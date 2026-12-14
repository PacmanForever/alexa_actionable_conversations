"""Config and options flows for Alexa Actionable Conversations."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import script, selector, trigger

from .const import (
    CONF_ALEXA_ENTITY_ID,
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
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)


def _basic_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the first-step schema for the name and Alexa transport."""
    return vol.Schema(
        {
            vol.Required(
                CONF_NAME, default=defaults.get(CONF_NAME, "")
            ): selector.TextSelector(),
            vol.Required(
                CONF_ENABLED, default=defaults.get(CONF_ENABLED, True)
            ): selector.BooleanSelector(),
            vol.Required(
                CONF_TRANSPORT,
                default=defaults.get(CONF_TRANSPORT, TRANSPORT_ALEXA_MEDIA),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[
                        selector.SelectOptionDict(
                            value=TRANSPORT_ALEXA_MEDIA,
                            label="Alexa Media Player",
                        ),
                        selector.SelectOptionDict(
                            value=TRANSPORT_ALEXA_DEVICES,
                            label="Alexa Devices",
                        ),
                    ],
                    mode=selector.SelectSelectorMode.DROPDOWN,
                )
            ),
        }
    )


def _transport_schema(
    defaults: dict[str, Any], include_skill_id: bool = True
) -> vol.Schema:
    """Create the Alexa settings schema for the selected transport."""
    if defaults.get(CONF_TRANSPORT) == TRANSPORT_ALEXA_MEDIA:
        fields: dict[Any, Any] = {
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
                    ]
                )
            )
        }
        if include_skill_id:
            fields[
                vol.Required(
                    CONF_SKILL_ID, default=defaults.get(CONF_SKILL_ID, "")
                )
            ] = selector.TextSelector()
        return vol.Schema(fields)
    return vol.Schema(
        {
            vol.Required(
                CONF_DEVICE_ID, default=defaults.get(CONF_DEVICE_ID)
            ): selector.DeviceSelector(
                selector.DeviceSelectorConfig(
                    filter={"integration": "alexa_devices"}
                )
            ),
            vol.Required(
                CONF_INVOCATION_NAME,
                default=defaults.get(CONF_INVOCATION_NAME, ""),
            ): selector.TextSelector(),
        }
    )


def _question_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the trigger and question schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_TRIGGERS, default=defaults.get(CONF_TRIGGERS, [])
            ): selector.TriggerSelector(),
            vol.Required(
                CONF_QUESTION, default=defaults.get(CONF_QUESTION, "")
            ): selector.TextSelector(
                selector.TextSelectorConfig(multiline=True)
            ),
        }
    )


def _actions_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the yes/no actions schema."""
    return vol.Schema(
        {
            vol.Required(
                CONF_YES_ACTIONS, default=defaults.get(CONF_YES_ACTIONS, [])
            ): selector.ActionSelector(),
            vol.Required(
                CONF_NO_ACTIONS, default=defaults.get(CONF_NO_ACTIONS, [])
            ): selector.ActionSelector(),
        }
    )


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


def _validate_transport(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate the settings required by the selected Alexa transport."""
    errors: dict[str, str] = {}
    transport = user_input.get(CONF_TRANSPORT)
    if transport == TRANSPORT_ALEXA_MEDIA:
        if not user_input.get(CONF_ALEXA_ENTITY_ID):
            errors[CONF_ALEXA_ENTITY_ID] = "required"
        if not (user_input.get(CONF_SKILL_ID) or "").strip():
            errors[CONF_SKILL_ID] = "required"
    elif transport == TRANSPORT_ALEXA_DEVICES:
        if not user_input.get(CONF_DEVICE_ID):
            errors[CONF_DEVICE_ID] = "required"
        if not (user_input.get(CONF_INVOCATION_NAME) or "").strip():
            errors[CONF_INVOCATION_NAME] = "required"
    else:
        errors[CONF_TRANSPORT] = "invalid_transport"
    return errors


async def _validate_question(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate the question and its Home Assistant triggers."""
    errors: dict[str, str] = {}
    if not (user_input.get(CONF_QUESTION) or "").strip():
        errors[CONF_QUESTION] = "required"
    if not user_input.get(CONF_TRIGGERS):
        errors[CONF_TRIGGERS] = "required"
    else:
        try:
            await trigger.async_validate_trigger_config(
                hass, user_input[CONF_TRIGGERS]
            )
        except (HomeAssistantError, vol.Invalid):
            errors[CONF_TRIGGERS] = "invalid_triggers"
    return errors


async def _validate_actions(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate the yes and no response actions."""
    errors: dict[str, str] = {}
    for action_key in (CONF_YES_ACTIONS, CONF_NO_ACTIONS):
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
    errors.update(_validate_transport(user_input))
    errors.update(await _validate_question(hass, user_input))
    errors.update(await _validate_actions(hass, user_input))
    return errors


class _ConversationFlow:
    """Shared multi-step flow for creating or editing a conversation."""

    _conversation_data: dict[str, Any]
    _include_skill_id = True

    async def async_step_alexa(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the selected Alexa transport."""
        defaults = {**self._conversation_data, **(user_input or {})}
        include_skill_id = self._include_skill_id or (
            defaults.get(CONF_TRANSPORT) == TRANSPORT_ALEXA_MEDIA
            and not defaults.get(CONF_SKILL_ID)
        )
        if user_input is not None:
            errors = _validate_transport(defaults)
            if errors:
                return self.async_show_form(
                    step_id="alexa",
                    data_schema=_transport_schema(defaults, include_skill_id),
                    errors=errors,
                )
            self._conversation_data.update(user_input)
            if defaults[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA:
                self._conversation_data.pop(CONF_DEVICE_ID, None)
                self._conversation_data.pop(CONF_INVOCATION_NAME, None)
            else:
                self._conversation_data.pop(CONF_ALEXA_ENTITY_ID, None)
                if self._include_skill_id:
                    self._conversation_data.pop(CONF_SKILL_ID, None)
            return await self.async_step_question()
        return self.async_show_form(
            step_id="alexa",
            data_schema=_transport_schema(defaults, include_skill_id),
        )

    async def async_step_question(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the Home Assistant trigger and question."""
        defaults = {**self._conversation_data, **(user_input or {})}
        if user_input is not None:
            errors = await _validate_question(self.hass, user_input)
            if errors:
                return self.async_show_form(
                    step_id="question",
                    data_schema=_question_schema(defaults),
                    errors=errors,
                )
            self._conversation_data.update(user_input)
            return await self.async_step_actions()
        return self.async_show_form(
            step_id="question",
            data_schema=_question_schema(defaults),
        )

    async def async_step_actions(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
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
            return await self._async_save_conversation()
        return self.async_show_form(
            step_id="actions",
            data_schema=_actions_schema(defaults),
        )

    async def _async_save_conversation(self) -> config_entries.FlowResult:
        """Save the configured conversation."""
        raise NotImplementedError


class AlexaActionableConversationsConfigFlow(
    _ConversationFlow, config_entries.ConfigFlow, domain=DOMAIN
):
    """Set up one Alexa conversation."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Set the conversation name and Alexa transport."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            errors = _validate_basics(user_input)
            if errors:
                return self.async_show_form(
                    step_id="user",
                    data_schema=_basic_schema(user_input),
                    errors=errors,
                )
            self._conversation_data = dict(user_input)
            self._conversation_data.setdefault(CONF_ENABLED, True)
            return await self.async_step_alexa()
        return self.async_show_form(
            step_id="user",
            data_schema=_basic_schema({}),
        )

    async def _async_save_conversation(self) -> config_entries.FlowResult:
        """Create the config entry."""
        return self.async_create_entry(
            title=self._conversation_data[CONF_NAME].strip(),
            data=self._conversation_data,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        _config_entry: config_entries.ConfigEntry,
    ) -> AlexaActionableConversationsOptionsFlow:
        """Return the options flow."""
        return AlexaActionableConversationsOptionsFlow()


class AlexaActionableConversationsOptionsFlow(
    _ConversationFlow, config_entries.OptionsFlow
):
    """Edit a configured conversation."""

    _include_skill_id = False

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Choose which integration settings to edit."""
        return self.async_show_menu(
            step_id="init",
            menu_options=["conversation", "alexa_settings"],
        )

    async def async_step_conversation(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Set the conversation name and Alexa transport."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            errors = _validate_basics(user_input)
            if errors:
                return self.async_show_form(
                    step_id="conversation",
                    data_schema=_basic_schema({**defaults, **user_input}),
                    errors=errors,
                )
            self._conversation_data = dict(user_input)
            self._conversation_data.setdefault(CONF_ENABLED, True)
            return await self.async_step_alexa()
        self._conversation_data = defaults
        return self.async_show_form(
            step_id="conversation",
            data_schema=_basic_schema(defaults),
        )

    async def async_step_alexa_settings(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Configure the skill ID shared by Alexa Media Player conversations."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        schema = vol.Schema(
            {
                vol.Required(
                    CONF_SKILL_ID, default=defaults.get(CONF_SKILL_ID, "")
                ): selector.TextSelector()
            }
        )
        if user_input is not None:
            options = {**self.config_entry.options, **user_input}
            return self.async_create_entry(title="", data=options)
        return self.async_show_form(
            step_id="alexa_settings",
            data_schema=schema,
        )

    async def _async_save_conversation(self) -> config_entries.FlowResult:
        """Save updated options and reload the conversation."""
        self.hass.config_entries.async_update_entry(
            self.config_entry,
            title=self._conversation_data[CONF_NAME].strip(),
        )
        return self.async_create_entry(title="", data=self._conversation_data)
