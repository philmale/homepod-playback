"""Select a discovered HomePod or labelled stereo pair from the UI."""

import asyncio

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_NAME
from homeassistant.helpers import selector

from .const import CONF_KIND, CONF_MEMBERS, CONF_TARGET, DISCOVERY_SECONDS, DOMAIN
from .discovery import HomePodDiscovery
from .model import Target, selectable_targets, target_labels


class HomePodPlaybackConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure one playback sensor; repeat setup for additional targets."""

    VERSION = 1

    def __init__(self) -> None:
        self._targets: dict[str, Target] | None = None

    async def _discover(self) -> None:
        observer = HomePodDiscovery(self.hass)
        try:
            await observer.async_start()
            await asyncio.sleep(DISCOVERY_SECONDS)
            self._targets = selectable_targets(list(observer.pods.values()))
        finally:
            await observer.async_stop()

    async def async_step_user(self, user_input=None) -> ConfigFlowResult:
        return await self._select(user_input, reconfigure=False)

    async def async_step_reconfigure(self, user_input=None) -> ConfigFlowResult:
        return await self._select(user_input, reconfigure=True)

    async def _select(self, user_input, *, reconfigure: bool) -> ConfigFlowResult:
        if self._targets is None:
            await self._discover()
        assert self._targets is not None
        if not self._targets:
            return self.async_abort(reason="no_homepods")
        errors = {}
        entry = self._get_reconfigure_entry() if reconfigure else None
        if user_input is not None:
            target = self._targets.get(user_input[CONF_TARGET])
            if target is None:
                errors[CONF_TARGET] = "target_missing"
            elif any(
                e.unique_id == target.key and e != entry for e in self._async_current_entries()
            ):
                errors[CONF_TARGET] = "already_configured"
            else:
                name = user_input.get(CONF_NAME, "").strip() or target.name
                data = {
                    CONF_TARGET: target.key,
                    CONF_MEMBERS: list(target.members),
                    CONF_KIND: target.kind,
                }
                if entry:
                    return self.async_update_reload_and_abort(
                        entry, unique_id=target.key, title=name, data=data
                    )
                await self.async_set_unique_id(target.key)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(title=name, data=data)
        labels = target_labels(self._targets, "stereo pair")
        target_field = (
            vol.Required(CONF_TARGET, default=entry.data[CONF_TARGET])
            if entry and entry.data[CONF_TARGET] in labels
            else vol.Required(CONF_TARGET)
        )
        return self.async_show_form(
            step_id="reconfigure" if reconfigure else "user",
            data_schema=vol.Schema(
                {
                    target_field: selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[
                                selector.SelectOptionDict(value=k, label=v)
                                for k, v in labels.items()
                            ],
                            mode=selector.SelectSelectorMode.DROPDOWN,
                        )
                    ),
                    vol.Optional(
                        CONF_NAME, default=entry.title if entry else ""
                    ): selector.TextSelector(),
                }
            ),
            errors=errors,
        )
