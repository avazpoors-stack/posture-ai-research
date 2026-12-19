"""The N-photo capture session: soft caps, duplicates, views and representatives."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from posture_ai.lab.capture_set import (
    CAPTURE_POLICY_PATH,
    CaptureLimitReached,
    CaptureSet,
    CaptureSetStore,
    load_capture_policy,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend

from conftest import synthetic_photo

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "lab"


@pytest.fixture
def backend():
    return JsonLandmarkBackend(FIXTURES / "landmarks_front_symmetric.json")


def _photo(index: int) -> bytes:
    """A unique (but valid) JPEG per index, so the hashes differ."""
    return synthetic_photo() + bytes([index % 251]) * (index + 1)


def test_the_policy_file_holds_the_approved_caps():
    policy = load_capture_policy()
    assert policy["soft_cap_total"] == 12
    assert policy["soft_cap_per_view"] == 4
    assert CAPTURE_POLICY_PATH.is_file()
    raw = json.loads(CAPTURE_POLICY_PATH.read_text(encoding="utf-8"))
    assert raw["soft_cap_total"] == 12 and raw["soft_cap_per_view"] == 4


def test_a_policy_file_can_change_the_caps(tmp_path):
    custom = tmp_path / "policy.json"
    custom.write_text(json.dumps({"soft_cap_total": 2, "soft_cap_per_view": 1}), encoding="utf-8")
    policy = load_capture_policy(custom)
    capture_set = CaptureSet(policy=policy)
    capture_set.add(_photo(1))
    capture_set.add(_photo(2))
    with pytest.raises(CaptureLimitReached, match="soft_cap_total"):
        capture_set.add(_photo(3))


def test_a_missing_policy_file_keeps_the_defaults(tmp_path):
    policy = load_capture_policy(tmp_path / "missing.json")
    assert policy["soft_cap_total"] == 12


@pytest.mark.parametrize("count", [1, 3, 8, 12])
def test_any_number_of_photos_is_analysed(count, backend):
    capture_set = CaptureSet()
    for index in range(count):
        capture_set.add(_photo(index))
    summary = capture_set.analyze(pose_backend=backend)
    analysed = [row for row in summary["captures"] if row["state"] != "duplicate"]
    assert len(analysed) == count
    assert all(row["state"] in {"accepted", "needs_retake", "failed", "unassigned"} for row in analysed)
    assert summary["counts"]["total"] == count
    assert summary["remaining"] == 12 - count


def test_the_thirteenth_photo_is_refused_with_a_readable_code():
    capture_set = CaptureSet()
    for index in range(12):
        capture_set.add(_photo(index))
    with pytest.raises(CaptureLimitReached) as error:
        capture_set.add(_photo(99))
    assert str(error.value).startswith("soft_cap_total")


def test_a_duplicate_is_stored_but_not_analysed_again(backend):
    capture_set = CaptureSet()
    photo = synthetic_photo()
    first, _ = capture_set.add(photo)
    second, warnings = capture_set.add(photo)
    assert second.state == "duplicate"
    assert second.duplicate_of == first.capture_id
    assert warnings and "قبلاً" in warnings[0]
    summary = capture_set.analyze(pose_backend=backend)
    analysed = [row for row in summary["captures"] if row["state"] != "duplicate"]
    assert len(analysed) == 1


def test_a_manual_view_override_wins_and_is_recorded(backend):
    capture_set = CaptureSet()
    entry, _ = capture_set.add(_photo(1))
    capture_set.set_view(entry.capture_id, "side")
    summary = capture_set.analyze(pose_backend=backend)
    row = next(item for item in summary["captures"] if item["capture_id"] == entry.capture_id)
    assert row["view"] == "side"
    assert row["view_source"] == "manual"


def test_changing_the_view_re_runs_that_photo_only(backend):
    capture_set = CaptureSet()
    first, _ = capture_set.add(_photo(1))
    second, _ = capture_set.add(_photo(2))
    capture_set.analyze(pose_backend=backend)
    capture_set.set_view(first.capture_id, "side")
    summary = capture_set.analyze(pose_backend=backend)
    rows = {row["capture_id"]: row for row in summary["captures"]}
    assert rows[first.capture_id]["view"] == "side"
    assert rows[second.capture_id]["state"] == "accepted"


def test_the_best_photo_represents_the_view(backend):
    capture_set = CaptureSet()
    for index in range(4):
        capture_set.add(_photo(index))
    summary = capture_set.analyze(pose_backend=backend)
    accepted = [row for row in summary["captures"] if row["state"] == "accepted"]
    representatives = [row for row in accepted if row["is_representative"]]
    assert len(representatives) == 1
    per_view = summary["counts"]["per_view"]
    assert per_view["front"] == 4
    assert len(capture_set.repeats().get("front", ())) == 3


def test_a_view_without_an_accepted_photo_has_no_representative():
    capture_set = CaptureSet()
    capture_set.add(_photo(1))  # never analysed: still queued
    summary = capture_set.summary()
    assert summary["representatives"] == {}
    assert "front" in summary["views_missing"]


def test_an_unreadable_photo_is_failed_not_fatal(backend):
    capture_set = CaptureSet()
    entry, _ = capture_set.add(b"not-an-image")
    summary = capture_set.analyze(pose_backend=backend)
    row = next(item for item in summary["captures"] if item["capture_id"] == entry.capture_id)
    assert row["state"] == "failed"
    assert row["messages_fa"]


def test_the_payload_never_contains_pixels(backend):
    capture_set = CaptureSet()
    capture_set.add(_photo(1))
    payload = json.dumps(capture_set.analyze(pose_backend=backend), ensure_ascii=False)
    assert "image" not in payload or "image_sha" in payload
    assert "base64" not in payload
    row = capture_set.summary()["captures"][0]
    assert len(row["sha256"]) == 64
    assert "image" not in row


def test_store_creates_and_drops_sessions():
    store = CaptureSetStore()
    first = store.create()
    assert store.get(first.set_id) is first
    assert store.delete(first.set_id) is True
    assert store.get(first.set_id) is None
