"""Observe public TXT records using Home Assistant's shared Bonjour service."""

import asyncio
import re
from collections.abc import Callable

from homeassistant.components import zeroconf
from homeassistant.core import HomeAssistant, callback
from zeroconf import (
    DNSOutgoing,
    DNSQuestion,
    DNSText,
    RecordUpdateListener,
    ServiceInfo,
    ServiceStateChange,
    current_time_millis,
)
from zeroconf.asyncio import AsyncServiceBrowser

from .const import REFRESH_SECONDS, SERVICE_TYPE, STALE_SECONDS
from .model import HomePod, parse_homepod


class HomePodDiscovery(RecordUpdateListener):
    """Own a browser and subscriptions, never the shared Zeroconf instance."""

    def __init__(self, hass: HomeAssistant, members: tuple[str, ...] | None = None) -> None:
        self.hass = hass
        self._members = members
        self._records: dict[str, HomePod] = {}
        self._known_services: set[str] = set()
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._listeners: set[Callable[[], None]] = set()
        self._pending: set[str] = set()
        self._zc = None
        self._browser = None
        self._refresh_timer: asyncio.TimerHandle | None = None
        self._stopped = False

    @property
    def pods(self) -> dict[str, HomePod]:
        """Collapse rename aliases onto their stable device identities."""
        return {pod.device_id: pod for pod in self._records.values()}

    @callback
    def diagnostic_members(self, members: tuple[str, ...]) -> list[dict]:
        """Whitelist technical fields; never export Bonjour names or identifiers."""
        now = current_time_millis()
        pods = self.pods
        result = []
        for member in members:
            pod = pods.get(member)
            if pod is None:
                result.append({"present": False})
                continue
            name = next(n for n, p in reversed(self._records.items()) if p.device_id == member)
            record = max(
                self._zc.cache.async_all_by_details(name, 16, 1),
                key=lambda candidate: candidate.get_remaining_ttl(now),
                default=None,
            )
            properties = (
                ServiceInfo(SERVICE_TYPE, name, properties=record.text).decoded_properties
                if record
                else {}
            )
            flags = properties.get("flags") or ""
            model = properties.get("model") or ""
            software = properties.get("osvers") or ""
            result.append(
                {
                    "present": True,
                    "playing": pod.playing,
                    "flags": hex(int(flags, 16))
                    if re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]{1,16}", flags)
                    else None,
                    "model": model if re.fullmatch(r"AudioAccessory[0-9]+,[0-9]+", model) else None,
                    "software_version": software
                    if re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", software)
                    else None,
                    "record_age_seconds": round(max(0, (now - record.created) / 1000), 3)
                    if record
                    else None,
                    "dns_ttl_seconds": record.ttl if record else None,
                    "has_tsid": bool(properties.get("tsid")),
                    "has_gpn": bool(properties.get("gpn")),
                }
            )
        return result

    async def async_start(self) -> None:
        aiozc = await zeroconf.async_get_async_instance(self.hass)
        self._zc = aiozc.zeroconf
        self._zc.async_add_listener(self, None)
        self._browser = AsyncServiceBrowser(
            self._zc, SERVICE_TYPE, handlers=[self._service_changed]
        )
        self._refresh_timer = self.hass.loop.call_later(REFRESH_SECONDS, self._refresh)

    async def async_stop(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if self._browser:
            await self._browser.async_cancel()
        if self._zc:
            self._zc.async_remove_listener(self)
        if self._refresh_timer:
            self._refresh_timer.cancel()
        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()
        self._records.clear()
        self._known_services.clear()
        self._listeners.clear()
        self._pending.clear()

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def async_update_records(self, zc, now, records) -> None:
        """Include unchanged TXT replies, which browser updates alone omit."""
        if not self._stopped:
            self._pending.update(
                update.new.name
                for update in records
                if isinstance(update.new, DNSText) and update.new.name.endswith("." + SERVICE_TYPE)
            )

    def async_update_records_complete(self) -> None:
        for name in self._pending:
            self._read(name)
        self._pending.clear()

    def _service_changed(self, zeroconf, service_type, name, state_change) -> None:
        if self._stopped:
            return
        if state_change == ServiceStateChange.Removed:
            self._known_services.discard(name)
            self._forget(name)
        else:
            self._known_services.add(name)
            self._read(name)

    def _read(self, name: str) -> None:
        if self._stopped:
            return
        # TXT type=16, Internet class=1. Neither SRV nor address records are
        # needed. The original reception timestamp anchors freshness.
        now = current_time_millis()
        # Cache-flush leaves the previous TXT briefly present. An earlier
        # value can also be refreshed in place, so neither insertion order
        # nor creation time identifies the current record. The flushed
        # record has <=1s remaining; choose the longest-lived candidate.
        record = max(
            self._zc.cache.async_all_by_details(name, 16, 1),
            key=lambda candidate: candidate.get_remaining_ttl(now),
            default=None,
        )
        if record is None:
            if name in self._known_services:
                self._query({name})
            return
        info = ServiceInfo(SERVICE_TYPE, name, properties=record.text)
        pod = parse_homepod(name, info.decoded_properties)
        if pod is None or (self._members is not None and pod.device_id not in self._members):
            self._known_services.discard(name)
            self._forget(name)
            return
        self._known_services.add(name)
        remaining = min(
            record.get_remaining_ttl(now), (record.created - now) / 1000 + STALE_SECONDS
        )
        if remaining <= 0:
            self._forget(name)
            self._query({name})
            return
        changed = self._records.get(name) != pod
        self._records.pop(name, None)
        self._records[name] = pod
        if timer := self._timers.pop(name, None):
            timer.cancel()
        self._timers[name] = self.hass.loop.call_later(remaining, self._forget, name)
        if changed:
            self._notify()

    def _query(self, names: set[str]) -> None:
        """Ask for real TXT replies, without suppressing unchanged answers."""
        if names:
            query = DNSOutgoing(0)
            for name in sorted(names):
                query.add_question(DNSQuestion(name, 16, 1))
            self._zc.async_send(query)

    def _refresh(self) -> None:
        if self._stopped:
            return
        self._query(self._known_services)
        self._refresh_timer = self.hass.loop.call_later(REFRESH_SECONDS, self._refresh)

    def _forget(self, name: str) -> None:
        if timer := self._timers.pop(name, None):
            timer.cancel()
        if self._records.pop(name, None) is not None:
            self._notify()

    def _notify(self) -> None:
        for listener in tuple(self._listeners):
            listener()
