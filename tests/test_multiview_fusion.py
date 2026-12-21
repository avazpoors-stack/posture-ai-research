"""Fusion must combine evidence without ever inventing a result.

These tests encode the mission's fusion rules: one finding per metric, numbers
only from geometry, conflicts recorded rather than averaged, vision that lowers
confidence but never creates a value, and a Persian reason for every metric that
is not assessed.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from posture_ai.lab.contracts import Measurement, MeasurementStatus
from posture_ai.lab.evidence import (
    AssessmentStatus,
    ConfidenceLevel,
    EvidenceSource,
    GeometryEvidence,
    ViewEvidence,
    VisionEvidence,
    VisionObservation,
    VisionSeverity,
)
from posture_ai.lab.multiview.aggregator import (
    AGGREGATE_CONFLICT_THRESHOLD_DEG,
    CROSS_VIEW_PAIRS,
)
from posture_ai.lab.multiview.catalog import CATALOG
from posture_ai.lab.multiview.fusion import (
    PRE_VALIDATION_CONFIDENCE,
    ConflictRecord,
    fuse,
    view_label_fa,
)
from posture_ai.lab.multiview.messages import MESSAGE_FA

ROOT = Path(__file__).resolve().parents[1]
FUSION_SRC = ROOT / "src" / "posture_ai" / "lab" / "multiview" / "fusion.py"

FRONT_IDS = ("F01", "F02", "F03", "L01", "L02")
BACK_IDS = ("B01", "B02")
SIDE_IDS = ("S01", "S02")


# --------------------------------------------------------------------------- #
# Builders                                                                     #
# --------------------------------------------------------------------------- #


def geometry(metric_id: str, value: float | None, *, reason: str | None = None) -> GeometryEvidence:
    status = MeasurementStatus.VALID if value is not None else MeasurementStatus.NOT_ASSESSABLE
    return GeometryEvidence.from_measurement(
        Measurement(
            measurement_id=metric_id,
            name_fa=f"شاخص {metric_id}",
            unit="degrees",
            status=status,
            value=value,
            reason=reason if value is None else None,
            formula="formula",
        )
    )


def view(
    name: str,
    values: dict[str, float | None] | None = None,
    *,
    status: AssessmentStatus = AssessmentStatus.ASSESSED,
    observations: tuple[VisionObservation, ...] = (),
    vision_status: str = "ok",
) -> ViewEvidence:
    values = values or {}
    items = tuple(
        geometry(metric_id, value, reason=None if value is not None else "landmark_estimated_not_observed:left_hip")
        for metric_id, value in values.items()
    )
    vision = None
    if observations or vision_status != "ok":
        vision = VisionEvidence(view=name, status=vision_status, observations=observations)
    indicated = status is AssessmentStatus.ASSESSED and any(item.is_valid for item in items)
    return ViewEvidence(
        session_id="session-1",
        view=name,
        geometry=items,
        vision=vision,
        status=AssessmentStatus.ASSESSED if indicated else AssessmentStatus.NOT_EVALUABLE,
        confidence=ConfidenceLevel.MODERATE if indicated else None,
    )


def observation(metric_id: str, *, view_name: str = "front", severity: VisionSeverity = VisionSeverity.NONE) -> VisionObservation:
    return VisionObservation(
        observation=f"مشاهدهٔ مرتبط با {metric_id}",
        related_view=view_name,
        visual_evidence="لبهٔ بدن در تصویر",
        metric_ids=(metric_id,),
        severity=severity,
    )


def full_baseline() -> tuple[ViewEvidence, ...]:
    return (
        view("front", {metric_id: 1.5 for metric_id in FRONT_IDS}),
        view("back", {metric_id: 0.5 for metric_id in BACK_IDS}),
        view("side", {metric_id: 0.4 for metric_id in SIDE_IDS} | {"F01": 1.0}),
    )


# --------------------------------------------------------------------------- #
# Shape: one finding per metric, always                                         #
# --------------------------------------------------------------------------- #


def test_one_finding_per_catalogue_metric_even_with_no_images():
    report = fuse([])
    # Optional rows (S03) are computed only on request, so the fused set is the
    # non-optional catalogue — unchanged by the new row.
    assert [finding.metric_id for finding in report.findings] == [
        spec.metric_id for spec in CATALOG if not spec.optional
    ]
    assert len(report.findings) == 15
    assert report.counts["total"] == 15
    assert report.counts["ASSESSED"] == 0
    assert report.vision_used is False


def test_every_status_has_a_persian_label_and_no_value_except_assessed():
    report = fuse(full_baseline())
    for finding in report.findings:
        assert finding.status.label_fa
        if finding.status is not AssessmentStatus.ASSESSED:
            assert finding.value is None
            assert finding.why_not_evaluated_fa
        else:
            assert finding.value is not None
            assert finding.confidence is not None
            assert finding.view is not None


def test_findings_keep_the_field_order_of_the_catalogue():
    a = fuse(full_baseline()).findings
    b = fuse(list(reversed(full_baseline()))).findings
    assert [item.metric_id for item in a] == [item.metric_id for item in b]


# --------------------------------------------------------------------------- #
# Numbers come from geometry only                                              #
# --------------------------------------------------------------------------- #


def test_a_valid_geometry_result_is_assessed_with_its_own_view():
    report = fuse(full_baseline())
    finding = report.finding("F02")
    assert finding.status is AssessmentStatus.ASSESSED
    assert finding.value == pytest.approx(1.5)
    assert finding.view == "front"
    assert finding.confidence is PRE_VALIDATION_CONFIDENCE
    assert EvidenceSource.GEOMETRY_ENGINE in finding.sources


def test_fusion_never_produces_a_number_that_was_not_in_its_input():
    report = fuse(full_baseline())
    inputs = {1.5, 0.5, 0.4, 1.0}
    produced = {finding.value for finding in report.findings if finding.value is not None}
    assert produced <= inputs


def test_a_blocked_landmark_becomes_insufficient_evidence_not_a_number():
    report = fuse([view("front", {"F01": None})])
    finding = report.finding("F01")
    assert finding.status is AssessmentStatus.INSUFFICIENT_EVIDENCE
    assert finding.value is None
    assert finding.reason and finding.reason.startswith("landmark_estimated_not_observed")
    # the reader sees the existing Persian sentence, not the raw code
    assert finding.why_not_evaluated_fa == MESSAGE_FA["landmark_estimated_not_observed"]
    assert finding.reason not in finding.why_not_evaluated_fa


def test_an_unusable_picture_is_not_evaluable_rather_than_insufficient_evidence():
    """A seen-but-unusable photo is a different failure from an unseen point."""
    unusable = ViewEvidence(
        session_id="s",
        view="back",
        geometry=(geometry("B01", None, reason="capture_framing_failed"),),
        status=AssessmentStatus.NOT_EVALUABLE,
    )
    finding = fuse([unusable]).finding("B01")
    assert finding.status is AssessmentStatus.NOT_EVALUABLE
    assert finding.value is None
    assert finding.why_not_evaluated_fa == MESSAGE_FA["capture_framing_failed"]


def test_a_missing_view_is_unsupported_view_not_a_gap():
    report = fuse([view("front", {metric_id: 1.0 for metric_id in FRONT_IDS})])
    for metric_id in BACK_IDS + SIDE_IDS:
        finding = report.finding(metric_id)
        assert finding.status is AssessmentStatus.UNSUPPORTED_VIEW
        assert finding.value is None
        assert "نمای لازم" in finding.why_not_evaluated_fa


def test_permanent_metrics_stay_not_evaluable_even_with_all_three_views_and_vision():
    observations = tuple(observation(metric_id) for metric_id in ("K01", "K03", "K06"))
    views = [
        view("front", {metric_id: 1.0 for metric_id in FRONT_IDS}, observations=observations),
        view("back", {metric_id: 1.0 for metric_id in BACK_IDS}),
        view("side", {metric_id: 1.0 for metric_id in SIDE_IDS}),
    ]
    report = fuse(views)
    for metric_id in ("K01", "K02", "K03", "K04", "K05", "K06"):
        finding = report.finding(metric_id)
        assert finding.status is AssessmentStatus.NOT_EVALUABLE
        assert finding.value is None


# --------------------------------------------------------------------------- #
# Vision: may lower confidence, may never create evidence                      #
# --------------------------------------------------------------------------- #


def test_vision_alone_never_becomes_assessed():
    report = fuse([view("front", {}, observations=(observation("F02"),))])
    finding = report.finding("F02")
    assert finding.status is not AssessmentStatus.ASSESSED
    assert finding.value is None
    assert finding.vision  # the observation is preserved, not discarded
    assert finding.vision[0].observation


def test_a_marked_visual_finding_lowers_confidence_below_the_ceiling():
    aligned = fuse([view("front", {"F02": 1.0})]).finding("F02")
    marked = fuse(
        [view("front", {"F02": 1.0}, observations=(observation("F02", severity=VisionSeverity.MARKED),))]
    ).finding("F02")
    assert aligned.status is marked.status is AssessmentStatus.ASSESSED
    assert marked.confidence is ConfidenceLevel.LOW
    assert marked.confidence.value != aligned.confidence.value
    assert marked.warnings  # the reader is told both witnesses disagree
    assert marked.value == pytest.approx(aligned.value)  # the number itself is untouched


def test_vision_never_raises_confidence_to_high_anywhere():
    observations = tuple(observation(metric_id) for metric_id in FRONT_IDS)
    report = fuse([view("front", {metric_id: 1.0 for metric_id in FRONT_IDS}, observations=observations)])
    assert all(finding.confidence is not ConfidenceLevel.HIGH for finding in report.findings)
    assert PRE_VALIDATION_CONFIDENCE is ConfidenceLevel.MODERATE


def test_an_unlinked_observation_is_not_used_and_is_reported():
    loose = VisionObservation(
        observation="وضعیت کلی بدن آرام دیده می‌شود",
        related_view="front",
        visual_evidence="کل تصویر",
        metric_ids=(),
    )
    report = fuse([view("front", {"F02": 1.0}, observations=(loose,))])
    assert report.vision_used is False
    assert report.finding("F02").vision == ()
    assert any("هیچ شاخصی" in warning for warning in report.warnings)


def test_a_missing_vision_model_is_reported_as_absent_not_as_run():
    views = [
        view("front", {"F02": 1.0}, vision_status="unavailable"),
        view("back", {metric_id: 0.5 for metric_id in BACK_IDS}),
    ]
    report = fuse(views)
    assert report.vision_used is False
    assert any("بینایی" in warning and "ادعا" in warning for warning in report.warnings)
    assert report.finding("F02").status is AssessmentStatus.ASSESSED  # geometry continued alone


def test_vision_on_a_blocked_metric_stays_a_note():
    report = fuse(
        [view("front", {"F01": None}, observations=(observation("F01", severity=VisionSeverity.MARKED),))]
    )
    finding = report.finding("F01")
    assert finding.status is AssessmentStatus.INSUFFICIENT_EVIDENCE
    assert finding.value is None
    assert finding.vision


# --------------------------------------------------------------------------- #
# Conflict: recorded, never averaged                                           #
# --------------------------------------------------------------------------- #


def test_a_cross_view_disagreement_removes_both_numbers_and_keeps_both_candidates():
    report = fuse(
        [
            view("front", {metric_id: 1.0 for metric_id in FRONT_IDS} | {"F01": 9.0}),
            view("back", {"B01": 1.0, "B02": 0.5}),
        ]
    )
    front, back = report.finding("F01"), report.finding("B01")
    assert front.status is back.status is AssessmentStatus.CONFLICTING_EVIDENCE
    assert front.value is None and back.value is None
    assert dict(front.candidates)["front"] == pytest.approx(9.0)
    assert dict(front.candidates)["back"] == pytest.approx(1.0)
    assert front.conflicts and front.conflicts[0].delta == pytest.approx(8.0)
    assert "میانگین" in front.why_not_evaluated_fa
    # neighbouring metrics keep their own results
    assert report.finding("F02").status is AssessmentStatus.ASSESSED
    assert report.finding("B02").status is AssessmentStatus.ASSESSED


def test_a_disagreement_inside_the_threshold_is_not_a_conflict():
    report = fuse(
        [
            view("front", {metric_id: 1.0 for metric_id in FRONT_IDS} | {"F01": 3.0}),
            view("back", {"B01": 1.0, "B02": 0.5}),
        ]
    )
    assert report.finding("F01").status is AssessmentStatus.ASSESSED
    assert report.finding("B01").status is AssessmentStatus.ASSESSED
    assert report.conflicts == ()


def test_conflict_pairs_compare_magnitudes_because_the_back_view_mirrors_the_sign():
    report = fuse(
        [
            view("front", {metric_id: 1.0 for metric_id in FRONT_IDS} | {"F01": 4.0}),
            view("back", {"B01": -4.0, "B02": 0.5}),
        ]
    )
    assert report.finding("F01").status is AssessmentStatus.ASSESSED
    assert report.conflicts == ()


def test_one_missing_view_cannot_trigger_a_conflict():
    report = fuse([view("front", {metric_id: 1.0 for metric_id in FRONT_IDS} | {"F01": 9.0})])
    assert report.finding("F01").status is AssessmentStatus.ASSESSED
    assert report.finding("B01").status is AssessmentStatus.UNSUPPORTED_VIEW
    assert report.conflicts == ()


def test_a_conflict_is_reported_once_per_pair():
    report = fuse(
        [
            view("front", {metric_id: 1.0 for metric_id in FRONT_IDS} | {"F01": 9.0}),
            view("back", {"B01": 1.0, "B02": 0.5}),
        ]
    )
    assert len(report.conflicts) == 1
    assert isinstance(report.conflicts[0], ConflictRecord)
    assert report.conflicts[0].threshold == pytest.approx(AGGREGATE_CONFLICT_THRESHOLD_DEG)


def test_the_pairs_come_from_the_aggregator_so_the_two_layers_cannot_drift():
    for metric_a, metric_b in CROSS_VIEW_PAIRS:
        report = fuse(
            [
                view("front", {metric_a: 9.0}),
                view("back", {metric_b: 1.0}),
            ]
        )
        assert report.finding(metric_a).status is AssessmentStatus.CONFLICTING_EVIDENCE
        assert report.finding(metric_b).status is AssessmentStatus.CONFLICTING_EVIDENCE


# --------------------------------------------------------------------------- #
# Reader-facing text and purity                                                 #
# --------------------------------------------------------------------------- #


def test_every_explanation_is_persian_and_free_of_internal_codes():
    report = fuse(
        [
            view("front", {"F01": None}),
            ViewEvidence(session_id="s", view="back", status=AssessmentStatus.NOT_EVALUABLE, geometry=()),
        ]
    )
    for finding in report.findings:
        if finding.status is AssessmentStatus.ASSESSED:
            continue
        text = finding.why_not_evaluated_fa
        assert text
        assert not re.search(r"[a-z_]{4,}", text), (finding.metric_id, text)


def test_conflict_note_names_the_views_in_persian():
    report = fuse(
        [
            view("front", {**{metric_id: 1.0 for metric_id in FRONT_IDS}, "F01": 9.0}),
            view("back", {"B01": 1.0}),
        ]
    )
    note = report.conflicts[0].note_fa
    assert "روبه‌رو" in note and "پشت" in note
    assert "front" not in note and "back" not in note
    assert view_label_fa("front") == "روبه‌رو"


def test_the_report_declares_its_ceiling_and_the_agreement_caveat():
    report = fuse(full_baseline())
    text = " ".join(report.limitations)
    assert "متوسط" in text
    assert "حقیقت" in text  # agreement is not truth


def test_fusion_is_pure_and_deterministic():
    source = FUSION_SRC.read_text(encoding="utf-8")
    for forbidden in ("open(", "requests.", "urllib", "socket", "sqlite3", "Path(", "subprocess"):
        assert forbidden not in source, forbidden
    first = fuse(full_baseline()).as_dict()
    second = fuse(full_baseline()).as_dict()
    assert first == second


def test_the_report_serialises_without_numeric_confidence():
    payload = fuse(full_baseline()).as_dict()
    assert payload["counts"]["total"] == 15
    for finding in payload["findings"]:
        assert finding["confidence"] in (None, "HIGH", "MODERATE", "LOW")
        assert "%" not in str(finding["confidence"])
        assert finding["status"] in {status.value for status in AssessmentStatus}
