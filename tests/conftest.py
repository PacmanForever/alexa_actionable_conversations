"""Shared Home Assistant test fixtures."""

import habluetooth.util as habluetooth_util
import pytest


if not hasattr(habluetooth_util, "recover_adapter"):
    def _recover_adapter(*_args, **_kwargs):
        raise RuntimeError("Unexpected call to the removed recover_adapter API")

    habluetooth_util.recover_adapter = _recover_adapter


@pytest.fixture(autouse=True)
def enable_custom_integrations_fixture(enable_custom_integrations):
    """Allow Home Assistant to load this custom integration."""
