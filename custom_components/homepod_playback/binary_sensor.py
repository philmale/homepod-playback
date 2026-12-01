"""A binary playback sensor for a selected HomePod or stereo pair."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import HomePodConfigEntry
from .const import CONF_KIND, CONF_MEMBERS, DOMAIN
from .model import playback_state

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant, entry: HomePodConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Create one sensor per selected target."""
    async_add_entities([HomePodPlaying(entry)])


class HomePodPlaying(BinarySensorEntity):
    """True if any selected member advertises active playback."""

    _attr_has_entity_name = True
    _attr_translation_key = "playing"
    _attr_should_poll = False
    _attr_icon = "mdi:music"

    def __init__(self, entry: HomePodConfigEntry) -> None:
        self._observer = entry.runtime_data
        self._members = tuple(entry.data[CONF_MEMBERS])
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Apple",
            model="HomePod stereo pair" if entry.data[CONF_KIND] == "stereo_pair" else "HomePod",
        )

    @property
    def available(self) -> bool:
        return playback_state(self._members, self._observer.pods) is not None

    @property
    def is_on(self) -> bool | None:
        return playback_state(self._members, self._observer.pods)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self._observer.async_listen(self.async_write_ha_state))
