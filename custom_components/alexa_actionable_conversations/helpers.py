"""Helpers for Alexa Actionable Conversations."""

import json

from .const import MAX_STATE_LENGTH


def build_notification_state(
    question: str, event_id: str, request_id: str
) -> str:
    """Build the JSON state consumed by the Alexa Actionable Notifications skill."""
    state = json.dumps(
        {"text": question, "event": event_id, "request_id": request_id},
        ensure_ascii=False,
        separators=(",", ":"),
    )
    if len(state) > MAX_STATE_LENGTH:
        raise ValueError(
            "The Alexa Actionable Notifications question exceeds the 255-character "
            "state limit."
        )
    return state
