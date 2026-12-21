"""Phase D acceptance: median landmarks, camera roll, visible side, F04/S03.

Every test here has a "with" and a "without" half: the feature answers when the
input supports it, and says exactly why not when it does not. That is the whole
contract of this phase — nothing is guessed into a number.
"""
from __future__ import annotations

import json
import math
from dataclasses import replace
from pathlib import Path

import pytest

from posture_ai.lab.contracts import Landmark, LandmarkSet, MeasurementStatus
from posture_ai.lab.multiview.catalog import CATALOG, get_metric, validate_catalog
from posture_ai.lab.multiview.head_shoulder import (
    BLOCKED_REASON,
    MEASUREMENT_ID,
    REGISTRY_ID,
    ear_to_shoulder_angle,
)
from posture_ai.lab.multiview.robustness import (
    DEFAULT_TILT_WARNING_DEG,
    camera_tilt,
    median_landmarks,
    visible_side,
)

ROOT = Path(__file__).resolve().parents[1]


def _landmarks(**positions: tuple[float, float]) -> LandmarkSet:
    points = tuple(
        Landmark(name=name, x=x, y=y, visibility=0.95, presence=0.95)
        for name, (x, y) in positions.items()
    )
    return LandmarkSet(image_width=1080, image_height=1440, landmarks=points)


def _body(shoulder_x: float = 0.50, *, left_visibility: float = 0.95, right_visibility: float = 0.30) -> LandmarkSet:
    return LandmarkSet(
        image_width=1080,
        image_height=1440,
        landmarks=(
            Landmark(name="left_shoulder", x=shoulder_x, y=0.30, visibility=left_visibility),
            Landmark(name="right_shoulder", x=shoulder_x + 0.02, y=0.31, visibility=right_visibility),
            Landmark(name="left_hip", x=0.50, y=0.60, visibility=left_visibility),
            Landmark(name="right_hip", x=0.52, y=0.60, visibility=right_visibility),
            Landmark(name="left_ear", x=0.48, y=0.16, visibility=left_visibility),
            Landmark(name="right_ear", x=0.49, y=0.17, visibility=right_visibility),
            Landmark(name="nose", x=0.47, y=0.20, visibility=left_visibility),
        ),
    )


# --------------------------------------------------------------------------- #
# Median of landmarks, not mean of metrics
# --------------------------------------------------------------------------- #
def test_the_median_ignores_one_outlying_photo_where_a_mean_would_not():
    sets = [
        _landmarks(left_shoulder=(0.50, 0.30)),
        _landmarks(left_shoulder=(0.52, 0.31)),
        _landmarks(left_shoulder=(0.90, 0.30)),  # one bad detection
    ]
    merged = median_landmarks(sets)
    shoulder = merged.landmarks.get("left_shoulder")
    assert shoulder is not None
    assert shoulder.x == pytest.approx(0.52)  # the middle value, not 0.64
    mean = sum(item.get("left_shoulder").x for item in sets) / 3  # noqa: PD011 - fixture shape
    assert mean == pytest.approx((0.50 + 0.52 + 0.90) / 3)
    assert merged.n == 3
    assert merged.dispersion["left_shoulder"] == pytest.approx(0.40)


def test_dispersion_and_max_spread_are_recorded_per_landmark():
    sets = [
        _landmarks(left_shoulder=(0.50, 0.30), nose=(0.48, 0.20)),
        _landmarks(left_shoulder=(0.51, 0.305), nose=(0.52, 0.24)),
    ]
    merged = median_landmarks(sets)
    assert merged.dispersion["nose"] == pytest.approx(0.04)
    assert merged.dispersion["left_shoulder"] == pytest.approx(0.01)
    assert merged.max_spread == pytest.approx(0.04)
    payload = merged.as_dict()
    assert payload["n"] == 2
    assert payload["dispersion"]["nose"] == pytest.approx(0.04)


def test_a_landmark_missing_from_one_photo_is_dropped_not_averaged():
    sets = [
        _landmarks(left_shoulder=(0.50, 0.30), nose=(0.47, 0.20)),
        _landmarks(left_shoulder=(0.50, 0.30)),
    ]
    merged = median_landmarks(sets)
    assert "nose" in merged.dropped
    assert merged.landmarks.get("nose") is None
    assert any("کنار گذاشته" in note for note in merged.notes_fa)


def test_no_photo_means_no_median_at_all():
    merged = median_landmarks([])
    assert merged.n == 0
    assert merged.usable is False
    assert merged.as_dict()["landmarks"] == []


# --------------------------------------------------------------------------- #
# Camera roll
# --------------------------------------------------------------------------- #
def test_a_level_capture_has_no_tilt_warning():
    tilt = camera_tilt(_body())
    assert tilt.status == "estimated"
    assert tilt.degrees is not None and abs(tilt.degrees) < 1.0
    assert tilt.warning is False
    assert "پراکسی" in tilt.reason_fa[0]


def test_a_rotated_phone_produces_the_warning_before_the_number():
    tilted = LandmarkSet(
        image_width=1080,
        image_height=1440,
        landmarks=(
            Landmark(name="left_shoulder", x=0.60, y=0.30, visibility=0.95),  # shifted sideways
            Landmark(name="right_shoulder", x=0.64, y=0.31, visibility=0.95),
            Landmark(name="left_hip", x=0.50, y=0.60, visibility=0.95),
            Landmark(name="right_hip", x=0.52, y=0.60, visibility=0.95),
        ),
    )
    tilt = camera_tilt(tilted)
    assert tilt.status == "estimated"
    assert tilt.warning is True
    assert abs(tilt.degrees) > DEFAULT_TILT_WARNING_DEG
    assert "تراز" in tilt.reason_fa[-1]
    assert tilt.as_dict()["warning"] is True


def test_tilt_without_landmarks_is_not_a_zero():
    tilt = camera_tilt(None)
    assert tilt.status == "not_evaluable"
    assert tilt.degrees is None and tilt.warning is False


def test_the_tilt_threshold_lives_in_the_reviewed_policy():
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    assert policy["camera_tilt"]["warn_above_deg"] == DEFAULT_TILT_WARNING_DEG
    assert "not a validated limit" in policy["camera_tilt"]["note"]


# --------------------------------------------------------------------------- #
# Which side the camera sees
# --------------------------------------------------------------------------- #
def test_the_better_observed_side_is_chosen_with_a_reason():
    side = visible_side(_body())
    assert side.status == "chosen"
    assert side.side == "left"
    assert any("بهتر دیده" in reason for reason in side.reason_fa)


def test_two_equally_visible_sides_are_ambiguous_not_a_coin_toss():
    side = visible_side(_body(left_visibility=0.90, right_visibility=0.91))
    assert side.status == "ambiguous"
    assert side.side is None
    assert any("یکسان" in reason for reason in side.reason_fa)


def test_an_unseen_body_has_no_visible_side():
    side = visible_side(_body(left_visibility=0.10, right_visibility=0.10))
    assert side.status == "not_evaluable"
    assert side.side is None


# --------------------------------------------------------------------------- #
# F04 / S03: the side-view ear-to-shoulder proxy
# --------------------------------------------------------------------------- #
def test_the_proxy_is_computed_only_from_a_chosen_side():
    measurement = ear_to_shoulder_angle(_body(), side="left")
    assert measurement.status is MeasurementStatus.VALID
    assert measurement.registry_id == REGISTRY_ID
    expected = math.degrees(math.atan2(abs(0.16 - 0.30), abs(0.48 - 0.50)))
    assert measurement.value == pytest.approx(expected)


def test_without_a_chosen_side_the_metric_says_so():
    measurement = ear_to_shoulder_angle(_body(), side=None)
    assert measurement.status is MeasurementStatus.NOT_ASSESSABLE
    assert measurement.reason == "visible_side_not_determined"


def test_below_q2_the_metric_is_blocked_with_the_quality_reason():
    measurement = ear_to_shoulder_angle(_body(), side="left", measurement_allowed=False)
    assert measurement.status is MeasurementStatus.NOT_ASSESSABLE
    assert measurement.reason == BLOCKED_REASON
    assert measurement.value is None


def test_missing_landmarks_or_landmarks_nothing_had_are_both_stated():
    assert ear_to_shoulder_angle(None, side="left").reason == "pose_landmarks_unavailable"
    thin = LandmarkSet(
        image_width=1080,
        image_height=1440,
        landmarks=(
            Landmark(name="left_ear", x=0.48, y=0.16, visibility=0.10),
            Landmark(name="left_shoulder", x=0.50, y=0.30, visibility=0.10),
        ),
    )
    assert ear_to_shoulder_angle(thin, side="left").reason == "landmarks_below_visibility_floor"


def test_the_catalogue_and_the_registry_name_the_same_feature():
    validate_catalog()
    spec = get_metric(MEASUREMENT_ID)
    assert spec.optional is True
    assert spec.registry_id == REGISTRY_ID
    assert spec.limitations and "دوبعدی" in spec.limitations[0]
    registry = (ROOT / "configs" / "feature_registry.yaml").read_text(encoding="utf-8")
    assert f"feature_id: {REGISTRY_ID}" in registry
    block = registry.split(f"feature_id: {REGISTRY_ID}", 1)[1].split("feature_id:", 1)[0]
    assert "enabled: false" in block
    assert "visible-side selection" in block  # the registry already required it
    # The optional row is catalogued but never merged into the fused set.
    from posture_ai.lab.evidence import metric_contracts

    assert MEASUREMENT_ID not in {contract.metric_id for contract in metric_contracts()}
    assert MEASUREMENT_ID in {spec.metric_id for spec in CATALOG}


def test_the_default_per_view_set_is_unchanged():
    """S03 must not sneak into the side view's default measurements."""
    from posture_ai.lab.geometry_engine import compute_sideview_measurements

    assert {item.measurement_id for item in compute_sideview_measurements(None)} == {"S01", "S02"}


# --------------------------------------------------------------------------- #
# The HTTP surface
# --------------------------------------------------------------------------- #
def test_the_view_response_carries_tilt_and_side_but_no_side_metric_on_front():
    from posture_ai.lab.multiview.views import CaptureState, ViewReport, ViewName
    from posture_ai.lab.web.multiview_routes import _view_response

    body = _body()
    pose = type("Pose", (), {"landmarks": body})()
    front = ViewReport(view=ViewName.FRONT, state=CaptureState.ACCEPTED, pose=pose)
    payload = _view_response(ViewName.FRONT, front)
    assert payload["camera_tilt"]["status"] == "estimated"
    assert payload["visible_side"]["side"] == "left"
    assert payload["side_head_shoulder"] is None

    side = ViewReport(view=ViewName.SIDE, state=CaptureState.ACCEPTED, pose=pose, quality=_quality())
    side_payload = _view_response(ViewName.SIDE, side)
    assert side_payload["side_head_shoulder"]["id"] == MEASUREMENT_ID
    assert side_payload["side_head_shoulder"]["status"] == "valid"
    assert "دوبعدی" in side_payload["side_head_shoulder"]["label_fa"]


def test_a_side_view_below_q2_reports_the_blocked_reason():
    from posture_ai.lab.multiview.views import CaptureState, ViewReport, ViewName
    from posture_ai.lab.web.multiview_routes import _view_response

    pose = type("Pose", (), {"landmarks": _body()})()
    report = ViewReport(view=ViewName.SIDE, state=CaptureState.ACCEPTED, pose=pose, quality=_quality("q1"))
    payload = _view_response(ViewName.SIDE, report)
    assert payload["side_head_shoulder"]["status"] == "not_assessable"
    assert payload["side_head_shoulder"]["reason"] == BLOCKED_REASON
    assert payload["side_head_shoulder"]["value"] is None


def _quality(status: str = "q2"):
    from posture_ai.lab.contracts import QualityStatus

    value = {
        "q2": QualityStatus.Q2_ACCEPTABLE,
        "q3": QualityStatus.Q3_PROTOCOL_COMPLIANT,
        "q1": QualityStatus.Q1_RETAKE_REQUIRED,
    }[status]
    return type(
        "Quality",
        (),
        {
            "status": value,
            "width": 1080,
            "height": 1440,
            "sharpness": 9.0,
            "brightness": 120.0,
            "contrast": 30.0,
            "reasons": (),
            "details": {},
        },
    )()


def test_the_median_endpoint_merges_two_photos_of_one_view():
    from posture_ai.lab.multiview.views import CaptureState, ViewReport, ViewName
    from posture_ai.lab.web import state as web_state
    from posture_ai.lab.web.capture_routes import capture_median_payload

    capture_set = web_state.CAPTURE_SETS.create()
    for index, x in enumerate((0.50, 0.52), start=1):
        entry, _warnings = capture_set.add(b"\xff\xd8photo" + bytes([index]), view="side")
        landmarks = _body(shoulder_x=x)
        report = ViewReport(
            view=ViewName.SIDE,
            state=CaptureState.ACCEPTED,
            pose=type("Pose", (), {"landmarks": landmarks})(),
            quality=_quality(),
        )
        capture_set._entries[entry.capture_id] = replace(
            entry, state="accepted", quality_status="pass", report=report
        )

    payload = capture_median_payload({"set_id": capture_set.set_id, "view": "side"})
    assert payload["n"] == 2
    assert payload["status"] == "ok"
    median = {item["name"]: item for item in payload["median"]["landmarks"]}
    assert median["left_shoulder"]["x"] == pytest.approx(0.51)
    assert median["left_shoulder"]["dispersion"] == pytest.approx(0.02)
    assert payload["camera_tilt"]["status"] == "estimated"
    assert payload["visible_side"]["side"] == "left"


def test_the_median_endpoint_says_when_there_is_nothing_to_merge():
    from posture_ai.lab.web import state as web_state
    from posture_ai.lab.web.capture_routes import capture_median_payload

    capture_set = web_state.CAPTURE_SETS.create()
    payload = capture_median_payload({"set_id": capture_set.set_id, "view": "side"})
    assert payload["n"] == 0
    assert payload["status"] == "no_usable_captures"
    assert payload["median"] is None


def test_the_median_endpoint_refuses_an_unknown_view():
    from posture_ai.lab.image_service import ImageRejected
    from posture_ai.lab.web import state as web_state
    from posture_ai.lab.web.capture_routes import capture_median_payload

    capture_set = web_state.CAPTURE_SETS.create()
    with pytest.raises(ImageRejected) as excinfo:
        capture_median_payload({"set_id": capture_set.set_id, "view": "diagonal"})
    assert str(excinfo.value) == "invalid_view"
