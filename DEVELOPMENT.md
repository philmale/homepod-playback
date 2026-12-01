# Validation and release

The integration reads AirPlay TXT records directly from HA's shared Zeroconf
cache. Address and SRV records are unnecessary. A record listener includes
unchanged replies; a 60-second TXT query and 200-second freshness bound detect
silent devices. Cache reads never renew the original reception timestamp.
The freshness bound allows two missed refresh replies plus 20 seconds for the
third query to return, avoiding expiry at the query boundary. Three lost replies
can still make a healthy speaker lose availability; this is an explicit trade-off
for bounding stale positive reports.

Config entries store only member device IDs. Pair discovery uses matching
`tsid` values, but saved membership and pair unique IDs do not depend on the
current leader, IP address or session group. Splitting/rebuilding a pair needs
reconfiguration. A lone discovered member is not offered as a stereo pair.

Tests use real HA config flows, entity lifecycle and Zeroconf DNS caches with
network traffic mocked. Coverage includes TXT without address records,
unchanged responses, cached/stale data, partial pair state, reconfiguration,
rename aliases, setup failure, repeated unload/setup and removal. Development
dependencies pin HA 2026.10.4; passing tests are not a later-version validation.

One real stereo pair was observed through stopped → playing → paused; both
members toggled exactly `0x100000`. Both advertised matching `tsid` and `gpn`.
A separate TXT query received unchanged replies from both members (TTL 4500s).
Real names, addresses and IDs are kept outside this public repository.

## Test matrix

Automated tests use HA 2026.10.4, Zeroconf 0.151.5 and Python 3.14. Field
observations used HA 2026.11.3 and Zeroconf 0.152.0 on one stereo pair running
the earlier 0.1.0 trial code. Both speakers advertised model `AudioAccessory1,1`
and `osvers` `27.2.1` in the initial capture and a later playing observation.
Metadata was not captured at every acceptance step.
These observations do not establish compatibility across HomePod generations or
firmware. In the later observation, flags changed from `0xb8c04` / `0x29a404`
(stopped) to `0x1b8c04` / `0x39a404` (playing), exactly the `0x100000` bit
on each member. The beta diagnostics passed both synthetic HTTP-download tests and a live
download check on HA 2026.11.3. HA's standard setup metadata may include its
opaque config-entry ID; the integration payload omits speaker names and IDs. No hardware fixtures, names or identifiers are stored in this repository.

| Source or scenario | Initial result | Remaining check |
| --- | --- | --- |
| Mac Music play, pause and disconnect | Reported working; state transitions observed | Repeat on other firmware/models; measure action latency |
| Tap speaker to start native playback | On continuously for 86 minutes 27 seconds, then off after pause | Other models/firmware and longer everyday use |
| One stopped pair member loses power | Unknown after its report expires | Other models/firmware |
| Both stopped members lose power | Unavailable after reports expire | Other models/firmware |
| Both members lose power during music | Last playing report expires to unavailable; playback works after recovery | Matched cut/reply timestamps for latency |
| Both members return after power loss | Off recovers without HA restart or reconfigure; play/pause works again | Identity across factory reset or firmware update |
| Remove and re-add configuration | Registries clear; fresh stereo-pair setup works | HACS package install/update/uninstall |
| HA restart while already playing | Playing detected again automatically, without a new play command | Other models/firmware |
| Phone AirPlay | Play/pause/disconnect checked; on then off | Other apps/firmware |
| Siri music request | On while music plays; off after stop | Other music sources/firmware |
| Siri spoken weather response | Stayed off | Other speech responses/firmware |
| Timer ringing and Intercom | Stayed off in separate tests | Other models/firmware |
| Alarm | Untested | Characterise alarm audio separately |
| Temporary multi-room grouping | Untested | Pair selection and playback behaviour |

The expected power-loss timeout is 200 seconds from the last fresh TXT reply,
not from the moment a user reports disconnecting power. Partial pair recovery
may pass through unknown before both clear reports are available. No source-to-
sensor latency claim is made without matched action timestamps.

## Release checks

Before a stable release, broaden the matrix to other models/firmware and longer
everyday use. Alarms, temporary multi-room groups and identity persistence across
factory reset or firmware update remain untested. Results for speech and timer
audio apply to the specific tests, not every non-music source.

Before publication, run tests, Ruff, hassfest and HACS validation, and obtain
independent review. Publish a repository with issues, description, topics and
a versioned GitHub prerelease. Test custom-repository install, update and uninstall
against that release; the local installer does not validate HACS distribution.
Default catalog inclusion is a separate submission; no acceptance is implied by
the package layout.
