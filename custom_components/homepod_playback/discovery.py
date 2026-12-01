"""Observe AirPlay with HA's shared Zeroconf instance and DNS record lifetimes."""

import asyncio
import logging
from collections.abc import Callable

from homeassistant.components import zeroconf
from homeassistant.core import HomeAssistant, callback
from zeroconf import DNSOutgoing, DNSQuestion, DNSText, RecordUpdateListener, ServiceStateChange
from zeroconf._utils.time import current_time_millis
from zeroconf.asyncio import AsyncServiceBrowser, AsyncServiceInfo

from .const import REFRESH_SECONDS, RESOLVE_TIMEOUT_MS, SERVICE_TYPE, STALE_SECONDS
from .model import HomePod, parse_homepod

_LOGGER = logging.getLogger(__name__)


class HomePodDiscovery(RecordUpdateListener):
    """A browser using the shared network stack; each owner must stop it."""

    def __init__(self, hass: HomeAssistant, members: tuple[str, ...] | None = None) -> None:
        self.hass = hass
        self._members = members
        self.pods: dict[str, HomePod] = {}
        self._zc = None
        self._browser = None
        self._tasks: dict[str, asyncio.Task] = {}
        self._generation: dict[str, int] = {}
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._service_ids: dict[str, str] = {}
        self._service_pods: dict[str, HomePod] = {}
        self._known_services: set[str] = set()
        self._refresh_timer: asyncio.TimerHandle | None = None
        self._listeners: set[Callable[[], None]] = set()
        self._pending: set[str] = set()
        self._removed: set[str] = set()
        self._stopped = False

    async def async_start(self) -> None:
        """Subscribe without opening another mDNS socket stack."""
        aiozc = await zeroconf.async_get_async_instance(self.hass)
        self._zc = aiozc.zeroconf
        self._zc.async_add_listener(self, None)
        self._browser = AsyncServiceBrowser(
            self._zc, SERVICE_TYPE, handlers=[self._service_changed]
        )
        self._refresh_timer = self.hass.loop.call_later(REFRESH_SECONDS, self._refresh)

    async def async_stop(self) -> None:
        """Cancel callbacks/tasks, without closing HA's shared Zeroconf."""
        if self._stopped:
            return
        self._stopped = True
        if self._refresh_timer:
            self._refresh_timer.cancel()
            self._refresh_timer = None
        if self._browser:
            await self._browser.async_cancel()
        if self._zc:
            self._zc.async_remove_listener(self)
        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._listeners.clear()
        self._pending.clear()
        self._known_services.clear()
        self._service_ids.clear()
        self._service_pods.clear()
        self.pods.clear()

    @callback
    def _refresh(self) -> None:
        """Request fresh TXT data; cache-only resolution is not a liveness check."""
        if self._stopped:
            return
        if self._refresh_timer:
            self._refresh_timer.cancel()
        if self._known_services:
            query = DNSOutgoing(0)
            for name in sorted(self._known_services):
                query.add_question(DNSQuestion(name, 16, 1))
            self._zc.async_send(query)
        self._refresh_timer = self.hass.loop.call_later(REFRESH_SECONDS, self._refresh)

    @callback
    def async_listen(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Subscribe an entity to relevant discovery updates."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _notify(self) -> None:
        for listener in tuple(self._listeners):
            listener()

    def async_update_records(self, zc, now, records) -> None:
        """Observe TXT refreshes even when the value did not change.

        Browser change callbacks alone do not describe TTL refreshes. Resolving
        after the batch commits lets us use the actual cached TXT deadline,
        rather than starting a new freshness timeout on a cached read.
        """
        if self._stopped:
            return
        for update in records:
            record = update.new
            if isinstance(record, DNSText) and record.name.endswith("." + SERVICE_TYPE):
                self._pending.add(record.name)

    def async_update_records_complete(self) -> None:
        for name in self._pending:
            self._schedule(name)
        self._pending.clear()

    def _service_changed(self, zeroconf, service_type, name, state_change) -> None:
        if self._stopped:
            return
        if state_change == ServiceStateChange.Removed:
            self._removed.add(name)
            self._known_services.discard(name)
            self._generation[name] = self._generation.get(name, 0) + 1
            self._forget(name)
        else:
            self._removed.discard(name)
            self._schedule(name)

    def _schedule(self, name: str) -> None:
        if self._stopped:
            return
        self._generation[name] = self._generation.get(name, 0) + 1
        # One resolver per service. A new event invalidates an older read;
        # its finally block resolves the newest generation afterwards.
        if name not in self._tasks:
            self._tasks[name] = self.hass.async_create_task(
                self._resolve(name, self._generation[name]), eager_start=False
            )

    async def _resolve(self, name: str, generation: int) -> None:
        try:
            info = AsyncServiceInfo(SERVICE_TYPE, name)
            if not await info.async_request(self._zc, RESOLVE_TIMEOUT_MS):
                if generation == self._generation.get(name):
                    self._forget(name)
                return
            if self._stopped or name in self._removed or generation != self._generation.get(name):
                return
            pod = parse_homepod(name, info.decoded_properties)
            if self._members is not None and pod is not None and pod.device_id not in self._members:
                self._forget(name)
                return
            # DNS type TXT=16, class IN=1. Use the original record timestamp:
            # resolving from cache must not extend the lifetime of old flags.
            record = self._zc.cache.get_by_details(name, 16, 1)
            if pod is None or record is None:
                self._forget(name)
                return
            self._known_services.add(name)
            now = current_time_millis()
            remaining = min(
                record.get_remaining_ttl(now), (record.created - now) / 1000 + STALE_SECONDS
            )
            if remaining <= 0:
                self._forget(name)
                return
            if old_id := self._service_ids.get(name):
                if old_id != pod.device_id and list(self._service_ids.values()).count(old_id) == 1:
                    self.pods.pop(old_id, None)
            self._service_ids[name] = pod.device_id
            changed = self.pods.get(pod.device_id) != pod
            self._service_pods.pop(name, None)
            self._service_pods[name] = pod
            self.pods[pod.device_id] = pod
            if timer := self._timers.pop(name, None):
                timer.cancel()
            self._timers[name] = self.hass.loop.call_later(remaining, self._forget, name)
            if changed:
                self._notify()
        except (OSError, ValueError) as err:
            _LOGGER.debug("Could not resolve HomePod advertisement: %s", type(err).__name__)
            if generation == self._generation.get(name):
                self._forget(name)
        finally:
            self._tasks.pop(name, None)
            if (
                not self._stopped
                and name not in self._removed
                and generation != self._generation.get(name)
            ):
                self._tasks[name] = self.hass.async_create_task(
                    self._resolve(name, self._generation[name]), eager_start=False
                )

    def _forget(self, name: str) -> None:
        if timer := self._timers.pop(name, None):
            timer.cancel()
        if device_id := self._service_ids.pop(name, None):
            self._service_pods.pop(name, None)
            aliases = [p for p in self._service_pods.values() if p.device_id == device_id]
            if aliases:
                self.pods[device_id] = aliases[-1]
            else:
                self.pods.pop(device_id, None)
            self._notify()
