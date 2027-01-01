"""Alexa Actionable Conversations integration."""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any, Callable
from uuid import uuid4

from homeassistant import config_entries
from homeassistant.components import media_player, persistent_notification
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNAVAILABLE
from homeassistant.core import Context, Event, HomeAssistant
from homeassistant.exceptions import ConfigEntryError, HomeAssistantError, TemplateError
from homeassistant.helpers import condition, script, trigger
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.template import Template

from .const import (
    CONF_ALEXA_ENTITY_ID,
    CONF_ANY_ACTIONS,
    CONF_CHAIN_LIMIT,
    CONF_CONDITIONS,
    CONF_DATE_TIME_NEXT,
    CONF_DELAY_SECONDS,
    CONF_DEVICE_ID,
    CONF_DURATION_NEXT,
    CONF_ENABLED,
    CONF_INVOCATION_NAME,
    CONF_INVOCATION_PREFIX,
    CONF_NAME,
    CONF_NONE_ACTIONS,
    CONF_NONE_NEXT,
    CONF_NO_ACTIONS,
    CONF_NO_NEXT,
    CONF_NUMERIC_NEXT,
    CONF_QUESTION,
    CONF_RESPONSE_ACTIONS,
    CONF_RESPONSE_NEXT,
    CONF_SELECT_NEXT,
    CONF_SKILL_ID,
    CONF_STRING_NEXT,
    CONF_TRANSPORT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    CONF_YES_NEXT,
    DEFAULT_CHAIN_LIMIT,
    DEFAULT_INVOCATION_PREFIX,
    DOMAIN,
    EVENT_RESPONSE,
    INPUT_TEXT_ENTITY,
    MAX_CHAIN_LIMIT,
    RESPONSE_DATE_TIME,
    RESPONSE_DURATION,
    RESPONSE_NONE,
    RESPONSE_NUMERIC,
    RESPONSE_NO,
    RESPONSE_SELECT,
    RESPONSE_STRING,
    RESPONSE_TIMEOUT,
    RESPONSE_TIMEOUT_SECONDS,
    RESPONSE_YES,
    SUBENTRY_TYPE_CONVERSATION,
    TRANSPORT_ALEXA_DEVICES,
    TRANSPORT_ALEXA_MEDIA,
)
from .helpers import (
    build_notification_state,
    conversation_display_title,
    conversation_ref,
    incoming_conversation_refs,
)

_LOGGER = logging.getLogger(__name__)

_RESPONSE_NEXT_FIELDS = {
    RESPONSE_SELECT: CONF_SELECT_NEXT,
    RESPONSE_NUMERIC: CONF_NUMERIC_NEXT,
    RESPONSE_DURATION: CONF_DURATION_NEXT,
    RESPONSE_DATE_TIME: CONF_DATE_TIME_NEXT,
    RESPONSE_STRING: CONF_STRING_NEXT,
}


@dataclass
class _Question:
    """A queued question with its conversation and trigger context."""

    conversation: _Conversation
    variables: dict[str, Any]
    context: Context | None
    chain: _ChainRun | None = None


@dataclass
class _ChainRun:
    """Track the bounded lifetime of an integration-managed conversation chain."""

    origin: _Conversation
    limit: int
    started_questions: int = 0
    stopped: bool = False
    notified: bool = False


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
        self.condition_check: Callable[..., bool] | None = None
        self.key = (
            conversation_ref(entry.entry_id, subentry_id)
            if subentry_id is not None
            else entry.entry_id
        )
        self.yes_script = script.Script(
            hass, config.get(CONF_YES_ACTIONS, []), f"{self.title} - yes", DOMAIN
        )
        self.any_script = script.Script(
            hass,
            config.get(CONF_ANY_ACTIONS, []),
            f"{self.title} - any response",
            DOMAIN,
        )
        self.no_script = script.Script(
            hass, config.get(CONF_NO_ACTIONS, []), f"{self.title} - no", DOMAIN
        )
        self.response_script = script.Script(
            hass,
            config.get(CONF_RESPONSE_ACTIONS, []),
            f"{self.title} - response",
            DOMAIN,
        )
        self.none_script = script.Script(
            hass, config.get(CONF_NONE_ACTIONS, []), f"{self.title} - no response", DOMAIN
        )

    async def async_triggered(
        self, variables: dict[str, Any], context: Context | None = None
    ) -> None:
        """Queue this conversation's question when its conditions pass."""
        assert self.coordinator is not None
        if self.condition_check is not None and not self.condition_check(variables):
            return
        delay = self.config.get(CONF_DELAY_SECONDS, 0)
        if delay:
            await asyncio.sleep(delay)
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
            if not (self.config.get(CONF_INVOCATION_NAME) or "").strip():
                raise HomeAssistantError(
                    "Set the shared skill invocation name under the Alexa Devices "
                    "general settings."
                )
            invocation_prefix = self.config.get(
                CONF_INVOCATION_PREFIX, DEFAULT_INVOCATION_PREFIX
            )
            if not invocation_prefix.strip():
                raise HomeAssistantError(
                    "Set the skill launch command prefix under the Alexa Devices "
                    "general settings."
                )
            await self.hass.services.async_call(
                "alexa_devices",
                "send_text_command",
                {
                    CONF_DEVICE_ID: self.config[CONF_DEVICE_ID],
                    "text_command": (
                        f"{invocation_prefix.strip()} "
                        f"{self.config[CONF_INVOCATION_NAME].strip()}"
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
        self.entries = {entry.entry_id: entry}
        self.conversations: dict[str, _Conversation] = {}
        self.queue: deque[_Question] = deque()
        self.active: _ActiveQuestion | None = None
        self.processing_response = False
        self.cancel_timeout = None
        self._chain_limit_warnings: set[str] = set()
        self._update_lock = asyncio.Lock()
        self._start_lock = asyncio.Lock()
        self._closed = False

    async def async_update(self) -> None:
        """Reconcile changed subentries without interrupting unrelated questions."""
        async with self._update_lock:
            if self._closed:
                return
            incoming_refs = incoming_conversation_refs(self.hass)
            for entry in self.entries.values():
                for subentry in entry.subentries.values():
                    if subentry.subentry_type != SUBENTRY_TYPE_CONVERSATION:
                        continue
                    data = dict(subentry.data)
                    name = data.setdefault(CONF_NAME, subentry.title)
                    target_ref = conversation_ref(entry.entry_id, subentry.subentry_id)
                    title = conversation_display_title(
                        name,
                        data,
                        has_incoming_continuation=target_ref in incoming_refs,
                    )
                    if title != subentry.title or data != subentry.data:
                        self.hass.config_entries.async_update_subentry(
                            entry, subentry, title=title, data=data
                        )
            desired = {
                conversation_ref(entry.entry_id, subentry.subentry_id): (
                    entry,
                    subentry.subentry_id,
                    subentry.data.get(CONF_NAME, subentry.title),
                    {
                        **dict(subentry.data),
                        CONF_TRANSPORT: entry.data[CONF_TRANSPORT],
                        CONF_SKILL_ID: entry.options.get(
                            CONF_SKILL_ID, entry.data.get(CONF_SKILL_ID, "")
                        ),
                        CONF_INVOCATION_NAME: entry.options.get(
                            CONF_INVOCATION_NAME,
                            entry.data.get(CONF_INVOCATION_NAME, ""),
                        ),
                        CONF_INVOCATION_PREFIX: entry.options.get(
                            CONF_INVOCATION_PREFIX,
                            entry.data.get(
                                CONF_INVOCATION_PREFIX,
                                DEFAULT_INVOCATION_PREFIX,
                            ),
                        ),
                    },
                )
                for entry in self.entries.values()
                for subentry in entry.subentries.values()
                if subentry.subentry_type == SUBENTRY_TYPE_CONVERSATION
                and subentry.data.get(CONF_ENABLED, True)
            }
            for conversation_key, conversation in list(self.conversations.items()):
                if desired.get(conversation_key) == (
                    conversation.entry,
                    conversation.subentry_id,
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
                del self.conversations[conversation_key]

            for conversation_key, (entry, subentry_id, title, config) in desired.items():
                if conversation_key in self.conversations:
                    continue
                source_config = dict(config)
                if config.get(CONF_TRIGGERS):
                    config[CONF_TRIGGERS] = (
                        await trigger.async_validate_trigger_config(
                            self.hass, config[CONF_TRIGGERS]
                        )
                    )
                else:
                    config[CONF_TRIGGERS] = []
                if config.get(CONF_CONDITIONS):
                    config[CONF_CONDITIONS] = (
                        await condition.async_validate_conditions_config(
                            self.hass, config[CONF_CONDITIONS]
                        )
                    )
                else:
                    config[CONF_CONDITIONS] = []
                for action_key in (
                    CONF_ANY_ACTIONS,
                    CONF_YES_ACTIONS,
                    CONF_NO_ACTIONS,
                    CONF_RESPONSE_ACTIONS,
                    CONF_NONE_ACTIONS,
                ):
                    config[action_key] = await script.async_validate_actions_config(
                        self.hass, config.get(action_key, [])
                    )
                conversation = _Conversation(
                    self.hass,
                    entry,
                    config,
                    title=title,
                    subentry_id=subentry_id,
                    coordinator=self,
                )
                conversation.source_config = source_config
                conversation.condition_check = (
                    await condition.async_conditions_from_config(
                        self.hass, config[CONF_CONDITIONS], _LOGGER, title
                    )
                )

                def log_callback(
                    level: int, message: str, *, _title: str = title, **kwargs: Any
                ) -> None:
                    _LOGGER.log(level, "%s: %s", _title, message, **kwargs)

                if config[CONF_TRIGGERS]:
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
                self.conversations[conversation_key] = conversation
            await self.async_start_next()

    async def async_enqueue(self, question: _Question) -> None:
        """Queue a triggered question."""
        if self._closed or not question.conversation.enabled:
            return
        if question.chain is None:
            question.chain = _ChainRun(
                origin=question.conversation,
                limit=self._effective_chain_limit(question.conversation),
            )
        self.queue.append(question)
        if self.active is None and not self.processing_response:
            await self.async_start_next()

    def _effective_chain_limit(self, conversation: _Conversation) -> int:
        """Clamp stored settings to the hard-coded chain safety ceiling."""
        entry = conversation.entry
        value = entry.options.get(
            CONF_CHAIN_LIMIT,
            entry.data.get(CONF_CHAIN_LIMIT, DEFAULT_CHAIN_LIMIT),
        )
        valid_number = isinstance(value, int) or (
            isinstance(value, float) and value.is_integer()
        )
        if (
            isinstance(value, bool)
            or not valid_number
        ):
            _LOGGER.error(
                "Invalid conversation chain limit for %s; using the default",
                conversation.title,
            )
            value = DEFAULT_CHAIN_LIMIT
        configured = int(value)
        effective = max(1, min(configured, MAX_CHAIN_LIMIT))
        if effective != configured:
            _LOGGER.warning(
                "Conversation chain limit for %s was clamped from %s to %s",
                conversation.title,
                configured,
                effective,
            )
            if entry.entry_id not in self._chain_limit_warnings:
                self._chain_limit_warnings.add(entry.entry_id)
                conversation.notify(
                    f"The configured chain limit was outside the supported range. "
                    f"It has been limited to {effective} questions."
                )
        return effective

    def _stop_chain(self, chain: _ChainRun) -> None:
        """Stop a chain once its question limit is reached."""
        chain.stopped = True
        if chain.notified:
            return
        chain.notified = True
        chain.origin.notify(
            f'Conversation chain stopped after reaching its limit of '
            f'{chain.limit} questions.'
        )

    def _queue_continuation(
        self,
        question: _Question,
        target_ref: str,
        variables: dict[str, Any],
        context: Context | None,
    ) -> None:
        """Queue a linked conversation while preserving its chain budget."""
        chain = question.chain
        if chain is None or chain.stopped:
            return
        if chain.started_questions >= chain.limit:
            self._stop_chain(chain)
            return
        target = self.conversations.get(target_ref)
        if target is None or not target.enabled:
            question.conversation.notify(
                "The linked conversation is unavailable or disabled."
            )
            return
        self.queue.appendleft(_Question(target, variables, context, chain))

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
            chain = question.chain
            if chain is None:
                chain = _ChainRun(
                    origin=question.conversation,
                    limit=self._effective_chain_limit(question.conversation),
                )
                question.chain = chain
            if chain.stopped:
                continue
            if chain.started_questions >= chain.limit:
                self._stop_chain(chain)
                continue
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

            chain.started_questions += 1
            self.active = _ActiveQuestion(question, event_id)
            try:
                helper = self.hass.states.get(INPUT_TEXT_ENTITY)
                # A removed helper can linger as a restored, unavailable state.
                if helper is None or helper.state == STATE_UNAVAILABLE:
                    raise HomeAssistantError(
                        f"The {INPUT_TEXT_ENTITY} helper is missing or unavailable. "
                        "Create it with a maximum length of 255 characters."
                    )
                await self.hass.services.async_call(
                    "input_text",
                    "set_value",
                    {"entity_id": INPUT_TEXT_ENTITY, "value": state},
                    blocking=True,
                    context=question.context,
                )
                if self.active is None or self.active.event_id != event_id:
                    continue
                # input_text only logs a warning when it rejects a value.
                helper = self.hass.states.get(INPUT_TEXT_ENTITY)
                if helper is None or helper.state != state:
                    raise HomeAssistantError(
                        f"The {INPUT_TEXT_ENTITY} helper did not accept the question. "
                        "Check that its maximum length is 255 characters."
                    )

                self.active.launched = True
                await conversation.async_launch(question.context)
                if self.active is None or self.active.event_id != event_id:
                    continue

                async def _async_timeout(_now: datetime) -> None:
                    await self.async_handle_timeout(event_id)

                self.cancel_timeout = async_call_later(
                    self.hass,
                    RESPONSE_TIMEOUT_SECONDS,
                    _async_timeout,
                )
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
        """Run the matching response route and advance the shared queue."""
        if self.active is None or event.data.get("event_id") != self.active.event_id:
            return
        question = self.active.question
        response_type = event.data.get("event_response_type")
        if response_type == RESPONSE_YES:
            response_scripts = [
                question.conversation.any_script,
                question.conversation.yes_script,
            ]
            next_key = CONF_YES_NEXT
        elif response_type == RESPONSE_NO:
            response_scripts = [
                question.conversation.any_script,
                question.conversation.no_script,
            ]
            next_key = CONF_NO_NEXT
        elif response_type == RESPONSE_NONE:
            response_scripts = [question.conversation.none_script]
            next_key = CONF_NONE_NEXT
        elif response_type in _RESPONSE_NEXT_FIELDS:
            response_scripts = [question.conversation.response_script]
            next_key = _RESPONSE_NEXT_FIELDS[response_type]
        else:
            return

        next_ref = question.conversation.config.get(next_key, "")
        if response_type != RESPONSE_NONE and not next_ref:
            next_ref = question.conversation.config.get(CONF_RESPONSE_NEXT, "")

        self.finish_active()
        if not question.conversation.enabled:
            await self.async_start_next()
            return
        await self._async_run_response_route(
            question,
            response_scripts,
            response_type,
            event.data.get("event_response"),
            next_ref,
            event.context or question.context,
        )

    async def async_handle_timeout(self, event_id: str) -> None:
        """Release an unanswered question and advance the shared queue."""
        if self.active is None or self.active.event_id != event_id:
            return
        question = self.active.question
        conversation = question.conversation
        _LOGGER.warning(
            "Conversation %s timed out while waiting for Alexa", conversation.title
        )
        self.finish_active()
        if conversation.enabled:
            conversation.notify(
                f'No response was received for conversation "{conversation.title}".'
            )
            await self._async_run_response_route(
                question,
                [conversation.none_script],
                RESPONSE_TIMEOUT,
                None,
                conversation.config.get(CONF_NONE_NEXT, ""),
                question.context,
            )
        else:
            await self.async_start_next()

    async def _async_run_response_route(
        self,
        question: _Question,
        response_scripts: list[script.Script],
        response_type: str,
        response_value: Any,
        next_ref: str,
        context: Context | None,
    ) -> None:
        """Run response actions, then queue the selected continuation."""
        conversation = question.conversation
        variables = {
            **question.variables,
            "alexa_response_type": response_type,
            "alexa_response": response_value,
        }
        self.processing_response = True
        try:
            for response_script in response_scripts:
                try:
                    await response_script.async_run(variables, context)
                except HomeAssistantError:
                    _LOGGER.exception(
                        "Could not run the %s response action for conversation %s",
                        response_type,
                        conversation.title,
                    )
                    conversation.notify(
                        "The response action could not be completed."
                    )
        finally:
            if conversation.enabled and next_ref:
                self._queue_continuation(
                    question, next_ref, variables, context
                )
            self.processing_response = False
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


async def async_setup_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Set up one group within the shared coordinator."""
    if (
        CONF_QUESTION in entry.data
        or CONF_QUESTION in entry.options
        or entry.data.get(CONF_TRANSPORT)
        not in (TRANSPORT_ALEXA_MEDIA, TRANSPORT_ALEXA_DEVICES)
    ):
        raise ConfigEntryError(
            "The previous beta configuration is not compatible. Remove and add "
            "the integration again to set up the Alexa groups."
        )
    domain_data = hass.data.setdefault(DOMAIN, {})
    lock = domain_data.setdefault("lock", asyncio.Lock())
    async with lock:
        return await _async_setup_group(hass, entry, domain_data)


async def _async_setup_group(
    hass: HomeAssistant,
    entry: config_entries.ConfigEntry,
    domain_data: dict[str, Any],
) -> bool:
    """Attach the group to the shared coordinator."""
    coordinator = domain_data.get("coordinator")
    is_first = coordinator is None
    if is_first:
        coordinator = _Coordinator(hass, entry)
    else:
        coordinator.entries[entry.entry_id] = entry
    ready = False
    try:
        await coordinator.async_update()
        ready = True
    finally:
        if not ready:
            coordinator.entries.pop(entry.entry_id, None)
            if is_first:
                coordinator.shutdown()
            else:
                await coordinator.async_update()
    if is_first:
        domain_data["coordinator"] = coordinator
        domain_data["remove_listener"] = hass.bus.async_listen(
            EVENT_RESPONSE, coordinator.async_handle_event
        )
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> bool:
    """Unload the shared coordinator."""
    domain_data = hass.data.get(DOMAIN, {})
    if lock := domain_data.get("lock"):
        async with lock:
            if coordinator := domain_data.get("coordinator"):
                coordinator.entries.pop(entry.entry_id, None)
                if coordinator.entries:
                    await coordinator.async_update()
                else:
                    await coordinator.async_shutdown()
                    domain_data["remove_listener"]()
                    domain_data.pop("coordinator")
                    domain_data.pop("remove_listener")
    return True


async def _async_update_listener(
    hass: HomeAssistant, entry: config_entries.ConfigEntry
) -> None:
    """Apply changes to global settings and conversation subentries."""
    if coordinator := hass.data.get(DOMAIN, {}).get("coordinator"):
        await coordinator.async_update()
