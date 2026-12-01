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
    entry.runtime_data = observer
    entry.async_on_unload(observer.async_stop)
    await observer.async_start()

    async def stop(_event) -> None:
        await observer.async_stop()

    entry.async_on_unload(hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, stop))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HomePodConfigEntry) -> bool:
    """Stop only this observer; HA owns the shared Zeroconf instance."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
