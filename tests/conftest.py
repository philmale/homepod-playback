"""Enable the integration under Home Assistant's real test fixtures."""

from unittest.mock import patch

import pytest


@pytest.fixture(autouse=True)
def custom_integrations(enable_custom_integrations):
    """Allow HA to load this repository's custom component."""
    with patch("homeassistant.components.zeroconf.async_setup", return_value=True):
        yield
