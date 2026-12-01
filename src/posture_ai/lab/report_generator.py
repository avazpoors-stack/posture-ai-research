"""Render a lab report as machine-readable JSON and as Persian Markdown."""
from __future__ import annotations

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
        "pose": None
        if report.pose is None
        else {
            "backend": report.pose.backend,
            "status": report.pose.status,
            "reason": report.pose.reason,
            "landmark_count": len(report.pose.landmarks.landmarks) if report.pose.landmarks else 0,
        },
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
            state = "معتبر" if item.is_valid else "ارزیابی نشد"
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
