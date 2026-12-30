"""Shared Home Assistant test fixtures."""

from homeassistant.setup import async_setup_component
import habluetooth.util as habluetooth_util
import pytest


if not hasattr(habluetooth_util, "recover_adapter"):
    def _recover_adapter(*_args, **_kwargs):
        raise RuntimeError("Unexpected call to the removed recover_adapter API")

    habluetooth_util.recover_adapter = _recover_adapter


@pytest.fixture
async def notification_helper(hass, request):
    """Set up the input_text helper required by the Alexa skill."""
    assert await async_setup_component(
        hass,
        "input_text",
        {
            "input_text": {
                "alexa_actionable_notification": {
                    "max": getattr(request, "param", 255)
                }
            }
        },
    )


@pytest.fixture(autouse=True)
def enable_custom_integrations_fixture(enable_custom_integrations):
    """Allow Home Assistant to load this custom integration."""
