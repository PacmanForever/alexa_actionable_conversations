"""Component tests for trigger, Alexa launch, and response handling."""

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntryState
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.alexa_actionable_conversations.const import (
    CONF_DEVICE_ID,
    CONF_ALEXA_ENTITY_ID,
    CONF_ANY_ACTIONS,
    CONF_CHAIN_LIMIT,
    CONF_CONDITIONS,
    CONF_DATE_TIME_NEXT,
    CONF_DELAY_SECONDS,
    CONF_DURATION_NEXT,
    CONF_ENABLED,
    CONF_INVOCATION_NAME,
    CONF_INVOCATION_PREFIX,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_NO_NEXT,
    CONF_NONE_ACTIONS,
    CONF_NONE_NEXT,
    CONF_NUMERIC_NEXT,
    CONF_QUESTION,
    CONF_RESPONSE_ACTIONS,
    CONF_RESPONSE_NEXT,
    CONF_SELECT_NEXT,
    CONF_SKILL_ID,
    CONF_STRING_NEXT,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    CONF_YES_NEXT,
    DEFAULT_INVOCATION_PREFIX,
    DOMAIN,
    EVENT_RESPONSE,
    INPUT_TEXT_ENTITY,
    MAX_CHAIN_LIMIT,
    RESPONSE_DATE_TIME,
    RESPONSE_DURATION,
    RESPONSE_NONE,
    RESPONSE_NUMERIC,
    RESPONSE_NO,
    RESPONSE_SELECT,
    RESPONSE_STRING,
    RESPONSE_TIMEOUT_SECONDS,
    RESPONSE_TIMEOUT,
    RESPONSE_YES,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)

pytestmark = pytest.mark.usefixtures("notification_helper")


def _conversation_entry(*, domain, title, data, options=None):
    """Create one conversation in its native Alexa Devices group."""
    config = dict(data)
    invocation = config.pop(CONF_INVOCATION_NAME, "actionable notifications")
    invocation_prefix = config.pop(
        CONF_INVOCATION_PREFIX, DEFAULT_INVOCATION_PREFIX
    )
    config.pop(CONF_NAME, None)
    return MockConfigEntry(
        domain=domain,
        title="Alexa Devices",
        data={
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_INVOCATION_NAME: invocation,
            CONF_INVOCATION_PREFIX: invocation_prefix,
        },
        options=options or {},
        subentries_data=[{
            "subentry_id": "conversation",
            "subentry_type": SUBENTRY_TYPE_CONVERSATION,
            "title": title,
            "data": config,
        }],
    )


async def test_disabled_conversation_does_not_start(hass) -> None:
    """Keep disabled conversations idle, then start when enabled in options."""
    launches = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: launches.append(call.data),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_ENABLED: False,
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.LOADED

    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()

    assert hass.states.get(INPUT_TEXT_ENTITY).state == "unknown"

    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry, subentry, data={**subentry.data, CONF_ENABLED: True}
    )
    await hass.async_block_till_done()
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()

    assert len(launches) == 1
    assert hass.states.get(INPUT_TEXT_ENTITY).state != "unknown"
    await hass.config_entries.async_unload(entry.entry_id)


def _multiple_conversation_entry():
    """Create two independent conversations sharing the Alexa state."""
    return MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Actionable Conversations",
        data={CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES, CONF_INVOCATION_NAME: "actionable notifications"},
        subentries_data=[
            {
                "subentry_id": name,
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": name,
                "unique_id": name,
                "data": {
                    CONF_ENABLED: True,
                    CONF_TRIGGERS: [{"platform": "event", "event_type": name}],
                    CONF_QUESTION: f"Question {name}?",
                    CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
                    CONF_DEVICE_ID: name,
                    "invocation_name": "actionable notifications",
                    CONF_YES_ACTIONS: [
                        {"action": "test_conversation.record", "data": {"response": name}}
                    ],
                    CONF_NO_ACTIONS: [],
                },
            }
            for name in ("door", "window")
        ],
    )


async def test_conversations_share_queue_and_route_responses(hass) -> None:
    """A second conversation waits, then receives only its own response."""
    launches = []
    responses = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    hass.services.async_register(
        "test_conversation", "record", lambda call: responses.append(call.data["response"])
    )
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)

    hass.bus.async_fire("door")
    hass.bus.async_fire("window")
    await hass.async_block_till_done()
    first = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    assert first["text"] == "Question door?"
    assert [call[CONF_DEVICE_ID] for call in launches] == ["door"]

    hass.bus.async_fire(EVENT_RESPONSE, {"event_id": first["event"], "event_response_type": RESPONSE_YES})
    await hass.async_block_till_done()
    second = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    assert second["text"] == "Question window?"
    assert [call[CONF_DEVICE_ID] for call in launches] == ["door", "window"]
    assert responses == ["door"]

    hass.bus.async_fire(EVENT_RESPONSE, {"event_id": first["event"], "event_response_type": RESPONSE_YES})
    hass.bus.async_fire(EVENT_RESPONSE, {"event_id": second["event"], "event_response_type": RESPONSE_YES})
    await hass.async_block_till_done()
    assert responses == ["door", "window"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_any_response_actions_run_before_yes_or_no_only(hass) -> None:
    """Run shared actions before yes/no actions, but not for no response."""
    calls = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda _call: None
    )
    hass.services.async_register(
        "test_conversation",
        "record",
        lambda call: calls.append(call.data["result"]),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_DEVICE_ID: "echo",
            CONF_ANY_ACTIONS: [
                {"action": "test_conversation.record", "data": {"result": "any"}}
            ],
            CONF_YES_ACTIONS: [
                {"action": "test_conversation.record", "data": {"result": "yes"}}
            ],
            CONF_NO_ACTIONS: [
                {"action": "test_conversation.record", "data": {"result": "no"}}
            ],
            CONF_NONE_ACTIONS: [
                {"action": "test_conversation.record", "data": {"result": "none"}}
            ],
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    for response_type, expected in (
        (RESPONSE_YES, ["any", "yes"]),
        (RESPONSE_NO, ["any", "no"]),
        (RESPONSE_NONE, ["none"]),
    ):
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()
        state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
        hass.bus.async_fire(
            EVENT_RESPONSE,
            {
                "event_id": state["event"],
                "event_response_type": response_type,
            },
        )
        await hass.async_block_till_done()
        assert calls[-len(expected):] == expected

    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN]["coordinator"]
    await coordinator.async_handle_timeout(coordinator.active.event_id)
    await hass.async_block_till_done()
    assert calls == ["any", "yes", "any", "no", "none", "none"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_linked_conversation_can_start_without_a_trigger(hass) -> None:
    """Run a triggerless follow-up after the previous answer."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Devices",
        data={
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_INVOCATION_NAME: "actionable notifications",
        },
        subentries_data=[
            {
                "subentry_id": "first",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "First",
                "data": {
                    CONF_TRIGGERS: [{"platform": "event", "event_type": "first"}],
                    CONF_QUESTION: "First question?",
                    CONF_DEVICE_ID: "echo",
                    CONF_YES_ACTIONS: [],
                    CONF_NO_ACTIONS: [],
                    CONF_YES_NEXT: "",
                },
            },
            {
                "subentry_id": "followup",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "Follow-up",
                "data": {
                    CONF_TRIGGERS: [],
                    CONF_QUESTION: "Follow-up question?",
                    CONF_DEVICE_ID: "echo",
                    CONF_YES_ACTIONS: [],
                    CONF_NO_ACTIONS: [],
                },
            },
        ],
    )
    entry.add_to_hass(hass)
    first = entry.subentries["first"]
    hass.config_entries.async_update_subentry(
        entry,
        first,
        data={
            **first.data,
            CONF_YES_NEXT: f"{entry.entry_id}/followup",
        },
    )
    await hass.config_entries.async_setup(entry.entry_id)

    hass.bus.async_fire("first")
    await hass.async_block_till_done()
    first_state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {"event_id": first_state["event"], "event_response_type": RESPONSE_YES},
    )
    await hass.async_block_till_done()

    assert len(launches) == 2
    assert json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)["text"] == (
        "Follow-up question?"
    )
    assert hass.data[DOMAIN]["coordinator"].active.question.conversation.title == (
        "Follow-up"
    )
    await hass.config_entries.async_unload(entry.entry_id)


async def test_shared_continuation_fallback_and_no_response_are_separate(hass) -> None:
    """Use shared links for answers, with specific and no-response routes separate."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    hass.services.async_register("test_conversation", "record", lambda call: None)
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    door = entry.subentries["door"]
    hass.config_entries.async_update_subentry(
        entry,
        door,
        data={
            **door.data,
            CONF_RESPONSE_NEXT: f"{entry.entry_id}/window",
            CONF_NO_NEXT: f"{entry.entry_id}/door",
        },
    )
    await hass.config_entries.async_setup(entry.entry_id)

    hass.bus.async_fire("door")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {"event_id": state["event"], "event_response_type": RESPONSE_YES},
    )
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN]["coordinator"]
    assert coordinator.active.question.conversation.title == "window"

    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {"event_id": state["event"], "event_response_type": RESPONSE_NO},
    )
    await hass.async_block_till_done()

    hass.bus.async_fire("door")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {"event_id": state["event"], "event_response_type": RESPONSE_NO},
    )
    await hass.async_block_till_done()
    assert coordinator.active.question.conversation.title == "door"

    launches_before_no_response = len(launches)
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {"event_id": state["event"], "event_response_type": RESPONSE_NONE},
    )
    await hass.async_block_till_done()
    assert coordinator.active is None
    assert len(launches) == launches_before_no_response

    hass.bus.async_fire("door")
    await hass.async_block_till_done()
    await coordinator.async_handle_timeout(coordinator.active.event_id)
    await hass.async_block_till_done()
    assert coordinator.active is None
    assert len(launches) == launches_before_no_response + 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_linked_cycle_stops_at_configured_question_limit(hass) -> None:
    """Stop a self-linked conversation after its shared chain budget is spent."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Loop",
        options={CONF_CHAIN_LIMIT: 2},
        data={
            CONF_NAME: "Loop",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "loop"}],
            CONF_QUESTION: "Continue?",
            CONF_DEVICE_ID: "echo",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry,
        subentry,
        data={
            **subentry.data,
            CONF_YES_NEXT: f"{entry.entry_id}/conversation",
        },
    )
    await hass.config_entries.async_setup(entry.entry_id)

    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("loop")
        await hass.async_block_till_done()
        hass.bus.async_fire("loop")
        await hass.async_block_till_done()
        assert len(hass.data[DOMAIN]["coordinator"].queue) == 1
        for _ in range(2):
            state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
            hass.bus.async_fire(
                EVENT_RESPONSE,
                {"event_id": state["event"], "event_response_type": RESPONSE_YES},
            )
            await hass.async_block_till_done()

    assert len(launches) == 3
    assert (
        hass.data[DOMAIN]["coordinator"].active.question.chain.started_questions
        == 1
    )
    assert not hass.data[DOMAIN]["coordinator"].queue
    notify.assert_called_once()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_chain_limit_is_clamped_to_hard_maximum(hass) -> None:
    """Do not honor a chain limit above the integration's internal ceiling."""
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        options={CONF_CHAIN_LIMIT: MAX_CHAIN_LIMIT + 10},
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_DEVICE_ID: "echo",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    coordinator = hass.data[DOMAIN]["coordinator"]
    conversation = next(iter(coordinator.conversations.values()))
    assert coordinator._effective_chain_limit(conversation) == MAX_CHAIN_LIMIT
    await hass.config_entries.async_unload(entry.entry_id)


async def test_chain_never_exceeds_hard_question_limit(hass) -> None:
    """Stop a self-linked chain at 20 questions even with an oversized setting."""
    launches = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: launches.append(call.data),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Hard limit",
        options={CONF_CHAIN_LIMIT: MAX_CHAIN_LIMIT + 10},
        data={
            CONF_NAME: "Hard limit",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "hard_limit"}],
            CONF_QUESTION: "Continue?",
            CONF_DEVICE_ID: "echo",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry,
        subentry,
        data={
            **subentry.data,
            CONF_YES_NEXT: f"{entry.entry_id}/conversation",
        },
    )
    await hass.config_entries.async_setup(entry.entry_id)
    coordinator = hass.data[DOMAIN]["coordinator"]

    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("hard_limit")
        await hass.async_block_till_done()
        assert coordinator.active.question.chain.limit == MAX_CHAIN_LIMIT

        for _ in range(MAX_CHAIN_LIMIT):
            state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
            hass.bus.async_fire(
                EVENT_RESPONSE,
                {"event_id": state["event"], "event_response_type": RESPONSE_YES},
            )
            await hass.async_block_till_done()

    assert len(launches) == MAX_CHAIN_LIMIT
    assert coordinator.active is None
    assert not coordinator.queue
    assert any(
        "stopped after reaching its limit of 20 questions" in call.args[1]
        for call in notify.call_args_list
    )
    await hass.config_entries.async_unload(entry.entry_id)


async def test_other_response_types_preserve_values_for_actions(hass) -> None:
    """Pass non-binary values into actions and follow their configured links."""
    launches = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: launches.append(call.data),
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Devices",
        data={
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_INVOCATION_NAME: "actionable notifications",
        },
        subentries_data=[
            {
                "subentry_id": "typed",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "Typed response",
                "data": {
                    CONF_TRIGGERS: [{"platform": "event", "event_type": "typed"}],
                    CONF_QUESTION: "What is the answer?",
                    CONF_DEVICE_ID: "echo",
                    CONF_YES_ACTIONS: [],
                    CONF_NO_ACTIONS: [],
                    CONF_RESPONSE_ACTIONS: [],
                },
            },
            {
                "subentry_id": "followup",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "Follow-up",
                "data": {
                    CONF_TRIGGERS: [],
                    CONF_QUESTION: "Follow-up question?",
                    CONF_DEVICE_ID: "echo",
                    CONF_YES_ACTIONS: [],
                    CONF_NO_ACTIONS: [],
                },
            },
        ],
    )
    entry.add_to_hass(hass)
    typed = entry.subentries["typed"]
    linked_ref = f"{entry.entry_id}/followup"
    hass.config_entries.async_update_subentry(
        entry,
        typed,
        data={
            **typed.data,
            CONF_SELECT_NEXT: linked_ref,
            CONF_NUMERIC_NEXT: linked_ref,
            CONF_DURATION_NEXT: linked_ref,
            CONF_DATE_TIME_NEXT: linked_ref,
            CONF_STRING_NEXT: linked_ref,
        },
    )
    await hass.config_entries.async_setup(entry.entry_id)
    conversation = hass.data[DOMAIN]["coordinator"].conversations[
        f"{entry.entry_id}/typed"
    ]
    run_response = AsyncMock()
    conversation.response_script.async_run = run_response

    expected = [
        (RESPONSE_SELECT, "kitchen"),
        (RESPONSE_NUMERIC, 42),
        (RESPONSE_DURATION, 300),
        (RESPONSE_DATE_TIME, "2026-12-14T09:00:00"),
        (RESPONSE_STRING, "free text"),
    ]
    for response_type, response_value in expected:
        hass.bus.async_fire("typed")
        await hass.async_block_till_done()
        state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
        hass.bus.async_fire(
            EVENT_RESPONSE,
            {
                "event_id": state["event"],
                "event_response_type": response_type,
                "event_response": response_value,
            },
        )
        await hass.async_block_till_done()
        assert json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)["text"] == (
            "Follow-up question?"
        )
        followup_state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
        hass.bus.async_fire(
            EVENT_RESPONSE,
            {
                "event_id": followup_state["event"],
                "event_response_type": RESPONSE_NO,
            },
        )
        await hass.async_block_till_done()

    assert [
        (
            call.args[0]["alexa_response_type"],
            call.args[0]["alexa_response"],
        )
        for call in run_response.call_args_list
    ] == expected
    assert len(launches) == len(expected) * 2
    await hass.config_entries.async_unload(entry.entry_id)


async def test_none_response_and_timeout_use_their_own_action_route(hass) -> None:
    """Run and link no-response actions for cancellation and timeouts."""
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda _call: None
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Devices",
        data={
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_INVOCATION_NAME: "actionable notifications",
        },
        subentries_data=[
            {
                "subentry_id": "no_response",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "No response",
                "data": {
                    CONF_TRIGGERS: [
                        {"platform": "event", "event_type": "no_response"}
                    ],
                    CONF_QUESTION: "Continue?",
                    CONF_DEVICE_ID: "echo",
                    CONF_YES_ACTIONS: [],
                    CONF_NO_ACTIONS: [],
                    CONF_NONE_ACTIONS: [],
                },
            },
            {
                "subentry_id": "followup",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "Follow-up",
                "data": {
                    CONF_TRIGGERS: [],
                    CONF_QUESTION: "Follow-up question?",
                    CONF_DEVICE_ID: "echo",
                    CONF_YES_ACTIONS: [],
                    CONF_NO_ACTIONS: [],
                },
            },
        ],
    )
    entry.add_to_hass(hass)
    conversation = entry.subentries["no_response"]
    hass.config_entries.async_update_subentry(
        entry,
        conversation,
        data={
            **conversation.data,
            CONF_NONE_NEXT: f"{entry.entry_id}/followup",
        },
    )
    await hass.config_entries.async_setup(entry.entry_id)
    conversation = hass.data[DOMAIN]["coordinator"].conversations[
        f"{entry.entry_id}/no_response"
    ]
    run_none = AsyncMock()
    conversation.none_script.async_run = run_none

    hass.bus.async_fire("no_response")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": state["event"],
            "event_response_type": RESPONSE_NONE,
        },
    )
    await hass.async_block_till_done()
    followup = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": followup["event"],
            "event_response_type": RESPONSE_NO,
        },
    )
    await hass.async_block_till_done()

    hass.bus.async_fire("no_response")
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN]["coordinator"]
    await coordinator.async_handle_timeout(coordinator.active.event_id)
    await hass.async_block_till_done()
    followup = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": followup["event"],
            "event_response_type": RESPONSE_NO,
        },
    )
    await hass.async_block_till_done()

    assert [
        call.args[0]["alexa_response_type"] for call in run_none.call_args_list
    ] == [RESPONSE_NONE, RESPONSE_TIMEOUT]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_groups_share_one_queue_and_survive_group_removal(hass) -> None:
    """Keep the other group's question queued until the removed one finishes."""
    calls = []
    hass.services.async_register(
        "alexa_devices", "send_text_command",
        lambda call: calls.append(("devices", call.data)),
    )
    hass.services.async_register(
        "media_player", "play_media",
        lambda call: calls.append(("media", call.data)),
    )
    devices = _multiple_conversation_entry()
    media = MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Media Player",
        data={CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA, CONF_SKILL_ID: "skill-id"},
        subentries_data=[{
            "subentry_id": "media",
            "subentry_type": SUBENTRY_TYPE_CONVERSATION,
            "title": "Media question",
            "data": {
                CONF_TRIGGERS: [{"platform": "event", "event_type": "media"}],
                CONF_QUESTION: "Media question?",
                CONF_ALEXA_ENTITY_ID: "media_player.echo",
                CONF_YES_ACTIONS: [],
                CONF_NO_ACTIONS: [],
            },
        }],
    )
    devices.add_to_hass(hass)
    media.add_to_hass(hass)
    await hass.config_entries.async_setup(devices.entry_id)
    await hass.async_block_till_done()
    hass.bus.async_fire("door")
    hass.bus.async_fire("media")
    await hass.async_block_till_done()
    first = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    assert [kind for kind, _ in calls] == ["devices"]

    await hass.config_entries.async_remove(devices.entry_id)
    await hass.async_block_till_done()
    assert [kind for kind, _ in calls] == ["devices"]
    hass.bus.async_fire(
        EVENT_RESPONSE, {"event_id": first["event"], "event_response_type": RESPONSE_YES}
    )
    await hass.async_block_till_done()
    assert [kind for kind, _ in calls] == ["devices", "media"]
    assert calls[-1][1]["media_content_id"] == "skill-id"
    assert json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)["text"] == "Media question?"
    await hass.config_entries.async_unload(media.entry_id)


async def test_devices_group_launch_settings_are_shared(hass) -> None:
    """Changing group settings updates the launch command for all conversations."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.config_entries.async_update_entry(
        entry,
        options={
            CONF_INVOCATION_NAME: "new skill",
            CONF_INVOCATION_PREFIX: "abre",
        },
    )
    await hass.async_block_till_done()
    hass.bus.async_fire("door")
    await hass.async_block_till_done()
    first = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire("window")
    hass.bus.async_fire(
        EVENT_RESPONSE, {"event_id": first["event"], "event_response_type": RESPONSE_NO}
    )
    await hass.async_block_till_done()
    assert [call["text_command"] for call in launches] == [
        "abre new skill",
        "abre new skill",
    ]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_editing_another_conversation_preserves_active_question(hass) -> None:
    """Changing one subentry does not cancel an unrelated active question."""
    hass.services.async_register("alexa_devices", "send_text_command", lambda _call: None)
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire("door")
    await hass.async_block_till_done()
    coordinator = hass.data[DOMAIN]["coordinator"]
    original = coordinator.active
    window = entry.subentries["window"]
    hass.config_entries.async_update_subentry(
        entry, window, data={**window.data, CONF_QUESTION: "Changed?"}
    )
    await hass.async_block_till_done()
    assert coordinator.active is original
    await hass.config_entries.async_unload(entry.entry_id)


async def test_subentry_names_reconcile_on_load_and_update(hass) -> None:
    """Keep conversation names clean while migrating existing subentries."""
    hass.config.language = "en"
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)

    await hass.config_entries.async_setup(entry.entry_id)
    door = entry.subentries["door"]
    assert door.data[CONF_NAME] == "door"
    assert door.title == "door\u2002\u2002▪️ ⚡ 🚀 ▪️"
    assert hass.data[DOMAIN]["coordinator"].conversations[
        f"{entry.entry_id}/door"
    ].title == "door"

    data = dict(door.data)
    data[CONF_TRIGGERS] = []
    data[CONF_RESPONSE_NEXT] = f"{entry.entry_id}/window"
    hass.config_entries.async_update_subentry(entry, door, data=data)
    await hass.async_block_till_done()

    assert door.title == "door\u2002\u2002▪️ ▪️ 🚀 🔗"
    assert door.data[CONF_NAME] == "door"
    assert entry.subentries["window"].title == "window\u2002\u2002🔗 ⚡ 🚀 ▪️"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_subentry_list_websocket_exposes_status_icons(
    hass, hass_ws_client
) -> None:
    """Return the status-marked title used by Home Assistant's subentry list."""
    hass.config.language = "en"
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    door = entry.subentries["door"]
    hass.config_entries.async_update_subentry(
        entry,
        door,
        data={**door.data, CONF_RESPONSE_NEXT: f"{entry.entry_id}/window"},
    )
    await hass.async_block_till_done()
    await async_setup_component(hass, "config", {})
    client = await hass_ws_client()

    await client.send_json(
        {
            "id": 1,
            "type": "config_entries/subentries/list",
            "entry_id": entry.entry_id,
        }
    )
    response = await client.receive_json()

    assert response["success"]
    assert {
        item["title"] for item in response["result"]
    } == {
        "door\u2002\u2002▪️ ⚡ 🚀 🔗",
        "window\u2002\u2002🔗 ⚡ 🚀 ▪️",
    }
    await hass.config_entries.async_unload(entry.entry_id)


async def test_removing_active_conversation_waits_before_starting_next(hass) -> None:
    """Keep the shared state reserved until the removed question finishes."""
    launches = []
    responses = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    hass.services.async_register(
        "test_conversation", "record", lambda call: responses.append(call.data)
    )
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire("door")
    hass.bus.async_fire("door")
    hass.bus.async_fire("window")
    await hass.async_block_till_done()
    first = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)

    hass.config_entries.async_remove_subentry(entry, "door")
    await hass.async_block_till_done()
    assert [call[CONF_DEVICE_ID] for call in launches] == ["door"]
    hass.bus.async_fire(
        EVENT_RESPONSE, {"event_id": first["event"], "event_response_type": RESPONSE_YES}
    )
    await hass.async_block_till_done()
    assert [call[CONF_DEVICE_ID] for call in launches] == ["door", "window"]
    assert responses == []
    assert json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)["text"] == "Question window?"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_removing_question_while_helper_update_is_pending(hass) -> None:
    """Do not overwrite a later question when removing an in-flight one."""
    first_started = asyncio.Event()
    release_first = asyncio.Event()
    writes = []
    launches = []
    hass.states.async_set(INPUT_TEXT_ENTITY, "{}")

    async def set_value(call):
        state = json.loads(call.data["value"])
        if state["text"] == "Question door?":
            first_started.set()
            await release_first.wait()
        writes.append(state["text"])
        hass.states.async_set(INPUT_TEXT_ENTITY, call.data["value"])

    hass.services.async_register("input_text", "set_value", set_value)
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    coordinator = hass.data[DOMAIN]["coordinator"]
    hass.bus.async_fire("door")
    await asyncio.wait_for(first_started.wait(), 1)
    hass.bus.async_fire("window")

    async def wait_for_queue():
        while not coordinator.queue:
            await asyncio.sleep(0)

    await asyncio.wait_for(wait_for_queue(), 1)
    hass.config_entries.async_remove_subentry(entry, "door")

    async def wait_for_removal():
        while coordinator.active is not None:
            await asyncio.sleep(0)

    await asyncio.wait_for(wait_for_removal(), 1)
    assert not launches
    release_first.set()
    await hass.async_block_till_done()

    assert writes == ["Question door?", "Question window?"]
    assert [call[CONF_DEVICE_ID] for call in launches] == ["window"]
    assert json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)["text"] == "Question window?"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_removed_active_question_times_out_before_next(hass) -> None:
    """Release the shared state even when a removed question is not answered."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = _multiple_conversation_entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire("door")
    hass.bus.async_fire("window")
    await hass.async_block_till_done()
    hass.config_entries.async_remove_subentry(entry, "door")
    await hass.async_block_till_done()
    assert len(launches) == 1
    async_fire_time_changed(
        hass,
        dt_util.utcnow() + timedelta(seconds=RESPONSE_TIMEOUT_SECONDS),
    )
    await hass.async_block_till_done()
    assert [call[CONF_DEVICE_ID] for call in launches] == ["door", "window"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_response_timeout_starts_after_skill_launch(hass) -> None:
    """Do not count skill launch time against the response timeout."""
    launch_started = asyncio.Event()
    release_launch = asyncio.Event()

    async def launch(call):
        launch_started.set()
        await release_launch.wait()

    hass.services.async_register("alexa_devices", "send_text_command", launch)
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_DEVICE_ID: "alexa-device",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    coordinator = hass.data[DOMAIN]["coordinator"]
    hass.bus.async_fire("doorbell")
    await asyncio.wait_for(launch_started.wait(), 1)

    async_fire_time_changed(
        hass,
        dt_util.utcnow() + timedelta(seconds=RESPONSE_TIMEOUT_SECONDS),
    )
    await asyncio.sleep(0)
    assert coordinator.active is not None

    release_launch.set()
    await hass.async_block_till_done()
    assert coordinator.active is not None

    async_fire_time_changed(
        hass,
        dt_util.utcnow() + timedelta(seconds=RESPONSE_TIMEOUT_SECONDS),
    )
    await hass.async_block_till_done()
    assert coordinator.active is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_event_trigger_launches_question_and_runs_yes_action(hass) -> None:
    """Launch AAN on a trigger, then run its configured yes action."""
    calls = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: calls.append(call.data),
    )
    hass.services.async_register(
        "test_conversation",
        "record",
        lambda call: calls.append({"response": call.data["response"]}),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [
                {
                    "action": "test_conversation.record",
                    "data": {"response": "yes"},
                }
            ],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()

    assert calls == [
        {
            CONF_DEVICE_ID: "alexa-device",
            "text_command": "open actionable notifications",
        }
    ]
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    assert state["text"] == "Should I turn on the light?"
    assert state["event"]
    assert "request_id" not in state

    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": state["event"],
            "event_response": RESPONSE_YES,
            "event_response_type": RESPONSE_YES,
        },
    )
    await hass.async_block_till_done()

    assert calls[-1] == {"response": "yes"}
    await hass.config_entries.async_unload(entry.entry_id)


async def test_event_trigger_only_launches_when_conditions_pass(hass) -> None:
    """Skip the question when its trigger conditions are false."""
    launches = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: launches.append(call.data),
    )
    hass.states.async_set("binary_sensor.door", "off")
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_CONDITIONS: [
                {
                    "condition": "state",
                    "entity_id": "binary_sensor.door",
                    "state": "on",
                }
            ],
            CONF_DELAY_SECONDS: 5,
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            CONF_INVOCATION_NAME: "actionable notifications",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    async_mock = SimpleNamespace(sleep=AsyncMock())
    with patch(
        "custom_components.alexa_actionable_conversations.asyncio",
        new=async_mock,
    ):
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()
        assert launches == []
        async_mock.sleep.assert_not_awaited()

        hass.states.async_set("binary_sensor.door", "on")
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()
        async_mock.sleep.assert_awaited_once_with(5)
    assert len(launches) == 1

    await hass.config_entries.async_unload(entry.entry_id)


async def test_no_response_action_is_optional(hass) -> None:
    """A no response with no configured action completes without running one."""
    calls = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: calls.append(call.data),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)

    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": state["event"],
            "event_response": RESPONSE_NO,
            "event_response_type": RESPONSE_NO,
        },
    )
    await hass.async_block_till_done()

    assert len(calls) == 1
    await hass.config_entries.async_unload(entry.entry_id)


async def test_no_response_runs_configured_action(hass) -> None:
    """Run the no action for the standard Alexa response event."""
    calls = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: calls.append(call.data),
    )
    hass.services.async_register(
        "test_conversation",
        "record",
        lambda call: calls.append({"response": call.data["response"]}),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [
                {
                    "action": "test_conversation.record",
                    "data": {"response": "no"},
                }
            ],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)

    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": state["event"],
            "event_response": RESPONSE_NO,
            "event_response_type": RESPONSE_NO,
        },
    )
    await hass.async_block_till_done()

    assert calls[-1] == {"response": "no"}
    await hass.config_entries.async_unload(entry.entry_id)


async def test_stale_response_does_not_run_an_action(hass) -> None:
    """Ignore responses whose event ID does not match the active question."""
    calls = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: calls.append(call.data),
    )
    hass.services.async_register(
        "test_conversation",
        "record",
        lambda call: calls.append({"response": call.data["response"]}),
    )
    entry = _conversation_entry(
        domain=DOMAIN,
        title="Doorbell",
        data={
            CONF_NAME: "Doorbell",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [
                {
                    "action": "test_conversation.record",
                    "data": {"response": "yes"},
                }
            ],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    hass.bus.async_fire(EVENT_RESPONSE, {})
    await hass.async_block_till_done()
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)

    hass.bus.async_fire(
        EVENT_RESPONSE,
        {
            "event_id": "stale-event",
            "event_response_type": RESPONSE_YES,
        },
    )
    await hass.async_block_till_done()

    assert len(calls) == 1
    await hass.config_entries.async_unload(entry.entry_id)
