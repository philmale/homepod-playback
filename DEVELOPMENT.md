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
on each member. The new beta diagnostics have synthetic coverage, not a live download
test yet. No hardware fixtures, names or identifiers are stored in this repository.

| Source or scenario | Initial result | Remaining check |
| --- | --- | --- |
| Mac Music play, pause and disconnect | Reported working; state transitions observed | Repeat on other firmware/models; measure action latency |
| Tap speaker to start native playback | Playing detected | Long-running uninterrupted playback |
| One stopped pair member loses power | Unknown after its report expires | Power loss while playing |
| Both stopped members lose power | Unavailable after reports expire | Power loss while playing |
| Both members return after power loss | Off recovers without HA restart or reconfigure; play/pause works again | Identity across factory reset or firmware update |
| Remove and re-add configuration | Registries clear; fresh stereo-pair setup works | HACS package install/update/uninstall |
| HA restart while already playing | Untested | Confirm automatic playing-state recovery |
| Phone AirPlay | Untested | Play/pause/disconnect |
| Siri music request and spoken response | Untested | Characterise music versus speech |
| Alarm, timer and intercom | Untested | Characterise each audio source |
| Temporary multi-room grouping | Untested | Pair selection and playback behaviour |

The expected power-loss timeout is 200 seconds from the last fresh TXT reply,
not from the moment a user reports disconnecting power. Partial pair recovery
may pass through unknown before both clear reports are available. No source-to-
sensor latency claim is made without matched action timestamps.

## Release checks

Before a stable release, validate long-running unchanged playback, silent power
loss while playing, HA restart during playback, identity persistence, Siri/timer/
announcement audio, phone AirPlay and temporary multi-room groups. These checks
establish the empirical flag's meaning for each source and firmware.

Before publication, run tests, Ruff, hassfest and HACS validation, and obtain
independent review. Publish a repository with issues, description, topics and
a versioned GitHub prerelease. Test custom-repository install, update and uninstall
against that release; the local installer does not validate HACS distribution.
Default catalog inclusion is a separate submission; no acceptance is implied by
the package layout.
