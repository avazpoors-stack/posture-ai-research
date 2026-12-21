"""Phase 1 of the multi-view upgrade: vocabulary, catalogue and schema v5.

Two promises are checked here:

1. the new layer cannot invent a number — an unmeasurable metric is marked
   ``evaluable=False`` and a not-yet-built one ``implemented=False``;
2. adding the layer does not change the single-image lab: the same fixture
   produces byte-identical measurement values and reasons as before.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FIXTURES, FixturePoseBackend, synthetic_photo  # noqa: E402

from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from posture_ai.lab.contracts import Measurement, MeasurementStatus  # noqa: E402
from posture_ai.lab.geometry_engine import compute_measurements  # noqa: E402
from posture_ai.lab.database.migrations import SCHEMA_VERSION, migrate  # noqa: E402
from posture_ai.lab.multiview import (  # noqa: E402
    CATALOG,
    CaptureState,
    MetricStatus,
    ViewName,
    get_metric,
    metric_ids,
    metric_status_for,
    metrics_for_view,
    validate_catalog,
)


# --------------------------------------------------------------------------- #
# Vocabulary
# --------------------------------------------------------------------------- #
def test_three_views_and_nothing_else():
    assert [view.value for view in ViewName] == ["front", "side", "back"]
    assert all(view.label_fa for view in ViewName)


def test_capture_states_match_the_mission():
    assert {state.value for state in CaptureState} == {
        "NOT_UPLOADED",
        "UPLOADED",
        "QUALITY_CHECKING",
        "ACCEPTED",
        "NEEDS_RETAKE",
        "PROCESSING_FAILED",
    }
    assert CaptureState.ACCEPTED.is_terminal
    assert CaptureState.NEEDS_RETAKE.is_terminal
    assert CaptureState.PROCESSING_FAILED.is_terminal
    assert not CaptureState.UPLOADED.is_terminal
    assert all(state.label_fa for state in CaptureState)


def test_metric_statuses_match_the_mission():
    assert {status.value for status in MetricStatus} == {
        "EVALUATED",
        "NOT_EVALUABLE",
        "LOW_CONFIDENCE",
        "INSUFFICIENT_VISIBILITY",
        "UNSUPPORTED_VIEW",
        "PROCESSING_FAILED",
    }
    assert all(status.label_fa for status in MetricStatus)


# --------------------------------------------------------------------------- #
# Status mapping
# --------------------------------------------------------------------------- #
def _measurement(reason: str | None = None, value: float | None = None) -> Measurement:
    return Measurement(
        measurement_id="F01",
        name_fa="شیب خط شانه",
        unit="degrees",
        status=MeasurementStatus.VALID if value is not None else MeasurementStatus.NOT_ASSESSABLE,
        value=value,
        reason=reason,
    )


def test_valid_measurement_is_evaluated():
    assert metric_status_for(_measurement(value=1.5)) is MetricStatus.EVALUATED


@pytest.mark.parametrize(
    ("reason", "expected"),
    [
        ("landmark_estimated_not_observed:left_hip", MetricStatus.INSUFFICIENT_VISIBILITY),
        ("landmark_visibility_below_threshold:left_shoulder", MetricStatus.INSUFFICIENT_VISIBILITY),
        ("landmark_missing:left_ankle", MetricStatus.INSUFFICIENT_VISIBILITY),
        ("landmark_out_of_frame:nose", MetricStatus.NOT_EVALUABLE),
        ("pose_landmarks_unavailable", MetricStatus.PROCESSING_FAILED),
        ("degenerate_geometry", MetricStatus.PROCESSING_FAILED),
        ("capture_quality_below_q2_measurement_blocked", MetricStatus.NOT_EVALUABLE),
    ],
)
def test_every_engine_reason_maps_to_a_status(reason, expected):
    assert metric_status_for(_measurement(reason=reason)) is expected


def test_unknown_reason_is_never_evaluated():
    assert metric_status_for(_measurement(reason="something_new")) is MetricStatus.NOT_EVALUABLE
    assert metric_status_for(_measurement(reason=None)) is MetricStatus.NOT_EVALUABLE


# --------------------------------------------------------------------------- #
# Catalogue
# --------------------------------------------------------------------------- #
def test_catalogue_is_internally_consistent():
    validate_catalog()
    assert len(metric_ids()) == len(set(metric_ids()))


def test_front_metrics_mirror_the_geometry_engine():
    engine = {item.measurement_id for item in compute_measurements(None)}
    catalog_front = {spec.metric_id for spec in metrics_for_view(ViewName.FRONT)}
    assert engine == catalog_front
    assert all(spec.implemented for spec in metrics_for_view(ViewName.FRONT))


def test_back_and_side_metrics_are_implemented_in_phase_two():
    """Phase 1 declared them; phase 2 computes them — the catalogue must say so."""
    for view in (ViewName.BACK, ViewName.SIDE):
        specs = metrics_for_view(view)
        assert specs, view
        assert all(spec.evaluable for spec in specs)
        assert all(spec.implemented for spec in specs), f"{view.value} metrics must be built now"


def test_back_view_metrics_carry_the_mirroring_limitation():
    for spec in metrics_for_view(ViewName.BACK):
        assert any("قرینه" in item for item in spec.limitations), spec.metric_id


def test_side_view_metrics_are_ratios_not_spinal_angles():
    for spec in metrics_for_view(ViewName.SIDE):
        if spec.optional:
            # S03 carries degrees by design, and says in its own limitations that it
            # is a two-dimensional proxy rather than a spinal angle.
            assert spec.metric_id == "S03"
            assert spec.limitations and "دوبعدی" in spec.limitations[0]
            continue
        assert spec.unit == "ratio"
        assert any("ساژیتال" in item for item in spec.limitations), spec.metric_id
        assert "کیفوز" in " ".join(spec.limitations)


def test_unmeasurable_metrics_are_permanently_blocked():
    for metric_id in ("K01", "K02", "K03", "K04", "K05", "K06"):
        spec = get_metric(metric_id)
        assert spec.evaluable is False
        assert spec.implemented is False
        assert spec.not_evaluable_reason
        assert spec.formula is None
        assert spec.needs_number is False
        assert spec.view is None


def test_no_catalogue_entry_can_carry_a_number_without_a_view_and_landmarks():
    for spec in CATALOG:
        if spec.needs_number:
            assert spec.view is ViewName(spec.view)
            assert spec.required_landmarks
            assert spec.unit


def test_catalogue_rejects_a_metric_without_a_reason():
    from posture_ai.lab.multiview.catalog import MetricSpec

    broken = (
        MetricSpec(metric_id="K99", name_fa="x", unit="degrees", view=None, evaluable=False),
    )
    with pytest.raises(ValueError, match="must state why"):
        validate_catalog(broken)


def test_catalogue_rejects_a_mismatched_view_prefix():
    from posture_ai.lab.multiview.catalog import MetricSpec

    broken = (
        MetricSpec(metric_id="F99", name_fa="x", unit="degrees", view=ViewName.SIDE,
                   required_landmarks=("left_shoulder",), implemented=True),
    )
    with pytest.raises(ValueError, match="must be declared for"):
        validate_catalog(broken)


def test_catalogue_rejects_unknown_landmarks():
    from posture_ai.lab.multiview.catalog import MetricSpec

    broken = (
        MetricSpec(metric_id="F98", name_fa="x", unit="degrees", view=ViewName.FRONT,
                   required_landmarks=("tailbone",), implemented=True),
    )
    with pytest.raises(ValueError, match="unknown landmark"):
        validate_catalog(broken)


# --------------------------------------------------------------------------- #
# The single-image lab must not change
# --------------------------------------------------------------------------- #
def _fingerprint() -> str:
    report = analyze_image(
        synthetic_photo(),
        pose_backend=FixturePoseBackend(FIXTURES / "landmarks_front_symmetric.json"),
        use_vision=False,
    )
    payload = {
        "status": report.status.value,
        "quality": report.quality.status.value,
        "measurements": [
            [item.measurement_id, item.status.value, item.value, item.reason, item.unit]
            for item in report.measurements
        ],
        "occlusion": json.loads(json.dumps(report.occlusion, sort_keys=True, ensure_ascii=False)),
        "pose_backend": report.pose.backend if report.pose else None,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def test_single_image_pipeline_is_byte_for_byte_unchanged():
    # Frozen before phase 1 touched the repository; any change to the
    # single-image outcome must be deliberate and update this constant.
    assert _fingerprint() == "656a715ba645e48d7d64f4d271b052d59ef1ef375c816a1092378f1b8f281ce5"


# --------------------------------------------------------------------------- #
# Schema v6
# --------------------------------------------------------------------------- #
def test_schema_version_is_current():
    assert SCHEMA_VERSION == "11"


def test_fresh_database_has_the_multiview_tables(tmp_path):
    connection = sqlite3.connect(tmp_path / "fresh.sqlite")
    migrate(connection)
    tables = {
        row[0]
        for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    assert {"multiview_sessions", "multiview_views", "multiview_metrics"} <= tables
    columns = {row[1] for row in connection.execute("PRAGMA table_info(analysis_runs)")}
    assert "view" in columns
    metric_columns = {row[1] for row in connection.execute("PRAGMA table_info(multiview_metrics)")}
    assert {"confidence", "candidates_json", "why_fa"} <= metric_columns
    assert connection.execute(
        "SELECT value FROM schema_meta WHERE key='schema_version'"
    ).fetchone()[0] == SCHEMA_VERSION


def test_v4_database_upgrades_without_losing_rows(tmp_path):
    path = tmp_path / "legacy.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE analysis_runs (
            run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, lab_version TEXT NOT NULL,
            status TEXT NOT NULL, quality_status TEXT NOT NULL, quality_json TEXT NOT NULL,
            image_sha256 TEXT NOT NULL, occlusion_json TEXT
        );
        INSERT INTO schema_meta(key, value) VALUES('schema_version', '4');
        INSERT INTO analysis_runs(run_id, created_at, lab_version, status, quality_status,
                                  quality_json, image_sha256, occlusion_json)
        VALUES('run_legacy', '2026-11-01T10:00:00', 'lab/0.3', 'completed_geometry_only',
               'q2_acceptable', '{}', 'sha-legacy', '{"observed": []}');
        """
    )
    assert migrate(connection) == "11"
    row = connection.execute(
        "SELECT run_id, image_sha256, occlusion_json, view FROM analysis_runs"
    ).fetchone()
    assert row[0] == "run_legacy"
    assert row[1] == "sha-legacy"
    assert row[2] == '{"observed": []}'
    assert row[3] is None  # old rows are not retro-labelled
    # the v6 metric columns are added to a database that never had them
    metric_columns = {row[1] for row in connection.execute("PRAGMA table_info(multiview_metrics)")}
    assert {"confidence", "candidates_json", "why_fa"} <= metric_columns
    assert connection.execute(
        "SELECT value FROM schema_meta WHERE key='schema_version'"
    ).fetchone()[0] == SCHEMA_VERSION
