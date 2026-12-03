"""Render a lab report as machine-readable JSON and as Persian Markdown."""
from __future__ import annotations

from html import escape
from typing import Any

from posture_ai.lab import LAB_NOTICE_FA
from posture_ai.lab.assessment_engine import QUALITY_LABEL_FA, REASON_LABEL_FA, VIEW_LABEL_FA
from posture_ai.lab.contracts import LabReport, LabStatus, ObservationSource

STATUS_LABEL_FA = {
    LabStatus.COMPLETED_GEOMETRY_ONLY: "تحلیل هندسی انجام شد (مدل بینایی در دسترس نبود)",
    LabStatus.COMPLETED_WITH_VISION: "تحلیل هندسی و توصیف تصویری انجام شد",
    LabStatus.RETAKE_REQUIRED: "نیازمند عکس مجدد؛ اندازه‌گیری انجام نشد",
    LabStatus.NOT_ASSESSABLE: "غیرقابل ارزیابی",
}

SOURCE_LABEL_FA = {
    ObservationSource.VISION_MODEL: "مدل بینایی (توصیفی، بدون عدد)",
    ObservationSource.GEOMETRY_ENGINE: "موتور هندسه",
    ObservationSource.PROTOCOL: "پروتکل عکس‌برداری",
}

STAGE_LABEL_FA = {
    "image": "کیفیت تصویر",
    "pose": "نقاط بدن",
    "geometry": "شاخص‌های هندسی",
    "silhouette": "سیلوئت",
    "vision": "مدل بینایی",
}

STAGE_STATUS_LABEL_FA = {
    "ok": "سالم",
    "degraded": "با محدودیت",
    "blocked": "مسدود",
    "skipped": "اجرا نشد",
}

CONFIDENCE_LABEL_FA = {"high": "بالا", "medium": "متوسط", "low": "پایین"}

REGISTRY_LABEL_FA = {
    "candidate_proxy_display_only": "پراکسی نامزد (فقط نمایشی، غیرفعال در رجیستری)",
    "not_registered_display_only": "شاخص نمایشی ثبت‌نشده",
}


def _fmt(value: float) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return text if text else "0"


def report_to_dict(report: LabReport) -> dict[str, Any]:
    quality = report.quality
    return {
        "version": report.version,
        "generated_at": report.generated_at,
        "status": report.status.value,
        "status_label_fa": STATUS_LABEL_FA[report.status],
        "disclaimer_fa": LAB_NOTICE_FA,
        "image": dict(report.image_meta),
        "quality": {
            "status": quality.status.value,
            "label_fa": QUALITY_LABEL_FA[quality.status],
            "width": quality.width,
            "height": quality.height,
            "sharpness": quality.sharpness,
            "brightness": quality.brightness,
            "contrast": quality.contrast,
            "view_likelihood": quality.details.get("view_likelihood", "not_determinable"),
            "reasons": [
                {"code": code, "label_fa": REASON_LABEL_FA.get(code, code)} for code in quality.reasons
            ],
        },
        "measurements": [
            {
                "id": item.measurement_id,
                "name_fa": item.name_fa,
                "unit": item.unit,
                "status": item.status.value,
                "value": item.value,
                "reason": item.reason,
                "reason_label_fa": REASON_LABEL_FA.get(item.reason or "", item.reason),
                "registry_id": item.registry_id,
                "registry_status": item.registry_status,
                "formula": item.formula,
                "limitations": list(item.limitations),
                "provenance": item.provenance.value,
            }
            for item in report.measurements
        ],
        "observations": [
            {
                "source": item.source.value,
                "region": item.region,
                "text": item.text,
                "confidence": item.confidence,
            }
            for item in report.observations
        ],
        "occlusion": dict(report.occlusion),
        "not_assessable": list(report.not_assessable),
        "limitations": list(report.limitations),
        "vision": None
        if report.vision is None
        else {
            "model": report.vision.model,
            "status": report.vision.status,
            "reason": report.vision.reason,
            "image_description": report.vision.image_description,
            "not_visible": list(report.vision.not_visible),
            "capture_issues": list(report.vision.capture_issues),
            "rejected_claims": list(report.vision.rejected_claims),
        },
        "silhouette": None
        if report.silhouette is None
        else {
            "status": report.silhouette.status,
            "reason": report.silhouette.reason,
            "backend": report.silhouette.backend,
            "coverage": report.silhouette.coverage,
            "bbox": list(report.silhouette.bbox) if report.silhouette.bbox else None,
            "shoulder_width_ratio": report.silhouette.shoulder_width_ratio,
            "hip_width_ratio": report.silhouette.hip_width_ratio,
            "symmetry_score": report.silhouette.symmetry_score,
            "centroid_offset_ratio": report.silhouette.centroid_offset_ratio,
            "fill_ratio": report.silhouette.fill_ratio,
            "band_profile": list(report.silhouette.band_profile),
        },
        "pose": None
        if report.pose is None
        else {
            "backend": report.pose.backend,
            "status": report.pose.status,
            "reason": report.pose.reason,
            "landmark_count": len(report.pose.landmarks.landmarks) if report.pose.landmarks else 0,
        },
        "stage_quality": [
            {
                "stage": item.stage,
                "label_fa": STAGE_LABEL_FA.get(item.stage, item.stage),
                "status": item.status,
                "status_label_fa": STAGE_STATUS_LABEL_FA.get(item.status, item.status),
                "confidence": item.confidence,
                "confidence_label_fa": CONFIDENCE_LABEL_FA.get(item.confidence or "", None),
                "score": item.score,
                "reasons": list(item.reasons),
                "details": dict(item.details),
            }
            for item in report.stage_quality
        ],
        "provenance": dict(report.provenance),
    }


def render_markdown_fa(report: LabReport) -> str:
    quality = report.quality
    lines: list[str] = []
    lines.append("# گزارش تحلیل پاسچر — تک‌عکس، نمای روبه‌رو")
    lines.append("")
    lines.append(f"> {LAB_NOTICE_FA}")
    lines.append("")
    lines.append(f"- وضعیت: **{STATUS_LABEL_FA[report.status]}**")
    lines.append(f"- نسخه: `{report.version}` — {report.generated_at}")
    lines.append(f"- تصویر: {report.image_meta.get('width')}×{report.image_meta.get('height')} "
                 f"({report.image_meta.get('format')}) — ذخیره نشد")
    lines.append("")

    if report.stage_quality:
        lines.append("## ۰. وضعیت و اطمینان هر مرحله")
        lines.append("")
        lines.append("| مرحله | وضعیت | اطمینان | امتیاز | دلیل |")
        lines.append("|---|---|---|---|---|")
        for item in report.stage_quality:
            confidence = CONFIDENCE_LABEL_FA.get(item.confidence or "", "—")
            score = "—" if item.score is None else _fmt(item.score)
            reason = "، ".join(REASON_LABEL_FA.get(code, code) for code in item.reasons) or "—"
            lines.append(
                f"| {STAGE_LABEL_FA.get(item.stage, item.stage)} | "
                f"{STAGE_STATUS_LABEL_FA.get(item.status, item.status)} | {confidence} | {score} | {reason} |"
            )
        lines.append("")
        lines.append("امتیازها شاخص کیفیت همان مرحله‌اند و اعتبار بالینی نیستند.")
        lines.append("")

    lines.append("## ۱. کیفیت تصویر")
    lines.append("")
    lines.append(f"**{QUALITY_LABEL_FA[quality.status]}** (`{quality.status.value}`)")
    lines.append("")
    lines.append("| سنجه | مقدار |")
    lines.append("|---|---|")
    lines.append(f"| وضوح لبه‌ها | {_fmt(quality.sharpness)} |")
    lines.append(f"| روشنایی | {_fmt(quality.brightness)} |")
    lines.append(f"| تضاد | {_fmt(quality.contrast)} |")
    likelihood = str(quality.details.get("view_likelihood", "not_determinable"))
    lines.append(f"| تخمین نما | {VIEW_LABEL_FA.get(likelihood, likelihood)} |")
    lines.append("")
    if quality.reasons:
        lines.append("دلایل کاهش کیفیت:")
        for code in quality.reasons:
            lines.append(f"- {REASON_LABEL_FA.get(code, code)} (`{code}`)")
        lines.append("")

    lines.append("## ۲. شاخص‌های هندسی")
    lines.append("")
    if any(item.is_valid for item in report.measurements):
        lines.append("| شناسه | شاخص | مقدار | واحد | وضعیت | منبع در رجیستری |")
        lines.append("|---|---|---|---|---|---|")
        for item in report.measurements:
            value = _fmt(item.value) if item.is_valid and item.value is not None else "—"
            state = "محاسبه شد (پراکسی غیرتشخیصی)" if item.is_valid else "ارزیابی نشد"
            registry = REGISTRY_LABEL_FA.get(item.registry_status, item.registry_status)
            lines.append(f"| `{item.measurement_id}` | {item.name_fa} | {value} | {item.unit} | {state} | {registry} |")
    else:
        lines.append("هیچ شاخص هندسی معتبری تولید نشد؛ دلیل در بخش موارد ارزیابی‌نشده آمده است.")
    lines.append("")
    lines.append("محدودیت‌های شاخص‌ها:")
    for item in report.measurements:
        if item.limitations:
            lines.append(f"- **{item.measurement_id}**: " + " ".join(item.limitations))
    lines.append("")

    lines.append("## ۳. مشاهدات")
    lines.append("")
    if report.observations:
        for source, label in SOURCE_LABEL_FA.items():
            items = [item for item in report.observations if item.source is source]
            if not items:
                continue
            lines.append(f"**{label}**")
            lines.append("")
            for item in items:
                lines.append(f"- {item.text}")
            lines.append("")
    else:
        lines.append("مشاهده‌ای ثبت نشد.")
        lines.append("")

    if report.vision is not None and report.vision.image_description:
        lines.append("توصیف تصویری مدل:")
        lines.append("")
        lines.append(f"> {report.vision.image_description}")
        lines.append("")
    if report.vision is not None and report.vision.rejected_claims:
        lines.append("موارد ردشده از خروجی مدل: " + "، ".join(f"`{item}`" for item in report.vision.rejected_claims))
        lines.append("")

    if report.silhouette is not None:
        silhouette = report.silhouette
        lines.append("## ۳.۱ سیلوئت بدن (نمایشی)")
        lines.append("")
        if silhouette.available:
            lines.append("| سنجه | مقدار |")
            lines.append("|---|---|")
            lines.append(f"| پوشش بدن در کادر | {_fmt(silhouette.coverage or 0)} |")
            lines.append(f"| عرض شانه / ارتفاع بدن | {_fmt(silhouette.shoulder_width_ratio or 0)} |")
            lines.append(f"| عرض لگن / ارتفاع بدن | {_fmt(silhouette.hip_width_ratio or 0)} |")
            lines.append(f"| امتیاز تقارن | {_fmt(silhouette.symmetry_score or 0)} |")
            lines.append(f"| انحراف مرکز از محور کادر | {_fmt(silhouette.centroid_offset_ratio or 0)} |")
            lines.append("")
        else:
            from posture_ai.lab.silhouette_engine import REASON_FA as SILHOUETTE_REASON_FA

            reason = SILHOUETTE_REASON_FA.get(silhouette.reason or "", silhouette.reason or "نامشخص")
            lines.append(f"سیلوئت قابل استفاده نبود: {reason} (`{silhouette.reason}`)")
            lines.append("")
        lines.append("این سنجه‌ها از ماسک بدن محاسبه شده‌اند، نه از مکان آناتومیک استخوان؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شوند.")
        lines.append("")

    occlusion = report.occlusion or {}
    if occlusion:
        lines.append("## ۳.۲ پوشیدگی لباس و وضعیت مشاهدهٔ نقاط")
        lines.append("")
        lines.append(
            f"- نقاط مشاهده‌شده: {len(occlusion.get('observed', []))} از ۱۱"
            f" · تخمینی: {len(occlusion.get('estimated', []))}"
            f" · ناموجود: {len(occlusion.get('missing', []))}"
        )
        if occlusion.get("estimated"):
            lines.append("- تخمینی: " + "، ".join(occlusion["estimated"]))
        if occlusion.get("missing"):
            lines.append("- ناموجود: " + "، ".join(occlusion["missing"]))
        lines.append(f"- {occlusion.get('note_fa', '')}")
        lines.append("")

    lines.append("## ۴. موارد غیرقابل ارزیابی")
    lines.append("")
    for item in report.not_assessable:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## ۵. محدودیت‌ها")
    lines.append("")
    for item in report.limitations:
        lines.append(f"- {item}")
    lines.append("")

    lines.append("## ۶. ردیابی فنی")
    lines.append("")
    lines.append("| کلید | مقدار |")
    lines.append("|---|---|")
    for key, value in report.provenance.items():
        lines.append(f"| `{key}` | `{value}` |")
    lines.append("")
    lines.append("موتور هندسه تنها منبع اعداد است؛ خروجی مدل بینایی فقط توصیفی است.")
    lines.append("")
    return "\n".join(lines)


def render_html_fa(report: LabReport, overlay_svg: str = "") -> str:
    """Self-contained, print-ready report.

    PDF is produced by the browser's print engine (``window.print()`` or
    "Save as PDF"): Persian shaping and RTL layout stay correct and no extra
    dependency is added to the project.
    """
    quality = report.quality
    likelihood = str(quality.details.get("view_likelihood", "not_determinable"))
    rows = []
    for item in report.measurements:
        value = _fmt(item.value) if item.is_valid and item.value is not None else "—"
        status = "محاسبه شد (پراکسی غیرتشخیصی)" if item.is_valid else "ارزیابی نشد"
        rows.append(
            "<tr>"
            f"<td><code>{escape(item.measurement_id)}</code></td>"
            f"<td>{escape(item.name_fa)}</td>"
            f"<td>{escape(value)}</td>"
            f"<td>{escape(item.unit)}</td>"
            f"<td>{escape(status)}</td>"
            f"<td>{escape(REGISTRY_LABEL_FA.get(item.registry_status, item.registry_status))}</td>"
            "</tr>"
        )
    observations = "".join(
        f"<li><span class='src'>{escape(SOURCE_LABEL_FA.get(item.source, item.source.value))}</span> "
        f"{escape(item.text)}</li>"
        for item in report.observations
    )
    occlusion = report.occlusion or {}
    if occlusion:
        estimated = "، ".join(occlusion.get("estimated", [])) or "—"
        missing = "، ".join(occlusion.get("missing", [])) or "—"
        occlusion_html = (
            "<h2>۳.۲ پوشیدگی لباس و وضعیت مشاهدهٔ نقاط</h2>"
            f"<p>نقاط مشاهده‌شده: {len(occlusion.get('observed', []))} از ۱۱"
            f" · تخمینی: {len(occlusion.get('estimated', []))}"
            f" · ناموجود: {len(occlusion.get('missing', []))}</p>"
            f"<p class='muted'>تخمینی: {escape(estimated)} · ناموجود: {escape(missing)}</p>"
            f"<p class='muted'>{escape(str(occlusion.get('note_fa', '')))}</p>"
        )
    else:
        occlusion_html = ""
    not_assessable = "".join(f"<li>{escape(item)}</li>" for item in report.not_assessable)
    limitations = "".join(f"<li>{escape(item)}</li>" for item in report.limitations)
    reasons = "".join(
        f"<li>{escape(REASON_LABEL_FA.get(code, code))} <code>{escape(code)}</code></li>"
        for code in quality.reasons
    )
    provenance = "".join(
        f"<tr><td><code>{escape(str(key))}</code></td><td>{escape(str(value))}</td></tr>"
        for key, value in report.provenance.items()
    )
    description = ""
    if report.vision is not None and report.vision.image_description:
        description = f"<h3>توصیف تصویری مدل</h3><p class='quote'>{escape(report.vision.image_description)}</p>"
    stage_rows = "".join(
        "<tr>"
        f"<td>{escape(STAGE_LABEL_FA.get(item.stage, item.stage))}</td>"
        f"<td>{escape(STAGE_STATUS_LABEL_FA.get(item.status, item.status))}</td>"
        f"<td>{escape(CONFIDENCE_LABEL_FA.get(item.confidence or '', '—'))}</td>"
        f"<td>{'—' if item.score is None else _fmt(item.score)}</td>"
        f"<td>{escape('، '.join(REASON_LABEL_FA.get(code, code) for code in item.reasons) or '—')}</td>"
        "</tr>"
        for item in report.stage_quality
    )
    stage_html = (
        "<h2>۰. وضعیت و اطمینان هر مرحله</h2>"
        "<table><tr><th>مرحله</th><th>وضعیت</th><th>اطمینان</th><th>امتیاز</th><th>دلیل</th></tr>"
        f"{stage_rows}</table><p class='muted'>امتیازها کیفیت همان مرحله‌اند، نه اعتبار بالینی.</p>"
        if stage_rows
        else ""
    )

    silhouette_html = ""
    if report.silhouette is not None:
        silhouette = report.silhouette
        if silhouette.available:
            silhouette_html = (
                "<h2>۳.۱ سیلوئت بدن (نمایشی)</h2><table>"
                "<tr><th>پوشش</th><th>عرض شانه/ارتفاع</th><th>عرض لگن/ارتفاع</th><th>تقارن</th><th>انحراف مرکز</th></tr>"
                f"<tr><td>{_fmt(silhouette.coverage or 0)}</td><td>{_fmt(silhouette.shoulder_width_ratio or 0)}</td>"
                f"<td>{_fmt(silhouette.hip_width_ratio or 0)}</td><td>{_fmt(silhouette.symmetry_score or 0)}</td>"
                f"<td>{_fmt(silhouette.centroid_offset_ratio or 0)}</td></tr></table>"
                "<p class='muted'>محاسبه‌شده از ماسک بدن، نه از مکان آناتومیک استخوان.</p>"
            )
        else:
            silhouette_html = (
                "<h2>۳.۱ سیلوئت بدن</h2><p class='muted'>سیلوئت قابل استفاده نبود: "
                f"<code>{escape(str(silhouette.reason))}</code></p>"
            )
    rejected = ""
    if report.vision is not None and report.vision.rejected_claims:
        rejected = (
            "<p class='muted'>موارد ردشده از خروجی مدل: "
            + "، ".join(f"<code>{escape(item)}</code>" for item in report.vision.rejected_claims)
            + "</p>"
        )

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<title>گزارش تحلیل پاسچر — {escape(report.version)}</title>
<style>
  @page {{ size: A4; margin: 14mm; }}
  body {{ font-family: "Vazirmatn","Segoe UI",Tahoma,sans-serif; line-height: 1.85; color:#111827; background:#fff; }}
  header {{ border-bottom: 2px solid #111827; padding-bottom: 10px; margin-bottom: 16px; }}
  h1 {{ font-size: 20px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; margin: 20px 0 6px; border-right: 3px solid #0ea5e9; padding-right: 8px; }}
  h3 {{ font-size: 13px; margin: 12px 0 4px; color:#374151; }}
  .disclaimer {{ background:#fff7ed; border:1px solid #fdba74; padding:8px 12px; border-radius:8px; font-size:12px; }}
  table {{ width:100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }}
  th, td {{ border:1px solid #d1d5db; padding:5px 7px; text-align:right; vertical-align:top; }}
  th {{ background:#f3f4f6; }}
  code {{ background:#f3f4f6; padding:0 4px; border-radius:4px; font-size:11px; }}
  .muted {{ color:#6b7280; font-size:12px; }}
  .quote {{ background:#f9fafb; border-right:3px solid #9ca3af; padding:6px 10px; }}
  .src {{ color:#0ea5e9; font-size:11px; }}
  .meta {{ display:flex; gap:18px; flex-wrap:wrap; font-size:12px; color:#374151; }}
  .overlay {{ max-width:220px; }}
  footer {{ margin-top:22px; border-top:1px solid #d1d5db; padding-top:8px; font-size:11px; color:#6b7280; }}
  @media print {{ .no-print {{ display:none; }} }}
</style>
</head>
<body>
<header>
  <h1>گزارش تحلیل پاسچر — تک‌عکس، نمای روبه‌رو</h1>
  <div class="meta">
    <span>وضعیت: <b>{escape(STATUS_LABEL_FA[report.status])}</b></span>
    <span>نسخه: <code>{escape(report.version)}</code></span>
    <span>زمان: {escape(report.generated_at)}</span>
    <span>تصویر: {escape(str(report.image_meta.get('width')))}×{escape(str(report.image_meta.get('height')))} — ذخیره نشد</span>
  </div>
  <p class="disclaimer">{escape(LAB_NOTICE_FA)}</p>
</header>

{stage_html}

<h2>۱. کیفیت تصویر</h2>
<p>سطح کیفیت: <b>{escape(QUALITY_LABEL_FA[quality.status])}</b> <code>{escape(quality.status.value)}</code></p>
<table>
  <tr><th>وضوح</th><th>روشنایی</th><th>تضاد</th><th>تخمین نما</th></tr>
  <tr><td>{_fmt(quality.sharpness)}</td><td>{_fmt(quality.brightness)}</td><td>{_fmt(quality.contrast)}</td>
      <td>{escape(str(VIEW_LABEL_FA.get(likelihood, likelihood)))}</td></tr>
</table>
{('<h3>دلایل کاهش کیفیت</h3><ul>' + reasons + '</ul>') if reasons else '<p class="muted">دلیلی برای کاهش کیفیت ثبت نشد.</p>'}

<h2>۲. نقاط بدن و شاخص‌های هندسی</h2>
{("<div class='overlay'>" + overlay_svg + "</div>") if overlay_svg else ""}
<table>
  <tr><th>شناسه</th><th>شاخص</th><th>مقدار</th><th>واحد</th><th>وضعیت</th><th>منبع در رجیستری</th></tr>
  {''.join(rows) if rows else '<tr><td colspan="6">شاخصی محاسبه نشد.</td></tr>'}
</table>
<p class="muted">همهٔ اعداد از موتور هندسه می‌آیند؛ مدل بینایی هیچ عددی تولید نمی‌کند.</p>

<h2>۳. مشاهدات</h2>
{('<ul>' + observations + '</ul>') if observations else '<p class="muted">مشاهده‌ای ثبت نشد.</p>'}
{description}
{rejected}

{silhouette_html}

{occlusion_html}
<h2>۴. موارد غیرقابل ارزیابی</h2>
<ul>{not_assessable}</ul>

<h2>۵. محدودیت‌ها و ردیابی فنی</h2>
<ul>{limitations}</ul>
<table>{provenance}</table>

<footer>
  این خروجی نمونهٔ پژوهشی است؛ ابزار پزشکی نیست. تصویر خام در سرور ذخیره نشده و تنها هش SHA-256 آن برای ردیابی نگه داشته می‌شود.
</footer>
</body>
</html>
"""
