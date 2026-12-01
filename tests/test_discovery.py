"""Real DNS-cache tests for freshness, TXT-only state, aliases and cleanup."""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from zeroconf import (
    DNSCache,
    DNSIncoming,
    DNSOutgoing,
    DNSText,
    ServiceInfo,
    ServiceStateChange,
    current_time_millis,
)
from zeroconf._handlers.record_manager import RecordManager

from custom_components.homepod_playback.const import SERVICE_TYPE, STALE_SECONDS
from custom_components.homepod_playback.diagnostics import async_get_config_entry_diagnostics
from custom_components.homepod_playback.discovery import HomePodDiscovery

NAME = "Example._airplay._tcp.local."
DEVICE = "02:00:00:00:00:01"
PROPERTIES = {"deviceid": DEVICE, "model": "AudioAccessory1,1", "flags": "0x120404"}


@pytest.fixture
async def observer(hass):
    observer = HomePodDiscovery(hass)
    zc = MagicMock(cache=DNSCache())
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


def update(obs, zc, age=0, ttl=4500, name=NAME, properties=None):
    text = ServiceInfo(SERVICE_TYPE, name, properties=properties or PROPERTIES).text
    record = DNSText(name, 16, 32769, ttl, text, created=current_time_millis() - age * 1000)
    zc.cache.async_add_records([record])
    obs.async_update_records(zc, current_time_millis(), [SimpleNamespace(new=record)])
    obs.async_update_records_complete()
    return record


async def test_txt_alone_needs_no_srv_or_address_records(observer):
    obs, zc, _ = observer
    update(obs, zc)
    assert zc.cache.get_by_details(NAME, 33, 1) is None
    assert obs.pods[DEVICE].playing is True
    zc.async_send.assert_not_called()


async def test_cached_record_does_not_reset_freshness(observer):
    obs, zc, _ = observer
    update(obs, zc, age=STALE_SECONDS + 1)
    assert obs.pods == {}
    assert NAME in obs._known_services
    obs._refresh_timer.cancel()  # Simulate a fired scheduled callback.
    obs._refresh()
    assert zc.async_send.call_count == 2
    assert zc.async_send.call_args.args[0].questions[0].name == NAME


async def test_unchanged_txt_reply_refreshes_bounded_liveness(observer):
    obs, zc, _ = observer
    update(obs, zc, age=100)
    first_deadline = obs._timers[NAME].when()
    update(obs, zc)
    assert obs.pods[DEVICE].playing is True
    assert obs._timers[NAME].when() > first_deadline + 90


async def test_third_refresh_reply_after_two_losses_does_not_interrupt_state(observer):
    """A reply just after query three must beat freshness expiry."""
    obs, zc, _ = observer
    obs._refresh_timer.cancel()
    start = current_time_millis()
    now = 0.0
    pending = []

    def schedule(delay, callback, *args):
        handle = MagicMock()
        handle.cancelled.return_value = False
        handle.cancel.side_effect = lambda: setattr(handle.cancelled, "return_value", True)
        pending.append((now + delay, handle, callback, args))
        return handle

    def advance(target):
        nonlocal now
        while pending:
            deadline, handle, callback, args = min(pending, key=lambda item: item[0])
            if deadline > target:
                break
            pending.remove((deadline, handle, callback, args))
            now = deadline
            if not handle.cancelled():
                callback(*args)
        now = target

    obs.hass = SimpleNamespace(loop=SimpleNamespace(call_later=schedule))
    listener = MagicMock()
    obs.async_listen(listener)
    with (
        patch(
            "custom_components.homepod_playback.discovery.current_time_millis",
            side_effect=lambda: start + now * 1000,
        ),
        patch(__name__ + ".current_time_millis", side_effect=lambda: start + now * 1000),
    ):
        update(obs, zc)
        obs._refresh()
        zc.async_send.reset_mock()
        # No responses to queries at 60 or 120 seconds.
        advance(180.1)
        assert zc.async_send.call_count == 3
        assert DEVICE in obs.pods
        update(obs, zc)
        assert obs.pods[DEVICE].playing is True
        assert listener.call_count == 1
        # A real reply renews freshness beyond the original expiry.
        advance(STALE_SECONDS + 0.1)
        assert DEVICE in obs.pods


async def test_short_dns_ttl_wins_over_stale_limit(observer):
    obs, zc, _ = observer
    update(obs, zc, ttl=10)
    assert obs._timers[NAME].when() - obs.hass.loop.time() <= 10


async def test_expiry_and_cached_reads_do_not_fake_freshness_but_fresh_reply_recovers(observer):
    obs, zc, _ = observer
    listener = MagicMock()
    obs.async_listen(listener)
    update(obs, zc)
    update(obs, zc, age=STALE_SECONDS + 1)
    assert obs.pods == {} and NAME in obs._known_services
    obs._read(NAME)
    assert obs.pods == {}
    update(obs, zc)
    assert obs.pods[DEVICE].playing is True
    assert listener.call_count == 3


async def test_goodbye_removes_state_and_stops_queries_until_rediscovery(observer):
    obs, zc, _ = observer
    update(obs, zc)
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Removed)
    assert not obs.pods and not obs._known_services and not obs._timers
    obs._refresh_timer.cancel()
    obs._refresh()
    zc.async_send.assert_not_called()
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Added)
    assert obs.pods[DEVICE].playing is True


async def test_missing_txt_is_queried_without_requiring_address(observer):
    obs, zc, _ = observer
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Added)
    assert obs.pods == {}
    assert zc.async_send.call_args.args[0].questions[0].type == 16
    update(obs, zc)
    assert obs.pods[DEVICE].playing is True


async def test_lost_initial_txt_reply_is_retried_until_non_homepod_is_identified(observer):
    obs, zc, _ = observer
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Added)
    assert obs.pods == {}
    for _ in range(5):
        obs._refresh_timer.cancel()
        obs._refresh()
    assert zc.async_send.call_count == 6
    update(obs, zc, properties={**PROPERTIES, "model": "AppleTV14,1"})
    assert obs.pods == {} and NAME not in obs._known_services
    obs._refresh_timer.cancel()
    obs._refresh()
    assert zc.async_send.call_count == 6


@pytest.mark.parametrize("model", ["AudioAccessory1,1", "AppleTV14,1"])
async def test_departed_txt_expiry_does_not_restart_queries(observer, model):
    obs, zc, _ = observer
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Added)
    record = update(obs, zc, ttl=10, properties={**PROPERTIES, "model": model})
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Removed)
    zc.async_send.reset_mock()
    # Zeroconf expires cached records before dispatching RecordUpdate(rec, rec).
    now = record.created + 10_001
    expired = zc.cache.async_expire(now)
    assert expired == [record]
    obs.async_update_records(zc, now, [SimpleNamespace(new=record, old=record)])
    obs.async_update_records_complete()
    for _ in range(5):
        obs._refresh_timer.cancel()
        obs._refresh()
    assert obs.pods == {} and NAME not in obs._known_services
    zc.async_send.assert_not_called()


async def test_rename_alias_removal_keeps_same_device_available(observer):
    obs, zc, _ = observer
    update(obs, zc)
    update(obs, zc, name="Renamed._airplay._tcp.local.")
    obs._service_changed(zc, SERVICE_TYPE, NAME, ServiceStateChange.Removed)
    assert obs.pods[DEVICE].playing is True


async def test_stop_removes_browser_record_listener_timers_and_callbacks(observer):
    obs, zc, browser = observer
    update(obs, zc)
    obs.async_listen(MagicMock())
    expiry, refresh = obs._timers[NAME], obs._refresh_timer
    await obs.async_stop()
    assert refresh.cancelled() and expiry.cancelled()
    assert not obs._timers and not obs._listeners and not obs.pods
    browser.async_cancel.assert_awaited_once()
    zc.async_remove_listener.assert_called_once_with(obs)
    zc.close.assert_not_called()
    update(obs, zc)
    obs._refresh()
    assert not obs.pods
    zc.async_send.assert_not_called()
    await obs.async_stop()
    browser.async_cancel.assert_awaited_once()


async def test_non_homepod_and_invalid_flags(observer):
    obs, zc, _ = observer
    update(obs, zc, properties={**PROPERTIES, "model": "AppleTV14,1"})
    assert obs.pods == {} and not obs._known_services
    update(obs, zc, properties={**PROPERTIES, "flags": "invalid"})
    assert obs.pods[DEVICE].playing is None


@pytest.mark.parametrize(
    "states", [(False, True, False), (True, False, True), (False, True, False, True)]
)
async def test_real_packet_flush_and_rapid_return_to_earlier_value(observer, states):
    """Exercise the real packet manager, including refresh-in-place of old TXT."""
    obs, zc, _ = observer
    manager = RecordManager(zc)
    manager.async_add_listener(obs, None)
    now = current_time_millis() - 20_000
    for index, playing in enumerate(states):
        now += 2000 if index == 1 else 400
        text = ServiceInfo(
            SERVICE_TYPE,
            NAME,
            properties={**PROPERTIES, "flags": "0x100404" if playing else "0x404"},
        ).text
        outgoing = DNSOutgoing(0x8400)
        outgoing.add_answer_at_time(DNSText(NAME, 16, 0x8001, 4500, text), 0)
        incoming = DNSIncoming(outgoing.packets()[0], now=now)
        with patch(
            "custom_components.homepod_playback.discovery.current_time_millis", return_value=now
        ):
            manager.async_updates_from_response(incoming)
        assert obs.pods[DEVICE].playing is playing
    assert len(zc.cache.async_all_by_details(NAME, 16, 1)) == 2
    with patch(
        "custom_components.homepod_playback.discovery.current_time_millis",
        return_value=now + 14_000,
    ):
        obs._read(NAME)
    assert obs.pods[DEVICE].playing is states[-1]


async def test_diagnostics_exports_only_selected_technical_fields(observer):
    obs, zc, _ = observer
    properties = {
        **PROPERTIES,
        "osvers": "18.2",
        "tsid": "11111111-2222-3333-4444-555555555555",
        "gpn": "Private pair name",
        "serialNumber": "private-serial",
    }
    now = current_time_millis()
    with (
        patch("custom_components.homepod_playback.discovery.current_time_millis", return_value=now),
        patch(__name__ + ".current_time_millis", return_value=now),
    ):
        update(obs, zc, age=17, ttl=300, properties=properties)
        update(
            obs,
            zc,
            name="Unselected._airplay._tcp.local.",
            properties={**PROPERTIES, "deviceid": "02:00:00:00:00:03"},
        )
        entry = SimpleNamespace(
            title="Private entry",
            unique_id="private-entry-id",
            data={"members": [DEVICE, "02:00:00:00:00:02"]},
            runtime_data=obs,
        )
        before = zc.async_send.call_count
        report = await async_get_config_entry_diagnostics(obs.hass, entry)
    assert zc.async_send.call_count == before  # Diagnostics never refresh or query.
    assert report["zeroconf_version"]
    assert report["members"] == [
        {
            "present": True,
            "playing": True,
            "flags": "0x120404",
            "model": "AudioAccessory1,1",
            "software_version": "18.2",
            "record_age_seconds": 17.0,
            "dns_ttl_seconds": 300.0,
            "has_tsid": True,
            "has_gpn": True,
        },
        {"present": False},
    ]
    serialized = json.dumps(report)
    for secret in [
        DEVICE,
        "02:00:00:00:00:02",
        "02:00:00:00:00:03",
        NAME,
        "Private pair name",
        "private-serial",
        properties["tsid"],
        "Private entry",
        "private-entry-id",
        "Unselected",
    ]:
        assert secret not in serialized


async def test_diagnostics_does_not_echo_malformed_metadata_or_expired_members(observer):
    obs, zc, _ = observer
    update(
        obs,
        zc,
        properties={
            **PROPERTIES,
            "model": "AudioAccessory private model",
            "flags": "private flags",
            "osvers": "private software",
            "gpn": "private group",
        },
    )
    report = obs.diagnostic_members((DEVICE,))
    assert report[0]["model"] is report[0]["flags"] is report[0]["software_version"] is None
    assert "private" not in json.dumps(report)
    obs._forget(NAME)
    assert obs.diagnostic_members((DEVICE,)) == [{"present": False}]
