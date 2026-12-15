"""Alexa Actionable Conversations integration."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
import logging
from types import MappingProxyType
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
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)
from .helpers import build_notification_state

_LOGGER = logging.getLogger(__name__)
_LEGACY_CONVERSATION_ID = "legacy-conversation"


@dataclass
class _Question:
    """A queued question with its conversation and trigger context."""

    conversation: _Conversation
    variables: dict[str, Any]
    context: Context | None


@dataclass
class _ActiveQuestion:
    """The question currently waiting for an Alexa response."""

    question: _Question
    event_id: str
    launched: bool = False


class _Conversation:
    """Configuration and actions for one conversation."""

    def __init__(
        self,
        hass: HomeAssistant,
        entry: config_entries.ConfigEntry,
        config: dict[str, Any],
        *,
        title: str | None = None,
        subentry_id: str | None = None,
        coordinator: _Coordinator | None = None,
    ) -> None:
        self.hass = hass
        self.entry = entry
        self.title = title or entry.title
        self.subentry_id = subentry_id
        self.config = config
        self.source_config = dict(config)
        self.enabled = True
        self.coordinator = coordinator
        self.remove_triggers = None
        self.yes_script = script.Script(
            hass, config.get(CONF_YES_ACTIONS, []), f"{self.title} - yes", DOMAIN
        )
        self.no_script = script.Script(
            hass, config.get(CONF_NO_ACTIONS, []), f"{self.title} - no", DOMAIN
        )

    async def async_triggered(
        self, variables: dict[str, Any], context: Context | None = None
    ) -> None:
        """Queue this conversation's question."""
        assert self.coordinator is not None
        await self.coordinator.async_enqueue(_Question(self, variables, context))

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

    def notify(self, message: str) -> None:
        """Show an actionable error in Home Assistant."""
        persistent_notification.async_create(
            self.hass,
            message,
            title=self.title,
            notification_id=(
                f"{DOMAIN}_{self.entry.entry_id}_{self.subentry_id}"
                if self.subentry_id
                else f"{DOMAIN}_{self.entry.entry_id}"
            ),
        )


class _Coordinator:
    """Own all conversations and serialize access to Alexa's shared state."""

    def __init__(self, hass: HomeAssistant, entry: config_entries.ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.conversations: dict[str, _Conversation] = {}
        self.queue: deque[_Question] = deque()
        self.active: _ActiveQuestion | None = None
        self.processing_response = False
        self.cancel_timeout = None
        self._update_lock = asyncio.Lock()
        self._start_lock = asyncio.Lock()
        self._closed = False

    async def async_update(self) -> None:
        """Reconcile changed subentries without interrupting unrelated questions."""
        async with self._update_lock:
            if self._closed:
                return
            global_config = {**self.entry.data, **self.entry.options}
            desired = {
                subentry.subentry_id: (
                    subentry.title,
                    {
                        **dict(subentry.data),
                        **(
                            {CONF_SKILL_ID: global_config.get(CONF_SKILL_ID, "")}
                            if subentry.data.get(CONF_TRANSPORT) == TRANSPORT_ALEXA_MEDIA
                            else {}
                        ),
                    },
                )
                for subentry in self.entry.subentries.values()
                if subentry.subentry_type == SUBENTRY_TYPE_CONVERSATION
                and subentry.data.get(CONF_ENABLED, True)
            }
            for subentry_id, conversation in list(self.conversations.items()):
                if desired.get(subentry_id) == (
                    conversation.title,
                    conversation.source_config,
                ):
                    continue
                conversation.enabled = False
                if conversation.remove_triggers is not None:
                    conversation.remove_triggers()
                self.queue = deque(
                    question for question in self.queue
                    if question.conversation is not conversation
                )
                if (
                    self.active
                    and self.active.question.conversation is conversation
                    and not self.active.launched
                ):
                    self.finish_active()
                del self.conversations[subentry_id]

            for subentry_id, (title, config) in desired.items():
                if subentry_id in self.conversations:
                    continue
                source_config = dict(config)
                config[CONF_TRIGGERS] = await trigger.async_validate_trigger_config(
                    self.hass, config[CONF_TRIGGERS]
                )
                config[CONF_YES_ACTIONS] = await script.async_validate_actions_config(
                    self.hass, config.get(CONF_YES_ACTIONS, [])
                )
                config[CONF_NO_ACTIONS] = await script.async_validate_actions_config(
                    self.hass, config.get(CONF_NO_ACTIONS, [])
                )
                conversation = _Conversation(
                    self.hass,
                    self.entry,
                    config,
                    title=title,
                    subentry_id=subentry_id,
                    coordinator=self,
                )
                conversation.source_config = source_config

                def log_callback(
                    level: int, message: str, *, _title: str = title, **kwargs: Any
                ) -> None:
                    _LOGGER.log(level, "%s: %s", _title, message, **kwargs)

                remove = await trigger.async_initialize_triggers(
                    self.hass,
                    config[CONF_TRIGGERS],
                    conversation.async_triggered,
                    DOMAIN,
                    title,
                    log_callback,
                )
                if remove is None:
                    raise HomeAssistantError(
                        f"No valid triggers could be initialized for {title}."
                    )
                conversation.remove_triggers = remove
                self.conversations[subentry_id] = conversation
            await self.async_start_next()

    async def async_enqueue(self, question: _Question) -> None:
        """Queue a triggered question."""
        if self._closed or not question.conversation.enabled:
            return
        self.queue.append(question)
        if self.active is None and not self.processing_response:
            await self.async_start_next()

    async def async_start_next(self) -> None:
        """Launch the next question when the shared state is available."""
        async with self._start_lock:
            await self._async_drain_queue()

    async def _async_drain_queue(self) -> None:
        """Publish and launch queued questions one at a time."""
        while (
            not self._closed
            and self.active is None
            and not self.processing_response
            and self.queue
        ):
            question = self.queue.popleft()
            conversation = question.conversation
            try:
                rendered = Template(
                    conversation.config[CONF_QUESTION], self.hass
                ).async_render(question.variables, parse_result=False, limited=True)
            except TemplateError:
                _LOGGER.exception(
                    "Could not render the question for conversation %s",
                    conversation.title,
                )
                continue
            event_id = str(uuid4())
            try:
                state = build_notification_state(rendered, event_id)
            except ValueError as err:
                _LOGGER.error(
                    "Could not start conversation %s: %s", conversation.title, err
                )
                conversation.notify(str(err))
                continue

            self.active = _ActiveQuestion(question, event_id)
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
                if self.active is None or self.active.event_id != event_id:
                    continue
                self.cancel_timeout = async_call_later(
                    self.hass,
                    RESPONSE_TIMEOUT_SECONDS,
                    lambda _now: self.hass.async_create_task(
                        self.async_handle_timeout(event_id)
                    ),
                )
                self.active.launched = True
                await conversation.async_launch(question.context)
            except HomeAssistantError as err:
                _LOGGER.exception(
                    "Could not prepare or launch Alexa conversation %s",
                    conversation.title,
                )
                conversation.notify(
                    f"Could not prepare or launch the Alexa question: {err}"
                )
                if self.active and self.active.event_id == event_id:
                    self.finish_active()

    async def async_handle_event(self, event: Event) -> None:
        """Run the matching action and advance the shared queue."""
        if self.active is None or event.data.get("event_id") != self.active.event_id:
            return
        question = self.active.question
        response_type = event.data.get("event_response_type")
        if response_type == RESPONSE_YES:
            response_script = question.conversation.yes_script
        elif response_type == RESPONSE_NO:
            response_script = question.conversation.no_script
        else:
            return

        self.finish_active()
        if not question.conversation.enabled:
            await self.async_start_next()
            return
        self.processing_response = True
        try:
            await response_script.async_run(
                question.variables, event.context or question.context
            )
        except HomeAssistantError:
            _LOGGER.exception(
                "Could not run the %s response action for conversation %s",
                "yes" if response_type == RESPONSE_YES else "no",
                question.conversation.title,
            )
            question.conversation.notify("The response action could not be completed.")
        finally:
            self.processing_response = False
            await self.async_start_next()

    async def async_handle_timeout(self, event_id: str) -> None:
        """Release an unanswered question and advance the shared queue."""
        if self.active is None or self.active.event_id != event_id:
            return
        conversation = self.active.question.conversation
        _LOGGER.warning(
            "Conversation %s timed out while waiting for Alexa", conversation.title
        )
        self.finish_active()
        if conversation.enabled:
            conversation.notify(
                f'No response was received for conversation "{conversation.title}".'
            )
        await self.async_start_next()

    def finish_active(self) -> None:
        """Clear the active request and its timeout."""
        self.active = None
        if self.cancel_timeout is not None:
            self.cancel_timeout()
            self.cancel_timeout = None

    def shutdown(self) -> None:
        """Remove triggers and cancel pending questions."""
        self._closed = True
        self.finish_active()
        self.queue.clear()
        for conversation in self.conversations.values():
            conversation.enabled = False
            if conversation.remove_triggers is not None:
                conversation.remove_triggers()
        self.conversations.clear()

    async def async_shutdown(self) -> None:
        """Wait for an in-progress configuration update before unloading."""
        async with self._update_lock:
            self.shutdown()


def _migrate_legacy_conversation(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> None:
    """Move the original single conversation into a subentry."""
    config = {**entry.data, **entry.options}
    if CONF_QUESTION not in config:
        return
    if not any(
        subentry.unique_id == _LEGACY_CONVERSATION_ID
        for subentry in entry.subentries.values()
    ):
        conversation = {
            key: value for key, value in config.items()
            if key not in (CONF_NAME, CONF_SKILL_ID)
        }
        hass.config_entries.async_add_subentry(
            entry,
            config_entries.ConfigSubentry(
                data=MappingProxyType(conversation),
                subentry_type=SUBENTRY_TYPE_CONVERSATION,
                title=config.get(CONF_NAME, entry.title),
                unique_id=_LEGACY_CONVERSATION_ID,
            ),
        )
    hass.config_entries.async_update_entry(
        entry,
        title="Alexa Actionable Conversations",
        data={CONF_SKILL_ID: config.get(CONF_SKILL_ID, "")},
        options={},
    )


async def async_setup_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Set up the shared coordinator and all configured conversations."""
    _migrate_legacy_conversation(hass, entry)
    coordinator = _Coordinator(hass, entry)
    ready = False
    try:
        await coordinator.async_update()
        ready = True
    finally:
        if not ready:
            coordinator.shutdown()
    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    entry.async_on_unload(
        hass.bus.async_listen(EVENT_RESPONSE, coordinator.async_handle_event)
    )
    entry.async_on_unload(coordinator.shutdown)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Unload the shared coordinator."""
    coordinators = hass.data.get(DOMAIN, {})
    if coordinator := coordinators.get(entry.entry_id):
        await coordinator.async_shutdown()
        coordinators.pop(entry.entry_id)
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> None:
    """Apply changes to global settings and conversation subentries."""
    if coordinator := hass.data.get(DOMAIN, {}).get(entry.entry_id):
        await coordinator.async_update()
