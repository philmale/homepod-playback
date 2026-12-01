"""Redacted technical status for the configured HomePods only."""

import zeroconf
from homeassistant.core import HomeAssistant

from . import HomePodConfigEntry
from .const import CONF_MEMBERS, REFRESH_SECONDS, STALE_SECONDS


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HomePodConfigEntry
) -> dict:
    """HA adds its version and the integration manifest to the download."""
    return {
        "zeroconf_version": zeroconf.__version__,
        "refresh_seconds": REFRESH_SECONDS,
        "stale_seconds": STALE_SECONDS,
        "members": entry.runtime_data.diagnostic_members(tuple(entry.data[CONF_MEMBERS])),
    }
