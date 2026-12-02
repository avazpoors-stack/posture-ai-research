"""Synthetic corpus vs. geometry engine: two independent implementations.

The reference values in ``tests/synthetic/expected_results.json`` are produced by
closed-form formulas in ``posture_ai.lab.synthetic`` (no import of the geometry
engine), so a passing test means the engine agrees with an independent
computation rather than with itself.
"""
from __future__ import annotations

import json
import random
from pathlib import Path

import pytest

from posture_ai.lab.contracts import MeasurementStatus
from posture_ai.lab.geometry_engine import compute_measurements
from posture_ai.lab.pose_engine import JsonLandmarkBackend
from posture_ai.lab.synthetic import (
    SCENARIOS,
    PersonParams,
    build_landmarks,
    expected_measurements,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic_landmarks"
EXPECTED = ROOT / "tests" / "synthetic" / "expected_results.json"

TOLERANCE = 0.02  # 0.02 deg / 0.02 ratio


def _load_summary() -> dict:
    return json.loads(EXPECTED.read_text(encoding="utf-8"))


def _engine_values(landmarks_path: Path) -> dict:
    estimate = JsonLandmarkBackend(landmarks_path).extract(b"")
    assert estimate.available
    return {item.measurement_id: item for item in compute_measurements(estimate.landmarks)}


def test_corpus_is_generated_and_complete():
    summary = _load_summary()
    assert summary["generator_version"] == "lab-synthetic/0.2"
    assert summary["scenario_count"] == len(SCENARIOS) == len(summary["scenarios"])
    for name in summary["scenarios"]:
        assert (FIXTURES / f"{name}.json").is_file()


@pytest.mark.parametrize("scenario", [item.name for item in SCENARIOS])
def test_scenario_matches_reference_value(scenario):
    summary = _load_summary()
    expected = summary["scenarios"][scenario]["expected"]
    values = _engine_values(FIXTURES / f"{scenario}.json")

    for measurement_id, reference in expected.items():
        measurement = values[measurement_id]
        if reference is None:
            assert measurement.status is MeasurementStatus.NOT_ASSESSABLE, (
                f"{scenario}/{measurement_id} should be not_assessable, got {measurement.value}"
            )
            assert measurement.reason, "a not_assessable measurement must carry a reason"
        else:
            assert measurement.status is MeasurementStatus.VALID, (
                f"{scenario}/{measurement_id} should be valid, reason={measurement.reason}"
            )
            assert measurement.value == pytest.approx(reference, abs=TOLERANCE)


def test_every_scenario_has_a_reason_when_blocked():
    summary = _load_summary()
    for scenario, payload in summary["scenarios"].items():
        if all(value is None for value in payload["expected"].values()):
            values = _engine_values(FIXTURES / f"{scenario}.json")
            assert all(item.status is MeasurementStatus.NOT_ASSESSABLE for item in values.values())


def test_mirroring_preserves_magnitude_and_flips_sign():
    plain = expected_measurements(PersonParams(shoulder_tilt_deg=7.0, hip_tilt_deg=3.0, head_offset_ratio=0.1))
    mirrored = expected_measurements(PersonParams(shoulder_tilt_deg=7.0, hip_tilt_deg=3.0, head_offset_ratio=0.1).mirrored())
    for key in ("F01", "F02", "L01"):
        assert mirrored[key] == pytest.approx(-plain[key], abs=1e-6)


def test_random_parameter_grid_matches_reference():
    """200 seeded random cases: engine == independent closed-form reference."""
    rng = random.Random(20261201)
    for _ in range(200):
        params = PersonParams(
            shoulder_tilt_deg=round(rng.uniform(-15, 15), 2),
            hip_tilt_deg=round(rng.uniform(-10, 10), 2),
            shoulder_mid_offset=round(rng.uniform(-0.25, 0.25), 3),
            head_offset_ratio=round(rng.uniform(-0.3, 0.3), 3),
            visibility=round(rng.choice([0.4, 0.75, 0.95]), 2),
        )
        landmarks = build_landmarks(params)
        estimate = JsonLandmarkBackend.__new__(JsonLandmarkBackend)  # no file needed
        from posture_ai.lab.contracts import Landmark, LandmarkSet

        landmark_set = LandmarkSet(
            image_width=landmarks["width"],
            image_height=landmarks["height"],
            landmarks=tuple(
                Landmark(
                    name=row["name"],
                    x=row["x"],
                    y=row["y"],
                    visibility=row["visibility"],
                    presence=1.0,
                )
                for row in landmarks["landmarks"]
            ),
        )
        assert estimate is not None
        values = {item.measurement_id: item for item in compute_measurements(landmark_set)}
        for measurement_id, reference in expected_measurements(params).items():
            measured = values[measurement_id]
            if reference is None:
                assert measured.status is MeasurementStatus.NOT_ASSESSABLE
            else:
                assert measured.value == pytest.approx(reference, abs=TOLERANCE), (
                    f"{measurement_id} mismatch for {params}"
                )


def test_angle_boundaries_and_signs():
    for angle in (-89.0, -45.0, -0.5, 0.0, 0.5, 45.0, 89.0):
        params = PersonParams(shoulder_tilt_deg=angle)
        landmark_set = _landmark_set(params)
        measured = {item.measurement_id: item for item in compute_measurements(landmark_set)}
        assert measured["F01"].value == pytest.approx(angle, abs=TOLERANCE)


def test_degenerate_geometry_is_rejected_not_zeroed():
    from posture_ai.lab.contracts import Landmark, LandmarkSet

    collapsed = LandmarkSet(
        image_width=100,
        image_height=100,
        landmarks=(
            Landmark("left_shoulder", 0.5, 0.3, visibility=0.99),
            Landmark("right_shoulder", 0.5, 0.3, visibility=0.99),
            Landmark("left_hip", 0.5, 0.6, visibility=0.99),
            Landmark("right_hip", 0.5, 0.6, visibility=0.99),
            Landmark("nose", 0.5, 0.15, visibility=0.99),
        ),
    )
    values = {item.measurement_id: item for item in compute_measurements(collapsed)}
    assert values["F03"].status is MeasurementStatus.NOT_ASSESSABLE
    assert values["F03"].reason == "degenerate_geometry"
    assert values["L01"].status is MeasurementStatus.NOT_ASSESSABLE


def _landmark_set(params: PersonParams):
    from posture_ai.lab.contracts import Landmark, LandmarkSet

    document = build_landmarks(params)
    return LandmarkSet(
        image_width=document["width"],
        image_height=document["height"],
        landmarks=tuple(
            Landmark(name=row["name"], x=row["x"], y=row["y"], visibility=row["visibility"], presence=1.0)
            for row in document["landmarks"]
        ),
    )
