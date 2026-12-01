"""Check real HA entity setup, reload and config-entry removal."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homepod_playback.const import DOMAIN
from custom_components.homepod_playback.model import HomePod

DEVICE = "02:00:00:00:00:01"


class ObserverStub:
    """Network boundary only: HA platforms and registries remain real."""

    def __init__(self, *args):
        self.pods = {}
        self.listeners = set()
        self.async_start = AsyncMock()
        self.async_stop = AsyncMock()

    def async_listen(self, listener):
        self.listeners.add(listener)
        return lambda: self.listeners.discard(listener)

    def update(self, playing):
        if playing is None:
            self.pods.clear()
        else:
            self.pods[DEVICE] = HomePod(DEVICE, "Den", playing, None, None)
        for listener in tuple(self.listeners):
            listener()


@pytest.fixture
def entry(hass):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Den",
        unique_id="device:" + DEVICE,
        data={"members": [DEVICE]},
    )
    entry.add_to_hass(hass)
    return entry


async def test_entity_reports_playback_and_availability(hass, entry):
    observer = ObserverStub()
    with patch("custom_components.homepod_playback.HomePodDiscovery", return_value=observer):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    entity = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0]
    assert hass.states.get(entity.entity_id).state == "unavailable"
    assert len(observer.listeners) == 1
    for playing, expected in [(True, "on"), (False, "off"), (None, "unavailable")]:
        observer.update(playing)
        assert hass.states.get(entity.entity_id).state == expected
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    observer.async_stop.assert_awaited_once()
    assert not observer.listeners
    assert hass.states.get(entity.entity_id) is None
    assert not er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)


async def test_repeated_setup_unload_and_remove_has_one_listener_per_entry(hass, entry):
    observers = [ObserverStub(), ObserverStub()]
    with patch("custom_components.homepod_playback.HomePodDiscovery", side_effect=observers):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert await hass.config_entries.async_unload(entry.entry_id)
        assert not observers[0].listeners
        observers[0].async_stop.assert_awaited_once()
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        assert len(observers[1].listeners) == 1
        assert await hass.config_entries.async_remove(entry.entry_id)
        await hass.async_block_till_done()
    assert not observers[1].listeners
    observers[1].async_stop.assert_awaited_once()


async def test_partial_pair_is_unknown_until_both_are_clear_or_either_plays(hass, entry):
    hass.config_entries.async_update_entry(entry, data={"members": [DEVICE, "02:00:00:00:00:02"]})
    observer = ObserverStub()
    with patch("custom_components.homepod_playback.HomePodDiscovery", return_value=observer):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    entity = er.async_entries_for_config_entry(er.async_get(hass), entry.entry_id)[0]
    observer.update(False)
    assert hass.states.get(entity.entity_id).state == "unknown"
    observer.update(True)
    assert hass.states.get(entity.entity_id).state == "on"
    observer.update(None)
    assert hass.states.get(entity.entity_id).state == "unavailable"
    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_failure_stops_partially_started_observer(hass, entry):
    observer = ObserverStub()
    observer.async_start.side_effect = OSError("synthetic setup failure")
    with patch("custom_components.homepod_playback.HomePodDiscovery", return_value=observer):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    observer.async_stop.assert_awaited_once()


async def test_platform_setup_failure_stops_observer(hass, entry):
    observer = ObserverStub()
    with (
        patch("custom_components.homepod_playback.HomePodDiscovery", return_value=observer),
        patch.object(
            hass.config_entries,
            "async_forward_entry_setups",
            side_effect=RuntimeError("synthetic platform failure"),
        ),
    ):
        assert not await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    observer.async_stop.assert_awaited_once()
