"""Phase 3: combining three views without inventing, averaging or hiding anything.

The rules under test come straight from the mission:

1. every metric is attached to the view that can measure it;
2. two views are never averaged;
3. a broken view blocks only its own metrics;
4. the other views' valid results survive;
5. three photos never upgrade a metric no still image can measure;
6. every metric keeps its source views, reason and limitations.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from test_multiview_engine import (  # noqa: E402
    back_rows,
    front_rows,
    pose,
    side_rows,
    _write,
)

from posture_ai.lab.contracts import Measurement, MeasurementStatus  # noqa: E402
from posture_ai.lab.database import LabRepository  # noqa: E402
def _fused(views):
    """The pair the page, the CLI and the database all read."""
    from posture_ai.lab.multiview.fusion import fuse, view_evidence_from_report
    from posture_ai.lab.multiview.report import build_unified_report

    fusion = fuse([view_evidence_from_report(item, session_id="test") for item in views.values()])
    return fusion, build_unified_report(fusion, views, session_id="test")


from posture_ai.lab.multiview import (  # noqa: E402
    AGGREGATE_CONFLICT_THRESHOLD_DEG,
    CaptureState,
    MetricStatus,
    ViewName,
    ViewReport,
    aggregate,
    analyze_view,
)
from posture_ai.lab.pose_engine import UnavailableBackend  # noqa: E402

from conftest import synthetic_photo  # noqa: E402


def _report(view: ViewName, tmp_path: Path, rows, name: str) -> ViewReport:
    return analyze_view(synthetic_photo(), view, pose_backend=pose(_write(tmp_path, rows, name)))


@pytest.fixture(scope="module")
def three_good_views(tmp_path_factory):
    tmp_path = tmp_path_factory.mktemp("three")
    return {
        ViewName.FRONT: _report(ViewName.FRONT, tmp_path, front_rows(), "f.json"),
        ViewName.SIDE: _report(ViewName.SIDE, tmp_path, side_rows(), "s.json"),
        ViewName.BACK: _report(ViewName.BACK, tmp_path, back_rows(), "b.json"),
    }


# --------------------------------------------------------------------------- #
# Rule 1 — every metric belongs to its view
# --------------------------------------------------------------------------- #
def test_three_good_views_evaluate_nine_metrics(three_good_views):
    report = aggregate(three_good_views)
    assert all(item.state is CaptureState.ACCEPTED for item in three_good_views.values())
    evaluated = {item.metric_id for item in report.evaluated_metrics}
    assert evaluated == {"F01", "F02", "F03", "L01", "L02", "B01", "B02", "S01", "S02"}
    assert report.coverage["evaluated"] == 9
    assert report.coverage["total"] == 15


def test_each_metric_names_the_view_it_came_from(three_good_views):
    report = aggregate(three_good_views)
    assert report.metric("F01").source_views == (ViewName.FRONT,)
    assert report.metric("B01").source_views == (ViewName.BACK,)
    assert report.metric("S01").source_views == (ViewName.SIDE,)
    for item in report.metrics:
        if item.evaluated:
            assert item.source_views and item.required_view in item.source_views


# --------------------------------------------------------------------------- #
# Rule 2 — never average, record disagreement instead
# --------------------------------------------------------------------------- #
def _measurement(metric_id: str, value: float) -> Measurement:
    return Measurement(
        measurement_id=metric_id,
        name_fa=metric_id,
        unit="degrees",
        status=MeasurementStatus.VALID,
        value=value,
    )


def _view(view: ViewName, measurements) -> ViewReport:
    return ViewReport(view=view, state=CaptureState.ACCEPTED, measurements=tuple(measurements))


def test_equal_magnitudes_are_not_a_conflict():
    report = aggregate(
        {
            ViewName.FRONT: _view(ViewName.FRONT, [_measurement("F01", 6.0)]),
            ViewName.BACK: _view(ViewName.BACK, [_measurement("B01", -6.0)]),
        }
    )
    assert report.conflicts == ()


def test_disagreeing_views_record_a_conflict_and_keep_both_values():
    report = aggregate(
        {
            ViewName.FRONT: _view(ViewName.FRONT, [_measurement("F01", 6.0)]),
            ViewName.BACK: _view(ViewName.BACK, [_measurement("B01", -14.5)]),
        }
    )
    assert len(report.conflicts) == 1
    conflict = report.conflicts[0]
    assert {conflict.metric_a, conflict.metric_b} == {"F01", "B01"}
    assert conflict.threshold == AGGREGATE_CONFLICT_THRESHOLD_DEG
    assert abs(conflict.delta) == pytest.approx(8.5)
    assert "میانگین" in conflict.note_fa
    # both values survive, and no averaged value appears anywhere
    assert report.metric("F01").value == 6.0
    assert report.metric("B01").value == -14.5
    values = [item.value for item in report.metrics if item.value is not None]
    assert 4.25 not in values and -4.25 not in values


def test_conflict_note_explains_that_nothing_was_averaged():
    report = aggregate(
        {
            ViewName.FRONT: _view(ViewName.FRONT, [_measurement("F02", 2.0)]),
            ViewName.BACK: _view(ViewName.BACK, [_measurement("B02", -9.0)]),
        }
    )
    assert report.conflicts
    assert "میانگین" in report.summary_fa


# --------------------------------------------------------------------------- #
# Rules 3 and 4 — a broken view does not delete the others
# --------------------------------------------------------------------------- #
def test_broken_side_view_keeps_front_and_back_results(tmp_path):
    broken_side = analyze_view(
        synthetic_photo(), ViewName.SIDE, pose_backend=UnavailableBackend("pose_model_file_missing")
    )
    assert broken_side.state is CaptureState.PROCESSING_FAILED
    report = aggregate(
        {
            ViewName.FRONT: _report(ViewName.FRONT, tmp_path, front_rows(), "f.json"),
            ViewName.SIDE: broken_side,
            ViewName.BACK: _report(ViewName.BACK, tmp_path, back_rows(), "b.json"),
        }
    )
    for metric_id in ("F01", "F02", "F03", "L01", "L02", "B01", "B02"):
        assert report.metric(metric_id).evaluated, metric_id
    for metric_id in ("S01", "S02"):
        item = report.metric(metric_id)
        assert not item.evaluated
        assert item.status is MetricStatus.PROCESSING_FAILED
        assert item.value is None
    assert "نمای جانبی" in report.summary_fa


def test_retake_view_blocks_only_its_own_metrics(tmp_path):
    small = front_rows()
    for name in ("nose", "left_ankle", "right_ankle"):
        small[name]["y"] = 0.45 + small[name]["y"] * 0.05
    bad_front = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=pose(_write(tmp_path, small, "small.json")))
    assert bad_front.state is CaptureState.NEEDS_RETAKE
    report = aggregate(
        {
            ViewName.FRONT: bad_front,
            ViewName.BACK: _report(ViewName.BACK, tmp_path, back_rows(), "b.json"),
        }
    )
    assert not any(report.metric(metric_id).evaluated for metric_id in ("F01", "F02", "F03", "L01", "L02"))
    assert report.metric("B01").evaluated and report.metric("B02").evaluated


def test_refused_view_is_not_reported_as_a_missing_view(tmp_path):
    """A capture that was sent and refused is "not evaluated", not "no view"."""
    front_looking_back = analyze_view(
        synthetic_photo(), ViewName.BACK, pose_backend=pose(_write(tmp_path, front_rows(), "b.json"))
    )
    report = aggregate(
        {
            ViewName.FRONT: _report(ViewName.FRONT, tmp_path, front_rows(), "f.json"),
            ViewName.BACK: front_looking_back,
        }
    )
    for metric_id in ("B01", "B02"):
        item = report.metric(metric_id)
        assert item.status is MetricStatus.NOT_EVALUABLE
        assert item.value is None
        assert item.reason == "view_state_needs_retake"
    assert report.metric("F01").evaluated


def test_missing_view_is_unsupported_not_borrowed(tmp_path):
    report = aggregate({ViewName.FRONT: _report(ViewName.FRONT, tmp_path, front_rows(), "f.json")})
    for metric_id in ("B01", "B02", "S01", "S02"):
        item = report.metric(metric_id)
        assert item.status is MetricStatus.UNSUPPORTED_VIEW
        assert item.reason == "view_not_provided"
        assert item.value is None
        assert item.source_views == ()
    assert report.metric("F01").evaluated


def test_no_view_at_all_produces_no_numbers():
    report = aggregate({})
    assert report.evaluated_metrics == ()
    assert report.coverage["evaluated"] == 0
    assert "هیچ تصویری" in report.summary_fa


# --------------------------------------------------------------------------- #
# Rule 5 — three pictures never make the impossible measurable
# --------------------------------------------------------------------------- #
def test_three_good_views_leave_spinal_metrics_not_evaluable(three_good_views):
    report = aggregate(three_good_views)
    for metric_id in ("K01", "K02", "K03", "K04", "K05", "K06"):
        item = report.metric(metric_id)
        assert item.status is MetricStatus.NOT_EVALUABLE
        assert item.value is None
        assert item.reason and len(item.reason) > 20
        assert item.source_views == ()


def test_limitations_say_three_photos_do_not_remove_the_limit(three_good_views):
    report = aggregate(three_good_views)
    joined = " ".join(report.limitations)
    assert "کیفوز" in joined and "سه تصویر" in joined


# --------------------------------------------------------------------------- #
# Rule 6 — provenance stays attached
# --------------------------------------------------------------------------- #
def test_every_metric_keeps_its_limitations(three_good_views):
    report = aggregate(three_good_views)
    for item in report.metrics:
        if item.status is MetricStatus.EVALUATED:
            assert item.limitations, item.metric_id


def test_payload_is_json_serialisable(three_good_views):
    payload = aggregate(three_good_views).as_dict()
    text = json.dumps(payload, ensure_ascii=False)
    assert "EVALUATED" in text and "NOT_EVALUABLE" in text
    assert payload["coverage"]["evaluated"] == 9
    assert len(payload["metrics"]) == 15


def test_summary_is_built_from_real_states(three_good_views, tmp_path):
    good = aggregate(three_good_views).summary_fa
    assert "نمای جلو" in good and "نمای جانبی" in good and "نمای پشت" in good
    assert "۹ شاخص ارزیابی شد" in good

    partial = aggregate({ViewName.FRONT: three_good_views[ViewName.FRONT]}).summary_fa
    assert "دریافت نشد" in partial
    assert "ابزار تشخیص پزشکی نیست" in partial


# --------------------------------------------------------------------------- #
# Storage: the session can be audited later
# --------------------------------------------------------------------------- #
def test_multiview_session_round_trips_through_sqlite(three_good_views, tmp_path):
    repository = LabRepository(tmp_path / "lab.sqlite")
    fusion, document = _fused(three_good_views)
    try:
        session_id = repository.save_unified_report(
            fusion, document, three_good_views, lab_version="test/1"
        )
        stored = repository.load_multiview_report(session_id)
        assert stored is not None
        assert stored["coverage"]["evaluated"] == 9
        assert {row["view"] for row in stored["views"]} == {"front", "side", "back"}
        assert len(stored["metrics"]) == 15
        f01 = next(row for row in stored["metrics"] if row["metric_id"] == "F01")
        # the stored word is the word the document prints — not an older vocabulary
        assert f01["status"] == "ASSESSED"
        assert f01["confidence"] == "MODERATE"
        assert f01["why_fa"] is None
        assert f01["source_views"] == ["front"]
        k01 = next(row for row in stored["metrics"] if row["metric_id"] == "K01")
        assert k01["status"] == "NOT_EVALUABLE" and k01["value"] is None
        assert stored["summary_fa"]
        # no image data, ever
        assert "image" not in json.dumps(stored["metrics"]).lower()
    finally:
        repository.close()


def test_storage_records_an_audit_event(three_good_views, tmp_path):
    repository = LabRepository(tmp_path / "audit.sqlite")
    fusion, document = _fused(three_good_views)
    try:
        session_id = repository.save_unified_report(fusion, document, three_good_views)
        row = repository.connection.execute(
            "SELECT event, entity_id FROM audit_events WHERE entity_id = ?", (session_id,)
        ).fetchone()
        assert row is not None and row["event"] == "multiview_saved"
    finally:
        repository.close()
