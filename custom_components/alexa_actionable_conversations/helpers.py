"""Helpers for Alexa Actionable Conversations."""

import json
from collections.abc import Mapping
from typing import Any

from .const import (
    CONF_NONE_NEXT,
    CONF_NO_NEXT,
    CONF_RESPONSE_NEXT,
    CONF_TRIGGERS,
    CONF_YES_NEXT,
    MAX_STATE_LENGTH,
)


def conversation_ref(entry_id: str, subentry_id: str) -> str:
    """Create a stable reference to a conversation subentry."""
    return f"{entry_id}/{subentry_id}"


def conversation_display_title(name: str, data: Mapping[str, Any]) -> str:
    """Append compact indicators for triggers and conversation continuations."""
    indicators = []
    if data.get(CONF_TRIGGERS):
        indicators.append("⚡")
    if any(
        data.get(key)
        for key in (
            CONF_RESPONSE_NEXT,
            CONF_YES_NEXT,
            CONF_NO_NEXT,
            CONF_NONE_NEXT,
        )
    ):
        indicators.append("🔗")
    return f"{name} {' '.join(indicators)}" if indicators else name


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
