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


async def test_diagnostics_download_uses_real_platform_without_identifiers(
    hass, hass_client, entry
):
    import json
    from unittest.mock import MagicMock

    from homeassistant.const import __version__
    from homeassistant.loader import async_get_integration
    from homeassistant.setup import async_setup_component
    from zeroconf import DNSCache, DNSText, ServiceInfo

    from custom_components.homepod_playback.const import SERVICE_TYPE
    from custom_components.homepod_playback.discovery import HomePodDiscovery

    observer = HomePodDiscovery(hass)
    observer.async_start = AsyncMock()
    observer._zc = MagicMock(cache=DNSCache())
    name = "Private Speaker." + SERVICE_TYPE
    text = ServiceInfo(
        SERVICE_TYPE,
        name,
        properties={
            "deviceid": DEVICE,
            "model": "AudioAccessory1,1",
            "flags": "0x100000",
            "osvers": "18.2",
            "gpn": "Private Group",
            "tsid": "11111111-2222-3333-4444-555555555555",
            "serialNumber": "private-serial",
        },
    ).text
    observer._zc.cache.async_add_records([DNSText(name, 16, 32769, 4500, text)])
    observer._read(name)
    other_name = "Unselected Speaker." + SERVICE_TYPE
    other_id = "02:00:00:00:00:03"
    other = ServiceInfo(
        SERVICE_TYPE,
        other_name,
        properties={
            "deviceid": other_id,
            "model": "AudioAccessory1,1",
            "flags": "0x0",
        },
    )
    observer._zc.cache.async_add_records([DNSText(other_name, 16, 32769, 4500, other.text)])
    observer._read(other_name)
    with patch("custom_components.homepod_playback.HomePodDiscovery", return_value=observer):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert await async_setup_component(hass, "diagnostics", {})
    await hass.async_block_till_done()
    client = await hass_client()
    response = await client.get(f"/api/diagnostics/config_entry/{entry.entry_id}")
    assert response.status == 200
    payload = await response.json()
    integration = await async_get_integration(hass, DOMAIN)
    assert payload["integration_manifest"]["version"] == integration.version
    assert payload["home_assistant"]["version"] == __version__
    assert payload["data"]["members"][0]["playing"] is True
    assert payload["data"]["members"][0]["model"] == "AudioAccessory1,1"
    serialized = json.dumps(payload)
    assert len(payload["data"]["members"]) == 1
    for private in [
        DEVICE,
        name,
        "Private Group",
        entry.entry_id,
        other_id,
        other_name,
        "11111111-2222-3333-4444-555555555555",
        "private-serial",
    ]:
        assert private not in serialized
    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
