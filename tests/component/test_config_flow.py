"""Component tests for integration and conversation configuration."""

import json
from pathlib import Path

import pytest
from homeassistant.config_entries import SOURCE_RECONFIGURE, SOURCE_USER
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.helpers.translation import async_get_translations
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.alexa_actionable_conversations.config_flow import (
    _alexa_media_entity_ids,
    _actions_schema,
    _conversation_schema,
    _continuations_schema,
    _global_schema,
    _prompt_schema,
    _transport_schema,
    _triggers_schema,
    _validate_transport,
)
from custom_components.alexa_actionable_conversations.const import (
    CONF_ALEXA_ENTITY_ID,
    CONF_ANY_ACTIONS,
    CONF_CHAIN_LIMIT,
    CONF_CONDITIONS,
    CONF_DEVICE_ID,
    CONF_DELAY_SECONDS,
    CONF_ENABLED,
    CONF_INVOCATION_NAME,
    CONF_INVOCATION_PREFIX,
    CONF_NAME,
    CONF_NO_ACTIONS,
    CONF_NO_NEXT,
    CONF_NONE_ACTIONS,
    CONF_NONE_NEXT,
    CONF_QUESTION,
    CONF_RESPONSE_NEXT,
    CONF_SKILL_ID,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    CONF_YES_NEXT,
    DEFAULT_CHAIN_LIMIT,
    MAX_CHAIN_LIMIT,
    DOMAIN,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)
from custom_components.alexa_actionable_conversations.helpers import (
    conversation_display_title,
    conversation_ref,
)


async def test_alexa_media_selector_excludes_speaker_groups(hass) -> None:
    """Hide idle and active Alexa speaker groups while allowing individual Echos."""
    amp_entry = MockConfigEntry(domain="alexa_media")
    amp_entry.add_to_hass(hass)
    devices = device_registry.async_get(hass)
    entities = entity_registry.async_get(hass)

    def add_player(unique_id, *, model_id=None, group_members=None):
        device = devices.async_get_or_create(
            config_entry_id=amp_entry.entry_id,
            identifiers={("alexa_media", unique_id)},
            manufacturer="Amazon",
            model_id=model_id,
        )
        entity = entities.async_get_or_create(
            "media_player",
            "alexa_media",
            unique_id,
            device_id=device.id,
            suggested_object_id=unique_id,
        )
        hass.states.async_set(
            entity.entity_id,
            "idle",
            {} if group_members is None else {"group_members": group_members},
        )
        return entity.entity_id

    echo_id = add_player("echo")
    idle_group_id = add_player("idle_group", model_id="A3C9PE6TNYLTCH")
    active_group_id = add_player(
        "active_group", group_members=["media_player.active_group"]
    )
    active_member_id = add_player(
        "active_member",
        group_members=[active_group_id, "media_player.active_member"],
    )

    assert _alexa_media_entity_ids(hass) == sorted(
        [echo_id, active_member_id]
    )
    schema = _transport_schema({CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}, hass)
    marker = next(
        key for key in schema.schema if key.schema == CONF_ALEXA_ENTITY_ID
    )
    assert set(schema.schema[marker].config["include_entities"]) == {
        echo_id,
        active_member_id,
    }
    assert _validate_transport(
        hass,
        {
            CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
            CONF_ALEXA_ENTITY_ID: idle_group_id,
        },
    ) == {CONF_ALEXA_ENTITY_ID: "invalid_alexa_entity"}
    assert _validate_transport(
        hass,
        {
            CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
            CONF_ALEXA_ENTITY_ID: active_group_id,
        },
    ) == {CONF_ALEXA_ENTITY_ID: "invalid_alexa_entity"}
    assert not _validate_transport(
        hass,
        {
            CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA,
            CONF_ALEXA_ENTITY_ID: echo_id,
        },
    )


def _defaults(schema) -> dict:
    return {
        key.schema: key.default() if callable(key.default) else key.default
        for key in schema.schema
    }


def test_actions_schema_contains_only_response_actions() -> None:
    """Keep conversation links out of the response actions form."""
    defaults = _defaults(_actions_schema({}))
    assert {
        CONF_ANY_ACTIONS,
        CONF_NO_ACTIONS,
        CONF_NONE_ACTIONS,
        CONF_YES_ACTIONS,
    } == set(defaults)


def test_prompt_schema_places_non_negative_delay_before_question() -> None:
    """Make the delay optional, defaulted to zero, and shown before question."""
    schema = _prompt_schema({})
    defaults = _defaults(schema)
    assert list(defaults) == [CONF_DELAY_SECONDS, CONF_QUESTION]
    assert defaults[CONF_DELAY_SECONDS] == 0
    marker = next(
        key for key in schema.schema if key.schema == CONF_DELAY_SECONDS
    )
    assert schema.schema[marker].config["min"] == 0
    assert schema.schema[marker].config["step"] == 1


def test_triggers_schema_contains_only_triggers_and_conditions() -> None:
    """Keep the triggers step limited to its two fields."""
    assert set(_defaults(_triggers_schema({}))) == {
        CONF_TRIGGERS,
        CONF_CONDITIONS,
    }


def test_continuations_schema_contains_only_conversation_links(hass) -> None:
    """Give conversation links their own form step."""
    defaults = _defaults(_continuations_schema({}, hass))
    assert {
        CONF_NO_NEXT,
        CONF_NONE_NEXT,
        CONF_RESPONSE_NEXT,
        CONF_YES_NEXT,
    } == set(defaults)


def test_continuation_options_are_sorted_alphabetically(hass) -> None:
    """Sort destinations and omit transport details from group names."""
    media_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Media Player (Custom Integration)",
        data={CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA},
        subentries_data=[
            {
                "subentry_id": name.lower(),
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": name,
                "data": {CONF_NAME: name},
            }
            for name in ("zulu", "alpha")
        ],
    )
    devices_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Alexa Devices (Native Integration)",
        data={CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES},
        subentries_data=[
            {
                "subentry_id": "bravo",
                "subentry_type": SUBENTRY_TYPE_CONVERSATION,
                "title": "Bravo",
                "data": {CONF_NAME: "Bravo"},
            }
        ],
    )
    media_entry.add_to_hass(hass)
    devices_entry.add_to_hass(hass)

    schema = _continuations_schema(
        {CONF_RESPONSE_NEXT: "missing-entry/missing-subentry"}, hass
    )
    marker = next(key for key in schema.schema if key.schema == CONF_RESPONSE_NEXT)
    options = schema.schema[marker].config["options"]

    assert [option["label"] for option in options] == [
        "alpha (Alexa Media Player)",
        "Bravo (Alexa Devices)",
        "End conversation",
        "Unavailable conversation (missing-entry/missing-subentry)",
        "zulu (Alexa Media Player)",
    ]


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        ({}, "Entry\u2002\u2002▪️ ▪️ ▪️ ▪️"),
        (
            {CONF_TRIGGERS: [{"platform": "event"}]},
            "Entry\u2002\u2002▪️ ⚡ ▪️ ▪️",
        ),
        ({CONF_RESPONSE_NEXT: "entry/next"}, "Entry\u2002\u2002▪️ ▪️ ▪️ 🔗"),
        (
            {CONF_YES_ACTIONS: [{"service": "light.turn_on"}]},
            "Entry\u2002\u2002▪️ ▪️ 🚀 ▪️",
        ),
        (
            {
                CONF_TRIGGERS: [{"platform": "event"}],
                CONF_YES_ACTIONS: [{"service": "light.turn_on"}],
                CONF_YES_NEXT: "entry/next",
            },
            "Entry\u2002\u2002▪️ ⚡ 🚀 🔗",
        ),
    ],
)
def test_conversation_display_title_uses_compact_status_icons(data, expected) -> None:
    """Use a neutral icon when a conversation has no matching feature."""
    assert conversation_display_title("Entry", data) == expected


def test_conversation_display_title_shows_incoming_continuation() -> None:
    """Mark a conversation that another conversation links to."""
    assert conversation_display_title(
        "Entry",
        {CONF_TRIGGERS: [{"platform": "event"}]},
        has_incoming_continuation=True,
    ) == "Entry\u2002\u2002🔗 ⚡ ▪️ ▪️"


def test_conversation_display_title_replaces_existing_spacing_marker() -> None:
    """Keep the title to a single pair of Unicode spacing characters."""
    assert conversation_display_title("Entry\u2002\u2002", {}) == (
        "Entry\u2002\u2002▪️ ▪️ ▪️ ▪️"
    )


def test_chain_limit_schema_has_a_default_and_hard_maximum() -> None:
    """Keep the UI limit aligned with the runtime safety ceiling."""
    schema = _global_schema({})
    marker = next(key for key in schema.schema if key.schema == CONF_CHAIN_LIMIT)

    assert _defaults(schema)[CONF_CHAIN_LIMIT] == DEFAULT_CHAIN_LIMIT
    assert schema.schema[marker].config["min"] == 1
    assert schema.schema[marker].config["max"] == MAX_CHAIN_LIMIT


def _add_available_alexa_services(hass, monkeypatch) -> None:
    """Provide one loaded player and one loaded Alexa Devices target."""
    entries = [
        MockConfigEntry(domain=TRANSPORT_ALEXA_MEDIA),
        MockConfigEntry(domain=TRANSPORT_ALEXA_DEVICES),
    ]
    for entry in entries:
        entry.add_to_hass(hass)

    original_loaded_entries = hass.config_entries.async_loaded_entries
    monkeypatch.setattr(
        hass.config_entries,
        "async_loaded_entries",
        lambda domain: [
            *[entry for entry in entries if entry.domain == domain],
            *original_loaded_entries(domain),
        ],
    )

    devices = device_registry.async_get(hass)
    media_device = devices.async_get_or_create(
        config_entry_id=entries[0].entry_id,
        identifiers={(TRANSPORT_ALEXA_MEDIA, "test-echo")},
        manufacturer="Amazon",
        model="Echo",
        model_id="test-echo",
    )
    entity = entity_registry.async_get(hass).async_get_or_create(
        "media_player",
        TRANSPORT_ALEXA_MEDIA,
        "test-echo",
        config_entry=entries[0],
        device_id=media_device.id,
        suggested_object_id="test_echo",
    )
    hass.states.async_set(entity.entity_id, "idle")
    devices.async_get_or_create(
        config_entry_id=entries[1].entry_id,
        identifiers={(TRANSPORT_ALEXA_DEVICES, "test-echo")},
        manufacturer="Amazon",
        model="Echo",
        name="Alexa Echo",
    )


async def _finish_conversation(
    hass, result, name, question, previous_question=None, previous_delay=None
):
    """Complete a conversation creation or reconfiguration flow."""
    manager = hass.config_entries.subentries
    details = _defaults(result["data_schema"])
    assert {
        CONF_NAME,
        CONF_ENABLED,
        CONF_DEVICE_ID,
        CONF_DELAY_SECONDS,
        CONF_QUESTION,
    } <= set(details)
    assert CONF_TRIGGERS not in details
    assert CONF_CONDITIONS not in details
    if previous_question is not None:
        assert details[CONF_DEVICE_ID] == "alexa-device"
        assert details[CONF_QUESTION] == previous_question
    if previous_delay is not None:
        assert details[CONF_DELAY_SECONDS] == previous_delay
    result = await manager.async_configure(
        result["flow_id"],
        {
            CONF_NAME: name,
            CONF_ENABLED: True,
            CONF_DEVICE_ID: "alexa-device",
            CONF_DELAY_SECONDS: 7 if previous_delay is None else 0,
            CONF_QUESTION: question,
        },
    )
    assert result["step_id"] == "triggers"
    assert set(_defaults(result["data_schema"])) == {
        CONF_TRIGGERS,
        CONF_CONDITIONS,
    }
    if previous_question is not None:
        assert _defaults(result["data_schema"])[CONF_TRIGGERS] == [
            {"platform": "event", "event_type": "doorbell"}
        ]
    result = await manager.async_configure(
        result["flow_id"],
        {CONF_TRIGGERS: [{"platform": "event", "event_type": "doorbell"}]},
    )
    assert result["step_id"] == "actions"
    if previous_question is not None:
        assert _defaults(result["data_schema"])[CONF_ANY_ACTIONS] == []
        assert _defaults(result["data_schema"])[CONF_YES_ACTIONS] == []
        assert _defaults(result["data_schema"])[CONF_NO_ACTIONS] == []
    result = await manager.async_configure(
        result["flow_id"], {CONF_YES_ACTIONS: []}
    )
    assert result["step_id"] == "continuations"
    if previous_question is not None:
        assert _defaults(result["data_schema"])[CONF_YES_NEXT] == ""
    result = await manager.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry" or result["type"] == "abort"
    return result


@pytest.mark.parametrize(
    ("transport", "target_field"),
    [
        (TRANSPORT_ALEXA_DEVICES, CONF_DEVICE_ID),
        (TRANSPORT_ALEXA_MEDIA, CONF_ALEXA_ENTITY_ID),
    ],
)
async def test_conversation_first_step_combines_details_and_prompt(
    hass, monkeypatch, transport, target_field
) -> None:
    """Show conversation details, Alexa target, delay and question together."""
    _add_available_alexa_services(hass, monkeypatch)
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_TRANSPORT: transport})
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)

    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, SUBENTRY_TYPE_CONVERSATION),
        context={"source": SOURCE_USER},
    )

    assert result["step_id"] == "user"
    fields = set(_defaults(result["data_schema"]))
    assert fields == {
        CONF_NAME,
        CONF_ENABLED,
        target_field,
        CONF_DELAY_SECONDS,
        CONF_QUESTION,
    }


async def test_conversation_question_is_required_on_first_step(hass) -> None:
    """Keep the flow on the combined first step until a question is entered."""
    entry = MockConfigEntry(
        domain=DOMAIN, data={CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    manager = hass.config_entries.subentries
    result = await manager.async_init(
        (entry.entry_id, SUBENTRY_TYPE_CONVERSATION),
        context={"source": SOURCE_USER},
    )

    result = await manager.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Door",
            CONF_ENABLED: True,
            CONF_DEVICE_ID: "alexa-device",
            CONF_DELAY_SECONDS: 7,
            CONF_QUESTION: "  ",
        },
    )

    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_QUESTION: "required"}
    assert set(_defaults(result["data_schema"])) == {
        CONF_NAME,
        CONF_ENABLED,
        CONF_DEVICE_ID,
        CONF_DELAY_SECONDS,
        CONF_QUESTION,
    }


async def test_global_setup_and_optional_skill_id(hass, monkeypatch) -> None:
    """Set up the integration without a skill ID and edit or clear it later."""
    _add_available_alexa_services(hass, monkeypatch)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert set(_defaults(result["data_schema"])) == {CONF_TRANSPORT}
    assert _defaults(result["data_schema"])[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA
    transport_marker = next(
        key for key in result["data_schema"].schema if key.schema == CONF_TRANSPORT
    )
    assert result["data_schema"].schema[transport_marker].config["options"] == [
        {
            "value": TRANSPORT_ALEXA_DEVICES,
            "label": "Alexa Devices (Native Integration)",
        },
        {
            "value": TRANSPORT_ALEXA_MEDIA,
            "label": "Alexa Media Player (Custom Integration)",
        },
    ]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}
    )
    assert set(_defaults(result["data_schema"])) == {
        CONF_CHAIN_LIMIT,
        CONF_SKILL_ID,
    }
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] == "create_entry"
    entry = result["result"]
    assert entry.title == "Alexa Media Player (Custom Integration)"
    assert entry.data[CONF_CHAIN_LIMIT] == DEFAULT_CHAIN_LIMIT
    await hass.async_block_till_done()
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].data[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert set(_defaults(result["data_schema"])) == {
        CONF_SKILL_ID,
        CONF_CHAIN_LIMIT,
    }
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_SKILL_ID: "skill-id"}
    )
    assert result["data"][CONF_SKILL_ID] == "skill-id"
    assert result["data"][CONF_CHAIN_LIMIT] == DEFAULT_CHAIN_LIMIT
    result = await hass.config_entries.options.async_init(entry.entry_id)
    marker = next(iter(result["data_schema"].schema))
    assert marker.description["suggested_value"] == "skill-id"
    result = await hass.config_entries.options.async_configure(result["flow_id"], {})
    assert result["data"][CONF_SKILL_ID] == ""

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}
    )
    assert set(_defaults(result["data_schema"])) == {
        CONF_INVOCATION_NAME,
        CONF_INVOCATION_PREFIX,
        CONF_CHAIN_LIMIT,
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INVOCATION_NAME: "actionable notifications"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    entries = hass.config_entries.async_entries(DOMAIN)
    devices = next(
        item for item in entries if item.data[CONF_TRANSPORT] == TRANSPORT_ALEXA_DEVICES
    )
    assert devices.data[CONF_INVOCATION_PREFIX] == "open"
    assert {item.data[CONF_TRANSPORT] for item in entries} == {
        TRANSPORT_ALEXA_MEDIA,
        TRANSPORT_ALEXA_DEVICES,
    }
    assert {
        item.title: item.data[CONF_TRANSPORT] for item in entries
    } == {
        "Alexa Media Player (Custom Integration)": TRANSPORT_ALEXA_MEDIA,
        "Alexa Devices (Native Integration)": TRANSPORT_ALEXA_DEVICES,
    }


async def test_duplicate_main_entry_is_rejected(hass) -> None:
    for transport in (TRANSPORT_ALEXA_MEDIA, TRANSPORT_ALEXA_DEVICES):
        MockConfigEntry(
            domain=DOMAIN, unique_id=transport, data={CONF_TRANSPORT: transport}
        ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    translations = await async_get_translations(hass, "ca", "config", {DOMAIN})
    assert translations[f"component.{DOMAIN}.config.abort.already_configured"] == (
        "Tots els possibles serveis ja estan configurats."
    )
    assert translations[
        f"component.{DOMAIN}.config.abort.reconfigure_successful"
    ] == "Conversa actualitzada."
    assert translations[
        f"component.{DOMAIN}.config.abort.alexa_media_unavailable"
    ].startswith("No hi ha cap Echo")
    assert translations[
        f"component.{DOMAIN}.config.abort.alexa_devices_unavailable"
    ].startswith("No hi ha cap dispositiu")
    spanish = await async_get_translations(hass, "es", "config", {DOMAIN})
    english = await async_get_translations(hass, "en", "config", {DOMAIN})
    assert spanish[f"component.{DOMAIN}.config.abort.already_configured"] == (
        "Todos los servicios posibles ya están configurados."
    )
    assert spanish[
        f"component.{DOMAIN}.config.abort.reconfigure_successful"
    ] == "Conversación actualizada."
    assert spanish[
        f"component.{DOMAIN}.config.abort.alexa_media_unavailable"
    ].startswith("No hay ningún Echo")
    assert spanish[
        f"component.{DOMAIN}.config.abort.alexa_devices_unavailable"
    ].startswith("No hay ningún dispositivo")
    assert english[f"component.{DOMAIN}.config.abort.already_configured"] == (
        "All available services are already configured."
    )
    assert english[
        f"component.{DOMAIN}.config.abort.reconfigure_successful"
    ] == "Conversation updated."
    assert english[
        f"component.{DOMAIN}.config.abort.alexa_media_unavailable"
    ].startswith("No usable Alexa Media Player Echo")
    assert english[
        f"component.{DOMAIN}.config.abort.alexa_devices_unavailable"
    ].startswith("No Alexa Devices device")


@pytest.mark.parametrize(
    ("transport", "reason"),
    [
        (TRANSPORT_ALEXA_MEDIA, "alexa_media_unavailable"),
        (TRANSPORT_ALEXA_DEVICES, "alexa_devices_unavailable"),
    ],
)
async def test_unavailable_transport_aborts_setup(hass, transport, reason) -> None:
    """Stop setup when the selected Alexa integration is not loaded."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: transport}
    )
    assert result["type"] == "abort"
    assert result["reason"] == reason
    assert not hass.config_entries.async_entries(DOMAIN)


@pytest.mark.parametrize(
    ("transport", "reason"),
    [
        (TRANSPORT_ALEXA_MEDIA, "alexa_media_unavailable"),
        (TRANSPORT_ALEXA_DEVICES, "alexa_devices_unavailable"),
    ],
)
async def test_loaded_transport_without_targets_aborts_setup(
    hass, monkeypatch, transport, reason
) -> None:
    """Stop setup when the integration is loaded but has no usable target."""
    entry = MockConfigEntry(domain=transport)
    entry.add_to_hass(hass)
    monkeypatch.setattr(
        hass.config_entries,
        "async_loaded_entries",
        lambda domain: [entry] if domain == transport else [],
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: transport}
    )
    assert result["type"] == "abort"
    assert result["reason"] == reason


async def test_deleted_group_can_be_recreated_without_recreating_it_automatically(
    hass, monkeypatch
) -> None:
    """Create one group, add the other later, then recreate it after deletion."""
    _add_available_alexa_services(hass, monkeypatch)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_INVOCATION_NAME: "actionable notifications"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    devices = next(entry for entry in entries if entry.data[CONF_TRANSPORT] == TRANSPORT_ALEXA_DEVICES)
    assert devices.data[CONF_INVOCATION_NAME] == "actionable notifications"
    options = await hass.config_entries.options.async_init(devices.entry_id)
    assert set(_defaults(options["data_schema"])) == {
        CONF_INVOCATION_NAME,
        CONF_INVOCATION_PREFIX,
        CONF_CHAIN_LIMIT,
    }
    options = await hass.config_entries.options.async_configure(
        options["flow_id"],
        {
            CONF_INVOCATION_NAME: "new invocation",
            CONF_INVOCATION_PREFIX: "abre",
        },
    )
    assert options["data"][CONF_INVOCATION_NAME] == "new invocation"
    assert options["data"][CONF_INVOCATION_PREFIX] == "abre"
    assert CONF_SKILL_ID not in options["data"]

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SKILL_ID: "skill-id"}
    )
    assert result["type"] == "create_entry"
    await hass.async_block_till_done()
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 2
    media = next(entry for entry in entries if entry.data[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA)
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
    assert translations[f"{prefix}.step.reconfigure.title"] == (
        "Tria quina part de la conversa vols editar"
    )
    assert translations[f"{prefix}.step.reconfigure.menu_options.triggers"] == (
        "Disparadors i condicions \u2002\u2002⚡"
    )
    assert translations[f"{prefix}.step.reconfigure.menu_options.continuations"] == (
        "Enllaçament de converses \u2002\u2002🔗"
    )
    assert translations[f"{prefix}.step.triggers.title"] == (
        "Disparadors i condicions \u2002\u2002⚡"
    )
    assert translations[f"{prefix}.step.user.data.question"] == "Pregunta"
    assert translations[f"{prefix}.step.continuations.title"] == (
        "Enllaçament de converses \u2002\u2002🔗"
    )
    assert translations[f"{prefix}.step.triggers.data.triggers"] == (
        "Disparadors (opcional per a converses enllaçades)"
    )
    english = await async_get_translations(hass, "en", "config_subentries", {DOMAIN})
    assert english[f"{prefix}.initiate_flow.user"] == "New conversation"


async def test_spanish_continuation_translations(hass) -> None:
    """Expose the Spanish continuation label in the flow and reconfigure menu."""
    translations = await async_get_translations(
        hass, "es", "config_subentries", {DOMAIN}
    )
    prefix = f"component.{DOMAIN}.config_subentries.conversation"
    expected = "Enlace de conversaciones \u2002\u2002🔗"
    assert translations[f"{prefix}.step.reconfigure.menu_options.continuations"] == (
        expected
    )
    assert translations[f"{prefix}.step.continuations.title"] == expected


@pytest.mark.parametrize(
    ("language", "expected"),
    [
        ("ca", "Paràmetres de la conversa"),
        ("en", "Conversation settings"),
        ("es", "Configuración de la conversación"),
    ],
)
async def test_conversation_settings_translations(hass, language, expected) -> None:
    """Expose the translated conversation settings section labels."""
    translations = await async_get_translations(
        hass, language, "config_subentries", {DOMAIN}
    )
    prefix = f"component.{DOMAIN}.config_subentries.conversation"
    assert translations[f"{prefix}.step.reconfigure.menu_options.details"] == expected
    assert translations[f"{prefix}.step.details.title"] == expected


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
        ("config_subentries", "user"): [
            _conversation_schema(
                {CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}, hass
            ),
            _conversation_schema(
                {CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}, hass
            ),
        ],
        ("config_subentries", "details"): [
            _conversation_schema(
                {CONF_TRANSPORT: TRANSPORT_ALEXA_DEVICES}, hass
            ),
            _conversation_schema(
                {CONF_TRANSPORT: TRANSPORT_ALEXA_MEDIA}, hass
            ),
        ],
        ("config_subentries", "triggers"): [_triggers_schema({})],
        ("config_subentries", "actions"): [_actions_schema({})],
        ("config_subentries", "continuations"): [
            _continuations_schema({}, hass)
        ],
    }
    for (category, step), step_schemas in schemas.items():
        loaded = await async_get_translations(hass, language, category, {DOMAIN})
        prefix = f"component.{DOMAIN}.{category}"
        if category == "config_subentries":
            prefix += ".conversation"
        step_data = translations[category]
        if category == "config_subentries":
            step_data = step_data["conversation"]
        step_translation = step_data["step"][step]
        assert loaded[f"{prefix}.step.{step}.title"] == step_translation["title"]
        if category == "config_subentries" and step == "details":
            menu_options = step_data["step"]["reconfigure"]["menu_options"]
            for option, label in menu_options.items():
                assert label == step_data["step"][option]["title"]
                assert (
                    loaded[
                        f"{prefix}.step.reconfigure.menu_options.{option}"
                    ]
                    == label
                )
        description_key = f"{prefix}.step.{step}.description"
        if "description" in step_translation:
            assert loaded[description_key] == step_translation["description"]
        else:
            assert description_key not in loaded
        labels = step_translation["data"]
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
    door = next(
        item for item in entry.subentries.values() if item.data[CONF_NAME] == "Door"
    )
    window = next(
        item for item in entry.subentries.values() if item.data[CONF_NAME] == "Window"
    )
    assert door.title == "Door\u2002\u2002▪️ ⚡ ▪️ ▪️"
    assert window.title == "Window\u2002\u2002▪️ ⚡ ▪️ ▪️"
    result = await manager.async_init(
        (entry.entry_id, SUBENTRY_TYPE_CONVERSATION),
        context={"source": SOURCE_RECONFIGURE, "subentry_id": door.subentry_id},
    )
    assert result["type"] == "menu"
    assert set(result["menu_options"]) == {
        "details",
        "triggers",
        "actions",
        "continuations",
    }
    result = await manager.async_configure(
        result["flow_id"], {"next_step_id": "details"}
    )
    assert result["step_id"] == "details"
    assert _defaults(result["data_schema"])[CONF_NAME] == "Door"
    result = await manager.async_configure(
        result["flow_id"],
        {
            CONF_NAME: "Door edited",
            CONF_ENABLED: True,
            CONF_DEVICE_ID: "alexa-device",
            CONF_DELAY_SECONDS: 0,
            CONF_QUESTION: "New question?",
        },
    )
    assert result["type"] == "abort"
    assert result["reason"] == "reconfigure_successful"
    assert door.data[CONF_NAME] == "Door edited"
    assert door.title == "Door edited\u2002\u2002▪️ ⚡ ▪️ ▪️"
    assert door.data[CONF_QUESTION] == "New question?"
    assert door.data[CONF_DELAY_SECONDS] == 0

    for section, section_data in (
        (
            "triggers",
            {CONF_TRIGGERS: [{"platform": "event", "event_type": "window_opened"}]},
        ),
        (
            "actions",
            {
                CONF_YES_ACTIONS: [
                    {
                        "action": "homeassistant.turn_on",
                        "target": {"entity_id": "light.test"},
                    }
                ]
            },
        ),
        (
            "continuations",
            {
                CONF_RESPONSE_NEXT: conversation_ref(
                    entry.entry_id, window.subentry_id
                )
            },
        ),
    ):
        result = await manager.async_init(
            (entry.entry_id, SUBENTRY_TYPE_CONVERSATION),
            context={"source": SOURCE_RECONFIGURE, "subentry_id": door.subentry_id},
        )
        result = await manager.async_configure(
            result["flow_id"], {"next_step_id": section}
        )
        assert result["step_id"] == section
        result = await manager.async_configure(result["flow_id"], section_data)
        assert result["type"] == "abort"
        assert result["reason"] == "reconfigure_successful"
        assert door.data[CONF_NAME] == "Door edited"
        assert door.data[CONF_QUESTION] == "New question?"
    assert door.data[CONF_TRIGGERS] == [
        {"platform": "event", "event_type": "window_opened"}
    ]
    assert door.data[CONF_YES_ACTIONS] == [
        {
            "action": "homeassistant.turn_on",
            "target": {"entity_id": "light.test"},
        }
    ]
    assert door.data[CONF_RESPONSE_NEXT] == conversation_ref(
        entry.entry_id, window.subentry_id
    )
    assert window.data[CONF_QUESTION] == "Question Window?"
    assert window.data[CONF_DELAY_SECONDS] == 7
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
