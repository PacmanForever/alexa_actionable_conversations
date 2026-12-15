"""Component tests for integration and conversation configuration."""

import json
from pathlib import Path

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.helpers.translation import async_get_translations
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations.config_flow import (
    _actions_schema,
    _basic_schema,
    _global_schema,
    _question_schema,
    _transport_schema,
)
from custom_components.alexa_actionable_conversations.const import (
    CONF_DEVICE_ID,
    CONF_ENABLED,
    CONF_INVOCATION_NAME,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_QUESTION,
    CONF_SKILL_ID,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    DOMAIN,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)


def _defaults(schema) -> dict:
    return {
        key.schema: key.default() if callable(key.default) else key.default
        for key in schema.schema
    }


async def _finish_conversation(hass, result, name, question, previous_question=None):
    """Complete a conversation creation or reconfiguration flow."""
    manager = hass.config_entries.subentries
    result = await manager.async_configure(
        result["flow_id"],
        {CONF_NAME: name, CONF_ENABLED: True},
    )
    assert result["step_id"] == "alexa"
    if previous_question is not None:
        assert _defaults(result["data_schema"])[CONF_DEVICE_ID] == "alexa-device"
    result = await manager.async_configure(
        result["flow_id"],
        {CONF_DEVICE_ID: "alexa-device"},
    )
    assert result["step_id"] == "question"
    if previous_question is not None:
        assert _defaults(result["data_schema"])[CONF_QUESTION] == previous_question
        assert _defaults(result["data_schema"])[CONF_TRIGGERS] == [
            {"platform": "event", "event_type": "doorbell"}
        ]
    result = await manager.async_configure(
        result["flow_id"],
        {CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}], CONF_QUESTION: question},
    )
    assert result["step_id"] == "actions"
    if previous_question is not None:
        assert _defaults(result["data_schema"])[CONF_YES_ACTIONS] == []
        assert _defaults(result["data_schema"])[CONF_NO_ACTIONS] == []
    return await manager.async_configure(
        result["flow_id"], {CONF_YES_ACTIONS: [], CONF_NO_ACTIONS: []}
    )


async def test_global_setup_and_optional_skill_id(hass) -> None:
    """Set up the integration without a skill ID and edit or clear it later."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert set(_defaults(result["data_schema"])) == {CONF_TRANSPORT}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}
    )
    assert set(_defaults(result["data_schema"])) == {CONF_SKILL_ID}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    entry = result["result"]
    await hass.async_block_till_done()
    entries = hass.config_entries.async_entries(DOMAIN)
    assert {item.data[CONF_TRANSPORT] for item in entries} == {
        TRANSPORT_ALEXA_MEDIA, TRANSPORT_ALEXA_DEVICES
    }

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SKILL_ID: "skill-id"}
    )
    assert result["data"][CONF_SKILL_ID] == "skill-id"
    result = await hass.config_entries.options.async_init(entry.entry_id)
    marker = next(iter(result["data_schema"].schema))
    assert marker.description["suggested_value"] == "skill-id"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["data"][CONF_SKILL_ID] == ""


async def test_duplicate_main_entry_is_rejected(hass) -> None:
    for transport in (TRANSPORT_ALEXA_MEDIA, TRANSPORT_ALEXA_DEVICES):
        MockConfigEntry(
            domain=DOMAIN, unique_id=transport, data={CONF_TRANSPORT: transport}
        ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    translations = await async_get_translations(hass, "ca", "config", {DOMAIN})
    assert translations[f"component.{DOMAIN}.config.abort.single_instance_allowed"] == (
        "Aquesta integració ja està configurada."
    )


async def test_deleted_group_can_be_recreated_without_recreating_it_automatically(hass) -> None:
    """Bootstrap both groups once and let the user delete and re-add either."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INVOCATION_NAME: "actionable notifications"}
    )
    await hass.async_block_till_done()
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 2
    devices = next(entry for entry in entries if entry.data[CONF_TRANSPORT] == TRANSPORT_ALEXA_DEVICES)
    media = next(entry for entry in entries if entry.data[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA)
    assert devices.data[CONF_INVOCATION_NAME] == "actionable notifications"
    options = await hass.config_entries.options.async_init(devices.entry_id)
    assert set(_defaults(options["data_schema"])) == {CONF_INVOCATION_NAME}
    options = await hass.config_entries.options.async_configure(
        options["flow_id"], {CONF_INVOCATION_NAME: "new invocation"}
    )
    assert options["data"][CONF_INVOCATION_NAME] == "new invocation"
    assert CONF_SKILL_ID not in options["data"]

    await hass.config_entries.async_remove(media.entry_id)
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    await hass.config_entries.async_reload(devices.entry_id)
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1

    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SKILL_ID: "skill-id"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    assert len(hass.config_entries.async_entries(DOMAIN)) == 2
    assert result["result"].data[CONF_SKILL_ID] == "skill-id"


async def test_catalan_subentry_translations(hass) -> None:
    """Expose translated creation, reconfiguration and subsequent steps."""
    translations = await async_get_translations(
        hass, "ca", "config_subentries", {DOMAIN}
    )
    prefix = f"component.{DOMAIN}.config_subentries.conversation"
    assert translations[f"{prefix}.initiate_flow.user"] == "Nova conversa"
    assert translations[f"{prefix}.step.reconfigure.title"] == "Detalls de la conversa"
    assert translations[f"{prefix}.step.question.data.question"] == "Pregunta"
    english = await async_get_translations(hass, "en", "config_subentries", {DOMAIN})
    assert english[f"{prefix}.initiate_flow.user"] == "New conversation"


@pytest.mark.parametrize("language", ["ca", "es", "en"])
async def test_all_form_fields_have_translations(hass, language) -> None:
    """Every form field has an explicit, nonempty label in each language."""
    root = Path(__file__).parents[2] / "custom_components" / DOMAIN
    translations = json.loads((root / "translations" / f"{language}.json").read_text())
    base = json.loads((root / "strings.json").read_text())

    def check_keys(reference, translated):
        assert set(translated) == set(reference)
        for key, value in reference.items():
            if isinstance(value, dict):
                check_keys(value, translated[key])
            else:
                assert isinstance(translated[key], str) and translated[key].strip()

    check_keys(base, translations)
    user_flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    schemas = {
        ("config", "user"): [user_flow["data_schema"]],
        ("config", "settings"): [
            _global_schema({}, TRANSPORT_ALEXA_MEDIA),
            _global_schema({}, TRANSPORT_ALEXA_DEVICES),
        ],
        ("options", "init"): [
            _global_schema({}, TRANSPORT_ALEXA_MEDIA),
            _global_schema({}, TRANSPORT_ALEXA_DEVICES),
        ],
        ("config_subentries", "user"): [_basic_schema({})],
        ("config_subentries", "reconfigure"): [_basic_schema({})],
        ("config_subentries", "alexa"): [
            _transport_schema({CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}),
            _transport_schema({CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}),
        ],
        ("config_subentries", "question"): [_question_schema({})],
        ("config_subentries", "actions"): [_actions_schema({})],
    }
    for (category, step), step_schemas in schemas.items():
        loaded = await async_get_translations(hass, language, category, {DOMAIN})
        prefix = f"component.{DOMAIN}.{category}"
        if category == "config_subentries":
            prefix += ".conversation"
        step_data = translations[category]
        if category == "config_subentries":
            step_data = step_data["conversation"]
        labels = step_data["step"][step]["data"]
        for schema in step_schemas:
            for field in _defaults(schema):
                assert labels[field].strip()
                assert loaded[f"{prefix}.step.{step}.data.{field}"] == labels[field]


async def test_multiple_conversations_and_reconfiguration(hass) -> None:
    """Create two independent subentries and edit one without affecting the other."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES, CONF_INVOCATION_NAME: "actionable notifications"},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    manager = hass.config_entries.subentries
    for name in ("Door", "Window"):
        result = await manager.async_init(
            (entry.entry_id, SUBENTRY_TYPE_CONVERSATION), context={"source": SOURCE_USER}
        )
        result = await _finish_conversation(hass, result, name, f"Question {name}?")
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()

    assert len(entry.subentries) == 2
    door = next(item for item in entry.subentries.values() if item.title == "Door")
    window = next(item for item in entry.subentries.values() if item.title == "Window")
    result = await manager.async_init(
        (entry.entry_id, SUBENTRY_TYPE_CONVERSATION),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": door.subentry_id},
    )
    assert _defaults(result["data_schema"])[CONF_NAME] == "Door"
    result = await _finish_conversation(
        hass, result, "Door edited", "New question?", "Question Door?"
    )
    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert door.title == "Door edited"
    assert door.data[CONF_QUESTION] == "New question?"
    assert window.data[CONF_QUESTION] == "Question Window?"
    assert entry.data[CONF_INVOCATION_NAME] == "actionable notifications"
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)


async def test_legacy_configuration_is_not_modified(hass) -> None:
    """Ask for a fresh setup instead of silently deleting old beta data."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Old title",
        data={
            CONF_NAME: "Old title",
            CONF_ENABLED: True,
            CONF_QUESTION: "Old question?",
            CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}],
            CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES,
            CONF_DEVICE_ID: "alexa-device",
            CONF_INVOCATION_NAME: "actionable notifications",
            CONF_YES_ACTIONS: [],
            CONF_NO_ACTIONS: [],
            CONF_SKILL_ID: "old-skill",
        },
        options={
            CONF_NAME: "Edited title",
            CONF_QUESTION: "Edited question?",
            CONF_ENABLED: False,
            CONF_SKILL_ID: "new-skill",
        },
    )
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.data[CONF_QUESTION] == "Old question?"
    assert entry.options[CONF_QUESTION] == "Edited question?"
    assert entry.options[CONF_SKILL_ID] == "new-skill"
