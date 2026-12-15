"""Component tests for trigger, Alexa launch, and response handling."""

import asyncio
import json

from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations.const import (
    CONF_DEVICE_ID,
    CONF_ALEXA_ENTITY_ID,
    CONF_ENABLED,
    CONF_INVOCATION_NAME,
    CONF_INVOCATION_PREFIX,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_QUESTION,
    CONF_SKILL_ID,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    DEFAULT_INVOCATION_PREFIX,
    DOMAIN,
    EVENT_RESPONSE,
    INPUT_TEXT_ENTITY,
    RESPONSE_NO,
    RESPONSE_YES,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)


def _conversation_entry(*, domain, title, data):
    """Create one conversation in its native Alexa Devices group."""
    config = dict(data)
    invocation = config.pop(CONF_INVOCATION_NAME)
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

    assert hass.states.get(INPUT_TEXT_ENTITY) is None

    subentry = next(iter(entry.subentries.values()))
    hass.config_entries.async_update_subentry(
        entry, subentry, data={**subentry.data, CONF_ENABLED: True}
    )
    await hass.async_block_till_done()
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()

    assert len(launches) == 1
    assert hass.states.get(INPUT_TEXT_ENTITY) is not None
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
    coordinator = hass.data[DOMAIN]["coordinator"]
    event_id = coordinator.active.event_id
    hass.config_entries.async_remove_subentry(entry, "door")
    await hass.async_block_till_done()
    assert len(launches) == 1
    await coordinator.async_handle_timeout(event_id)
    assert [call[CONF_DEVICE_ID] for call in launches] == ["door", "window"]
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
