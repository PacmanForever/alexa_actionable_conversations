"""Config and options flows for Alexa Actionable Conversations."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import (
    condition,
    device_registry,
    entity_registry,
    script,
    selector,
    trigger,
)

from .const import (
    CONF_ALEXA_ENTITY_ID,
    CONF_ANY_ACTIONS,
    CONF_CHAIN_LIMIT,
    CONF_CONDITIONS,
    CONF_DELAY_SECONDS,
    CONF_DEVICE_ID,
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
    DEFAULT_INVOCATION_PREFIX,
    DOMAIN,
    MAX_CHAIN_LIMIT,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)
from .helpers import (
    conversation_display_title,
    conversation_ref,
    incoming_conversation_refs,
)

_ALEXA_MEDIA_SPEAKER_GROUP_MODEL_ID = "A3C9PE6TNYLTCH"


def _basic_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the schema for the conversation name and enabled state."""
    return vol.Schema(
        {
            vol.Required(
                CONF_NAME, default=defaults.get(CONF_NAME, "")
            ): selector.TextSelector(),
            vol.Required(
                CONF_ENABLED, default=defaults.get(CONF_ENABLED, True)
            ): selector.BooleanSelector(),
        }
    )


def _prompt_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the delay and question fields for the first step."""
    return vol.Schema(
        {
            vol.Optional(
                CONF_DELAY_SECONDS, default=defaults.get(CONF_DELAY_SECONDS, 0)
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=0,
                    step=1,
                    mode=selector.NumberSelectorMode.BOX,
                )
            ),
            vol.Required(
                CONF_QUESTION, default=defaults.get(CONF_QUESTION, "")
            ): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
        }
    )


def _conversation_schema(
    defaults: dict[str, Any], hass: HomeAssistant
) -> vol.Schema:
    """Create the first-step schema for conversation and Alexa settings."""
    fields = {
        **_basic_schema(defaults).schema,
        **_transport_schema(defaults, hass).schema,
        **_prompt_schema(defaults).schema,
    }
    return vol.Schema(fields)


def _alexa_media_entity_ids(hass: HomeAssistant) -> list[str]:
    """Return Alexa Media Player entities that can launch a skill."""
    entities = entity_registry.async_get(hass)
    devices = device_registry.async_get(hass)
    entity_ids = []
    for entity in entities.entities.values():
        if (
            entity.platform != "alexa_media"
            or entity.domain != "media_player"
            or entity.disabled
        ):
            continue
        state = hass.states.get(entity.entity_id)
        if state is None:
            continue
        device = devices.async_get(entity.device_id) if entity.device_id else None
        if device and device.model_id == _ALEXA_MEDIA_SPEAKER_GROUP_MODEL_ID:
            continue
        group_members = state.attributes.get("group_members")
        if (
            isinstance(group_members, list)
            and group_members
            and group_members[0] == entity.entity_id
        ):
            continue
        entity_ids.append(entity.entity_id)
    return sorted(entity_ids, key=str.casefold)


def _transport_unavailable_reason(
    hass: HomeAssistant, transport: str
) -> str | None:
    """Return an abort reason when the selected transport has no usable target."""
    loaded_entries = hass.config_entries.async_loaded_entries(transport)
    if transport == TRANSPORT_ALEXA_MEDIA:
        if not loaded_entries or not _alexa_media_entity_ids(hass):
            return "alexa_media_unavailable"
    elif transport == TRANSPORT_ALEXA_DEVICES:
        devices = device_registry.async_get(hass)
        if not loaded_entries or not any(
            not device.disabled
            for entry in loaded_entries
            for device in device_registry.async_entries_for_config_entry(
                devices, entry.entry_id
            )
        ):
            return "alexa_devices_unavailable"
    return None


def _transport_schema(
    defaults: dict[str, Any], hass: HomeAssistant
) -> vol.Schema:
    """Create the Alexa settings schema for the selected transport."""
    if defaults.get(CONF_TRANSPORT) == TRANSPORT_ALEXA_MEDIA:
        return vol.Schema(
            {
                vol.Required(
                    CONF_ALEXA_ENTITY_ID,
                    default=defaults.get(CONF_ALEXA_ENTITY_ID),
                ): selector.EntitySelector(
                    selector.EntitySelectorConfig(
                        filter=[
                            {
                                "integration": "alexa_media",
                                "domain": "media_player",
                            }
                        ],
                        include_entities=_alexa_media_entity_ids(hass),
                    )
                )
            }
        )
    return vol.Schema(
        {
            vol.Required(
                CONF_DEVICE_ID, default=defaults.get(CONF_DEVICE_ID)
            ): selector.DeviceSelector(
                selector.DeviceSelectorConfig(
                    filter={"integration": "alexa_devices"}
                )
            ),
        }
    )


def _triggers_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the trigger and condition schema."""
    return vol.Schema(
        {
            vol.Optional(
                CONF_TRIGGERS, default=defaults.get(CONF_TRIGGERS, [])
            ): selector.TriggerSelector(),
            vol.Optional(
                CONF_CONDITIONS, default=defaults.get(CONF_CONDITIONS, [])
            ): selector.ConditionSelector(),
        }
    )


def _conversation_options(hass: HomeAssistant, defaults: dict[str, Any]) -> list:
    """List configured conversations for continuation selectors."""
    options = [
        selector.SelectOptionDict(value="", label="End conversation")
    ]
    for entry in hass.config_entries.async_entries(DOMAIN):
        group_title = entry.title.removesuffix(" (Custom Integration)")
        group_title = group_title.removesuffix(" (Native Integration)")
        for subentry in entry.subentries.values():
            if subentry.subentry_type != SUBENTRY_TYPE_CONVERSATION:
                continue
            options.append(
                selector.SelectOptionDict(
                    value=conversation_ref(entry.entry_id, subentry.subentry_id),
                    label=(
                        f"{subentry.data.get(CONF_NAME, subentry.title)} "
                        f"({group_title})"
                    ),
                )
            )

    known_values = {option["value"] for option in options}
    for key in (
        CONF_RESPONSE_NEXT,
        CONF_YES_NEXT,
        CONF_NO_NEXT,
        CONF_NONE_NEXT,
    ):
        value = defaults.get(key)
        if value and value not in known_values:
            options.append(
                selector.SelectOptionDict(
                    value=value, label=f"Unavailable conversation ({value})"
                )
            )
            known_values.add(value)
    return sorted(options, key=lambda option: option["label"].casefold())


def _actions_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create response action selectors."""
    return vol.Schema(
        {
            vol.Optional(
                CONF_ANY_ACTIONS, default=defaults.get(CONF_ANY_ACTIONS, [])
            ): selector.ActionSelector(),
            vol.Optional(
                CONF_YES_ACTIONS, default=defaults.get(CONF_YES_ACTIONS, [])
            ): selector.ActionSelector(),
            vol.Optional(
                CONF_NO_ACTIONS, default=defaults.get(CONF_NO_ACTIONS, [])
            ): selector.ActionSelector(),
            vol.Optional(
                CONF_NONE_ACTIONS, default=defaults.get(CONF_NONE_ACTIONS, [])
            ): selector.ActionSelector(),
        }
    )


def _continuations_schema(
    defaults: dict[str, Any], hass: HomeAssistant
) -> vol.Schema:
    """Create the conversation continuation selectors."""
    fields = {}
    options = _conversation_options(hass, defaults)
    for key in (
        CONF_RESPONSE_NEXT,
        CONF_YES_NEXT,
        CONF_NO_NEXT,
        CONF_NONE_NEXT,
    ):
        fields[
            vol.Optional(key, default=defaults.get(key, ""))
        ] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=options,
                mode=selector.SelectSelectorMode.DROPDOWN,
            )
        )
    return vol.Schema(fields)


def _validate_basics(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate the conversation name and selected Alexa transport."""
    errors: dict[str, str] = {}
    if not (user_input.get(CONF_NAME) or "").strip():
        errors[CONF_NAME] = "required"
    if user_input.get(CONF_TRANSPORT) not in (
        TRANSPORT_ALEXA_MEDIA,
        TRANSPORT_ALEXA_DEVICES,
    ):
        errors[CONF_TRANSPORT] = "invalid_transport"
    return errors


def _validate_transport(
    hass: HomeAssistant, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate the settings required by the selected Alexa transport."""
    errors: dict[str, str] = {}
    transport = user_input.get(CONF_TRANSPORT)
    if transport == TRANSPORT_ALEXA_MEDIA:
        entity_id = user_input.get(CONF_ALEXA_ENTITY_ID)
        if not entity_id:
            errors[CONF_ALEXA_ENTITY_ID] = "required"
        elif entity_id not in _alexa_media_entity_ids(hass):
            errors[CONF_ALEXA_ENTITY_ID] = "invalid_alexa_entity"
    elif transport == TRANSPORT_ALEXA_DEVICES:
        if not user_input.get(CONF_DEVICE_ID):
            errors[CONF_DEVICE_ID] = "required"
    else:
        errors[CONF_TRANSPORT] = "invalid_transport"
    return errors


async def _validate_triggers(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate Home Assistant triggers and conditions."""
    errors: dict[str, str] = {}
    if user_input.get(CONF_TRIGGERS):
        try:
            await trigger.async_validate_trigger_config(
                hass, user_input[CONF_TRIGGERS]
            )
        except (HomeAssistantError, vol.Invalid):
            errors[CONF_TRIGGERS] = "invalid_triggers"
    if user_input.get(CONF_CONDITIONS):
        try:
            await condition.async_validate_conditions_config(
                hass, user_input[CONF_CONDITIONS]
            )
        except (HomeAssistantError, vol.Invalid):
            errors[CONF_CONDITIONS] = "invalid_conditions"
    return errors


def _validate_prompt(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate that the conversation question is not empty."""
    if not (user_input.get(CONF_QUESTION) or "").strip():
        return {CONF_QUESTION: "required"}
    return {}


async def _validate_question(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate the question, its Home Assistant triggers, and conditions."""
    return {
        **_validate_prompt(user_input),
        **await _validate_triggers(hass, user_input),
    }


async def _validate_actions(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate actions for any response, yes, no, and no-response results."""
    errors: dict[str, str] = {}
    for action_key in (
        CONF_ANY_ACTIONS,
        CONF_YES_ACTIONS,
        CONF_NO_ACTIONS,
        CONF_NONE_ACTIONS,
    ):
        try:
            await script.async_validate_actions_config(
                hass, user_input.get(action_key, [])
            )
        except (HomeAssistantError, vol.Invalid):
            errors[action_key] = "invalid_actions"
    return errors


async def _validate_conversation(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate a complete conversation."""
    errors = _validate_basics(user_input)
    errors.update(_validate_transport(hass, user_input))
    errors.update(await _validate_question(hass, user_input))
    errors.update(await _validate_actions(hass, user_input))
    return errors


class _ConversationFlow(config_entries.ConfigSubentryFlow):
    """Shared multi-step flow for creating or editing a conversation."""

    _conversation_data: dict[str, Any]

    async def async_step_triggers(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Configure Home Assistant triggers and conditions."""
        defaults = {**self._conversation_data, **(user_input or {})}
        if user_input is not None:
            errors = await _validate_triggers(self.hass, user_input)
            if errors:
                return self.async_show_form(
                    step_id="triggers",
                    data_schema=_triggers_schema(defaults),
                    errors=errors,
                )
            self._conversation_data.update(user_input)
            if self.source == config_entries.SOURCE_RECONFIGURE:
                return await self._async_save_conversation()
            return await self.async_step_actions()
        return self.async_show_form(
            step_id="triggers",
            data_schema=_triggers_schema(defaults),
        )

    async def async_step_actions(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Configure actions for yes and no answers."""
        defaults = {**self._conversation_data, **(user_input or {})}
        if user_input is not None:
            errors = await _validate_actions(self.hass, user_input)
            if errors:
                return self.async_show_form(
                    step_id="actions",
                    data_schema=_actions_schema(defaults),
                    errors=errors,
                )
            self._conversation_data.update(user_input)
            if self.source == config_entries.SOURCE_RECONFIGURE:
                return await self._async_save_conversation()
            return await self.async_step_continuations()
        return self.async_show_form(
            step_id="actions",
            data_schema=_actions_schema(defaults),
        )

    async def async_step_continuations(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Configure optional links to follow-up conversations."""
        defaults = {**self._conversation_data, **(user_input or {})}
        if user_input is not None:
            self._conversation_data.update(user_input)
            return await self._async_save_conversation()
        return self.async_show_form(
            step_id="continuations",
            data_schema=_continuations_schema(defaults, self.hass),
        )

    async def _async_save_conversation(self) -> config_entries.SubentryFlowResult:
        """Save the configured conversation."""
        raise NotImplementedError


def _global_schema(
    defaults: dict[str, Any], transport: str = TRANSPORT_ALEXA_MEDIA
) -> vol.Schema:
    """Create the shared Alexa settings schema."""
    field = (
        CONF_SKILL_ID
        if transport == TRANSPORT_ALEXA_MEDIA
        else CONF_INVOCATION_NAME
    )
    fields = {
        vol.Optional(
            field,
            description={"suggested_value": defaults.get(field, "")},
        ): selector.TextSelector()
    }
    fields[
        vol.Required(
            CONF_CHAIN_LIMIT,
            default=defaults.get(CONF_CHAIN_LIMIT, DEFAULT_CHAIN_LIMIT),
        )
    ] = selector.NumberSelector(
        selector.NumberSelectorConfig(
            min=1,
            max=MAX_CHAIN_LIMIT,
            step=1,
            mode=selector.NumberSelectorMode.BOX,
        )
    )
    if transport == TRANSPORT_ALEXA_DEVICES:
        fields[
            vol.Optional(
                CONF_INVOCATION_PREFIX,
                description={
                    "suggested_value": defaults.get(
                        CONF_INVOCATION_PREFIX, DEFAULT_INVOCATION_PREFIX
                    )
                },
            )
        ] = selector.TextSelector()
    return vol.Schema(fields)


class AlexaActionableConversationsConfigFlow(
    config_entries.ConfigFlow, domain=DOMAIN
):
    """Set up the integration and its shared Alexa settings."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Select which Alexa group to add."""
        existing = {
            entry.data.get(CONF_TRANSPORT) for entry in self._async_current_entries()
        }
        available = [
            transport for transport in (TRANSPORT_ALEXA_MEDIA, TRANSPORT_ALEXA_DEVICES)
            if transport not in existing
        ]
        if not available:
            return self.async_abort(reason="already_configured")
        transport_options = [
            selector.SelectOptionDict(value=item, label=label)
            for item, label in (
                (
                    TRANSPORT_ALEXA_MEDIA,
                    "Alexa Media Player (Custom Integration)",
                ),
                (
                    TRANSPORT_ALEXA_DEVICES,
                    "Alexa Devices (Native Integration)",
                ),
            )
            if item in available
        ]
        transport_options.sort(key=lambda option: option["label"].casefold())
        if user_input is not None:
            self._transport = user_input[CONF_TRANSPORT]
            if self._transport not in available:
                return self.async_abort(reason="already_configured")
            if reason := _transport_unavailable_reason(self.hass, self._transport):
                return self.async_abort(reason=reason)
            return await self.async_step_settings()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_TRANSPORT, default=available[0]
                    ): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=transport_options,
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    )
                }
            )
        )

    async def async_step_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Save group settings and create the selected group."""
        if user_input is not None:
            return await self._async_create_group(
                self._transport, user_input
            )
        return self.async_show_form(
            step_id="settings",
            data_schema=_global_schema({}, self._transport),
        )

    async def _async_create_group(
        self, transport: str, data: dict[str, Any]
    ) -> config_entries.FlowResult:
        """Create one entry per supported launch method."""
        await self.async_set_unique_id(transport)
        self._abort_if_unique_id_configured()
        title = (
            "Alexa Media Player (Custom Integration)"
            if transport == TRANSPORT_ALEXA_MEDIA
            else "Alexa Devices (Native Integration)"
        )
        group_data = dict(data)
        if transport == TRANSPORT_ALEXA_DEVICES:
            group_data.setdefault(
                CONF_INVOCATION_PREFIX, DEFAULT_INVOCATION_PREFIX
            )
        return self.async_create_entry(
            title=title, data={**group_data, CONF_TRANSPORT: transport}
        )

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: config_entries.ConfigEntry
    ) -> dict[str, type[config_entries.ConfigSubentryFlow]]:
        """Allow independent conversation subentries."""
        return {SUBENTRY_TYPE_CONVERSATION: ConversationSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(
        _config_entry: config_entries.ConfigEntry,
    ) -> AlexaActionableConversationsOptionsFlow:
        """Return the options flow."""
        return AlexaActionableConversationsOptionsFlow()


class AlexaActionableConversationsOptionsFlow(config_entries.OptionsFlow):
    """Edit shared Alexa settings."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the settings shared by this group."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        transport = defaults[CONF_TRANSPORT]
        field = (
            CONF_SKILL_ID
            if transport == TRANSPORT_ALEXA_MEDIA
            else CONF_INVOCATION_NAME
        )
        if user_input is not None:
            data = {
                field: user_input.get(field, ""),
                CONF_CHAIN_LIMIT: user_input.get(
                    CONF_CHAIN_LIMIT, DEFAULT_CHAIN_LIMIT
                ),
            }
            if transport == TRANSPORT_ALEXA_DEVICES:
                data[CONF_INVOCATION_PREFIX] = user_input.get(
                    CONF_INVOCATION_PREFIX, DEFAULT_INVOCATION_PREFIX
                )
            return self.async_create_entry(
                title="", data=data
            )
        return self.async_show_form(
            step_id="init",
            data_schema=_global_schema(defaults, transport),
        )


class ConversationSubentryFlow(_ConversationFlow):
    """Create and reconfigure individual conversations."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Create a conversation."""
        return await self._async_basic_step(
            "user", {CONF_TRANSPORT: self._get_entry().data[CONF_TRANSPORT]}, user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Choose which part of the conversation to edit."""
        subentry = self._get_reconfigure_subentry()
        self._conversation_data = {
            **subentry.data,
            CONF_NAME: subentry.data.get(CONF_NAME, subentry.title),
            CONF_TRANSPORT: self._get_entry().data[CONF_TRANSPORT],
        }
        return self.async_show_menu(
            step_id="reconfigure",
            menu_options=["details", "triggers", "actions", "continuations"],
        )

    async def async_step_details(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Edit the conversation details."""
        return await self._async_basic_step(
            "details", self._conversation_data, user_input
        )

    async def _async_basic_step(
        self,
        step_id: str,
        defaults: dict[str, Any],
        user_input: dict[str, Any] | None,
    ) -> config_entries.SubentryFlowResult:
        """Collect conversation details."""
        if user_input is not None:
            all_data = {**defaults, **user_input}
            errors = _validate_basics(all_data)
            errors.update(_validate_transport(self.hass, all_data))
            errors.update(_validate_prompt(user_input))
            if errors:
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=_conversation_schema(all_data, self.hass),
                    errors=errors,
                )
            self._conversation_data = all_data
            self._conversation_data.setdefault(CONF_ENABLED, True)
            if all_data[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA:
                self._conversation_data.pop(CONF_DEVICE_ID, None)
                self._conversation_data.pop(CONF_INVOCATION_NAME, None)
            else:
                self._conversation_data.pop(CONF_ALEXA_ENTITY_ID, None)
            if self.source == config_entries.SOURCE_RECONFIGURE:
                return await self._async_save_conversation()
            return await self.async_step_triggers()
        return self.async_show_form(
            step_id=step_id,
            data_schema=_conversation_schema(defaults, self.hass),
        )

    async def _async_save_conversation(self) -> config_entries.SubentryFlowResult:
        """Save the conversation as a subentry."""
        data = dict(self._conversation_data)
        name = data[CONF_NAME].strip()
        data[CONF_NAME] = name
        subentry = None
        has_incoming_continuation = False
        if self.source == config_entries.SOURCE_RECONFIGURE:
            subentry = self._get_reconfigure_subentry()
            has_incoming_continuation = (
                conversation_ref(
                    self._get_entry().entry_id, subentry.subentry_id
                )
                in incoming_conversation_refs(self.hass)
            )
        title = conversation_display_title(
            name, data, has_incoming_continuation=has_incoming_continuation
        )
        if self.source == config_entries.SOURCE_RECONFIGURE:
            assert subentry is not None
            return self.async_update_and_abort(
                self._get_entry(),
                subentry,
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data)
