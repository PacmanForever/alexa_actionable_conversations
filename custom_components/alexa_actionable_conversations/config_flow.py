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
    SUBENTRY_TYPE_CONVERSATION,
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


def _transport_schema(defaults: dict[str, Any]) -> vol.Schema:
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
                        ]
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


class _ConversationFlow(config_entries.ConfigSubentryFlow):
    """Shared multi-step flow for creating or editing a conversation."""

    _conversation_data: dict[str, Any]

    async def async_step_alexa(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Configure the selected Alexa transport."""
        defaults = {**self._conversation_data, **(user_input or {})}
        if user_input is not None:
            errors = _validate_transport(defaults)
            if errors:
                return self.async_show_form(
                    step_id="alexa",
                    data_schema=_transport_schema(defaults),
                    errors=errors,
                )
            self._conversation_data.update(user_input)
            if defaults[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA:
                self._conversation_data.pop(CONF_DEVICE_ID, None)
                self._conversation_data.pop(CONF_INVOCATION_NAME, None)
            else:
                self._conversation_data.pop(CONF_ALEXA_ENTITY_ID, None)
            return await self.async_step_question()
        return self.async_show_form(
            step_id="alexa",
            data_schema=_transport_schema(defaults),
        )

    async def async_step_question(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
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
            return await self._async_save_conversation()
        return self.async_show_form(
            step_id="actions",
            data_schema=_actions_schema(defaults),
        )

    async def _async_save_conversation(self) -> config_entries.SubentryFlowResult:
        """Save the configured conversation."""
        raise NotImplementedError


def _global_schema(defaults: dict[str, Any]) -> vol.Schema:
    """Create the shared Alexa settings schema."""
    return vol.Schema(
        {
            vol.Optional(
                CONF_SKILL_ID,
                description={"suggested_value": defaults.get(CONF_SKILL_ID, "")},
            ): selector.TextSelector()
        }
    )


class AlexaActionableConversationsConfigFlow(
    config_entries.ConfigFlow, domain=DOMAIN
):
    """Set up the integration and its shared Alexa settings."""

    VERSION = 1

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.FlowResult:
        """Create the single integration entry."""
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        if user_input is not None:
            return self.async_create_entry(
                title="Alexa Actionable Conversations", data=user_input
            )
        return self.async_show_form(
            step_id="user",
            data_schema=_global_schema({}),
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
        """Configure the optional shared skill ID."""
        defaults = {**self.config_entry.data, **self.config_entry.options}
        if user_input is not None:
            return self.async_create_entry(
                title="", data={CONF_SKILL_ID: user_input.get(CONF_SKILL_ID, "")}
            )
        return self.async_show_form(
            step_id="init",
            data_schema=_global_schema(defaults),
        )


class ConversationSubentryFlow(_ConversationFlow):
    """Create and reconfigure individual conversations."""

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Create a conversation."""
        return await self._async_basic_step("user", {}, user_input)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.SubentryFlowResult:
        """Edit a conversation."""
        subentry = self._get_reconfigure_subentry()
        defaults = {**subentry.data, CONF_NAME: subentry.title}
        return await self._async_basic_step("reconfigure", defaults, user_input)

    async def _async_basic_step(
        self,
        step_id: str,
        defaults: dict[str, Any],
        user_input: dict[str, Any] | None,
    ) -> config_entries.SubentryFlowResult:
        """Collect conversation details."""
        if user_input is not None:
            errors = _validate_basics(user_input)
            if errors:
                return self.async_show_form(
                    step_id=step_id,
                    data_schema=_basic_schema({**defaults, **user_input}),
                    errors=errors,
                )
            self._conversation_data = {**defaults, **user_input}
            self._conversation_data.setdefault(CONF_ENABLED, True)
            return await self.async_step_alexa()
        return self.async_show_form(
            step_id=step_id,
            data_schema=_basic_schema(defaults),
        )

    async def _async_save_conversation(self) -> config_entries.SubentryFlowResult:
        """Save the conversation as a subentry."""
        data = dict(self._conversation_data)
        title = data.pop(CONF_NAME).strip()
        if self.source == config_entries.SOURCE_RECONFIGURE:
            return self.async_update_and_abort(
                self._get_entry(),
                self._get_reconfigure_subentry(),
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data)
