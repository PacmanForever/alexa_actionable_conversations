"""Helpers for Alexa Actionable Conversations."""

import json

from .const import MAX_STATE_LENGTH


def conversation_ref(entry_id: str, subentry_id: str) -> str:
    """Create a stable reference to a conversation subentry."""
    return f"{entry_id}/{subentry_id}"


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
