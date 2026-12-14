"""Alexa Actionable Conversations integration."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import logging
from typing import Any
from uuid import uuid4

from homeassistant import config_entries
from homeassistant.components import media_player, persistent_notification
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.exceptions import HomeAssistantError, TemplateError
from homeassistant.helpers import script, trigger
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.template import Template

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
    EVENT_RESPONSE,
    INPUT_TEXT_ENTITY,
    RESPONSE_NO,
    RESPONSE_TIMEOUT_SECONDS,
    RESPONSE_YES,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)
from .helpers import build_notification_state

_LOGGER = logging.getLogger(__name__)


@dataclass
class _Question:
    """A queued question with its original trigger context."""

    variables: dict[str, Any]
    context: Context | None


@dataclass
class _ActiveQuestion:
    """The question currently waiting for an Alexa response."""

    event_id: str
    variables: dict[str, Any]
    context: Context | None


class _Conversation:
    """Run one configured Alexa conversation."""

    def __init__(
        self, hass: HomeAssistant, entry: config_entries.ConfigEntry, config: dict
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.config = config
        self.queue: deque[_Question] = deque()
        self.active: _ActiveQuestion | None = None
        self.processing_response = False
        self.cancel_timeout = None
        self.yes_script = script.Script(
            hass,
            config.get(CONF_YES_ACTIONS, []),
            f"{entry.title} - yes",
            DOMAIN,
        )
        self.no_script = script.Script(
            hass,
            config.get(CONF_NO_ACTIONS, []),
            f"{entry.title} - no",
            DOMAIN,
        )

    async def async_triggered(
        self, variables: dict[str, Any], context: Context | None = None
    ) -> None:
        """Queue a question for an Alexa device."""
        self.queue.append(_Question(variables, context))
        if self.active is None and not self.processing_response:
            await self.async_start_next()

    async def async_start_next(self) -> None:
        """Launch the next queued question if none is waiting for a response."""
        while self.active is None and self.queue:
            question = self.queue.popleft()
            try:
                rendered_question = Template(
                    self.config[CONF_QUESTION], self.hass
                ).async_render(question.variables, parse_result=False, limited=True)
            except TemplateError:
                _LOGGER.exception(
                    "Could not render the question for conversation %s",
                    self.entry.title,
                )
                continue

            event_id = str(uuid4())
            try:
                state = build_notification_state(
                    rendered_question, event_id
                )
            except ValueError as err:
                _LOGGER.error(
                    "Could not start conversation %s: %s", self.entry.title, err
                )
                self.notify(str(err))
                continue

            self.active = _ActiveQuestion(
                event_id=event_id,
                variables=question.variables,
                context=question.context,
            )
            try:
                if (
                    self.hass.states.get(INPUT_TEXT_ENTITY) is not None
                    and self.hass.services.has_service("input_text", "set_value")
                ):
                    await self.hass.services.async_call(
                        "input_text",
                        "set_value",
                        {"entity_id": INPUT_TEXT_ENTITY, "value": state},
                        blocking=True,
                        context=question.context,
                    )
                else:
                    self.hass.states.async_set(INPUT_TEXT_ENTITY, state)
                self.cancel_timeout = async_call_later(
                    self.hass,
                    RESPONSE_TIMEOUT_SECONDS,
                    lambda _now: self.hass.async_create_task(
                        self.async_handle_timeout(event_id)
                    ),
                )
                await self.async_launch(question.context)
            except HomeAssistantError as err:
                _LOGGER.exception(
                    "Could not prepare or launch Alexa conversation %s",
                    self.entry.title,
                )
                self.notify(
                    f"Could not prepare or launch the Alexa question: {err}"
                )
                self.finish_active()

    async def async_launch(self, context: Context | None) -> None:
        """Launch the configured Alexa Actionable Notifications skill."""
        if self.config[CONF_TRANSPORT] == TRANSPORT_ALEXA_MEDIA:
            if not (self.config.get(CONF_SKILL_ID) or "").strip():
                raise HomeAssistantError(
                    "Set the shared Alexa Actionable Notifications skill ID "
                    "under the integration's Alexa general settings."
                )
            await self.hass.services.async_call(
                "media_player",
                media_player.SERVICE_PLAY_MEDIA,
                {
                    media_player.ATTR_MEDIA_CONTENT_TYPE: "skill",
                    media_player.ATTR_MEDIA_CONTENT_ID: self.config[CONF_SKILL_ID],
                },
                target={ATTR_ENTITY_ID: self.config[CONF_ALEXA_ENTITY_ID]},
                blocking=True,
                context=context,
            )
            return

        if self.config[CONF_TRANSPORT] == TRANSPORT_ALEXA_DEVICES:
            await self.hass.services.async_call(
                "alexa_devices",
                "send_text_command",
                {
                    CONF_DEVICE_ID: self.config[CONF_DEVICE_ID],
                    "text_command": (
                        f"open {self.config[CONF_INVOCATION_NAME].strip()}"
                    ),
                },
                blocking=True,
                context=context,
            )
            return

        raise HomeAssistantError(
            f"Unsupported Alexa transport: {self.config[CONF_TRANSPORT]}"
        )

    async def async_handle_event(self, event: Event) -> None:
        """Run the matching action after Alexa reports a response."""
        if self.active is None:
            return
        if event.data.get("event_id") != self.active.event_id:
            return

        response_type = event.data.get("event_response_type")
        if response_type == RESPONSE_YES:
            response_script = self.yes_script
        elif response_type == RESPONSE_NO:
            response_script = self.no_script
        else:
            return

        active = self.active
        self.finish_active()
        self.processing_response = True
        try:
            await response_script.async_run(
                active.variables, event.context or active.context
            )
        except HomeAssistantError:
            _LOGGER.exception(
                "Could not run the %s response action for conversation %s",
                "yes" if response_type == RESPONSE_YES else "no",
                self.entry.title,
            )
            self.notify("The response action could not be completed.")
        finally:
            self.processing_response = False
            await self.async_start_next()

    async def async_handle_timeout(self, event_id: str) -> None:
        """Release a conversation if Alexa does not return a response."""
        if self.active is None or self.active.event_id != event_id:
            return
        _LOGGER.warning(
            "Conversation %s timed out while waiting for Alexa", self.entry.title
        )
        self.finish_active()
        self.notify(
            f'No response was received for conversation "{self.entry.title}".'
        )
        await self.async_start_next()

    def finish_active(self) -> None:
        """Clear the active request and its timeout."""
        self.active = None
        if self.cancel_timeout is not None:
            self.cancel_timeout()
            self.cancel_timeout = None

    def notify(self, message: str) -> None:
        """Show an actionable error in Home Assistant."""
        persistent_notification.async_create(
            self.hass,
            message,
            title=self.entry.title,
            notification_id=f"{DOMAIN}_{self.entry.entry_id}",
        )

    def shutdown(self) -> None:
        """Cancel pending work when the config entry unloads."""
        self.finish_active()
        self.queue.clear()


async def async_setup_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Set up a configured conversation."""
    config = {**entry.data, **entry.options}
    if not config.get(CONF_ENABLED, True):
        _LOGGER.debug("Conversation %s is disabled", entry.title)
        entry.async_on_unload(entry.add_update_listener(_async_update_listener))
        return True

    config[CONF_TRIGGERS] = await trigger.async_validate_trigger_config(
        hass, config[CONF_TRIGGERS]
    )
    config[CONF_YES_ACTIONS] = await script.async_validate_actions_config(
        hass, config.get(CONF_YES_ACTIONS, [])
    )
    config[CONF_NO_ACTIONS] = await script.async_validate_actions_config(
        hass, config.get(CONF_NO_ACTIONS, [])
    )

    conversation = _Conversation(hass, entry, config)
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = conversation
    remove_response_listener = hass.bus.async_listen(
        EVENT_RESPONSE, conversation.async_handle_event
    )

    def log_callback(level: int, message: str, **kwargs: Any) -> None:
        _LOGGER.log(level, "%s: %s", entry.title, message, **kwargs)

    remove_triggers = await trigger.async_initialize_triggers(
        hass,
        config[CONF_TRIGGERS],
        conversation.async_triggered,
        DOMAIN,
        entry.title,
        log_callback,
    )
    if remove_triggers is None:
        remove_response_listener()
        conversation.shutdown()
        hass.data[DOMAIN].pop(entry.entry_id, None)
        raise HomeAssistantError(
            f"No valid triggers could be initialized for {entry.title}."
        )
    entry.async_on_unload(conversation.shutdown)
    entry.async_on_unload(remove_response_listener)
    entry.async_on_unload(remove_triggers)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Unload a configured conversation."""
    hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> None:
    """Reload a conversation after it is edited in the UI."""
    await hass.config_entries.async_reload(entry.entry_id)
