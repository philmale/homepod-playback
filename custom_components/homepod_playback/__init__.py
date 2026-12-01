"""Observe HomePod playback without pairing or controlling the speakers."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STOP, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_MEMBERS
from .discovery import HomePodDiscovery

PLATFORMS = [Platform.BINARY_SENSOR]
type HomePodConfigEntry = ConfigEntry[HomePodDiscovery]


async def async_setup_entry(hass: HomeAssistant, entry: HomePodConfigEntry) -> bool:
    """Start the read-only observer and load its sensor."""
    observer = HomePodDiscovery(hass, tuple(entry.data[CONF_MEMBERS]))
    try:
        await observer.async_start()
    except Exception:
        await observer.async_stop()
        raise
    entry.runtime_data = observer

    async def stop(_event) -> None:
        await observer.async_stop()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop))
    try:
        await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    except Exception:
        await observer.async_stop()
        raise
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomePodConfigEntry) -> bool:
    """Stop only this observer; HA owns the shared Zeroconf instance."""
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_stop()
        return True
    return False
