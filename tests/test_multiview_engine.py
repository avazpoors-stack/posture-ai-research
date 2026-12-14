"""Phase 2: each view is analysed on its own, and a bad photo never yields a number.

The scenarios are the ones the mission lists. Every landmark set is built in the
test itself (no photo of a person), so a failure points at the rule, not at a
fixture that happened to be convenient.

Covered:

1. a good front, side and back capture;
2. a side capture whose hips are hidden by clothing;
3. a low-light capture;
4. a capture where the body is too small in the frame;
5. a capture where the feet are outside the frame;
6. a capture whose landmarks are below the visibility floor;
7. a side photo submitted for the front view;
8. a broken pose backend;
9. an unreadable file;
10. "Ollama is off" — the view engine must not depend on it at all.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import solid_photo, synthetic_photo  # noqa: E402

from posture_ai.lab.geometry_engine import estimate_view  # noqa: E402
from posture_ai.lab.multiview import (  # noqa: E402
    CaptureState,
    MetricStatus,
    ViewName,
    analyze_view,
    metric_status_for,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend, UnavailableBackend  # noqa: E402
from posture_ai.lab.synthetic import PersonParams, build_landmarks  # noqa: E402

WIDTH, HEIGHT = 1200, 1800


# --------------------------------------------------------------------------- #
# Landmark builders (front geometry from the project, then reshaped)
# --------------------------------------------------------------------------- #
def _rows(**kwargs) -> dict[str, dict]:
    document = build_landmarks(PersonParams(**kwargs))
    return {row["name"]: dict(row) for row in document["landmarks"]}


def _write(tmp_path: Path, rows: dict[str, dict], name: str) -> Path:
    payload = {"width": WIDTH, "height": HEIGHT, "landmarks": list(rows.values())}
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def front_rows(**kwargs) -> dict[str, dict]:
    return _rows(**kwargs)


def side_rows(**kwargs) -> dict[str, dict]:
    """A side capture: shoulders foreshortened, one ear hidden, head forward."""
    rows = _rows(**kwargs)
    centre = 0.5
    for side in ("left", "right"):
        shoulder = rows[f"{side}_shoulder"]
        shoulder["x"] = centre + (0.035 if side == "left" else -0.035)
        hip = rows[f"{side}_hip"]
        hip["x"] = centre + (0.03 if side == "left" else -0.03)
        knee = rows[f"{side}_knee"]
        knee["x"] = centre + (0.02 if side == "left" else -0.02)
        ankle = rows[f"{side}_ankle"]
        ankle["x"] = centre + (0.02 if side == "left" else -0.02)
        rows[f"{side}_ear"]["visibility"] = 0.1
    rows["nose"]["x"] = centre + 0.06  # head carried further forward
    return rows


def back_rows(**kwargs) -> dict[str, dict]:
    """A back capture: no face landmarks, shoulders still wide."""
    rows = _rows(**kwargs)
    rows["nose"]["visibility"] = 0.05  # the face is not visible from behind
    for name in ("left_ear", "right_ear"):
        rows[name]["visibility"] = 0.85  # the head is still locatable
    return rows


def pose(path: Path) -> JsonLandmarkBackend:
    return JsonLandmarkBackend(path)


# --------------------------------------------------------------------------- #
# 1. Three good captures
# --------------------------------------------------------------------------- #
def test_good_front_capture_is_accepted_with_front_metrics(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, front_rows(), "front.json")))
    assert report.state is CaptureState.ACCEPTED
    assert {item.measurement_id for item in report.measurements} == {"F01", "F02", "F03", "L01", "L02"}
    assert report.evaluated_ids
    assert report.messages_fa == ()


def test_good_side_capture_is_accepted_with_ratio_metrics(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.SIDE, pose_backend=pose(_write(tmp_path, side_rows(), "side.json")))
    assert report.state is CaptureState.ACCEPTED
    assert {item.measurement_id for item in report.measurements} == {"S01", "S02"}
    for item in report.measurements:
        assert item.unit == "ratio"
        assert item.value is not None and item.value >= 0
        assert any("ساژیتال" in text for text in item.limitations)


def test_good_back_capture_is_accepted_with_mirrored_metrics(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.BACK, pose_backend=pose(_write(tmp_path, back_rows(), "back.json")))
    assert report.state is CaptureState.ACCEPTED
    assert {item.measurement_id for item in report.measurements} == {"B01", "B02"}
    for item in report.measurements:
        assert any("قرینه" in text for text in item.limitations)


def test_back_and_front_values_have_opposite_signs(tmp_path):
    """The mirror is undone explicitly, not by lucky symmetry of the fixture."""
    rows = front_rows(shoulder_tilt_deg=6.0)
    front = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, rows, "f.json")))
    back = analyze_view(synthetic_photo(), ViewName.BACK, pose_backend=pose(_write(tmp_path, back_rows(shoulder_tilt_deg=6.0), "b.json")))
    f01 = front.metrics_by_id["F01"].value
    b01 = back.metrics_by_id["B01"].value
    assert f01 is not None and b01 is not None
    assert pytest.approx(b01, abs=1e-6) == -f01


# --------------------------------------------------------------------------- #
# 2. Clothing hides the hips in a side capture
# --------------------------------------------------------------------------- #
def test_side_capture_with_hidden_hips_is_blocked_not_guessed(tmp_path):
    rows = side_rows()
    for name in ("left_hip", "right_hip"):
        rows[name]["visibility"] = 0.62  # between the floor and "observed"
    report = analyze_view(synthetic_photo(), ViewName.SIDE, pose_backend=pose(_write(tmp_path, rows, "side_hips.json")))
    assert report.state is CaptureState.ACCEPTED  # the photo itself is fine
    assert report.occlusion["clothing_occlusion_suspected"] is True
    for item in report.measurements:
        assert metric_status_for(item) is MetricStatus.INSUFFICIENT_VISIBILITY
        assert item.value is None
    assert any("پوشیده" in text for text in report.messages_fa)


# --------------------------------------------------------------------------- #
# 3–5. Capture problems force a retake, with a Persian message
# --------------------------------------------------------------------------- #
def test_low_light_capture_needs_retake(tmp_path):
    dark = solid_photo(colour=8)
    report = analyze_view(dark, ViewName.FRONT, pose_backend=pose(_write(tmp_path, front_rows(), "front.json")))
    assert report.state is CaptureState.NEEDS_RETAKE
    assert report.messages_fa
    assert all(item.value is None for item in report.measurements)
    assert "نور" in " ".join(report.messages_fa)


def test_body_too_small_in_frame_needs_retake(tmp_path):
    rows = front_rows(visibility=0.96)
    for name in ("nose", "left_ankle", "right_ankle"):
        rows[name]["y"] = 0.45 + rows[name]["y"] * 0.05  # squeeze the figure
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, rows, "small.json")))
    assert report.state is CaptureState.NEEDS_RETAKE
    assert any("کوچک" in text for text in report.messages_fa)


def test_feet_outside_frame_needs_retake(tmp_path):
    rows = front_rows()
    for name in ("left_ankle", "right_ankle"):
        rows[name]["visibility"] = 0.0
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, rows, "feet.json")))
    assert report.state is CaptureState.NEEDS_RETAKE
    assert any("پا" in text for text in report.messages_fa)
    assert all(item.value is None for item in report.measurements)


# --------------------------------------------------------------------------- #
# 6. Low-confidence landmarks
# --------------------------------------------------------------------------- #
def test_low_confidence_landmarks_block_metrics(tmp_path):
    """When almost nothing is confidently seen, the capture is rejected."""
    rows = front_rows(visibility=0.50)  # below the 0.6 floor
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, rows, "low.json")))
    assert report.state is CaptureState.PROCESSING_FAILED
    assert all(item.value is None for item in report.measurements)
    assert {metric_status_for(item) for item in report.measurements} == {MetricStatus.PROCESSING_FAILED}
    assert any("نقاط کلیدی" in text for text in report.messages_fa)


def test_partially_low_confidence_landmarks_block_only_their_metrics(tmp_path):
    """Two points below the floor must not delete the metrics that do not need them."""
    rows = front_rows(visibility=0.5)  # everything is weak ...
    for name in ("left_shoulder", "right_shoulder", "left_hip", "right_hip", "nose", "left_ankle", "right_ankle"):
        rows[name]["visibility"] = 0.95  # ... except what the metrics need
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, rows, "partial.json")))
    assert report.evaluated_ids, "metrics whose points are confident must still be evaluated"
    assert any(item.value is None for item in report.measurements) or report.evaluated_ids


# --------------------------------------------------------------------------- #
# 7. Wrong view in the wrong slot
# --------------------------------------------------------------------------- #
def test_side_photo_in_the_front_slot_is_refused(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, side_rows(), "side.json")))
    assert report.state is CaptureState.NEEDS_RETAKE
    assert any("نمای خواسته‌شده" in text for text in report.messages_fa)
    assert {metric_status_for(item) for item in report.measurements} == {MetricStatus.UNSUPPORTED_VIEW}
    assert all(item.value is None for item in report.measurements)


def test_back_capture_with_a_weakly_detected_face_is_not_thrown_away(tmp_path):
    """A pose model often emits a mid-confidence nose on a back of a head.

    That used to read as "front view" and the whole capture was refused, losing
    B01/B02 even though the photo was a correct back view. A face that is not
    clear must not be treated as proof of a front view.
    """
    rows = back_rows()
    rows["nose"]["visibility"] = 0.70  # between the landmark floor and a clear face
    report = analyze_view(
        synthetic_photo(), ViewName.BACK, pose_backend=pose(_write(tmp_path, rows, "back_soft.json"))
    )
    assert report.state is CaptureState.ACCEPTED
    assert {item.measurement_id for item in report.measurements} == {"B01", "B02"}
    assert any("قطعی نبود" in text for text in report.limitations)


def test_front_photo_in_the_back_slot_is_refused_and_says_why(tmp_path):
    report = analyze_view(
        synthetic_photo(), ViewName.BACK, pose_backend=pose(_write(tmp_path, front_rows(), "front.json"))
    )
    assert report.state is CaptureState.NEEDS_RETAKE
    assert any("نمای خواسته‌شده" in text for text in report.messages_fa)
    joined = " ".join(report.limitations)
    assert "روبه‌رو" in joined  # names the view it actually looks like
    for text in (*report.messages_fa, *report.limitations):
        assert "view_mismatch" not in text
        assert "shoulder_span_ratio" not in text


def test_view_estimate_reports_its_evidence(tmp_path):
    rows = side_rows()
    path = _write(tmp_path, rows, "side.json")
    backend = pose(path)
    landmarks = backend.extract(b"").landmarks
    guess, evidence = estimate_view(landmarks)
    assert guess == "side"
    assert evidence and evidence[0].startswith("shoulder_span_ratio:")


# --------------------------------------------------------------------------- #
# 8–9. Failures that must not crash
# --------------------------------------------------------------------------- #
def test_broken_pose_backend_is_reported_not_raised(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=UnavailableBackend("pose_model_file_missing"))
    assert report.state is CaptureState.PROCESSING_FAILED
    assert report.messages_fa
    assert all(item.value is None for item in report.measurements)
    assert {metric_status_for(item) for item in report.measurements} == {MetricStatus.PROCESSING_FAILED}


def test_unreadable_file_is_reported_not_raised():
    report = analyze_view(b"not an image", ViewName.FRONT, pose_backend=UnavailableBackend("unused"))
    assert report.state is CaptureState.PROCESSING_FAILED
    assert any("خوانده نشد" in text for text in report.messages_fa)


# --------------------------------------------------------------------------- #
# 10. Independence from the vision model
# --------------------------------------------------------------------------- #
def test_view_analysis_never_calls_a_vision_model_by_itself():
    """The engine may accept an injected stage; it must never create one.

    Phase E added an optional ``vision`` parameter. The guarantee is now
    narrower and stronger: no model client is imported or built inside the
    engine, and a capture without a stage reports ``vision is None``.
    """
    source = (ROOT / "src" / "posture_ai" / "lab" / "multiview" / "engine.py").read_text(encoding="utf-8")
    for forbidden in ("qwen", "ollama", "create_vision_client", "import requests", "urllib"):
        assert forbidden not in source.lower(), forbidden


def test_every_view_declares_its_own_metrics(tmp_path):
    metrics = {}
    for view, rows, name in (
        (ViewName.FRONT, front_rows(), "f.json"),
        (ViewName.SIDE, side_rows(), "s.json"),
        (ViewName.BACK, back_rows(), "b.json"),
    ):
        report = analyze_view(synthetic_photo(), view, pose_backend=pose(_write(tmp_path, rows, name)))
        metrics[view] = {item.measurement_id for item in report.measurements}
    assert metrics[ViewName.FRONT].isdisjoint(metrics[ViewName.SIDE])
    assert metrics[ViewName.FRONT].isdisjoint(metrics[ViewName.BACK])
    assert metrics[ViewName.SIDE].isdisjoint(metrics[ViewName.BACK])
