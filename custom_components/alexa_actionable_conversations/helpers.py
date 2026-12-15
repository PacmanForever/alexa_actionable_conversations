"""Helpers for Alexa Actionable Conversations."""

import json
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.translation import async_get_translations

from .const import (
    CONF_NAME,
    CONF_NONE_NEXT,
    CONF_NO_NEXT,
    CONF_RESPONSE_NEXT,
    CONF_TRIGGERS,
    CONF_YES_NEXT,
    DOMAIN,
    MAX_STATE_LENGTH,
)


def conversation_ref(entry_id: str, subentry_id: str) -> str:
    """Create a stable reference to a conversation subentry."""
    return f"{entry_id}/{subentry_id}"


async def async_conversation_display_title(
    hass: HomeAssistant, name: str, data: Mapping[str, Any]
) -> str:
    """Include translated trigger and continuation status in the subentry title."""
    translations = await async_get_translations(
        hass, hass.config.language, "config_subentries", {DOMAIN}
    )
    prefix = (
        f"component.{DOMAIN}.config_subentries.conversation."
        "step.reconfigure.data."
    )
    trigger_status = "has_trigger" if data.get(CONF_TRIGGERS) else "no_trigger"
    continuation_status = (
        "has_continuation"
        if any(
            data.get(key)
            for key in (
                CONF_RESPONSE_NEXT,
                CONF_YES_NEXT,
                CONF_NO_NEXT,
                CONF_NONE_NEXT,
            )
        )
        else "no_continuation"
    )
    return (
        f"{name} · {translations[prefix + trigger_status]} · "
        f"{translations[prefix + continuation_status]}"
    )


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
