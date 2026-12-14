"""Component tests for the conversation configuration flow."""

from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import SOURCE_USER
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations.config_flow import (
    _actions_schema,
    _basic_schema,
    _question_schema,
    _transport_schema,
)
from custom_components.alexa_actionable_conversations import _async_update_listener
from custom_components.alexa_actionable_conversations.const import (
    CONF_DEVICE_ID,
    CONF_ENABLED,
    CONF_ALEXA_ENTITY_ID,
    CONF_INVOCATION_NAME,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_QUESTION,
    CONF_SKILL_ID,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    DOMAIN,
    TRANSPORT_ALEXA_DEVICES,
)


def _schema_fields(schema) -> set[str]:
    """Return field names from a Home Assistant form schema."""
    return {key.schema for key in schema.schema}


def _schema_defaults(schema) -> dict[str, object]:
    """Return defaults from a Home Assistant form schema."""
    return {
        key.schema: key.default() if callable(key.default) else key.default
        for key in schema.schema
    }


async def test_user_flow_creates_conversation(hass) -> None:
    """Create a conversation through the four setup steps."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["step_id"] == "user"
    assert _schema_fields(result["data_schema"]) == {
        CONF_NAME,
        CONF_ENABLED,
        CONF_TRANSPORT,
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Front door",
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_ENABLED: True,
        },
    )
    assert result["step_id"] == "alexa"
    assert _schema_fields(result["data_schema"]) == {
        CONF_DEVICE_ID,
        CONF_INVOCATION_NAME,
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_DEVICE_ID: "alexa-device",
            CONF_INVOCATION_NAME: "actionable notifications",
        },
    )
    assert result["step_id"] == "question"
    assert _schema_fields(result["data_schema"]) == {CONF_TRIGGERS, CONF_QUESTION}

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Someone is at the door. Should I turn on the light?",
        },
    )
    assert result["step_id"] == "actions"
    assert _schema_fields(result["data_schema"]) == {
        CONF_YES_ACTIONS,
        CONF_NO_ACTIONS,
    }

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_YES_ACTIONS: [], CONF_NO_ACTIONS: []},
    )

    assert result["type"] == "create_entry"
    assert result["title"] == "Front door"
    assert result["data"][CONF_ENABLED] is True
    assert result["data"][CONF_TRIGGERS] == [
        {"platform": "event", "event_type": "doorbell"}
    ]


def test_schemas_use_saved_values_and_only_show_selected_transport() -> None:
    """Keep defaults while showing settings only for the chosen transport."""
    defaults = {
        CONF_NAME: "Front door",
        CONF_ENABLED: False,
        CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
        CONF_QUESTION: "Turn on the light?",
        CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
        CONF_DEVICE_ID: "alexa-device",
        CONF_INVOCATION_NAME: "actionable notifications",
        CONF_YES_ACTIONS: [],
        CONF_NO_ACTIONS: [],
    }
    basic = _basic_schema(defaults)
    transport = _transport_schema(defaults)
    question = _question_schema(defaults)
    actions = _actions_schema(defaults)

    basic_defaults = {
        key.schema: key.default() if callable(key.default) else key.default
        for key in basic.schema
    }
    assert basic_defaults[CONF_ENABLED] is False
    assert _schema_fields(transport) == {CONF_DEVICE_ID, CONF_INVOCATION_NAME}
    assert _schema_fields(question) == {CONF_TRIGGERS, CONF_QUESTION}
    assert _schema_fields(actions) == {CONF_YES_ACTIONS, CONF_NO_ACTIONS}

    media_schema = _transport_schema(
        {
            CONF_TRANSPORT: "alexa_media",
            CONF_ALEXA_ENTITY_ID: "media_player.echo",
            CONF_SKILL_ID: "skill-id",
        }
    )
    assert _schema_fields(media_schema) == {CONF_ALEXA_ENTITY_ID}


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
        options={CONF_SKILL_ID: "shared-skill-id"},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] == "menu"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "conversation"}
    )
    assert result["step_id"] == "conversation"
    assert _schema_defaults(result["data_schema"])[CONF_NAME] == "Front door"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Entry alarm",
            CONF_ENABLED: False,
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
        },
    )
    assert result["step_id"] == "alexa"
    alexa_defaults = _schema_defaults(result["data_schema"])
    assert alexa_defaults[CONF_DEVICE_ID] == "alexa-device"
    assert alexa_defaults[CONF_INVOCATION_NAME] == "actionable notifications"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_DEVICE_ID: "alexa-device",
            CONF_INVOCATION_NAME: "actionable notifications",
        },
    )
    question_defaults = _schema_defaults(result["data_schema"])
    assert question_defaults[CONF_TRIGGERS] == [
        {"platform": "event", "event_type": "doorbell"}
    ]
    assert question_defaults[CONF_QUESTION] == "Turn on the light?"
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_QUESTION: "Should I turn on the light?",
        },
    )
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
        },
    )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_QUESTION] == "Should I turn on the light?"
    assert result["data"][CONF_TRIGGERS] == [
        {"platform": "event", "event_type": "doorbell"}
    ]
    assert result["data"][CONF_ENABLED] is False
    assert result["data"][CONF_SKILL_ID] == "shared-skill-id"
    assert entry.title == "Entry alarm"


async def test_global_alexa_skill_id_can_be_configured(hass) -> None:
    """Keep the shared Alexa skill ID in the general integration options."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Front door",
        data={
            CONF_NAME: "Front door",
            CONF_TRANSPORT: "alexa_media",
            CONF_ALEXA_ENTITY_ID: "media_player.echo",
            CONF_SKILL_ID: "old-skill-id",
        },
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "alexa_settings"}
    )
    assert result["step_id"] == "alexa_settings"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SKILL_ID: "shared-skill-id"}
    )

    assert result["type"] == "create_entry"
    assert result["data"][CONF_SKILL_ID] == "shared-skill-id"


async def test_global_alexa_skill_id_is_required(hass) -> None:
    """Do not save an empty shared Alexa skill ID."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Front door",
        data={CONF_NAME: "Front door"},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "alexa_settings"}
    )

    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SKILL_ID: " "}
    )

    assert result["step_id"] == "alexa_settings"
    assert result["errors"] == {CONF_SKILL_ID: "required"}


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
