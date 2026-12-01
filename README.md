# HomePod Playback

Home Assistant playback sensors for individual HomePods and stereo pairs,
using their public AirPlay Bonjour advertisements. No pairing, Apple account,
Music Assistant or playback-control connection is required.

**Beta candidate (0.2.0b1, not published yet):** initial field testing covers one
stereo pair. Playback, removal/setup and power-loss recovery have been exercised;
audio-source compatibility and sustained playback still need validation. See the
[test matrix](DEVELOPMENT.md#test-matrix) for the limits of that evidence.

## Installation

Requires Home Assistant 2026.10 or later. The integration uses HA's shared
Zeroconf service; Home Assistant must be able to receive the HomePods' mDNS
traffic. Discovery across VLANs depends on your network's mDNS forwarding.

Once this repository is public, add its URL as an **Integration** custom
repository in HACS or the Home Assistant Marketplace, then download HomePod
Playback and restart Home Assistant. Custom-repository installation does not
mean the integration has been accepted into the default catalog.

For manual installation, copy `custom_components/homepod_playback` into your
HA configuration's `custom_components` folder and restart Home Assistant.

## Configuration

1. Go to **Settings → Devices & services → Add integration → HomePod Playback**.
2. Select a discovered target, for example:
   - Den Left
   - Den Right
   - Den **(stereo pair)**
3. Optionally choose a name. Otherwise the discovered name is used.

An unmarked entry is an individual HomePod. Stereo-pair entries are labelled;
their members are handled internally. Add the integration again for another
target. Each individual or pair can be configured once; overlapping individual
and pair sensors are allowed.

The integration creates one **Playing** binary sensor. It is on when the
selected individual advertises playback, or when either member of a selected
stereo pair does. It is off only when every selected member has a fresh,
valid advertisement with the playing bit clear. If no member is playing and
one has missing/invalid data, its state is unknown. If none of the selected
members has any current data, it is unavailable. Neither unknown nor unavailable
is treated as a positive playing report.

Use the integration entry's **Reconfigure** action to select another target or
update saved pair membership. Home Assistant's normal entity rename is also
available. Selections are saved by AirPlay device IDs, never IP addresses or
leader status. A rename or leader change needs no reconfiguration. Splitting,
rebuilding or replacing a pair does not silently retarget an existing sensor;
reconfigure it to select the current members. Device IDs have not yet been
verified across speaker factory resets or software upgrades; if they change,
rediscover the target through Reconfigure.

## Using the sensor

For example, a lighting automation can pause while either a TV reports `on` or
`binary_sensor.den_playing` reports `on`. Use an explicit `on` comparison if
you want normal lighting to continue when playback detection is unavailable.
This integration supplies the signal; it does not edit lighting automations.

## What is observed

HomePods advertise `_airplay._tcp.local.` TXT records. This integration:

- Recognizes HomePods by their `AudioAccessory` model prefix.
- Matches individuals by `deviceid`.
- Offers a stereo pair when exactly two distinct discovered HomePods share a
  valid `tsid` (tight-sync UUID). This is an inference from reverse-engineered
  fields; a shared session `gid` alone never creates a pair.
- Uses `gpn` for a pair's display name when both records agree.
- Interprets `flags & 0x100000` as playing. This bit is empirically observed,
  **not an Apple-published playback contract**. It does not distinguish music
  from other audio, nor paused from idle.

Track title, artist, album art, volume and playback controls are not part of
these advertisements. Those need a separate protocol connection such as the
native Apple TV integration. HomePod Playback does not open that connection.

Updates are event driven. To detect a device disappearing without a Bonjour
goodbye, the integration also requests its selected HomePods' public TXT
records every 60 seconds through HA's shared Zeroconf instance. A report expires
after 200 seconds without a fresh TXT response, or its DNS TTL if sooner.
Reading an old cached record does not renew its freshness. A responding
speaker with unchanged flags remains available. This is a bounded liveness
check, not an audible-output measurement; network loss can temporarily preserve
the last report until its expiry.

## Removal

Delete the entry under **Settings → Devices & services** to remove its sensor
and stop its observer. Unloading cancels the browser, scheduled queries,
expiry timers, record subscriptions, and entity callbacks.
Other integrations and HA's shared Zeroconf service remain running. Removing
all entries stops all observers. Uninstall the files through HACS/Marketplace
after removing the entries, then restart HA. No changes are made to HomePod
pairing, playback, volume or Apple Home.

## Troubleshooting

- **Nothing discovered:** ensure HA can receive `_airplay._tcp.local.` Bonjour
  advertisements. On separate VLANs, check mDNS forwarding in both directions.
  Setup scans for about five seconds; cancel and retry after the network recovers.
- **Unknown:** at least one selected member is present, but a complete stopped
  state cannot be established. This is expected with one stopped pair member
  offline. A positive playing report from either selected member still means on.
- **Unavailable:** no selected members have fresh reports. Without a Bonjour
  goodbye, the last report can persist for up to 200 seconds (or its TTL sooner).
  Repeatedly reading cached data does not extend that deadline.
- **Wrong or missing pair:** both members must advertise the same valid `tsid`.
  A multi-room session alone is not a stereo pair. After splitting or rebuilding
  a pair, use **Reconfigure** to explicitly select its current membership.
- **Unexpected playing state:** the observed flag may cover audio beyond music.
  Compare with Siri, timers or announcements before using it to control lighting.

For an issue report, use the integration entry's **Download diagnostics** action
when available. Its member data includes flags, model/software versions when
advertised, record age/TTL and whether grouping fields are present. It omits
speaker names, device IDs and pair IDs and does not query or control the speakers.
HA adds its usual system and integration metadata; review the file before sharing.
State the playback source and actions as well as the observed sensor states.

## Development

```sh
uv sync --group dev
uv run python -m pytest
uv run ruff check .
uv run ruff format --check .
```

The pinned custom-integration test harness currently supplies Home Assistant
2026.10.4 on Python 3.14. It tests real HA config flows and entity lifecycle with
networking mocked. Hardware validation and testing against later HA releases
are separate from those automated tests. All committed fixtures are synthetic.

Implementation notes are in [DEVELOPMENT.md](DEVELOPMENT.md).

## References

- [HA shared network discovery](https://contributors.home-assistant.io/core/integrations/network-discovery/#zeroconf)
- [python-zeroconf](https://github.com/python-zeroconf/python-zeroconf)
- [AirPlay field descriptions (unofficial)](https://github.com/lmcgartland/airplay2-rs/blob/master/AIRPLAY_2_SPEC.md)
- [Music Assistant's stereo-pair parsing](https://github.com/music-assistant/server/blob/dev/music_assistant/providers/airplay/helpers.py)
- [Native HomePod stereo-pair power-state bug](https://github.com/postlund/pyatv/issues/2916)

MIT licensed. HomePod and AirPlay are Apple trademarks. This project is independent
of Apple and is not affiliated with Home Assistant or HACS.
