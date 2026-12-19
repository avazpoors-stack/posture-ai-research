"""Render a lab report as machine-readable JSON and as Persian Markdown."""
from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from typing import Any

from posture_ai.lab import LAB_NOTICE_FA
from posture_ai.lab.assessment_engine import (
    QUALITY_LABEL_FA,
    REASON_LABEL_FA,
    UNIT_LABEL_FA,
    VIEW_LABEL_FA,
)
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

#: Model-service states are shown as plain sentences, never as internal codes.
VISION_STATUS_LABEL_FA = {
    "ok": "در دسترس",
    "not_requested": "درخواست نشد",
    "skipped": "اجرا نشد",
    "unavailable": "در دسترس نیست",
    "invalid_response": "پاسخ مدل قابل استفاده نبود",
    "rejected": "پاسخ مدل رد شد",
    "capture_unusable": "عکس برای توصیف تصویری مناسب نبود",
    "retake_required_before_vision": "پیش از توصیف تصویری باید عکس تکرار شود",
    "vision_call_failed": "فراخوانی مدل بینایی ناموفق بود",
    "ollama_unreachable": "سرویس مدل بینایی در دسترس نیست",
    "ollama_has_no_models": "مدل بینایی روی این سیستم نصب نشده است",
    "model_not_found": "مدل بینایی خواسته‌شده نصب نیست",
}

def vision_status_label_fa(status: object, reason: object = None) -> str:
    """One Persian sentence for the model's state, preferring the exact reason."""
    reason_text = str(reason or "").split(":")[0]
    for key in (str(reason or ""), reason_text, str(status or "")):
        if key and key in VISION_STATUS_LABEL_FA:
            return VISION_STATUS_LABEL_FA[key]
    return "وضعیت مدل بینایی نامشخص است"


SILHOUETTE_STATUS_LABEL_FA = {
    "ok": "انجام شد",
    "unavailable": "انجام نشد",
    "not_assessable": "قابل ارزیابی نیست",
}

#: The technical appendix is for developers; keys are still labelled in Persian.
PROVENANCE_LABEL_FA = {
    "lab_version": "نسخهٔ آزمایشگاه",
    "quality_policy_version": "نسخهٔ سیاست کیفیت",
    "pose_backend": "موتور نقاط بدن (بک‌اند)",
    "pose_status": "وضعیت استخراج نقاط",
    "vision_model": "مدل بینایی",
    "vision_status": "وضعیت مدل بینایی",
    "vision_prompt_version": "نسخهٔ پرسش مدل",
    "measurement_source": "منبع اعداد",
    "image_sha256": "هش SHA-256 تصویر",
    "image_transmitted_to_model": "تصویر به مدل ارسال شد",
    "silhouette_backend": "روش جداسازی سیلوئت",
    "silhouette_status": "وضعیت سیلوئت",
    "vision_gate": "گیت ارسال به مدل",
}

PROVENANCE_VALUE_FA = {
    "geometry_engine_only": "فقط موتور هندسه",
    "geometry_engine": "موتور هندسه",
    "not_requested": "درخواست نشد",
    "unavailable": "در دسترس نیست",
    "ok": "سالم",
    "q0_unusable": "غیرقابل استفاده",
    "q1_retake_required": "نیازمند عکس مجدد",
    "q2_acceptable": "قابل قبول",
    "q3_protocol_compliant": "منطبق با پروتکل",
    "sanitized_jpeg": "پاک‌سازی‌شده در حافظه",
    "ollama_unreachable": "سرویس مدل بینایی در دسترس نیست",
    "ollama_has_no_models": "مدل بینایی روی این سیستم نصب نشده است",
    "model_not_found": "مدل بینایی خواسته‌شده نصب نیست",
}

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")

#: Invisible isolates keep a sign on the correct side inside right-to-left text.
LRI, PDI = "\u2066", "\u2069"

GREGORIAN_DAYS_IN_MONTH = (0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)


def _num(value: float) -> str:
    """A number that cannot flip its sign inside RTL text."""
    return f"{LRI}{value}{PDI}"


def gregorian_to_jalali(year: int, month: int, day: int) -> tuple[int, int, int]:
    """Convert a Gregorian date to the Jalali calendar (arithmetic, no tables)."""
    if not 1 <= month <= 12 or not 1 <= day <= 31:
        raise ValueError("invalid gregorian date")
    gy2 = year + 1 if month > 2 else year
    days = (
        355_666
        + 365 * year
        + (gy2 + 3) // 4
        - (gy2 + 99) // 100
        + (gy2 + 399) // 400
        + day
        + GREGORIAN_DAYS_IN_MONTH[month - 1]
    )
    jy = -1595 + 33 * (days // 12_053)
    days %= 12_053
    jy += 4 * (days // 1_461)
    days %= 1_461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd


def format_datetime_fa(value: str) -> str:
    """ISO timestamp -> readable Jalali date and local time with Persian digits."""
    if not value:
        return "—"
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    if parsed.tzinfo is not None:
        parsed = parsed.astimezone()  # the operator's local clock
    jy, jm, jd = gregorian_to_jalali(parsed.year, parsed.month, parsed.day)
    text = f"{jy:04d}/{jm:02d}/{jd:02d} · {parsed.hour:02d}:{parsed.minute:02d}"
    return text.translate(_PERSIAN_DIGITS)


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
            "view_label_fa": VIEW_LABEL_FA.get(
                str(quality.details.get("view_likelihood", "not_determinable")), "قابل تعیین نیست"
            ),
            "reasons": [
                {"code": code, "label_fa": REASON_LABEL_FA.get(code, code)} for code in quality.reasons
            ],
        },
        "measurements": [
            {
                "id": item.measurement_id,
                "name_fa": item.name_fa,
                "unit": item.unit,
                "unit_label_fa": UNIT_LABEL_FA.get(item.unit, item.unit),
                "status": item.status.value,
                "value": item.value,
                "reason": item.reason,
                "reason_label_fa": REASON_LABEL_FA.get(item.reason or "", item.reason),
                "registry_id": item.registry_id,
                "registry_status": item.registry_status,
                "registry_label_fa": REGISTRY_LABEL_FA.get(item.registry_status, item.registry_status),
                "formula": item.formula,
                "limitations": list(item.limitations),
                "provenance": item.provenance.value,
            }
            for item in report.measurements
        ],
        "observations": [
            {
                "source": item.source.value,
                "source_label_fa": SOURCE_LABEL_FA.get(item.source, item.source.value),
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
            "status_label_fa": vision_status_label_fa(report.vision.status, report.vision.reason),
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
            "backend_label_fa": report.silhouette.backend.replace("_", " "),
            "status_label_fa": SILHOUETTE_STATUS_LABEL_FA.get(report.silhouette.status, "نامشخص"),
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
        "generated_at_fa": format_datetime_fa(report.generated_at),
    }


def render_markdown_fa(report: LabReport) -> str:
    quality = report.quality
    lines: list[str] = []
    lines.append("# گزارش تحلیل پاسچر — تک‌عکس، نمای روبه‌رو")
    lines.append("")
    lines.append(f"> {LAB_NOTICE_FA}")
    lines.append("")
    lines.append(f"- وضعیت: **{STATUS_LABEL_FA[report.status]}**")
    lines.append(f"- تاریخ و ساعت: {format_datetime_fa(report.generated_at)}")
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
            score = "—" if item.score is None else _num(_fmt(item.score))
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
    lines.append(f"**{QUALITY_LABEL_FA[quality.status]}**")
    lines.append("")
    lines.append("| سنجه | مقدار |")
    lines.append("|---|---|")
    lines.append(f"| وضوح لبه‌ها | {_num(_fmt(quality.sharpness))} |")
    lines.append(f"| روشنایی | {_num(_fmt(quality.brightness))} |")
    lines.append(f"| تضاد | {_num(_fmt(quality.contrast))} |")
    likelihood = str(quality.details.get("view_likelihood", "not_determinable"))
    lines.append(f"| تخمین نما | {VIEW_LABEL_FA.get(likelihood, likelihood)} |")
    lines.append("")
    if quality.reasons:
        lines.append("دلایل کاهش کیفیت:")
        for code in quality.reasons:
            lines.append(f"- {_reason_label(code)}")
        lines.append("")

    lines.append("## ۲. شاخص‌های هندسی")
    lines.append("")
    if any(item.is_valid for item in report.measurements):
        lines.append("| شناسه | شاخص | مقدار | واحد | وضعیت | منبع در رجیستری |")
        lines.append("|---|---|---|---|---|---|")
        for item in report.measurements:
            value = _num(_fmt(item.value)) if item.is_valid and item.value is not None else "—"
            state = "محاسبه شد (پراکسی غیرتشخیصی)" if item.is_valid else "ارزیابی نشد"
            registry = REGISTRY_LABEL_FA.get(item.registry_status, item.registry_status)
            unit = UNIT_LABEL_FA.get(item.unit, item.unit)
            lines.append(f"| `{item.measurement_id}` | {item.name_fa} | {value} | {unit} | {state} | {registry} |")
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
        label = PROVENANCE_LABEL_FA.get(str(key), str(key))
        lines.append(f"| {label} | `{_provenance_value_fa(str(key), value)}` |")
    lines.append("")
    lines.append("موتور هندسه تنها منبع اعداد است؛ خروجی مدل بینایی فقط توصیفی است.")
    lines.append("")
    return "\n".join(lines)


def _reason_label(code: str) -> str:
    """A reason a person can read; an unknown code is never printed raw."""
    if code in REASON_LABEL_FA:
        return REASON_LABEL_FA[code]
    return PROVENANCE_VALUE_FA.get(code, "دلیل فنی ثبت شد")


def _score_cell(score: float | None) -> str:
    if score is None:
        return "—"
    return "<span class='n'>" + escape(_fmt(score)) + "</span>"


def _provenance_value_fa(key: str, value: object) -> str:
    """Translate the appendix values that would otherwise leak internal codes."""
    if isinstance(value, bool):
        return "بله" if value else "خیر"
    text = str(value)
    return PROVENANCE_VALUE_FA.get(text, text)


def render_html_fa(report: LabReport, overlay_svg: str = "") -> str:
    """Self-contained, print-ready Persian report.

    Presentation rules learned from real printed output:

    * no internal identifier appears in a section a user reads — units, quality
      levels and model states are Persian sentences; codes stay in the JSON and
      in the clearly-marked technical appendix;
    * every number is wrapped in ``unicode-bidi: isolate`` so a minus sign keeps
      its position inside right-to-left text;
    * the date is a readable Jalali timestamp, not a raw ISO string;
    * the skeleton figure cannot be split from its heading by a page break.
    """
    quality = report.quality
    likelihood = str(quality.details.get("view_likelihood", "not_determinable"))

    rows = []
    for item in report.measurements:
        value = _fmt(item.value) if item.is_valid and item.value is not None else "—"
        status = "محاسبه شد (پراکسی غیرتشخیصی)" if item.is_valid else "ارزیابی نشد"
        unit = UNIT_LABEL_FA.get(item.unit, item.unit)
        rows.append(
            "<tr>"
            f"<td><code>{escape(item.measurement_id)}</code></td>"
            f"<td>{escape(item.name_fa)}</td>"
            f"<td><span class='n'>{escape(value)}</span></td>"
            f"<td>{escape(unit)}</td>"
            f"<td>{escape(status)}</td>"
            f"<td>{escape(REGISTRY_LABEL_FA.get(item.registry_status, 'شاخص نمایشی'))}</td>"
            "</tr>"
        )

    observations = "".join(
        f"<li><span class='src'>{escape(SOURCE_LABEL_FA.get(item.source, 'منبع نامشخص'))}</span> "
        f"{escape(item.text)}</li>"
        for item in report.observations
    )

    occlusion = report.occlusion or {}
    if occlusion:
        estimated = "، ".join(occlusion.get("estimated", [])) or "—"
        missing = "، ".join(occlusion.get("missing", [])) or "—"
        occlusion_html = (
            "<h3>۳.۲ پوشیدگی لباس و وضعیت مشاهدهٔ نقاط</h3>"
            f"<p>نقاط مشاهده‌شده: <span class='n'>{len(occlusion.get('observed', []))}</span> از ۱۱"
            f" · تخمینی: <span class='n'>{len(occlusion.get('estimated', []))}</span>"
            f" · ناموجود: <span class='n'>{len(occlusion.get('missing', []))}</span></p>"
            f"<p class='muted'>تخمینی: {escape(estimated)} · ناموجود: {escape(missing)}</p>"
            f"<p class='muted'>{escape(str(occlusion.get('note_fa', '')))}</p>"
        )
    else:
        occlusion_html = ""

    not_assessable = "".join(f"<li>{escape(item)}</li>" for item in report.not_assessable)
    limitations = "".join(f"<li>{escape(item)}</li>" for item in report.limitations)
    reasons = "".join(
        f"<li>{escape(REASON_LABEL_FA.get(code, 'دلیل ثبت‌شده'))}</li>" for code in quality.reasons
    )
    provenance = "".join(
        f"<tr><td>{escape(PROVENANCE_LABEL_FA.get(str(key), str(key)))}</td>"
        f"<td><code>{escape(_provenance_value_fa(str(key), value))}</code></td></tr>"
        for key, value in report.provenance.items()
    )
    stage_rows = "".join(
        "<tr>"
        f"<td>{escape(STAGE_LABEL_FA.get(item.stage, item.stage))}</td>"
        f"<td>{escape(STAGE_STATUS_LABEL_FA.get(item.status, item.status))}</td>"
        f"<td>{escape(CONFIDENCE_LABEL_FA.get(item.confidence or '', '—'))}</td>"
        f"<td>{_score_cell(item.score)}</td>"
        f"<td>{escape('، '.join(_reason_label(code) for code in item.reasons) or '—')}</td>"
        "</tr>"
        for item in report.stage_quality
    )
    stage_html = (
        "<section><h2>۰. وضعیت و اطمینان هر مرحله</h2>"
        "<table><tr><th>مرحله</th><th>وضعیت</th><th>اطمینان</th><th>امتیاز</th><th>دلیل</th></tr>"
        f"{stage_rows}</table><p class='muted'>امتیازها کیفیت همان مرحله‌اند، نه اعتبار بالینی.</p></section>"
        if stage_rows
        else ""
    )

    description = ""
    if report.vision is not None and report.vision.image_description:
        description = (
            "<h3>توصیف تصویری مدل</h3>"
            f"<p class='quote'>{escape(report.vision.image_description)}</p>"
        )
    rejected = ""
    if report.vision is not None and report.vision.rejected_claims:
        rejected = (
            "<p class='muted'>موارد ردشده از خروجی مدل: "
            + "، ".join(f"<code>{escape(item)}</code>" for item in report.vision.rejected_claims)
            + "</p>"
        )

    vision_note = ""
    if report.vision is not None and report.vision.status != "ok":
        code = str(report.vision.reason or "").split(":")[0]
        label = VISION_STATUS_LABEL_FA.get(code) or VISION_STATUS_LABEL_FA.get(
            report.vision.status, "وضعیت نامشخص"
        )
        vision_note = (
            "<p class='muted'>مدل بینایی: "
            f"{escape(label)} — شاخص‌های هندسی مستقل از آن اجرا شدند.</p>"
        )

    figure_html = (
        "<figure class='figure'>"
        f"<div class='overlay'>{overlay_svg}</div>"
        "<figcaption>نقاط سبز: مشاهده‌شده · نقطهٔ تخمینی رسم نمی‌شود (فقط در بلوک پوشیدگی نام برده می‌شود)</figcaption>"
        "</figure>"
        if overlay_svg
        else ""
    )

    silhouette_html = ""
    if report.silhouette is not None:
        silhouette = report.silhouette
        if silhouette.available:
            silhouette_html = (
                "<h3>۳.۱ سیلوئت بدن (نمایشی)</h3><table>"
                "<tr><th>پوشش</th><th>عرض شانه/ارتفاع</th><th>عرض لگن/ارتفاع</th><th>تقارن</th><th>انحراف مرکز</th></tr>"
                f"<tr><td><span class='n'>{escape(_fmt(silhouette.coverage or 0))}</span></td>"
                f"<td><span class='n'>{escape(_fmt(silhouette.shoulder_width_ratio or 0))}</span></td>"
                f"<td><span class='n'>{escape(_fmt(silhouette.hip_width_ratio or 0))}</span></td>"
                f"<td><span class='n'>{escape(_fmt(silhouette.symmetry_score or 0))}</span></td>"
                f"<td><span class='n'>{escape(_fmt(silhouette.centroid_offset_ratio or 0))}</span></td></tr>"
                "</table><p class='muted'>محاسبه‌شده از ماسک بدن، نه از مکان آناتومیک استخوان.</p>"
            )
        else:
            silhouette_html = (
                "<h3>۳.۱ سیلوئت بدن</h3><p class='muted'>سیلوئت قابل استفاده نبود: "
                f"{escape(SILHOUETTE_STATUS_LABEL_FA.get(str(silhouette.status), 'نامشخص'))}</p>"
            )
    body_section = (
        f"<section><h2>۳. سیلوئت و پوشیدگی بدن</h2>{silhouette_html}{occlusion_html}</section>"
        if (silhouette_html or occlusion_html)
        else ""
    )

    return f"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<title>گزارش تحلیل پاسچر</title>
<style>
  @page {{ size: A4; margin: 14mm; }}
  body {{ font-family: "Vazirmatn","Segoe UI",Tahoma,sans-serif; line-height: 1.85; color:#111827; background:#fff; }}
  header {{ border-bottom: 2px solid #111827; padding-bottom: 10px; margin-bottom: 16px; }}
  h1 {{ font-size: 20px; margin: 0 0 6px; }}
  h2 {{ font-size: 15px; margin: 20px 0 6px; border-right: 3px solid #0ea5e9; padding-right: 8px; break-after: avoid; page-break-after: avoid; }}
  h3 {{ font-size: 13px; margin: 12px 0 4px; color:#374151; break-after: avoid; page-break-after: avoid; }}
  .disclaimer {{ background:#fff7ed; border:1px solid #fdba74; padding:8px 12px; border-radius:8px; font-size:12px; }}
  table {{ width:100%; border-collapse: collapse; font-size: 12px; margin-top: 6px; }}
  th, td {{ border:1px solid #d1d5db; padding:5px 7px; text-align:right; vertical-align:top; }}
  th {{ background:#f3f4f6; }}
  tr {{ break-inside: avoid; page-break-inside: avoid; }}
  code {{ background:#f3f4f6; padding:0 4px; border-radius:4px; font-size:11px; }}
  .n {{ direction:ltr; unicode-bidi:isolate; white-space:nowrap; }}
  .muted {{ color:#6b7280; font-size:12px; }}
  .quote {{ background:#f9fafb; border-right:3px solid #9ca3af; padding:6px 10px; }}
  .src {{ color:#0ea5e9; font-size:11px; }}
  .meta {{ display:flex; gap:18px; flex-wrap:wrap; font-size:12px; color:#374151; }}
  .figure {{ margin: 6px 0 10px; break-inside: avoid; page-break-inside: avoid; }}
  .overlay {{ max-width: 210px; }}
  .overlay svg {{ width: 100%; height: auto; display: block; }}
  figcaption {{ font-size: 11px; color:#6b7280; }}
  footer {{ margin-top:22px; border-top:1px solid #d1d5db; padding-top:8px; font-size:11px; color:#6b7280; }}
  @media print {{ .no-print {{ display:none; }} }}
</style>
</head>
<body>
<header>
  <h1>گزارش تحلیل پاسچر — تک‌عکس، نمای روبه‌رو</h1>
  <div class="meta">
    <span>وضعیت: <b>{escape(STATUS_LABEL_FA[report.status])}</b></span>
    <span>تاریخ و ساعت: <bdi class="n">{escape(format_datetime_fa(report.generated_at))}</bdi></span>
    <span>تصویر: <span class="n">{escape(str(report.image_meta.get('width')))}×{escape(str(report.image_meta.get('height')))}</span> — ذخیره نشد</span>
  </div>
  <p class="disclaimer">{escape(LAB_NOTICE_FA)}</p>
  {vision_note}
</header>

{stage_html}

<section>
<h2>۱. کیفیت تصویر</h2>
<p>سطح کیفیت: <b>{escape(QUALITY_LABEL_FA[quality.status])}</b></p>
<table>
  <tr><th>وضوح</th><th>روشنایی</th><th>تضاد</th><th>تخمین نما</th></tr>
  <tr><td><span class="n">{escape(_fmt(quality.sharpness))}</span></td>
      <td><span class="n">{escape(_fmt(quality.brightness))}</span></td>
      <td><span class="n">{escape(_fmt(quality.contrast))}</span></td>
      <td>{escape(VIEW_LABEL_FA.get(likelihood, 'قابل تعیین نیست'))}</td></tr>
</table>
{('<h3>دلایل کاهش کیفیت</h3><ul>' + reasons + '</ul>') if reasons else '<p class="muted">دلیلی برای کاهش کیفیت ثبت نشد.</p>'}
</section>

<section>
<h2>۲. نقاط بدن و شاخص‌های هندسی</h2>
{figure_html}
<table>
  <tr><th>شناسه</th><th>شاخص</th><th>مقدار</th><th>واحد</th><th>وضعیت</th><th>منبع در رجیستری</th></tr>
  {''.join(rows) if rows else '<tr><td colspan="6">شاخصی محاسبه نشد.</td></tr>'}
</table>
<p class="muted">همهٔ اعداد از موتور هندسه می‌آیند؛ مدل بینایی هیچ عددی تولید نمی‌کند.</p>
</section>

{body_section}

<section>
<h2>۴. مشاهدات</h2>
{('<ul>' + observations + '</ul>') if observations else '<p class="muted">مشاهده‌ای ثبت نشد.</p>'}
{description}
{rejected}
</section>

<section>
<h2>۵. موارد غیرقابل ارزیابی</h2>
<ul>{not_assessable}</ul>
</section>

<section>
<h2>۶. محدودیت‌ها</h2>
<ul>{limitations}</ul>
</section>

<section>
<h2>۷. پیوست فنی (برای توسعه‌دهنده)</h2>
<p class="muted">این پیوست برای پیگیری اجرا است و برای خواندن نتیجه لازم نیست.</p>
<table>{provenance}</table>
</section>

<footer>
  این خروجی نمونهٔ پژوهشی است؛ ابزار پزشکی نیست. تصویر خام در سرور ذخیره نشده و تنها هش SHA-256 آن برای ردیابی نگه داشته می‌شود.
</footer>
</body>
</html>
"""
