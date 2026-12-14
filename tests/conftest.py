"""Shared Home Assistant test fixtures."""

import pytest


@pytest.fixture(autouse=True)
def enable_custom_integrations_fixture(enable_custom_integrations):
    """Allow Home Assistant to load this custom integration."""
