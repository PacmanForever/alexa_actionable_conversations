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


def _conversation_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the UI schema for one conversation."""
    def optional_field(name: str) -> vol.Optional:
        if name in defaults:
            return vol.Optional(name, default=defaults[name])
        return vol.Optional(name)

    fields: dict[Any, Any] = {
        vol.Required(
            CONF_NAME, default=defaults.get(CONF_NAME, "")
        ): selector.TextSelector(),
        vol.Required(
            CONF_TRIGGERS, default=defaults.get(CONF_TRIGGERS, [])
        ): selector.TriggerSelector(),
        vol.Required(
            CONF_QUESTION, default=defaults.get(CONF_QUESTION, "")
        ): selector.TextSelector(
            selector.TextSelectorConfig(multiline=True)
        ),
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
        optional_field(CONF_ALEXA_ENTITY_ID): selector.EntitySelector(
            selector.EntitySelectorConfig(
                filter=[
                    {
                        "integration": "alexa_media",
                        "domain": "media_player",
                    }
                ]
            )
        ),
        optional_field(CONF_SKILL_ID): selector.TextSelector(),
        optional_field(CONF_DEVICE_ID): selector.DeviceSelector(
            selector.DeviceSelectorConfig(
                filter={"integration": "alexa_devices"}
            )
        ),
        optional_field(CONF_INVOCATION_NAME): selector.TextSelector(),
        vol.Required(
            CONF_YES_ACTIONS, default=defaults.get(CONF_YES_ACTIONS, [])
        ): selector.ActionSelector(),
        vol.Required(
            CONF_NO_ACTIONS, default=defaults.get(CONF_NO_ACTIONS, [])
        ): selector.ActionSelector(),
    }
    return vol.Schema(fields)


async def _validate_conversation(
    hass, user_input: dict[str, Any]
) -> dict[str, str]:
    """Validate a conversation before saving it."""
    errors: dict[str, str] = {}
    if not (user_input.get(CONF_NAME) or "").strip():
        errors[CONF_NAME] = "required"
    if not (user_input.get(CONF_QUESTION) or "").strip():
        errors[CONF_QUESTION] = "required"
    if not user_input.get(CONF_TRIGGERS):
        errors[CONF_TRIGGERS] = "required"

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

    if errors:
        return errors

    try:
        await trigger.async_validate_trigger_config(hass, user_input[CONF_TRIGGERS])
    except (HomeAssistantError, vol.Invalid):
        errors[CONF_TRIGGERS] = "invalid_triggers"

    for action_key in (CONF_YES_ACTIONS, CONF_NO_ACTIONS):
        try:
            await script.async_validate_actions_config(
                hass, user_input.get(action_key, [])
            )
        except (HomeAssistantError, vol.Invalid):
            errors[action_key] = "invalid_actions"

    return errors


class AlexaActionableConversationsConfigFlow(
    config_entries.ConfigFlow, domain=DOMAIN
):
    """Set up one Alexa conversation."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Create a conversation."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await _validate_conversation(self.hass, user_input)
            if not errors:
                return self.async_create_entry(
                    title=user_input[CONF_NAME].strip(),
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_conversation_schema(user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(
        _config_entry: config_entries.ConfigEntry,
    ) -> AlexaActionableConversationsOptionsFlow:
        """Return the options flow."""
        return AlexaActionableConversationsOptionsFlow()


class AlexaActionableConversationsOptionsFlow(config_entries.OptionsFlow):
    """Edit a configured conversation."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Update the conversation."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = await _validate_conversation(self.hass, user_input)
            if not errors:
                self.hass.config_entries.async_update_entry(
                    self.config_entry, title=user_input[CONF_NAME].strip()
                )
                return self.async_create_entry(title="", data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=_conversation_schema(user_input or defaults),
            errors=errors,
        )
