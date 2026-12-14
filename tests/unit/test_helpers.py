"""Unit tests for integration helpers."""

import json

import pytest

from custom_components.alexa_actionable_conversations.const import MAX_STATE_LENGTH
from custom_components.alexa_actionable_conversations.helpers import (
    build_notification_state,
)


def test_build_notification_state() -> None:
    """Build the state Alexa Actionable Notifications reads from HA."""
    state = build_notification_state('Is the "front door" open?', "event-456")

    assert json.loads(state) == {
        "text": 'Is the "front door" open?',
        "event": "event-456",
    }


def test_build_notification_state_rejects_oversized_state() -> None:
    """Reject payloads that exceed the input_text-compatible state limit."""
    with pytest.raises(ValueError, match="255-character"):
        build_notification_state("x" * MAX_STATE_LENGTH, "event")
