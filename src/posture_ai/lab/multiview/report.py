"""Print-ready Persian report for a three-view session.

The first screen of the report is a summary card, exactly as the mission asks:
image quality per view, how many metrics were evaluated, why the rest were not,
and a short paragraph built from the real states.

Presentation rules from phase 4a apply here too: Persian units, isolated numbers,
a readable Jalali timestamp, and no internal identifier in reader-facing text.
"""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.assessment_engine import QUALITY_LABEL_FA, UNIT_LABEL_FA
from posture_ai.lab.report_generator import format_datetime_fa

from .aggregator import STATE_LABEL_FA, MultiViewReport
from .messages import fa_number, message_for
from .views import CaptureState, MetricStatus, ViewName

__all__ = ["render_multiview_html_fa", "metric_status_label_fa", "view_rows_fa"]

STATUS_LABEL_FA = {
    MetricStatus.EVALUATED: "ارزیابی شد",
    MetricStatus.NOT_EVALUABLE: "قابل ارزیابی نیست",
    MetricStatus.LOW_CONFIDENCE: "اطمینان پایین",
    MetricStatus.INSUFFICIENT_VISIBILITY: "نقاط کافی دیده نشد",
    MetricStatus.UNSUPPORTED_VIEW: "نمای لازم موجود نیست",
    MetricStatus.PROCESSING_FAILED: "پردازش ناموفق",
}

_VIEW_ORDER = (ViewName.FRONT, ViewName.SIDE, ViewName.BACK)

#: One short line for the summary table; the actionable sentence is written once,
#: in the "retake suggestions" section, instead of being repeated in every cell.
_STATE_NOTE_FA = {
    CaptureState.ACCEPTED: "مشکلی ثبت نشد.",
    CaptureState.NEEDS_RETAKE: "این تصویر برای محاسبهٔ هندسی پذیرفته نشد.",
    CaptureState.PROCESSING_FAILED: "پردازش این تصویر انجام نشد.",
}

#: Short reason for a metric blocked by its own capture.
_STATE_REASON_FA = {
    CaptureState.NEEDS_RETAKE: "تصویر این نما نیازمند اصلاح است؛ شاخص وابسته به آن ارزیابی نشد.",
    CaptureState.PROCESSING_FAILED: "پردازش تصویر این نما ناموفق بود؛ شاخص وابسته ارزیابی نشد.",
}


def metric_status_label_fa(status: MetricStatus) -> str:
    return STATUS_LABEL_FA.get(status, "نامشخص")


def view_rows_fa(report: MultiViewReport) -> list[dict]:
    """One row per view, in the order front → side → back."""
    rows: list[dict] = []
    for view in _VIEW_ORDER:
        item = report.view(view)
        if item is None:
            rows.append(
                {
                    "view": view,
                    "label_fa": view.label_fa,
                    "state_fa": "بارگذاری نشده",
                    "quality_fa": "—",
                    "note_fa": "تصویری برای این نما دریافت نشد.",
                }
            )
            continue
        quality_fa = QUALITY_LABEL_FA[item.quality.status] if item.quality is not None else "—"
        rows.append(
            {
                "view": view,
                "label_fa": view.label_fa,
                "state_fa": STATE_LABEL_FA[item.state],
                "quality_fa": quality_fa,
                "note_fa": _STATE_NOTE_FA.get(item.state, "وضعیت این نما ثبت شد."),
            }
        )
    return rows


_PERSIAN_RANGE = ("\u0600", "\u06ff")


def _is_persian(text: str) -> bool:
    return any(_PERSIAN_RANGE[0] <= char <= _PERSIAN_RANGE[1] for char in text)


def metric_reason_fa(item, report: MultiViewReport) -> str:
    """Plain Persian for why a metric was not evaluated.

    Internal codes (``view_mismatch``, ``landmark_missing:left_hip``) never reach
    the report: they are turned into the sentence the capture already produced,
    and an unknown code falls back to a neutral sentence instead of being echoed.
    """
    reason = (item.reason or "").strip()
    if reason.startswith("view_state_"):
        view_report = report.view(item.required_view) if item.required_view else None
        if view_report is not None:
            return _STATE_REASON_FA.get(
                view_report.state,
                "تصویر این نما قابل استفاده نبود؛ شاخص وابسته به آن ارزیابی نشد.",
            )
        return "تصویر این نما قابل استفاده نبود؛ شاخص وابسته به آن ارزیابی نشد."
    if not reason:
        return "دادهٔ کافی برای این شاخص وجود ندارد."
    if _is_persian(reason):
        return reason
    return message_for(reason)


def _value_cell(metric) -> str:
    if metric.value is None:
        return "—"
    unit = UNIT_LABEL_FA.get(metric.unit, metric.unit)
    return f"<span class='n'>{escape(f'{metric.value:g}')}</span> {escape(unit)}"


def render_multiview_html_fa(
    report: MultiViewReport,
    *,
    generated_at: str | None = None,
    version: str = LAB_VERSION,
) -> str:
    """Self-contained HTML for browser printing (Persian shaping stays correct)."""
    generated_at = generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds")
    rows = view_rows_fa(report)
    evaluated = report.evaluated_metrics
    blocked = report.blocked_metrics
    coverage = report.coverage or {}

    view_table = "".join(
        "<tr>"
        f"<td>{escape(row['label_fa'])}</td>"
        f"<td>{escape(row['state_fa'])}</td>"
        f"<td>{escape(row['quality_fa'])}</td>"
        f"<td class='muted'>{escape(row['note_fa'])}</td>"
        "</tr>"
        for row in rows
    )

    evaluated_rows = "".join(
        "<tr>"
        f"<td>{escape(item.name_fa)}</td>"
        f"<td>{_value_cell(item)}</td>"
        f"<td>{escape('، '.join(view.label_fa for view in item.source_views) or '—')}</td>"
        f"<td class='muted'>{escape(' '.join(item.limitations[:1]))}</td>"
        "</tr>"
        for item in evaluated
    ) or "<tr><td colspan='4'>هیچ شاخصی ارزیابی نشد.</td></tr>"

    blocked_rows = []
    for item in blocked:
        explanation = metric_reason_fa(item, report)
        label = (
            "ارزیابی نشد"
            if (item.reason or "").startswith("view_state_")
            else metric_status_label_fa(item.status)
        )
        blocked_rows.append(
            "<tr>"
            f"<td>{escape(item.name_fa)}</td>"
            f"<td>{escape(label)}</td>"
            f"<td class='muted'>{escape(explanation)}</td>"
            "</tr>"
        )
    blocked_table = "".join(blocked_rows) or "<tr><td colspan='3'>همهٔ شاخص‌ها ارزیابی شدند.</td></tr>"

    # Section numbers stay sequential even when a section is empty.
    number = 5
    conflicts_number = None
    if report.conflicts:
        conflicts_number = number
        number += 1
    suggestions_number = number
    number += 1
    limitations_number = number

    conflicts_html = ""
    if report.conflicts:
        items = "".join(f"<li>{escape(conflict.note_fa)}</li>" for conflict in report.conflicts)
        conflicts_html = (
            f"<section><h2>{fa_number(conflicts_number, 0)}. تعارض بین نماها</h2><ul>{items}</ul></section>"
        )

    figures = "".join(
        "<figure data-mv-figure='{key}'>"
        "<figcaption>{label} — {state}</figcaption>"
        "<div class='fig-body muted'>تصویر در این نسخهٔ متنی نگه داشته نشده است؛ "
        "برای دیدن تصویر و نقاط معتبر از دکمهٔ چاپ در برنامه استفاده کنید.</div>"
        "</figure>".format(
            key=row["view"].value,
            label=escape(row["label_fa"]),
            state=escape(row["state_fa"]),
        )
        for row in rows
    )

    limitations = "".join(f"<li>{escape(text)}</li>" for text in report.limitations) or "<li>—</li>"

    suggestions: list[str] = []
    for view in _VIEW_ORDER:
        view_report = report.view(view)
        if view_report is None:
            continue
        for message in view_report.messages_fa:
            if message not in suggestions:
                suggestions.append(message)
    suggestions_html = "".join(f"<li>{escape(text)}</li>" for text in suggestions) or "<li>همهٔ تصاویر از نظر فنی قابل استفاده بودند.</li>"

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
  h2 {{ font-size: 15px; margin: 20px 0 6px; border-right: 3px solid #0ea5e9; padding-right: 8px;
        break-after: avoid; page-break-after: avoid; }}
  .card {{ border:1px solid #d1d5db; border-radius:10px; padding:10px 14px; background:#f9fafb; }}
  .card p {{ margin: 6px 0; }}
  .figures {{ display:grid; grid-template-columns:repeat(3,1fr); gap:10px; }}
  figure {{ margin:0; border:1px solid #d1d5db; border-radius:10px; padding:8px; background:#fff; }}
  figure img {{ width:100%; border-radius:6px; display:block; }}
  figure .fig-skel {{ position:relative; }}
  figure .fig-skel svg {{ position:absolute; inset:0; width:100%; height:100%; }}
  figcaption {{ font-size:11.5px; color:#374151; margin-bottom:4px; }}
  .disclaimer {{ background:#fff7ed; border:1px solid #fdba74; padding:8px 12px; border-radius:8px; font-size:12px; }}
  table {{ width:100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }}
  th, td {{ border:1px solid #d1d5db; padding:5px 7px; text-align:right; vertical-align:top; }}
  th {{ background:#f3f4f6; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  .n {{ direction:ltr; unicode-bidi:isolate; white-space:nowrap; }}
  .muted {{ color:#6b7280; font-size:11.5px; }}
  footer {{ margin-top:22px; border-top:1px solid #d1d5db; padding-top:8px; font-size:11px; color:#6b7280; }}
</style>
</head>
<body>
<header>
  <h1>گزارش ارزیابی چندنمایی — نمای جلو، جانبی، پشت</h1>
  <div class="muted">تاریخ و ساعت: <bdi class="n">{escape(format_datetime_fa(generated_at))}</bdi>
   · نسخه: <bdi class="n">{escape(version)}</bdi></div>
  <p class="disclaimer">{escape(LAB_NOTICE_FA)}</p>
</header>

<section>
  <h2>۱. کارت خلاصه</h2>
  <div class="card">
    <p>{escape(report.summary_fa)}</p>
  </div>
  <table>
    <tr><th>نما</th><th>وضعیت تصویر</th><th>کیفیت</th><th>توضیح</th></tr>
    {view_table}
  </table>
</section>

<section>
  <h2>۲. شاخص‌های ارزیابی‌شده</h2>
  <table>
    <tr><th>شاخص</th><th>مقدار</th><th>نما</th><th>محدودیت</th></tr>
    {evaluated_rows}
  </table>
</section>

<section>
  <h2>۳. شاخص‌های ارزیابی‌نشده و دلیل آن‌ها</h2>
  <table>
    <tr><th>شاخص</th><th>وضعیت</th><th>دلیل</th></tr>
    {blocked_table}
  </table>
</section>

{conflicts_html}

<section>
  <h2>۴. تصاویر و نقاط معتبر</h2>
  <div class="figures">{figures}</div>
</section>

<section>
  <h2>{fa_number(suggestions_number, 0)}. پیشنهاد اصلاح تصاویر</h2>
  <ul>{suggestions_html}</ul>
</section>

<section>
  <h2>{fa_number(limitations_number, 0)}. محدودیت‌های علمی</h2>
  <ul>{limitations}</ul>
</section>

<footer>
  این خروجی نمونهٔ پژوهشی است و ابزار تشخیص پزشکی نیست. تصویر خام در سرور ذخیره نشده است؛
  برای نگه‌داری گزارش، خودتان آن را ذخیره کنید.
</footer>
</body>
</html>
"""
