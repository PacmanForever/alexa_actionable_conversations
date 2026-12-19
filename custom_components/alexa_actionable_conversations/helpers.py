"""Helpers for Alexa Actionable Conversations."""

import json
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant

from .const import (
    CONF_ANY_ACTIONS,
    CONF_NONE_NEXT,
    CONF_NONE_ACTIONS,
    CONF_NO_NEXT,
    CONF_NO_ACTIONS,
    CONF_RESPONSE_ACTIONS,
    CONF_RESPONSE_NEXT,
    CONF_TRIGGERS,
    CONF_YES_ACTIONS,
    CONF_YES_NEXT,
    DOMAIN,
    MAX_STATE_LENGTH,
    SUBENTRY_TYPE_CONVERSATION,
)


def conversation_ref(entry_id: str, subentry_id: str) -> str:
    """Create a stable reference to a conversation subentry."""
    return f"{entry_id}/{subentry_id}"


def incoming_conversation_refs(hass: HomeAssistant) -> set[str]:
    """Return conversations referenced by another configured conversation."""
    incoming = set()
    for entry in hass.config_entries.async_entries(DOMAIN):
        for subentry in entry.subentries.values():
            if subentry.subentry_type != SUBENTRY_TYPE_CONVERSATION:
                continue
            source = conversation_ref(entry.entry_id, subentry.subentry_id)
            for key in (
                CONF_RESPONSE_NEXT,
                CONF_YES_NEXT,
                CONF_NO_NEXT,
                CONF_NONE_NEXT,
            ):
                target = subentry.data.get(key)
                if target and target != source:
                    incoming.add(target)
    return incoming


def conversation_display_title(
    name: str,
    data: Mapping[str, Any],
    *,
    has_incoming_continuation: bool = False,
) -> str:
    """Show fixed indicators for incoming links, triggers, actions, and outgoing links."""
    name = name.replace("\u2002\u2002", "")
    incoming = "🔗" if has_incoming_continuation else "▪️"
    trigger = "⚡" if data.get(CONF_TRIGGERS) else "▪️"
    action = (
        "🚀"
        if any(
            data.get(key)
            for key in (
                CONF_ANY_ACTIONS,
                CONF_YES_ACTIONS,
                CONF_NO_ACTIONS,
                CONF_RESPONSE_ACTIONS,
                CONF_NONE_ACTIONS,
            )
        )
        else "▪️"
    )
    outgoing = (
        "🔗"
        if any(
            data.get(key)
            for key in (
                CONF_RESPONSE_NEXT,
                CONF_YES_NEXT,
                CONF_NO_NEXT,
                CONF_NONE_NEXT,
            )
        )
        else "▪️"
    )
    return f"{name}\u2002\u2002{incoming} {trigger} {action} {outgoing}"


def build_notification_state(
    question: str, event_id: str
) -> str:
    """Build the JSON state consumed by the Alexa Actionable Notifications skill."""
    state = json.dumps(
        {"text": question, "event": event_id},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if len(state) > MAX_STATE_LENGTH:
        raise ValueError(
            "The Alexa Actionable Notifications question exceeds the 255-character "
            "state limit."
        )
    return state
