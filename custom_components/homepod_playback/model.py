"""Parse public AirPlay status and build selectable HomePod targets.

No pairing, remote-control connections, IP identities or leader tracking.
"""

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from uuid import UUID

from .const import PLAYING_FLAG, SERVICE_TYPE


@dataclass(frozen=True)
class HomePod:
    """The subset of an advertisement needed to observe playback."""

    device_id: str
    name: str
    playing: bool | None
    pair_id: str | None
    pair_name: str | None


@dataclass(frozen=True)
class Target:
    """One selectable individual or inferred stereo pair."""

    key: str
    name: str
    members: tuple[str, ...]
    kind: str


def parse_homepod(name: str, properties: dict[str, str | None]) -> HomePod | None:
    """Accept only HomePods with a valid stable AirPlay device ID."""
    if not (properties.get("model") or "").startswith("AudioAccessory"):
        return None
    device_id = (properties.get("deviceid") or "").upper()
    if not re.fullmatch(r"(?:[0-9A-F]{2}:){5}[0-9A-F]{2}", device_id):
        return None
    raw_flags = properties.get("flags")
    playing = None
    if raw_flags and re.fullmatch(r"(?:0[xX])?[0-9a-fA-F]{1,16}", raw_flags):
        playing = bool(int(raw_flags, 16) & PLAYING_FLAG)
    pair_id = None
    try:
        pair_id = str(UUID(properties.get("tsid") or ""))
    except ValueError, AttributeError:
        pass
    suffix = "." + SERVICE_TYPE
    display_name = name[: -len(suffix)] if name.endswith(suffix) else name
    return HomePod(
        device_id,
        display_name,
        playing,
        pair_id,
        (properties.get("gpn") or "").strip() or None,
    )


def selectable_targets(pods: list[HomePod]) -> dict[str, Target]:
    """List individuals and pairs; never infer a pair from a session group ID."""
    by_id = {pod.device_id: pod for pod in pods}
    targets = [
        Target("device:" + p.device_id, p.name, (p.device_id,), "individual")
        for p in by_id.values()
    ]
    pairs: dict[str, list[HomePod]] = defaultdict(list)
    for pod in by_id.values():
        if pod.pair_id:
            pairs[pod.pair_id].append(pod)
    for pair_id, members in pairs.items():
        # A lone member cannot establish a stereo pair. Conflicting or larger
        # groups are deliberately not presented as stereo pairs.
        if len(members) == 2:
            names = {p.pair_name for p in members if p.pair_name}
            name = next(iter(names)) if len(names) == 1 else "HomePods " + pair_id[:8]
            targets.append(
                Target(
                    "pair:" + "-".join(sorted(p.device_id.replace(":", "") for p in members)),
                    name,
                    tuple(sorted(p.device_id for p in members)),
                    "stereo_pair",
                )
            )
    return {t.key: t for t in sorted(targets, key=lambda t: (t.name.casefold(), t.key))}


def target_labels(targets: dict[str, Target], pair_label: str) -> dict[str, str]:
    """Label only stereo pairs, with disambiguation for duplicate names."""
    labels = {
        key: t.name + (f" ({pair_label})" if t.kind == "stereo_pair" else "")
        for key, t in targets.items()
    }
    duplicates = Counter(labels.values())
    return {
        key: label
        if duplicates[label] == 1
        else f"{label} [{key.removeprefix('device:').removeprefix('pair:')}]"
        for key, label in labels.items()
    }


def playback_state(members: tuple[str, ...], pods: dict[str, HomePod]) -> bool | None:
    """A positive member suffices; all members must be known to say stopped."""
    states = [pods[member].playing if member in pods else None for member in members]
    if any(state is True for state in states):
        return True
    if states and all(state is False for state in states):
        return False
    return None
