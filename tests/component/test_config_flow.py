"""Component tests for the conversation configuration flow."""

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations.config_flow import (
    _conversation_schema,
)
from custom_components.alexa_actionable_conversations import _async_update_listener
from custom_components.alexa_actionable_conversations.const import (
    CONF_DEVICE_ID,
    CONF_INVOCATION_NAME,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_QUESTION,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    DOMAIN,
    TRANSPORT_ALEXA_DEVICES,
)


async def test_user_flow_creates_conversation(hass) -> None:
    """Create a conversation with a generic event trigger and both actions."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Front door",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Someone is at the door. Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            "device_id": "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )

    assert result["type"] == "create_entry"
    assert result["title"] == "Front door"
    assert result["data"][CONF_TRIGGERS] == [
        {"platform": "event", "event_type": "doorbell"}
    ]


def test_options_flow_schema_uses_saved_values() -> None:
    """Keep the saved trigger and question as editable UI defaults."""
    schema = _conversation_schema(
        {
            CONF_NAME: "Front door",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            CONF_INVOCATION_NAME: "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        }
    )

    defaults = {
        key.schema: key.default() if callable(key.default) else key.default
        for key in schema.schema
        if key.schema
        in (CONF_NAME, CONF_QUESTION, CONF_DEVICE_ID, CONF_INVOCATION_NAME)
    }

    assert defaults[CONF_NAME] == "Front door"
    assert defaults[CONF_QUESTION] == "Turn on the light?"
    assert defaults[CONF_DEVICE_ID] == "alexa-device"
    assert defaults[CONF_INVOCATION_NAME] == "actionable notifications"


async def test_only_one_conversation_is_allowed_in_mvp(hass) -> None:
    """Keep the single Alexa helper state from being overwritten by entries."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Front door",
        unique_id=DOMAIN,
        data={CONF_NAME: "Front door"},
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


async def test_options_flow_edits_conversation(hass) -> None:
    """Edit a saved conversation through the integration options UI."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Front door",
        unique_id=DOMAIN,
        data={
            CONF_NAME: "Front door",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            "device_id": "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Entry alarm",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            "device_id": "alexa-device",
            "invocation_name": "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_QUESTION] == "Should I turn on the light?"
    assert entry.title == "Entry alarm"


async def test_options_update_reloads_entry(hass) -> None:
    """Reload the integration after its conversation options change."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Front door",
        data={CONF_NAME: "Front door"},
    )
    with patch.object(
        hass.config_entries, "async_reload", new_callable=AsyncMock
    ) as reload_entry:
        await _async_update_listener(hass, entry)

    reload_entry.assert_awaited_once_with(entry.entry_id)
