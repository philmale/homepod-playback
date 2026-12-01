"""Test TTL, updates, rename races and cleanup without opening network sockets."""

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from zeroconf import DNSText, ServiceStateChange
from zeroconf._utils.time import current_time_millis

from custom_components.homepod_playback.const import STALE_SECONDS
from custom_components.homepod_playback.discovery import HomePodDiscovery

NAME = "Example._airplay._tcp.local."
DEVICE = "02:00:00:00:00:01"
PROPERTIES = {"deviceid": DEVICE, "model": "AudioAccessory1,1", "flags": "0x120404"}


@pytest.fixture
async def observer(hass):
    observer = HomePodDiscovery(hass)
    zc = MagicMock()
    browser = MagicMock(async_cancel=AsyncMock())
    with (
        patch(
            "custom_components.homepod_playback.discovery.zeroconf.async_get_async_instance",
            return_value=SimpleNamespace(zeroconf=zc),
        ),
        patch(
            "custom_components.homepod_playback.discovery.AsyncServiceBrowser", return_value=browser
        ),
    ):
        await observer.async_start()
        yield observer, zc, browser
        await observer.async_stop()


def info(properties=None):
    return SimpleNamespace(
        async_request=AsyncMock(return_value=True), decoded_properties=properties or PROPERTIES
    )


def record(age=0, ttl=4500):
    return DNSText(NAME, 16, 32769, ttl, b"", created=current_time_millis() - age * 1000)


async def resolve(observer, name=NAME, properties=None):
    with patch(
        "custom_components.homepod_playback.discovery.AsyncServiceInfo",
        return_value=info(properties),
    ):
        observer._schedule(name)
        await observer.hass.async_block_till_done()


async def test_cached_record_does_not_reset_freshness(observer):
    obs, zc, _ = observer
    zc.cache.get_by_details.return_value = record(age=STALE_SECONDS + 1)
    await resolve(obs)
    assert obs.pods == {}
    assert NAME in obs._known_services
    obs._refresh()
    zc.async_send.assert_called_once()
    assert zc.async_send.call_args.args[0].questions[0].name == NAME


async def test_unchanged_txt_reply_refreshes_bounded_liveness(observer):
    obs, zc, _ = observer
    zc.cache.get_by_details.return_value = record(age=100)
    await resolve(obs)
    first_deadline = obs._timers[NAME].when()
    refreshed = record()
    zc.cache.get_by_details.return_value = refreshed
    with patch(
        "custom_components.homepod_playback.discovery.AsyncServiceInfo", return_value=info()
    ):
        obs.async_update_records(zc, current_time_millis(), [SimpleNamespace(new=refreshed)])
        obs.async_update_records_complete()
        await obs.hass.async_block_till_done()
    assert obs.pods[DEVICE].playing is True
    assert obs._timers[NAME].when() > first_deadline + 90


async def test_short_dns_ttl_wins_over_stale_limit(observer):
    obs, zc, _ = observer
    zc.cache.get_by_details.return_value = record(ttl=10)
    await resolve(obs)
    assert obs._timers[NAME].when() - obs.hass.loop.time() <= 10


async def test_expiry_marks_unavailable_but_keeps_queries_for_recovery(observer):
    obs, zc, _ = observer
    zc.cache.get_by_details.return_value = record()
    listener = MagicMock()
    obs.async_listen(listener)
    await resolve(obs)
    obs._timers[NAME]._run()
    assert obs.pods == {}
    assert NAME in obs._known_services
    assert listener.call_count == 2
    zc.cache.get_by_details.return_value = record()
    await resolve(obs)
    assert obs.pods[DEVICE].playing is True


async def test_removed_during_resolve_cannot_resurrect(observer):
    obs, zc, _ = observer
    gate = asyncio.Event()

    async def request(*args):
        await gate.wait()
        return True

    service = info()
    service.async_request = request
    with patch(
        "custom_components.homepod_playback.discovery.AsyncServiceInfo", return_value=service
    ):
        obs._schedule(NAME)
        await asyncio.sleep(0)
        obs._service_changed(zc, "", NAME, ServiceStateChange.Removed)
        gate.set()
        await obs.hass.async_block_till_done()
    assert obs.pods == {} and obs._tasks == {}


async def test_rename_alias_removal_keeps_same_device_available(observer):
    obs, zc, _ = observer
    zc.cache.get_by_details.return_value = record()
    await resolve(obs)
    await resolve(obs, name="Renamed._airplay._tcp.local.")
    obs._service_changed(zc, "", NAME, ServiceStateChange.Removed)
    assert obs.pods[DEVICE].playing is True


async def test_stop_removes_browser_record_listener_timers_tasks_and_callbacks(observer):
    obs, zc, browser = observer
    zc.cache.get_by_details.return_value = record()
    await resolve(obs)
    obs.async_listen(MagicMock())
    expiry = obs._timers[NAME]
    refresh = obs._refresh_timer
    pending = asyncio.Event()
    service = info()
    service.async_request = lambda *args: pending.wait()
    with patch(
        "custom_components.homepod_playback.discovery.AsyncServiceInfo", return_value=service
    ):
        obs._schedule(NAME)
        await asyncio.sleep(0)
        task = obs._tasks[NAME]
        await obs.async_stop()
    assert task.cancelled()
    assert refresh.cancelled() and expiry.cancelled()
    assert not obs._tasks and not obs._timers and not obs._listeners and not obs.pods
    browser.async_cancel.assert_awaited_once()
    zc.async_remove_listener.assert_called_once_with(obs)
    zc.close.assert_not_called()
    await obs.async_stop()  # Idempotent unloading after HA shutdown.
    browser.async_cancel.assert_awaited_once()


async def test_non_homepod_and_invalid_flags(observer):
    obs, zc, _ = observer
    zc.cache.get_by_details.return_value = record()
    await resolve(obs, properties={**PROPERTIES, "model": "AppleTV14,1"})
    assert obs.pods == {} and not obs._known_services
    await resolve(obs, properties={**PROPERTIES, "flags": "invalid"})
    assert obs.pods[DEVICE].playing is None
