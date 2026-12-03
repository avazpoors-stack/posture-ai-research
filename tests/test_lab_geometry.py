import pytest

from posture_ai.lab.contracts import MeasurementStatus
from posture_ai.lab.geometry_engine import (
    compute_measurements,
    framing_reasons,
    view_likelihood,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend


def _measurements(path):
    estimate = JsonLandmarkBackend(path).extract(b"")
    assert estimate.available
    return {item.measurement_id: item for item in compute_measurements(estimate.landmarks)}


def test_symmetric_fixture_is_centered(symmetric_landmarks_path):
    values = _measurements(symmetric_landmarks_path)
    assert values["F01"].value == pytest.approx(0.0, abs=0.01)
    assert values["F02"].value == pytest.approx(0.0, abs=0.01)
    assert values["F03"].value == pytest.approx(0.0, abs=0.001)
    assert values["L01"].value == pytest.approx(0.0, abs=0.001)


def test_shoulder_tilt_matches_hand_computed_angle(asymmetric_landmarks_path):
    values = _measurements(asymmetric_landmarks_path)
    # atan2(0.31 - 0.29, 0.60 - 0.40) = atan2(0.02, 0.20) = 5.710 deg
    assert values["F01"].status is MeasurementStatus.VALID
    assert values["F01"].value == pytest.approx(5.71, abs=0.02)
    assert values["F01"].unit == "degrees"
    assert values["F01"].registry_id == "F01"
    assert values["F01"].registry_status == "candidate_proxy_display_only"
    # hip line is level in this fixture
    assert values["F02"].value == pytest.approx(0.0, abs=0.01)


def test_midpoint_offset_ratio_is_interval_scaled(asymmetric_landmarks_path):
    values = _measurements(asymmetric_landmarks_path)
    # shoulder midpoint x = 0.50, hip midpoint x = 0.51, shoulder width = 0.20
    assert values["F03"].value == pytest.approx(-0.05, abs=0.001)
    # shoulder width uses hypot(0.20, 0.02) = 0.201, so 0.03 / 0.201 = 0.149
    assert values["L01"].value == pytest.approx(0.149, abs=0.001)
    assert values["L02"].value == pytest.approx(-2.203, abs=0.02)


def test_lab_only_metrics_are_marked_unregistered(asymmetric_landmarks_path):
    values = _measurements(asymmetric_landmarks_path)
    assert values["L01"].registry_id is None
    assert values["L01"].registry_status == "not_registered_display_only"
    assert values["L02"].registry_status == "not_registered_display_only"


def test_low_visibility_landmark_blocks_measurement(asymmetric_landmarks_path):
    estimate = JsonLandmarkBackend(asymmetric_landmarks_path).extract(b"")
    values = {item.measurement_id: item for item in compute_measurements(estimate.landmarks)}
    # right_ear visibility is 0.41 in the fixture and is not used by geometry, but
    # the head metric relies on the nose only; force a visibility block instead:
    blocked = {
        item.measurement_id: item
        for item in compute_measurements(estimate.landmarks, measurement_allowed=False)
    }
    assert blocked["F01"].status is MeasurementStatus.NOT_ASSESSABLE
    assert blocked["F01"].reason == "capture_quality_below_q2_measurement_blocked"
    assert blocked["F01"].value is None
    assert values["F01"].status is MeasurementStatus.VALID


def test_missing_landmarks_make_everything_not_assessable():
    values = compute_measurements(None)
    assert len(values) == 5
    assert all(item.status is MeasurementStatus.NOT_ASSESSABLE for item in values)
    assert all(item.value is None for item in values)
    assert all(item.reason == "pose_landmarks_unavailable" for item in values)


def test_no_zero_fallback_for_missing_hip_landmark(symmetric_landmarks, tmp_path):
    payload = dict(symmetric_landmarks)
    payload["landmarks"] = [item for item in symmetric_landmarks["landmarks"] if item["name"] != "right_hip"]
    path = tmp_path / "landmarks.json"
    path.write_text(__import__("json").dumps(payload), encoding="utf-8")
    estimate = JsonLandmarkBackend(path).extract(b"")
    values = {item.measurement_id: item for item in compute_measurements(estimate.landmarks)}
    assert values["F02"].status is MeasurementStatus.NOT_ASSESSABLE
    assert "right_hip" in (values["F02"].reason or "")
    assert values["F01"].status is MeasurementStatus.VALID


def test_view_likelihood_flags_rotation(symmetric_landmarks, tmp_path):
    import json

    assert view_likelihood(None) == "not_determinable"

    payload = dict(symmetric_landmarks)
    payload["landmarks"] = [item for item in symmetric_landmarks["landmarks"] if item["name"] not in {"left_ear", "right_ear"}]
    path = tmp_path / "no_ears.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    no_ears = JsonLandmarkBackend(path).extract(b"")
    assert view_likelihood(no_ears.landmarks) == "possibly_side_or_rotated"


def test_framing_reasons_detect_cropped_feet(symmetric_landmarks, tmp_path):
    import json

    payload = dict(symmetric_landmarks)
    payload["landmarks"] = [item for item in symmetric_landmarks["landmarks"] if not item["name"].endswith("ankle")]
    path = tmp_path / "cropped.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    cropped = JsonLandmarkBackend(path).extract(b"")
    assert "feet_not_visible" in framing_reasons(cropped.landmarks)


def test_framing_reasons_pass_for_full_body(symmetric_landmarks_path):
    estimate = JsonLandmarkBackend(symmetric_landmarks_path).extract(b"")
    assert framing_reasons(estimate.landmarks) == ()


def test_line_angles_are_folded_for_front_facing_subjects(symmetric_landmarks, tmp_path):
    """MediaPipe puts the subject's left side on the image right: atan2 ~ 180 deg.

    The folded value for a level shoulder line must be near zero, not 180.
    """
    import json

    mirrored = []
    for item in symmetric_landmarks["landmarks"]:
        name = item["name"].replace("left", "TMP").replace("right", "left").replace("TMP", "right")
        mirrored.append({**item, "name": name, "x": 1 - item["x"]})
    path = tmp_path / "mirrored.json"
    path.write_text(json.dumps({"width": 1000, "height": 1500, "landmarks": mirrored}), encoding="utf-8")
    values = {item.measurement_id: item for item in compute_measurements(JsonLandmarkBackend(path).extract(b"").landmarks)}
    assert abs(values["F01"].value) < 1.0
    assert abs(values["F02"].value) < 1.0
    assert abs(values["L02"].value) < 1.0


def test_fold_line_angle_range():
    from posture_ai.lab.geometry_engine import fold_line_angle

    assert fold_line_angle(179.7) == pytest.approx(-0.3, abs=0.01)
    assert fold_line_angle(-179.7) == pytest.approx(0.3, abs=0.01)
    assert fold_line_angle(90.0) == pytest.approx(90.0)
    assert fold_line_angle(-90.0) == pytest.approx(90.0)
