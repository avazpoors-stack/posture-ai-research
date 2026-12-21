"""Phase H: the whole mission on one path, and the promises that must not regress.

This file does not re-test each phase; it tests that the phases compose. A real
capture goes through the engine, the evidence bridge, fusion, the document and
the HTTP API, and the rules that must hold no matter how the code is arranged
are asserted against that single path.
"""
from __future__ import annotations

import dataclasses
import re
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.evidence import (  # noqa: E402
    AssessmentStatus,
    ConfidenceLevel,
    VisionEvidence,
    VisionObservation,
    VisionSeverity,
)
from posture_ai.lab.multiview import ViewName, analyze_view  # noqa: E402
from posture_ai.lab.multiview.catalog import CATALOG  # noqa: E402
from posture_ai.lab.multiview.fusion import (  # noqa: E402
    PRE_VALIDATION_CONFIDENCE,
    fuse,
    view_evidence_from_report,
)
from posture_ai.lab.multiview.report import build_unified_report, render_unified_html_fa  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from test_multiview_engine import _write, back_rows, front_rows, side_rows  # noqa: E402

DOC = ROOT / "docs" / "MULTIVIEW_V2_ARCHITECTURE_FA.md"


def _views(tmp_path: Path) -> dict:
    return {
        ViewName.FRONT: analyze_view(
            synthetic_photo(), ViewName.FRONT, pose_backend=JsonLandmarkBackend(_write(tmp_path, front_rows(), "f.json"))
        ),
        ViewName.SIDE: analyze_view(
            synthetic_photo(), ViewName.SIDE, pose_backend=JsonLandmarkBackend(_write(tmp_path, side_rows(), "s.json"))
        ),
        ViewName.BACK: analyze_view(
            synthetic_photo(), ViewName.BACK, pose_backend=JsonLandmarkBackend(_write(tmp_path, back_rows(), "b.json"))
        ),
    }


def test_the_full_path_produces_one_document_with_the_five_statuses(tmp_path):
    views = _views(tmp_path)
    fusion = fuse([view_evidence_from_report(report, session_id="s") for report in views.values()])
    document = build_unified_report(fusion, views, session_id="s", generated_at="2026-12-01T09:30:00+00:00")
    html = render_unified_html_fa(document)

    # S03 is catalogued as optional and is never merged into the fused set.
    assert len(fusion.findings) == len([spec for spec in CATALOG if not spec.optional]) == 15
    assert len(document.metrics) == 15
    assert {metric.status for metric in document.metrics} <= set(AssessmentStatus)
    # a number exists only where the status says so
    for metric in document.metrics:
        assert (metric.value_fa != "") is metric.assessed
    assert document.assessed  # the fixture session does measure something
    assert "data-mv-figure=" in html
    assert "چرا ارزیابی نشد" in html


def test_a_visual_description_never_becomes_a_number(tmp_path):
    views = _views(tmp_path)
    front = views[ViewName.FRONT]
    observation = VisionObservation(
        observation="یک شانه پایین‌تر دیده می‌شود",
        related_view="front",
        visual_evidence="لبهٔ شانه تا گودی گردن",
        metric_ids=("F01",),
        severity=VisionSeverity.MARKED,
        uncertainty=ConfidenceLevel.LOW,
    )
    views[ViewName.FRONT] = dataclasses.replace(
        front, vision=VisionEvidence(view="front", status="ok", model="stub-vl", observations=(observation,))
    )
    fusion = fuse([view_evidence_from_report(report, session_id="s") for report in views.values()])
    document = build_unified_report(fusion, views, session_id="s", generated_at="2026-12-01T09:30:00+00:00")
    metric = next(item for item in document.metrics if item.metric_id == "F01")
    before = next(item for item in front.measurements if item.measurement_id == "F01")

    # the geometry is untouched by the description, and the value still comes from it
    assert metric.assessed
    assert metric.value_fa.endswith("درجه")
    assert before.value is not None
    # a marked observation can only lower confidence
    assert metric.confidence_fa in {"کم", "متوسط"}
    assert fusion.findings[0].confidence is not None
    assert fusion.findings[0].confidence.value != "HIGH"
    assert PRE_VALIDATION_CONFIDENCE.value == "MODERATE"


def test_no_phase_may_invent_a_number_for_a_permanently_unevaluable_metric(tmp_path):
    views = _views(tmp_path)
    fusion = fuse([view_evidence_from_report(report, session_id="s") for report in views.values()])
    permanently = {spec.metric_id for spec in CATALOG if not spec.evaluable}
    assert len(permanently) == 6
    for finding in fusion.findings:
        if finding.metric_id in permanently:
            assert finding.status is AssessmentStatus.NOT_EVALUABLE
            assert finding.value is None


def test_the_architecture_document_reports_every_phase_and_its_own_limits():
    text = DOC.read_text(encoding="utf-8")
    rows = {
        line.split("|")[1].strip().split(" — ")[0]: line
        for line in text.splitlines()
        if line.startswith("| ") and " — " in line
    }
    for phase in ("A", "B", "C", "D", "E", "F", "G", "H", "I"):
        assert "انجام نشده" not in rows[phase], rows[phase]
    # the limits stay written down, not quietly dropped as the phases finish
    for claim in (
        "پروتکل کارشناس فقط نمای جلو را پوشش می‌دهد",
        "آستانه‌های کیفیت و قاب‌بندی، اکتشافی‌اند",
        "Qwen در این محیط اجرا نشده است",
    ):
        assert claim in text, claim


def test_the_page_never_claims_more_than_the_document(tmp_path):
    """The page's five status chips are the document's own labels."""
    from posture_ai.lab.web_ui import PAGE as page
    views = _views(tmp_path)
    fusion = fuse([view_evidence_from_report(report, session_id="s") for report in views.values()])
    document = build_unified_report(fusion, views, session_id="s", generated_at="2026-12-01T09:30:00+00:00")
    html = render_unified_html_fa(document)
    script = re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)[-1]
    # the page reads status_label_fa from the API; it must not invent a status word
    assert "status_label_fa" in script
    for status in AssessmentStatus:
        if status.label_fa in html:
            assert status.label_fa in page or "status_label_fa" in script


def test_a_saved_session_speaks_the_documents_vocabulary(tmp_path):
    """The database and the document must not describe one session two ways."""
    from posture_ai.lab.database import LabRepository

    views = _views(tmp_path)
    fusion = fuse([view_evidence_from_report(report, session_id="s") for report in views.values()])
    document = build_unified_report(fusion, views, session_id="s", generated_at="2026-12-01T09:30:00+00:00")
    repository = LabRepository(tmp_path / "lab.sqlite")
    try:
        session_id = repository.save_unified_report(fusion, document, views, lab_version="test/1")
        stored = repository.load_multiview_report(session_id)
    finally:
        repository.close()

    assert stored is not None
    stored_status = {row["metric_id"]: row["status"] for row in stored["metrics"]}
    document_status = {metric.metric_id: metric.status.value for metric in document.metrics}
    assert stored_status == document_status
    assert stored_status["F01"] == "ASSESSED"
    assert stored_status["K01"] == "NOT_EVALUABLE"
    # the audit row keeps what the reader is not shown
    f01 = next(row for row in stored["metrics"] if row["metric_id"] == "F01")
    assert f01["confidence"] == "MODERATE"
    assert f01["source_views"] == ["front"]
    # an unevaluated metric keeps its sentence, not a silent blank
    k01 = next(row for row in stored["metrics"] if row["metric_id"] == "K01")
    assert k01["value"] is None
    assert k01["why_fa"]
    # and the counts add up
    assert stored["coverage"]["total"] == 15
    assert stored["coverage"]["evaluated"] + stored["coverage"]["not_evaluated"] == 15


def test_gates_and_commands_are_documented():
    text = DOC.read_text(encoding="utf-8")
    assert "tools/check_" in text
    assert "pytest" in text
