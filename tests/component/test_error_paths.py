"""Tests for validation and conversation edge cases."""

import json
from unittest.mock import AsyncMock, patch

import pytest
import voluptuous as vol
from homeassistant.exceptions import HomeAssistantError, TemplateError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations import (
    _Conversation,
    async_setup_entry,
)
from custom_components.alexa_actionable_conversations.config_flow import (
    _validate_conversation,
)
from custom_components.alexa_actionable_conversations.const import (
    CONF_ALEXA_ENTITY_ID,
    CONF_ANY_ACTIONS,
    CONF_CONDITIONS,
    CONF_DEVICE_ID,
    CONF_INVOCATION_NAME,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_NONE_ACTIONS,
    CONF_QUESTION,
    CONF_SKILL_ID,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    DOMAIN,
    EVENT_RESPONSE,
    INPUT_TEXT_ENTITY,
    RESPONSE_YES,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)

pytestmark = pytest.mark.usefixtures("notification_helper")


def _config(**overrides):
    """Return a valid Alexa Devices conversation config."""
    return {
        CONF_NAME: "Doorbell",
        CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
        CONF_QUESTION: "Should I turn on the light?",
        CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
        CONF_DEVICE_ID: "alexa-device",
        CONF_INVOCATION_NAME: "actionable notifications",
        CONF_YES_ACTIONS: [],
        CONF_NO_ACTIONS: [],
        **overrides,
    }


def _entry(**overrides) -> MockConfigEntry:
    """Create a group with one configured conversation."""
    config = _config(**overrides)
    name = config.pop(CONF_NAME)
    transport = config[CONF_TRANSPORT]
    invocation = config.get(CONF_INVOCATION_NAME, "")
    skill_id = config.get(CONF_SKILL_ID, "")
    return MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Devices",
        data={
            CONF_TRANSPORT: transport,
            CONF_INVOCATION_NAME: invocation,
            CONF_SKILL_ID: skill_id,
        },
        subentries_data=[{
            "subentry_id": "conversation",
            "subentry_type": SUBENTRY_TYPE_CONVERSATION,
            "title": name,
            "data": config,
        }],
    )


async def test_validation_reports_missing_fields(hass) -> None:
    """Require conversation details and the selected Alexa transport fields."""
    errors = await _validate_conversation(
        hass,
        {
            CONF_NAME: " ",
            CONF_QUESTION: "",
            CONF_TRIGGERS: [],
            CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
            CONF_ALEXA_ENTITY_ID: "",
            CONF_SKILL_ID: "",
        },
    )

    assert errors == {
        CONF_NAME: "required",
        CONF_QUESTION: "required",
        CONF_ALEXA_ENTITY_ID: "required",
    }


async def test_validation_requires_alexa_devices_fields(hass) -> None:
    """Require a device and invocation name for Alexa Devices."""
    errors = await _validate_conversation(
        hass,
        {
            **_config(),
            CONF_DEVICE_ID: "",
            CONF_INVOCATION_NAME: "",
        },
    )

    assert errors == {
        CONF_DEVICE_ID: "required",
    }


async def test_validation_rejects_unsupported_transport(hass) -> None:
    """Reject transport values outside the UI selector."""
    errors = await _validate_conversation(
        hass, _config(**{CONF_TRANSPORT: "unknown"})
    )

    assert errors == {CONF_TRANSPORT: "invalid_transport"}


async def test_validation_reports_invalid_triggers_and_actions(hass) -> None:
    """Show validation errors in the corresponding UI fields."""
    with (
        patch(
            "custom_components.alexa_actionable_conversations.config_flow.trigger.async_validate_trigger_config",
            side_effect=vol.Invalid("invalid trigger"),
        ),
        patch(
            "custom_components.alexa_actionable_conversations.config_flow.condition.async_validate_conditions_config",
            side_effect=vol.Invalid("invalid condition"),
        ),
        patch(
            "custom_components.alexa_actionable_conversations.config_flow.script.async_validate_actions_config",
            side_effect=vol.Invalid("invalid action"),
        ),
    ):
        errors = await _validate_conversation(
            hass, _config(**{CONF_CONDITIONS: [{"condition": "state"}]})
        )

    assert errors == {
        CONF_TRIGGERS: "invalid_triggers",
        CONF_CONDITIONS: "invalid_conditions",
        CONF_ANY_ACTIONS: "invalid_actions",
        CONF_YES_ACTIONS: "invalid_actions",
        CONF_NO_ACTIONS: "invalid_actions",
        CONF_NONE_ACTIONS: "invalid_actions",
    }


async def test_alexa_media_player_launch(hass) -> None:
    """Launch the configured skill through Alexa Media Player."""
    service_calls = []
    hass.services.async_register(
        "media_player",
        "play_media",
        lambda call: service_calls.append(call),
    )
    conversation = _Conversation(
        hass,
        _entry(
            **{
                CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
                CONF_ALEXA_ENTITY_ID: "media_player.echo",
                CONF_SKILL_ID: "amzn1.ask.skill.example",
            }
        ),
        _config(
            **{
                CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
                CONF_ALEXA_ENTITY_ID: "media_player.echo",
                CONF_SKILL_ID: "amzn1.ask.skill.example",
            }
        ),
    )
    await conversation.async_launch(None)

    assert service_calls[0].data == {
        "media_content_type": "skill",
        "media_content_id": "amzn1.ask.skill.example",
        "entity_id": "media_player.echo",
    }


async def test_alexa_media_player_launch_requires_shared_skill_id(hass) -> None:
    """Explain where to configure the shared skill ID when it is missing."""
    config = _config(
        **{
            CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
            CONF_ALEXA_ENTITY_ID: "media_player.echo",
            CONF_SKILL_ID: "",
        }
    )
    conversation = _Conversation(hass, _entry(**config), config)

    try:
        await conversation.async_launch(None)
    except HomeAssistantError as err:
        assert "Alexa general settings" in str(err)
    else:
        raise AssertionError("Expected missing shared skill ID to fail")


async def test_alexa_devices_launch_requires_shared_invocation_name(hass) -> None:
    """Explain where to configure the invocation name when it is missing."""
    config = _config(**{CONF_INVOCATION_NAME: ""})
    conversation = _Conversation(hass, _entry(**config), config)
    with pytest.raises(HomeAssistantError, match="Alexa Devices general settings"):
        await conversation.async_launch(None)


async def test_unsupported_launch_transport_raises(hass) -> None:
    """Fail explicitly when a stored entry contains an unknown transport."""
    conversation = _Conversation(
        hass,
        _entry(**{CONF_TRANSPORT: "unknown"}),
        _config(**{CONF_TRANSPORT: "unknown"}),
    )

    try:
        await conversation.async_launch(None)
    except HomeAssistantError as err:
        assert "Unsupported Alexa transport" in str(err)
    else:
        raise AssertionError("Expected unsupported transport to fail")


async def test_existing_input_text_helper_is_updated_by_its_service(hass) -> None:
    """Use the helper service when the expected entity already exists."""
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.states.async_set(INPUT_TEXT_ENTITY, "{}")
    service_calls = []

    async def set_value(call):
        service_calls.append(call.data)
        hass.states.async_set(INPUT_TEXT_ENTITY, call.data["value"])

    hass.services.async_register("input_text", "set_value", set_value)
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()

    assert len(service_calls) == 1
    assert json.loads(service_calls[0]["value"])["text"] == "Should I turn on the light?"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_input_text_service_failure_clears_active_question(hass) -> None:
    """Release the active question if updating an existing helper fails."""
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.states.async_set(INPUT_TEXT_ENTITY, "{}")

    async def fail_set_value(_call):
        raise HomeAssistantError("helper unavailable")

    hass.services.async_register("input_text", "set_value", fail_set_value)
    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()

    assert hass.data[DOMAIN]["coordinator"].active is None
    notify.assert_called_once()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_template_error_does_not_launch_question(hass) -> None:
    """Skip a question whose template cannot be rendered."""
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    with patch(
        "custom_components.alexa_actionable_conversations.Template.async_render",
        side_effect=TemplateError("invalid template"),
    ):
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()

    assert hass.states.get(INPUT_TEXT_ENTITY).state == "unknown"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_oversized_question_creates_notification(hass) -> None:
    """Do not publish state when the question exceeds the AAN limit."""
    entry = _entry(**{CONF_QUESTION: "x" * 255})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()

    assert hass.states.get(INPUT_TEXT_ENTITY).state == "unknown"
    notify.assert_called_once()
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("helper_state", [None, "unavailable"])
async def test_missing_helper_does_not_launch_question(hass, helper_state) -> None:
    """Report a missing helper, including the restored state of a removed one."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    if helper_state is None:
        hass.states.async_remove(INPUT_TEXT_ENTITY)
    else:
        hass.states.async_set(INPUT_TEXT_ENTITY, helper_state, {"restored": True})

    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()

    assert not launches
    assert "missing or unavailable" in str(notify.call_args)
    assert hass.data[DOMAIN]["coordinator"].active is None
    await hass.config_entries.async_unload(entry.entry_id)


@pytest.mark.parametrize("notification_helper", [100], indirect=True)
async def test_question_rejected_by_helper_is_not_launched(hass) -> None:
    """Do not launch Alexa if a short helper silently discards the question."""
    launches = []
    hass.services.async_register(
        "alexa_devices", "send_text_command", lambda call: launches.append(call.data)
    )
    entry = _entry(**{CONF_QUESTION: "Should I turn on the light? " * 3})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()

    assert not launches
    assert "did not accept the question" in str(notify.call_args)
    assert hass.data[DOMAIN]["coordinator"].active is None
    await hass.config_entries.async_unload(entry.entry_id)


async def test_alexa_launch_failure_creates_notification(hass) -> None:
    """Surface launch failures instead of leaving a pending request."""
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire("doorbell")
        await hass.async_block_till_done()

    conversation = hass.data[DOMAIN]["coordinator"]
    assert conversation.active is None
    notify.assert_called_once()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_response_errors_and_unrecognized_events(hass) -> None:
    """Ignore mismatched and unsupported events, then surface action failures."""
    entry = _entry(
        **{
            CONF_YES_ACTIONS: [
                {
                    "action": "test_conversation.missing",
                }
            ]
        }
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda _call: None,
    )
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)

    for event_data in (
        {
            "event_id": "other-event",
            "event_response_type": RESPONSE_YES,
        },
        {
            "event_id": "stale-event",
            "event_response_type": RESPONSE_YES,
        },
        {
            "event_id": state["event"],
            "event_response_type": "UnknownResponse",
        },
    ):
        hass.bus.async_fire(EVENT_RESPONSE, event_data)
        await hass.async_block_till_done()

    assert hass.data[DOMAIN]["coordinator"].active is not None
    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        hass.bus.async_fire(
            EVENT_RESPONSE,
            {
                "event_id": state["event"],
                "event_response": RESPONSE_YES,
                "event_response_type": RESPONSE_YES,
            },
        )
        await hass.async_block_till_done()

    assert hass.data[DOMAIN]["coordinator"].active is None
    notify.assert_called_once()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_timeout_releases_queue_and_ignores_stale_timeout(hass) -> None:
    """Start queued work after a timeout and ignore old timeout callbacks."""
    launches = []
    hass.services.async_register(
        "alexa_devices",
        "send_text_command",
        lambda call: launches.append(call.data),
    )
    entry = _entry()
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    conversation = hass.data[DOMAIN]["coordinator"]
    first_state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    hass.bus.async_fire("doorbell")
    await hass.async_block_till_done()
    await conversation.async_handle_timeout("old-request")
    assert conversation.active is not None
    assert len(launches) == 1

    with patch(
        "custom_components.alexa_actionable_conversations.persistent_notification.async_create"
    ) as notify:
        await conversation.async_handle_timeout(first_state["event"])
        await hass.async_block_till_done()
    notify.assert_called_once()

    second_state = json.loads(hass.states.get(INPUT_TEXT_ENTITY).state)
    assert len(launches) == 2
    assert second_state["event"] != first_state["event"]
    await hass.config_entries.async_unload(entry.entry_id)


async def test_setup_fails_if_no_trigger_was_attached(hass) -> None:
    """Fail the entry setup if none of its configured triggers initialize."""
    entry = _entry()
    entry.add_to_hass(hass)
    with patch(
        "custom_components.alexa_actionable_conversations.trigger.async_initialize_triggers",
        new_callable=AsyncMock,
        return_value=None,
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)

    assert entry.state.value == "setup_error"
