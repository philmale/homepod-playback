# Implementation and validation

The component owns its browser and callbacks, not the shared Zeroconf instance.
Each config entry monitors only its saved target's members. The configuration
flow uses a temporary browser, cancelled in a `finally` block, to discover
individuals and infer stereo pairs. All runtime records stay in memory.

## Identity and grouping

Individual keys use normalized AirPlay `deviceid`. Pair keys use the sorted
member IDs, not the pair name, `gid`, `tsid` or leader. `tsid` is only used to
offer targets at setup time. A selected pair keeps its explicit members until
reconfigured. Ordinary renames can produce overlapping service names; removing
one name must not remove a still-advertised identity under another name.

## Network lifecycle

Browser Added/Updated events schedule an async resolver. A record listener also
observes unchanged TXT refreshes, which browser change notifications omit.
Resolutions use the shared cache when complete and query missing records through
`AsyncServiceInfo`. A generation number rejects obsolete results. Task creation
uses `eager_start=False` so immediate cached resolution cannot finish before its
task is registered. Removed services cannot be resurrected by pending work.

Cache completeness does not prove liveness. Every 60 seconds an observer sends
one mDNS query batch for its selected known services' TXT records, without known
answers that would suppress an unchanged reply. The real DNS record creation
timestamp anchors freshness, capped at 180 seconds or the record TTL. Expired
members remain in the query set so they can recover; an explicit removal stops
querying that service until it is advertised again. The old cached timestamp
must never be renewed by resolving it again.

Setup failure, entry unload, HA stop and config-flow completion clean up owned
resources. No persistent helper, retained MQTT message, remote credential,
pairing or playback-control session exists to clean up on removal.

## Tests and hardware limits

Automated tests cover parsing, malformed fields, non-HomePod filtering, pair
inference, duplicates, OR/partial-state semantics, real HA forms, reconfiguration,
unchanged TXT refreshes, stale-cache rejection, silent expiry and recovery,
short TTL, removal races, rename aliases and complete observer cancellation.

One real stereo pair was observed through a stopped → playing → paused cycle;
both members toggled exactly bit `0x100000`. Both also advertised the same
`tsid` and `gpn`, with opposite `igl` values. Real names, addresses and IDs are
kept outside this public repository.

Before a stable release, validate long-running unchanged playback, speaker
restart/identity persistence, silent power loss, Siri/timer/announcement audio,
direct phone AirPlay, native playback and temporary multi-room groups. These
tests establish what audio the empirical flag represents on each firmware.
None of those unperformed checks is implied by passing unit tests.

## Release checklist

Run tests, Ruff, hassfest and HACS validation, and obtain an independent review.
Publish a public repository with issues, a description, suitable topics, and a
GitHub release. HACS/Marketplace custom-repository installation can then be
tested. Default catalog inclusion is a separate submission and review; no
catalog acceptance is claimed by the repository structure or validation jobs.
