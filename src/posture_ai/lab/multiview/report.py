"""The one printable report: per metric, with its evidence and its limits.

This replaces the two-renderer arrangement the audit flagged. There is now a
single document, built from the fused findings (``multiview.fusion``) and the
per-view reports, and a single HTML renderer for the browser print.

Rules the document keeps, because the mission asks for them:

* every metric appears once, with the five assessment statuses — never an
  invented "normal", never a zero for something that was not measured;
* an assessed metric shows its number, its view, its geometric basis, any
  matching visual observation, a qualitative confidence and its limitations;
* an unevaluated metric says *why* in a sentence a person can act on, and the
  internal code stays out of the document;
* sections are numbered in ascending Persian numerals, the timestamp is Jalali,
  and the whole thing is RTL;
* conflicts are shown as a disagreement between two views, with both values —
  never averaged.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from html import escape
from typing import Mapping, Optional

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.assessment_engine import QUALITY_LABEL_FA, UNIT_LABEL_FA
from posture_ai.lab.evidence import (
    AssessmentStatus,
    VisionEvidence,
)
from posture_ai.lab.report_generator import format_datetime_fa

from .aggregator import STATE_LABEL_FA
from .fusion import ConflictRecord, FusionReport, MetricFinding, view_label_fa
from .messages import fa_number
from .views import CaptureState, ViewName, ViewReport

__all__ = [
    "ReportMetric",
    "UnifiedReport",
    "build_unified_report",
    "render_unified_html_fa",
    "view_rows_fa",
    "metric_value_fa",
]

_VIEW_ORDER = (ViewName.FRONT, ViewName.SIDE, ViewName.BACK)
_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

_STATE_NOTE_FA = {
    CaptureState.ACCEPTED: "مشکلی ثبت نشد.",
    CaptureState.NEEDS_RETAKE: "این تصویر برای محاسبهٔ هندسی پذیرفته نشد.",
    CaptureState.PROCESSING_FAILED: "پردازش این تصویر انجام نشد.",
}


def _fa_count(value: int) -> str:
    return str(value).translate(_PERSIAN_DIGITS)


def metric_value_fa(value: Optional[float], unit: str) -> str:
    """A value as the report writes it: Persian digits, trimmed, with its unit."""
    if value is None:
        return ""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    if text in {"-0", ""}:
        text = "0"
    decimals = len(text.split(".")[1]) if "." in text else 0
    return f"{fa_number(float(text), decimals)} {UNIT_LABEL_FA.get(unit, unit)}"


@dataclass(frozen=True)
class ReportMetric:
    """One metric as the document shows it."""

    metric_id: str
    name_fa: str
    status: AssessmentStatus
    value_fa: str = ""
    view_fa: str = ""
    geometry_fa: str = ""
    vision_fa: tuple[str, ...] = ()
    confidence_fa: str = ""
    limitations_fa: tuple[str, ...] = ()
    why_fa: str = ""
    candidates_fa: tuple[str, ...] = ()

    @property
    def assessed(self) -> bool:
        return self.status is AssessmentStatus.ASSESSED


@dataclass(frozen=True)
class UnifiedReport:
    """The document model, independent from its HTML."""

    metrics: tuple[ReportMetric, ...] = ()
    views: tuple[dict, ...] = ()
    summary_fa: str = ""
    counts: dict[str, int] = field(default_factory=dict)
    conflicts: tuple[ConflictRecord, ...] = ()
    limitations: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    vision_rows: tuple[dict, ...] = ()
    generated_at: str = ""
    session_id: str = ""

    @property
    def assessed(self) -> tuple[ReportMetric, ...]:
        return tuple(item for item in self.metrics if item.assessed)

    @property
    def not_assessed(self) -> tuple[ReportMetric, ...]:
        return tuple(item for item in self.metrics if not item.assessed)


#: The report names a state by what happened to the picture, not by a verdict on
#: the person: «نامناسب» for a failed processing reads like a judgement on the body.
REPORT_STATE_LABEL_FA = {
    CaptureState.ACCEPTED: "پذیرفته‌شده",
    CaptureState.NEEDS_RETAKE: "نیازمند اصلاح",
    CaptureState.PROCESSING_FAILED: "پردازش‌نشده",
}

_STATE_SENTENCE_FA = {
    CaptureState.ACCEPTED: "پذیرفته شد",
    CaptureState.NEEDS_RETAKE: "نیازمند اصلاح است",
    CaptureState.PROCESSING_FAILED: "پردازش نشد",
}


def view_rows_fa(views: Mapping[ViewName, ViewReport]) -> list[dict]:
    """One row per view, in the order front → side → back.

    ``notes_fa`` carries everything the reader must know about this capture
    (its state, its own limitations, its capture messages), so a view-level
    sentence is written once here and not repeated under every metric.
    """
    rows: list[dict] = []
    for view in _VIEW_ORDER:
        report = views.get(view)
        if report is None:
            rows.append(
                {
                    "view": view,
                    "label_fa": view.label_fa,
                    "state_fa": "بارگذاری نشده",
                    "quality_fa": "—",
                    "note_fa": "تصویری برای این نما دریافت نشد.",
                    "notes_fa": ("تصویری برای این نما دریافت نشد.",),
                }
            )
            continue
        quality_fa = QUALITY_LABEL_FA[report.quality.status] if report.quality is not None else "—"
        notes: list[str] = []
        for text in tuple(getattr(report, "limitations", ())) + tuple(report.messages_fa):
            if text and text not in notes:
                notes.append(text)
        rows.append(
            {
                "view": view,
                "label_fa": view.label_fa,
                "state_fa": REPORT_STATE_LABEL_FA.get(report.state, STATE_LABEL_FA[report.state]),
                "quality_fa": quality_fa,
                "note_fa": _STATE_NOTE_FA.get(report.state, "وضعیت این نما ثبت شد."),
                "notes_fa": tuple(notes),
            }
        )
    return rows


def _vision_lines(finding: MetricFinding) -> tuple[str, ...]:
    lines: list[str] = []
    for observation in finding.vision:
        extent = {"NONE": "چشمگیر نیست", "MINOR": "کمی چشمگیر", "MARKED": "واضح دیده می‌شود"}[
            observation.severity.value
        ]
        certainty = {"LOW": "کم", "MODERATE": "متوسط", "HIGH": "زیاد"}[observation.uncertainty.value]
        text = f"{observation.observation} (شدت: {extent}؛ عدم‌قطعیت: {certainty})"
        if observation.visual_evidence:
            text += f" — شاهد تصویری: {observation.visual_evidence}"
        lines.append(text)
    return tuple(lines)


def _geometry_line(finding: MetricFinding) -> str:
    if finding.assessed and finding.view:
        return (
            f"محاسبهٔ مستقیم روی نقاط دیده‌شدهٔ نمای {view_label_fa(finding.view)}؛ "
            "هیچ نقطهٔ تخمینی وارد محاسبه نشده است."
        )
    if finding.status is AssessmentStatus.CONFLICTING_EVIDENCE:
        return "مقدار هندسی به‌دلیل ناهم‌خوانی دو نما کنار گذاشته شد؛ هیچ میانگینی گرفته نشد."
    return "هیچ عددی برای این شاخص محاسبه نشد."


def build_unified_report(
    fusion: FusionReport,
    views: Mapping[ViewName, ViewReport],
    *,
    session_id: str = "",
    generated_at: Optional[str] = None,
) -> UnifiedReport:
    """Assemble the document from the fused findings and the view reports."""
    metrics: list[ReportMetric] = []
    for finding in fusion.findings:
        candidates = tuple(
            f"{view_label_fa(view)}: {metric_value_fa(value, finding.unit)}"
            for view, value in finding.candidates
        )
        metrics.append(
            ReportMetric(
                metric_id=finding.metric_id,
                name_fa=finding.name_fa,
                status=finding.status,
                value_fa=metric_value_fa(finding.value, finding.unit) if finding.assessed else "",
                view_fa=view_label_fa(finding.view) if finding.view else "",
                geometry_fa=_geometry_line(finding),
                vision_fa=_vision_lines(finding),
                confidence_fa=finding.confidence.label_fa if finding.confidence else "",
                limitations_fa=tuple(finding.limitations),
                why_fa=finding.why_not_evaluated_fa or "",
                candidates_fa=candidates,
            )
        )

    counts = fusion.counts
    accepted = [item for item in views.values() if item.state is CaptureState.ACCEPTED]
    if not accepted:
        summary_parts = ["هیچ نمایی برای ارزیابی پذیرفته نشد"]
    else:
        view_sentences = []
        for view in _VIEW_ORDER:
            view_report = views.get(view)
            sentence = (
                "دریافت نشد"
                if view_report is None
                else _STATE_SENTENCE_FA.get(view_report.state, "وضعیت آن ثبت شد")
            )
            view_sentences.append(f"نمای {view_label_fa(view.value)} {sentence}")
        summary_parts = ["، ".join(view_sentences)]
    summary_parts.append(f"{_fa_count(counts.get('ASSESSED', 0))} شاخص ارزیابی شد")
    summary = "، ".join(summary_parts) + "."

    vision_rows: list[dict] = []
    any_vision = any(getattr(item, "vision", None) is not None for item in views.values())
    for view in _VIEW_ORDER:
        report = views.get(view)
        if report is None:
            continue
        vision: Optional[VisionEvidence] = getattr(report, "vision", None)
        if vision is None:
            # The session asked for descriptions, so every view is accounted for:
            # a silent omission would read as "nothing to report" for that view.
            if any_vision:
                vision_rows.append(
                    {
                        "label_fa": view.label_fa,
                        "ran": False,
                        "status_fa": "درخواست نشد",
                        "count": 0,
                    }
                )
            continue
        vision_rows.append(
            {
                "label_fa": view.label_fa,
                "ran": vision.ran,
                "status_fa": {
                    "ok": "اجرا شد",
                    "unavailable": "اجرا نشد (مدل در دسترس نبود)",
                    "invalid_response": "پاسخ معتبر نبود و استفاده نشد",
                    "rejected": "هیچ مشاهده‌ای پذیرفته نشد",
                }.get(vision.status, "اجرا نشد"),
                "count": len(vision.observations),
            }
        )

    # A view-level sentence is written once, in its own section: a metric that
    # would repeat it points there instead.
    view_notes = {
        text
        for report_view in views.values()
        for text in tuple(getattr(report_view, "limitations", ())) + tuple(report_view.messages_fa)
    }
    metrics = [
        metric
        if metric.why_fa not in view_notes or metric.assessed
        else ReportMetric(
            metric_id=metric.metric_id,
            name_fa=metric.name_fa,
            status=metric.status,
            geometry_fa=metric.geometry_fa,
            vision_fa=metric.vision_fa,
            limitations_fa=metric.limitations_fa,
            why_fa="دلیل در بخش «وضعیت هر نما» آمده است.",
        )
        for metric in metrics
    ]

    return UnifiedReport(
        metrics=tuple(metrics),
        views=tuple(view_rows_fa(views)),
        summary_fa=summary,
        counts=dict(counts),
        conflicts=fusion.conflicts,
        limitations=tuple(fusion.limitations),
        warnings=tuple(fusion.warnings),
        vision_rows=tuple(vision_rows),
        generated_at=generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds"),
        session_id=session_id,
    )


def _metric_block(metric: ReportMetric) -> str:
    rows: list[tuple[str, str, bool]] = []
    if metric.assessed:
        rows.append(("نما", metric.view_fa or "—", False))
    rows.append(("شاهد هندسی", metric.geometry_fa, False))
    if metric.vision_fa:
        rows.append(("مشاهدهٔ تصویری", " | ".join(metric.vision_fa), False))
    else:
        rows.append(("مشاهدهٔ تصویری", "مشاهدهٔ تصویری مرتبطی ثبت نشد.", True))
    if metric.assessed:
        rows.append(("سطح اطمینان", metric.confidence_fa or "—", False))
    if metric.limitations_fa:
        # each limitation is already a full sentence: joining with «؛» would double the punctuation
        rows.append(("محدودیت", " ".join(metric.limitations_fa), True))
    if not metric.assessed:
        rows.append(("چرا ارزیابی نشد", metric.why_fa, False))
    if metric.candidates_fa:
        rows.append(("مقدار هر نما (میانگین گرفته نشد)", "؛ ".join(metric.candidates_fa), False))

    cells = []
    for label, text, muted in rows:
        klass = ' class="muted"' if muted else ""
        cells.append(f"<tr><th>{escape(label)}</th><td{klass}>{escape(text)}</td></tr>")
    body = "".join(cells)
    value = (
        f"<span class=\"value\">{escape(metric.value_fa)}</span>" if metric.assessed else ""
    )
    return (
        "<div class=\"metric\">"
        f"<div class=\"metric-head\"><b>{escape(metric.name_fa)}</b>"
        f"<span class=\"chip {'good' if metric.assessed else 'bad'}\">{escape(metric.status.label_fa)}</span>"
        f"{value}</div>"
        f"<table class=\"kv\">{body}</table>"
        "</div>"
    )


def render_unified_html_fa(
    report: UnifiedReport,
    *,
    version: str = LAB_VERSION,
) -> str:
    """Self-contained RTL HTML for browser printing (A4)."""
    numbers = iter(range(1, 40))

    def section(title: str) -> str:
        return fa_number(next(numbers), 0) + ". " + title

    view_table = "".join(
        "<tr>"
        f"<td>{escape(row['label_fa'])}</td>"
        f"<td>{escape(row['state_fa'])}</td>"
        f"<td>{escape(row['quality_fa'])}</td>"
        f"<td class=\"muted\">{escape(row['note_fa'])}</td>"
        "</tr>"
        for row in report.views
    )

    metric_blocks = "".join(_metric_block(metric) for metric in report.metrics)

    not_assessed_rows = "".join(
        "<tr>"
        f"<td>{escape(metric.name_fa)}</td>"
        f"<td>{escape(metric.status.label_fa)}</td>"
        f"<td class=\"muted\">{escape(metric.why_fa)}</td>"
        "</tr>"
        for metric in report.not_assessed
    ) or "<tr><td colspan='3'>همهٔ شاخص‌ها ارزیابی شدند.</td></tr>"

    sections: list[str] = []

    sections.append(
        "<section>"
        f"<h2>{section('کارت خلاصه')}</h2>"
        f"<div class=\"card\"><p>{escape(report.summary_fa)}</p></div>"
        "<table><tr><th>نما</th><th>وضعیت تصویر</th><th>کیفیت</th><th>توضیح</th></tr>"
        f"{view_table}</table>"
        "</section>"
    )

    sections.append(
        "<section>"
        f"<h2>{section('شاخص‌ها، شاهدها و محدودیت‌ها')}</h2>"
        f"{metric_blocks}"
        "</section>"
    )

    sections.append(
        "<section>"
        f"<h2>{section('چرا این شاخص‌ها ارزیابی نشدند')}</h2>"
        "<table><tr><th>شاخص</th><th>وضعیت</th><th>دلیل</th></tr>"
        f"{not_assessed_rows}</table>"
        "</section>"
    )

    if report.conflicts:
        items = "".join(
            f"<li>{escape(conflict.note_fa)}</li>" for conflict in report.conflicts
        )
        sections.append(
            "<section>"
            f"<h2>{section('تعارض بین نماها')}</h2>"
            f"<ul>{items}</ul>"
            "</section>"
        )

    figures = "".join(
        "<figure data-mv-figure='{key}'>"
        "<figcaption>{label} — {state}</figcaption>"
        "<div class='fig-body muted'>تصویر خام در سرور نگه داشته نشده است؛ برای دیدن تصویر و "
        "نقاط معتبر از دکمهٔ چاپ در برنامه استفاده کنید.</div>"
        "</figure>".format(key=row["view"].value, label=escape(row["label_fa"]), state=escape(row["state_fa"]))
        for row in report.views
    )
    sections.append(
        "<section>"
        f"<h2>{section('تصاویر')}</h2>"
        f"<div class=\"figures\">{figures}</div>"
        "</section>"
    )

    view_blocks = []
    for row in report.views:
        notes = row.get("notes_fa") or (row["note_fa"],)
        items = "".join(f"<li>{escape(text)}</li>" for text in notes)
        view_blocks.append(
            "<div class=\"view-note\">"
            f"<b>{escape(row['label_fa'])}</b> — {escape(row['state_fa'])}"
            f"<ul>{items}</ul>"
            "</div>"
        )
    sections.append(
        "<section>"
        f"<h2>{section('وضعیت هر نما')}</h2>"
        f"{''.join(view_blocks)}"
        "</section>"
    )

    limitations = "".join(f"<li>{escape(text)}</li>" for text in report.limitations) or "<li>—</li>"
    sections.append(
        "<section>"
        f"<h2>{section('محدودیت‌های علمی')}</h2>"
        f"<ul>{limitations}</ul>"
        "</section>"
    )

    if report.warnings:
        warnings_html = "".join(f"<li>{escape(text)}</li>" for text in report.warnings)
        sections.append(
            "<section>"
            f"<h2>{section('هشدارهای اجرایی')}</h2>"
            f"<ul>{warnings_html}</ul>"
            "</section>"
        )

    vision_html = ""
    if report.vision_rows:
        rows = "".join(
            "<tr>"
            f"<td>{escape(row['label_fa'])}</td>"
            f"<td>{escape(row['status_fa'])}</td>"
            f"<td class=\"n\">{_fa_count(row['count'])}</td>"
            "</tr>"
            for row in report.vision_rows
        )
        vision_html = (
            "<section>"
            f"<h2>{section('پیوست فنی: وضعیت توصیف تصویری')}</h2>"
            "<table><tr><th>نما</th><th>وضعیت مدل</th><th>تعداد مشاهدهٔ پذیرفته‌شده</th></tr>"
            f"{rows}</table>"
            "<p class=\"muted\">هر جمله‌ای که از مدل می‌آید توصیف است، نه اندازه‌گیری؛ هیچ عددی از آن "
            "گرفته نشده و هیچ اندازه‌گیری‌ای را تغییر نداده است.</p>"
            "</section>"
        )
        sections.append(vision_html)

    view_list_fa = "، ".join(view_label_fa(view.value) for view in _VIEW_ORDER)
    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<title>گزارش ارزیابی چندنمایی</title>
<style>
  @page {{ size: A4; margin: 14mm; }}
  body {{ font-family: "Vazirmatn","Segoe UI",Tahoma,sans-serif; line-height: 1.85; color:#111827; background:#fff; }}
  header {{ border-bottom: 2px solid #111827; padding-bottom: 10px; margin-bottom: 14px; }}
  h1 {{ font-size: 20px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; margin: 22px 0 8px; border-right: 3px solid #0ea5e9; padding-right: 8px;
        break-after: avoid; page-break-after: avoid; }}
  .card {{ border:1px solid #d1d5db; border-radius:10px; padding:10px 14px; background:#f9fafb; }}
  .card p {{ margin: 6px 0; }}
  .metric {{ border:1px solid #d1d5db; border-radius:10px; padding:9px 12px; margin:8px 0; background:#fff;
             break-inside: avoid; page-break-inside: avoid; }}
  .metric-head {{ display:flex; gap:8px; align-items:baseline; flex-wrap:wrap; margin-bottom:4px; }}
  .metric-head b {{ font-size:13.5px; }}
  .metric-head .value {{ margin-inline-start:auto; font-size:14px; font-weight:600; direction:ltr; unicode-bidi:isolate; }}
  .chip {{ font-size:11px; border:1px solid #d1d5db; border-radius:999px; padding:1px 8px; color:#374151; }}
  .chip.good {{ border-color:#86efac; background:#f0fdf4; color:#166534; }}
  .chip.bad {{ border-color:#fca5a5; background:#fef2f2; color:#991b1b; }}
  table {{ width:100%; border-collapse:collapse; font-size:12px; margin-top:6px; }}
  th, td {{ border:1px solid #d1d5db; padding:5px 7px; text-align:right; vertical-align:top; }}
  th {{ background:#f3f4f6; width:28%; }}
  table.kv th {{ font-weight:600; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  .view-note {{ border:1px solid #e5e7eb; border-radius:10px; padding:8px 12px; margin:6px 0; }}
  .view-note ul {{ margin:4px 0 0; }}
  .figures {{ display:grid; grid-template-columns:repeat(3,1fr); gap:10px; }}
  figure {{ margin:0; border:1px solid #d1d5db; border-radius:10px; padding:8px; background:#fff; }}
  figcaption {{ font-size:11.5px; color:#374151; margin-bottom:4px; }}
  .disclaimer {{ background:#fff7ed; border:1px solid #fdba74; padding:8px 12px; border-radius:8px; font-size:12px; }}
  .n {{ direction:ltr; unicode-bidi:isolate; white-space:nowrap; }}
  .muted {{ color:#6b7280; font-size:11.5px; }}
  footer {{ margin-top:22px; border-top:1px solid #d1d5db; padding-top:8px; font-size:11px; color:#6b7280; }}
</style>
</head>
<body>
<header>
  <h1>گزارش ارزیابی چندنمایی — {view_list_fa}</h1>
  <div class="muted">تاریخ و ساعت: <bdi class="n">{escape(format_datetime_fa(report.generated_at))}</bdi>
   · نسخه: <bdi class="n">{escape(version)}</bdi></div>
  <p class="disclaimer">{escape(LAB_NOTICE_FA)}</p>
</header>
{"".join(sections)}
<footer>
  این خروجی نمونهٔ پژوهشی است و ابزار تشخیص پزشکی نیست. تصویر خام در سرور ذخیره نشده است؛
  برای نگه‌داری گزارش، خودتان آن را ذخیره کنید.
</footer>
</body>
</html>
"""
