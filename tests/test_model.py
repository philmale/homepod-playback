"""Protocol parsing and target semantics, with synthetic public fixtures."""

from dataclasses import replace

import pytest

from custom_components.homepod_playback.model import (
    parse_homepod,
    playback_state,
    selectable_targets,
    target_labels,
)

PAIR = "00000000-0000-4000-8000-000000000001"
LEFT = "02:00:00:00:00:01"
RIGHT = "02:00:00:00:00:02"


def pod(device_id=LEFT, flags="0x20404", **extra):
    return parse_homepod(
        "Speaker._airplay._tcp.local.",
        {
            "model": "AudioAccessory1,1",
            "deviceid": device_id,
            "flags": flags,
            **extra,
        },
    )


@pytest.mark.parametrize(
    "flags,expected",
    [
        ("0x20404", False),
        ("0x120404", True),
        ("120404", True),
        ("0X120404", True),
        (None, None),
        ("", None),
        ("nonsense", None),
        ("-1", None),
        ("0x1,0x2", None),
        ("0x" + "f" * 100, None),
    ],
)
def test_flags(flags, expected):
    assert pod(flags=flags).playing is expected


@pytest.mark.parametrize("model", ["AppleTV14,1", "iMac20,2", "", None])
def test_only_homepods(model):
    assert parse_homepod("Other", {"model": model, "deviceid": LEFT}) is None


@pytest.mark.parametrize("identifier", ["", "bad", "1:2:3:4:5:6", "02:00:00:00:00:GG"])
def test_reject_bad_ids(identifier):
    assert pod(device_id=identifier) is None


def test_pair_discovery_ignores_leader_and_session_group():
    left = pod(tsid=PAIR, gid="arbitrary-session", igl="0", gpn="Den")
    right = pod(RIGHT, tsid=PAIR, gid="another-session", igl="1", gpn="Den")
    targets = selectable_targets([left, right])
    assert len(targets) == 3
    pair = targets["pair:020000000001-020000000002"]
    assert pair.name == "Den"
    assert pair.members == (LEFT, RIGHT)
    assert pair.kind == "stereo_pair"
    labels = target_labels(targets, "stereo pair")
    assert labels[pair.key] == "Den (stereo pair)"
    assert LEFT not in labels[pair.key] and RIGHT not in labels[pair.key]
    assert all("stereo" not in value for key, value in labels.items() if key.startswith("device:"))


def test_no_pair_from_gid_or_single_member_or_malformed_tsid():
    assert len(selectable_targets([pod(gid=PAIR), pod(RIGHT, gid=PAIR)])) == 2
    assert len(selectable_targets([pod(tsid=PAIR)])) == 1
    assert pod(tsid="malformed").pair_id is None


def test_duplicate_advertisements_do_not_create_fake_pair():
    assert len(selectable_targets([pod(tsid=PAIR), pod(tsid=PAIR)])) == 1


def test_more_than_two_members_is_not_claimed_as_stereo():
    assert (
        len(
            selectable_targets(
                [pod(tsid=PAIR), pod(RIGHT, tsid=PAIR), pod("02:00:00:00:00:03", tsid=PAIR)]
            )
        )
        == 3
    )


@pytest.mark.parametrize(
    "left,right,expected",
    [
        (True, False, True),
        (False, True, True),
        (False, False, False),
        (None, False, None),
        (True, None, True),
        (None, None, None),
    ],
)
def test_pair_any_positive_all_known_negative(left, right, expected):
    pods = {LEFT: replace(pod(), playing=left), RIGHT: replace(pod(RIGHT), playing=right)}
    assert playback_state((LEFT, RIGHT), pods) is expected


def test_missing_members_and_single_targets():
    assert playback_state((LEFT,), {}) is None
    assert playback_state((LEFT, RIGHT), {LEFT: pod()}) is None
    assert playback_state((LEFT, RIGHT), {LEFT: pod(flags="0x120404")}) is True
    assert playback_state((LEFT,), {LEFT: pod()}) is False
    assert playback_state((), {}) is None
