"""Exercise real HA flows and duplicate/reconfigure handling."""

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.homepod_playback.const import DOMAIN
from custom_components.homepod_playback.model import Target

TARGETS = {
    "device:02:00:00:00:00:01": Target(
        "device:02:00:00:00:00:01", "Den Left", ("02:00:00:00:00:01",)
    ),
    "pair:example": Target("pair:example", "Den", ("02:00:00:00:00:01", "02:00:00:00:00:02")),
}


@pytest.fixture
def discovery():
    async def discover(flow):
        flow._targets = TARGETS.copy()

    with patch(
        "custom_components.homepod_playback.config_flow.HomePodPlaybackConfigFlow._discover",
        discover,
    ):
        yield


async def test_user_lists_individual_and_pair_and_saves_stable_members(hass, discovery):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    options = next(iter(result["data_schema"].schema.values())).config["options"]
    assert options == [
        {"value": key, "label": t.name + (" (stereo pair)" if len(t.members) == 2 else "")}
        for key, t in TARGETS.items()
    ]
    with patch("custom_components.homepod_playback.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"target": "pair:example", "name": "Music"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Music"
    assert result["data"] == {
        "members": list(TARGETS["pair:example"].members),
    }
    assert result["result"].unique_id == "pair:example"


async def test_duplicates_and_bad_selection_do_not_create_entry(hass, discovery):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="pair:example", data={})
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"target": "pair:example"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(result["flow_id"], {"target": "missing"})


async def test_no_homepods(hass):
    async def empty(flow):
        flow._targets = {}

    with patch(
        "custom_components.homepod_playback.config_flow.HomePodPlaybackConfigFlow._discover", empty
    ):
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "no_homepods"


async def test_reconfigure_preserves_entry_identity(hass, discovery):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Den Left",
        unique_id="device:02:00:00:00:00:01",
        data={
            "members": ["02:00:00:00:00:01"],
        },
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"target": "pair:example", "name": "Den"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.unique_id == "pair:example"
    assert entry.data["members"] == list(TARGETS["pair:example"].members)


@pytest.mark.parametrize("name_input", [{}, {"name": ""}, {"name": "  "}])
async def test_reconfigure_without_name_uses_discovered_target_name(hass, discovery, name_input):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Old",
        unique_id="device:02:00:00:00:00:01",
        data={"members": ["02:00:00:00:00:01"]},
    )
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    with patch.object(hass.config_entries, "async_reload", new=AsyncMock(return_value=True)):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"target": "pair:example", **name_input}
        )
        await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.title == "Den"


async def test_reconfigure_cannot_take_another_entries_target(hass, discovery):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Den",
        unique_id="pair:example",
        data={"members": list(TARGETS["pair:example"].members)},
    )
    entry.add_to_hass(hass)
    other = MockConfigEntry(
        domain=DOMAIN, unique_id="device:02:00:00:00:00:01", data={"members": ["02:00:00:00:00:01"]}
    )
    other.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_RECONFIGURE, "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"target": other.unique_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"target": "already_configured"}
    assert entry.unique_id == "pair:example"


async def test_discovery_cancellation_always_stops_temporary_browser(hass):
    import asyncio

    from custom_components.homepod_playback.config_flow import HomePodPlaybackConfigFlow

    observer = AsyncMock()
    observer.async_start.side_effect = asyncio.CancelledError
    flow = HomePodPlaybackConfigFlow()
    flow.hass = hass
    with (
        patch(
            "custom_components.homepod_playback.config_flow.HomePodDiscovery", return_value=observer
        ),
        pytest.raises(asyncio.CancelledError),
    ):
        await flow._discover()
    observer.async_stop.assert_awaited_once()
