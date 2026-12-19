"""One report: every metric, its evidence, its limits, and why it is missing.

This is the document the user prints. These tests check the promise rather than
the markup: nothing is shown as zero that was not measured, every metric carries
a status from the mission's five, the visual observations appear as description
and never as measurement, and no internal code leaks into the reader's copy.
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
from posture_ai.lab.multiview.fusion import fuse, view_evidence_from_report  # noqa: E402
from posture_ai.lab.multiview.report import (  # noqa: E402
    build_unified_report,
    metric_value_fa,
    render_unified_html_fa,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from test_multiview_engine import _write, back_rows, front_rows, side_rows  # noqa: E402

GENERATED = "2026-12-01T09:30:00+00:00"


def _capture(tmp_path: Path, view: ViewName, rows: dict, name: str):
    return analyze_view(
        synthetic_photo(), view, pose_backend=JsonLandmarkBackend(_write(tmp_path, rows, name))
    )


def three_views(tmp_path: Path) -> dict:
    return {
        ViewName.FRONT: _capture(tmp_path, ViewName.FRONT, front_rows(), "front.json"),
        ViewName.SIDE: _capture(tmp_path, ViewName.SIDE, side_rows(), "side.json"),
        ViewName.BACK: _capture(tmp_path, ViewName.BACK, back_rows(), "back.json"),
    }


def build(views: dict, session_id: str = "session-1"):
    evidences = [view_evidence_from_report(report, session_id=session_id) for report in views.values()]
    fusion = fuse(evidences)
    return fusion, build_unified_report(fusion, views, session_id=session_id, generated_at=GENERATED)


def html_of(unified) -> str:
    return render_unified_html_fa(unified)


def _visible_text(html: str) -> str:
    text = re.sub(r"<style.*?</style>", " ", html, flags=re.S)
    return re.sub(r"<[^>]+>", " ", text)


# --------------------------------------------------------------------------- #
# Coverage: one metric, one status, one place                                   #
# --------------------------------------------------------------------------- #


def test_every_catalogue_metric_appears_exactly_once_in_order(tmp_path):
    _, unified = build(three_views(tmp_path))
    # Optional rows (S03) are computed on request and stay out of the fused document.
    assert [metric.metric_id for metric in unified.metrics] == [
        spec.metric_id for spec in CATALOG if not spec.optional
    ]
    html = html_of(unified)
    for spec in CATALOG:
        if spec.optional:
            continue
        assert html.count(f"<b>{spec.name_fa}</b>") >= 1


def test_every_metric_uses_one_of_the_five_statuses(tmp_path):
    _, unified = build(three_views(tmp_path))
    allowed = {status.label_fa for status in AssessmentStatus}
    for metric in unified.metrics:
        assert metric.status.label_fa in allowed
        assert metric.status in set(AssessmentStatus)


def test_an_assessed_metric_shows_value_view_confidence_and_basis(tmp_path):
    _, unified = build(three_views(tmp_path))
    metric = next(item for item in unified.metrics if item.metric_id == "F01")
    assert metric.assessed
    assert re.match(r"^[۰-۹٫]+ درجه$", metric.value_fa)
    assert metric.view_fa == "روبه‌رو"
    assert metric.confidence_fa in {"زیاد", "متوسط", "کم"}
    assert "نقطهٔ تخمینی" in metric.geometry_fa
    html = html_of(unified)
    assert f"<b>{metric.name_fa}</b>" in html
    visible = _visible_text(html)
    assert "%" not in visible
    assert "٪" not in visible  # confidence is never a percentage


def test_an_unevaluated_metric_shows_no_zero_and_says_why(tmp_path):
    views = three_views(tmp_path)
    del views[ViewName.SIDE]  # side metrics lose their view
    _, unified = build(views)
    metric = next(item for item in unified.metrics if item.metric_id == "S01")
    assert not metric.assessed
    assert metric.value_fa == ""
    assert metric.why_fa
    assert "نمای لازم" in metric.why_fa
    html = html_of(unified)
    block = html[html.index(metric.name_fa):]
    block = block[: block.index("</div>", block.index("</table>"))]
    assert "0 درجه" not in block
    assert metric.why_fa in block


def test_permanently_impossible_metrics_keep_their_fixed_reason(tmp_path):
    _, unified = build(three_views(tmp_path))
    for metric_id in ("K01", "K02", "K03", "K04", "K05", "K06"):
        metric = next(item for item in unified.metrics if item.metric_id == metric_id)
        assert metric.status is AssessmentStatus.NOT_EVALUABLE
        assert len(metric.why_fa) > 30
        assert "کیفوز" in metric.why_fa or "لوردوز" in metric.why_fa or "اسکولیوز" in metric.why_fa or "کاب" in metric.why_fa or "مهره" in metric.why_fa or "طول پا" in metric.why_fa or "چرخش" in metric.why_fa


def test_a_missing_view_is_named_in_the_summary_and_in_the_table(tmp_path):
    views = {ViewName.FRONT: _capture(tmp_path, ViewName.FRONT, front_rows(), "f.json")}
    _, unified = build(views)
    assert "نمای جانبی دریافت نشد" in unified.summary_fa
    assert "نمای پشت دریافت نشد" in unified.summary_fa
    assert "این نماها" not in unified.summary_fa
    assert any(row["state_fa"] == "بارگذاری نشده" for row in unified.views)
    assert "بارگذاری نشده" in html_of(unified)


# --------------------------------------------------------------------------- #
# Vision in the document: description, never measurement                        #
# --------------------------------------------------------------------------- #


def _with_vision(report, observations):
    evidence = VisionEvidence(view=report.view.value, status="ok", model="stub-vl", observations=tuple(observations))
    return dataclasses.replace(report, vision=evidence)


def test_a_visual_observation_is_printed_as_a_description(tmp_path):
    views = three_views(tmp_path)
    views[ViewName.FRONT] = _with_vision(
        views[ViewName.FRONT],
        [
            VisionObservation(
                observation="خط شانه در سمت راست کمی پایین‌تر دیده می‌شود",
                related_view="front",
                visual_evidence="لبهٔ شانه تا گودی گردن",
                metric_ids=("F01",),
                severity=VisionSeverity.MINOR,
                uncertainty=ConfidenceLevel.LOW,
            )
        ],
    )
    fusion, unified = build(views)
    metric = next(item for item in unified.metrics if item.metric_id == "F01")
    assert metric.vision_fa
    assert "کمی چشمگیر" in metric.vision_fa[0]
    assert "شاهد تصویری" in metric.vision_fa[0]
    html = html_of(unified)
    assert "مشاهدهٔ تصویری" in html
    assert "توصیف" in html  # the appendix states these are descriptions
    assert fusion.vision_used is True


def test_a_missing_model_is_stated_and_never_claimed_as_run(tmp_path):
    views = three_views(tmp_path)
    unavailable = VisionEvidence(view="front", status="unavailable", model="", reason="ollama_unreachable")
    views[ViewName.FRONT] = dataclasses.replace(views[ViewName.FRONT], vision=unavailable)
    _, unified = build(views)
    html = html_of(unified)
    assert "اجرا نشد" in html
    assert "توصیف تصویری" in html  # the appendix exists because vision was asked for
    assert unified.vision_rows[0]["ran"] is False
    # geometry is still in the document
    metric = next(item for item in unified.metrics if item.metric_id == "F01")
    assert metric.assessed


def test_every_view_is_accounted_for_in_the_vision_appendix(tmp_path):
    views = three_views(tmp_path)
    views[ViewName.FRONT] = _with_vision(
        views[ViewName.FRONT],
        [
            VisionObservation(
                observation="شانه‌ها هم‌سطح دیده می‌شوند",
                related_view="front",
                visual_evidence="خط فرضی از گودی گردن تا لبهٔ شانه‌ها",
                metric_ids=("F01",),
                severity=VisionSeverity.NONE,
                uncertainty=ConfidenceLevel.LOW,
            )
        ],
    )
    _, unified = build(views)
    assert [row["label_fa"] for row in unified.vision_rows] == ["نمای روبه‌رو", "نمای جانبی", "نمای پشت"]
    assert [row["status_fa"] for row in unified.vision_rows][1:] == ["درخواست نشد", "درخواست نشد"]
    html = html_of(unified)
    assert "درخواست نشد" in html
    assert "اجرا نشد" not in _visible_text(html).split("پیوست فنی")[0]


def test_no_vision_appendix_when_vision_was_never_requested(tmp_path):
    _, unified = build(three_views(tmp_path))
    assert unified.vision_rows == ()
    assert "پیوست فنی" not in html_of(unified)


# --------------------------------------------------------------------------- #
# Presentation rules                                                            #
# --------------------------------------------------------------------------- #


def test_section_numbers_are_persian_ascending_and_unique(tmp_path):
    _, unified = build(three_views(tmp_path))
    headings = re.findall(r"<h2>([^<]+)</h2>", html_of(unified))
    numbers = [headline.split(".", 1)[0] for headline in headings]
    assert numbers
    persian = "۰۱۲۳۴۵۶۷۸۹"
    converted = [int("".join(str(persian.index(char)) for char in number)) for number in numbers]
    assert converted == sorted(converted)
    assert converted == list(range(1, len(converted) + 1))
    assert set(numbers) == {str(value).translate(str.maketrans("0123456789", persian)) for value in converted}


def test_no_internal_identifier_reaches_the_document(tmp_path):
    _, unified = build(three_views(tmp_path))
    html = html_of(unified)
    text = _visible_text(html)
    for code in (
        "landmark_",
        "NOT_EVALUABLE",
        "ASSESSED",
        "CONFLICTING_EVIDENCE",
        "cross_view_conflict",
        "view_mismatch",
        "mediapipe",
        "ollama",
        "qwen",
        "pose_backend",
    ):
        assert code not in text, code
    assert re.findall(r"[a-z]+_[a-z_]+", text) == []


def test_the_timestamp_is_jalali_and_the_document_is_rtl(tmp_path):
    _, unified = build(three_views(tmp_path))
    html = html_of(unified)
    assert 'dir="rtl"' in html
    assert "تاریخ و ساعت" in html
    assert "۲۰۲۶" not in html
    assert "2026" not in html


def test_the_document_has_a_figure_slot_for_each_view(tmp_path):
    _, unified = build(three_views(tmp_path))
    assert html_of(unified).count("data-mv-figure=") == 3


def test_the_document_is_deterministic(tmp_path):
    views = three_views(tmp_path)
    first = html_of(build(views)[1])
    second = html_of(build(views)[1])
    assert first == second


# --------------------------------------------------------------------------- #
# Conflicts and the one-sentence rule                                           #
# --------------------------------------------------------------------------- #


def test_a_conflict_shows_both_values_and_no_average(tmp_path):
    views = three_views(tmp_path)
    front = views[ViewName.FRONT]
    measurements = tuple(
        dataclasses.replace(item, value=9.0) if item.measurement_id == "F01" else item
        for item in front.measurements
    )
    views[ViewName.FRONT] = dataclasses.replace(front, measurements=measurements)
    fusion, unified = build(views)
    assert fusion.conflicts
    metric = next(item for item in unified.metrics if item.metric_id == "F01")
    assert metric.status is AssessmentStatus.CONFLICTING_EVIDENCE
    assert metric.value_fa == ""
    assert len(metric.candidates_fa) == 2
    joined = " ".join(metric.candidates_fa)
    assert "روبه‌رو" in joined and "پشت" in joined
    html = html_of(unified)
    assert "تعارض" in html
    assert "میانگین" in html


def test_a_view_sentence_is_written_once(tmp_path):
    views = three_views(tmp_path)
    # force a refused back capture, whose message would otherwise repeat per metric
    views[ViewName.BACK] = analyze_view(
        synthetic_photo(), ViewName.BACK, pose_backend=JsonLandmarkBackend(_write(tmp_path, front_rows(), "as_back.json"))
    )
    _, unified = build(views)
    html = html_of(unified)
    refused = next(
        (row for row in unified.views if "شبیه نمای خواسته‌شده" in " ".join(row["notes_fa"])),
        None,
    )
    assert refused is not None
    assert html.count("شبیه نمای خواسته‌شده") == 1


# --------------------------------------------------------------------------- #
# The transport contract used by the page                                       #
# --------------------------------------------------------------------------- #


def test_counts_add_up_and_values_are_trimmed(tmp_path):
    fusion, unified = build(three_views(tmp_path))
    assert sum(fusion.counts[key] for key in fusion.counts if key != "total") == 15
    assert len(unified.assessed) + len(unified.not_assessed) == 15
    assert metric_value_fa(1.0, "ratio") == "۱ نسبت"
    assert metric_value_fa(0.4567, "ratio") == "۰٫۴۶ نسبت"
    assert metric_value_fa(None, "ratio") == ""
