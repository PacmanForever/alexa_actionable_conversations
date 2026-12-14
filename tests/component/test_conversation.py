"""Component tests for trigger, Alexa launch, and response handling."""

import json

from homeassistant.config_entries import ConfigEntryState
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations.const import (
    CONF_DEVICE_ID,
    CONF_ENABLED,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_QUESTION,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    DOMAIN,
    EVENT_RESPONSE,
    INPUT_TEXT_ENTITY,
    RESPONSE_NO,
    RESPONSE_YES,
    TRANSPORT_ALEXA_DEVICES,
)


async def test_disabled_conversation_does_not_start(hass) -> None:
    """Keep disabled conversations idle, then start when enabled in options."""
    launches = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: launches.append(call.data),
    )
    entry = MockConfigEntry(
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

    hass.config_entries.async_update_entry(
        entry, data={**entry.data, CONF_ENABLED: True}
    )
    await hass.async_block_till_done()
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()

    assert len(launches) == 1
    assert hass.states.get(INPUT_TEXT_ENTITY) is not None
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
    entry = MockConfigEntry(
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
    entry = MockConfigEntry(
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
    entry = MockConfigEntry(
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
    entry = MockConfigEntry(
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
