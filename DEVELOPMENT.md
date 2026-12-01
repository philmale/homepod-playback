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

Before a stable release, validate long-running unchanged playback, silent power
loss, speaker restart/identity persistence, Siri/timer/announcement audio,
phone AirPlay, native playback and temporary multi-room groups. These checks
establish the empirical flag's meaning for each source and firmware.

Before publication, run tests, Ruff, hassfest and HACS validation, and obtain
independent review. Publish a repository with issues, description, topics and
a GitHub release. Test custom-repository installation. Default catalog inclusion
is a separate submission; no acceptance is implied by the package layout.
