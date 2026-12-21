"""Turn an upstream posture snapshot into explicit display bands and notes.

The coach never computes a posture number and never upgrades a missing value.
Its only use of posture data is to choose optional accessories, supported
variations and a mobility micro-break — never to claim correction or treatment.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from posture_ai.lab.program.contracts import (
    MeasurementStatus,
    PostureMeasurement,
    PostureSignal,
    PostureSnapshot,
)
from posture_ai.lab.program.policy import (
    BAND_LABEL_FA,
    IS_BAND_NOTICE_FA,
    POSTURE_BANDS,
    POSTURE_METRIC_NAME_FA,
    POSTURE_METRIC_UNIT,
)
from posture_ai.lab.program.text import fa_number

MINOR_BANDS = ("minor_proxy_difference", "noticeable_proxy_difference")

#: How much weight the written change deserves. It is a statement about the *data*,
#: not about the body: one photo at a low quality cannot support the same claim as a
#: three-photo median at high quality, and the sheet has to say which one it was.
CONFIDENCE_LABEL_FA = {"high": "بالا", "medium": "متوسط", "low": "کم"}
_QUALITY_ORDER = {"q3": 3, "q2": 2, "q1": 1}
_UNSUPPORTED_REASON_FA = "این شاخص در نسخهٔ مربی پشتیبانی نمی‌شود."


@dataclass(frozen=True)
class Emphasis:
    """Optional program changes justified by a posture band."""

    prefer_supported: bool = False
    add_rear_delt: bool = False
    add_lunge: bool = False
    mobility_break: bool = False

    @property
    def active(self) -> bool:
        return self.prefer_supported or self.add_rear_delt or self.add_lunge or self.mobility_break


def classify_band(measurement_id: str, value: float) -> str:
    """Classify the magnitude into a display band (never a clinical category).

    The sign is ignored on purpose: in a 2D photo it depends on camera side and
    mirroring, so only the magnitude is displayed or used.
    """
    bands = POSTURE_BANDS.get(measurement_id)
    if bands is None:
        return "no_valid_measurement"
    magnitude = abs(float(value))
    for upper, band in bands:
        if upper is None or magnitude < upper:
            return band
    return bands[-1][1]


def signals_from_snapshot(snapshot: Optional[PostureSnapshot]) -> tuple[PostureSignal, ...]:
    if snapshot is None:
        return ()
    signals: list[PostureSignal] = []
    for measurement in snapshot.measurements:
        supported = measurement.measurement_id in POSTURE_BANDS
        band = (
            classify_band(measurement.measurement_id, measurement.value)
            if supported and measurement.is_valid and measurement.value is not None
            else "no_valid_measurement"
        )
        reason = measurement.reason if supported else _UNSUPPORTED_REASON_FA
        signals.append(
            PostureSignal(
                measurement_id=measurement.measurement_id,
                name_fa=measurement.label_fa(),
                band=band,
                band_label_fa=BAND_LABEL_FA[band],
                value=measurement.value,
                unit_label_fa=measurement.unit_label_fa(),
                reason=reason,
                used_in_program=band in MINOR_BANDS,
            )
        )
    return tuple(signals)


def signal_confidence(snapshot: Optional[PostureSnapshot], signals: tuple[PostureSignal, ...]) -> str:
    """High/medium/low, decided by the evidence the number came from.

    The rule is deliberately blunt and auditable:

    * **high** — quality q3 and every measured signal valid in this view;
    * **medium** — q2, or q3 with one unreadable signal, or no quality recorded at
      all (an older dossier that never carried the field is not treated as bad data);
    * **low** — an explicit q1, or most signals unreadable.

    It never looks at the size of the deviation: a large number from a bad photo is
    still a bad number, and a small one from a good photo is still a small change.
    """
    if snapshot is None:
        return "low"
    quality = _QUALITY_ORDER.get(str(getattr(snapshot, "quality_status", "") or ""), 0)
    valid = [signal for signal in signals if signal.band != "no_valid_measurement"]
    if not signals or not valid:
        return "low"
    share = len(valid) / len(signals)
    if quality >= 3 and share >= 1.0:
        return "high"
    if (quality == 0 or quality >= 2) and share >= 0.5:
        return "medium"
    return "low"


def emphasise_only_gently(emphasis: Emphasis, confidence: str) -> Emphasis:
    """Low confidence buys a suggestion, not a rewritten program."""
    if confidence != "low":
        return emphasis
    return Emphasis(mobility_break=emphasis.mobility_break)


def emphasis_from_signals(signals: tuple[PostureSignal, ...]) -> Emphasis:
    bands = {signal.measurement_id: signal.band for signal in signals}
    active = {metric for metric, band in bands.items() if band in MINOR_BANDS}
    return Emphasis(
        prefer_supported=bool(active & {"F03", "L02"}),
        add_rear_delt=bool(active & {"F01", "F03"}),
        add_lunge=bool(active & {"F02", "L02"}),
        mobility_break="L01" in active,
    )


def posture_notes_fa(
    snapshot: Optional[PostureSnapshot],
    signals: tuple[PostureSignal, ...],
    emphasis: Emphasis,
) -> tuple[str, ...]:
    if snapshot is None:
        return (
            "هیچ اندازه‌گیری پاسچری به برنامه داده نشد؛ برنامه فقط بر پایهٔ هدف، سطح، تجهیزات و روزهای تمرین ساخته شده است.",
            IS_BAND_NOTICE_FA,
        )

    lines: list[str] = [
        "منبع دادهٔ پاسچر: "
        f"{snapshot.source}؛ نما: {snapshot.view}؛ کیفیت عکس: {snapshot.quality_status}.",
    ]
    for signal in signals:
        if signal.band == "no_valid_measurement":
            visible_reason = signal.reason if _is_persian(signal.reason or "") else None
            reason = f" ({visible_reason})" if visible_reason else ""
            lines.append(f"{signal.name_fa}: قابل ارزیابی نبود{reason} → در ساخت برنامه استفاده نشد.")
        else:
            unit = signal.unit_label_fa
            value = signal.value if signal.value is not None else 0.0
            digits = 3 if unit == "نسبت" else 1
            lines.append(
                f"{signal.name_fa}: {fa_number(value, digits=digits)} {unit} — "
                f"باند نمایشی: {signal.band_label_fa}."
            )

    if not any(signal.band in MINOR_BANDS for signal in signals):
        lines.append("هیچ باند پراکسی خارج از محدودهٔ نوسان اندازه‌گیری نبود؛ تغییری از این بابت اعمال نشد.")

    confidence = signal_confidence(snapshot, signals)
    lines.append(
        f"اطمینان این تغییر: {CONFIDENCE_LABEL_FA[confidence]} — "
        + (
            "از کیفیت همین عکس و تعداد شاخص‌های خوانده‌شده می‌آید، نه از بزرگی عدد."
        )
    )
    if confidence == "low":
        lines.append(
            "با اطمینان کم، فقط یک پیشنهاد ملایم ثبت شد: هیچ حرکتی جایگزین نشد و تمرین اصلاحی اضافه نشد. "
            "اگر می‌خواهی این پیشنهاد جدی گرفته شود، عکس دیگری در نور بهتر و با فاصلهٔ درست بگیر."
        )

    if emphasis.prefer_supported:
        lines.append(
            "چون باند پراکسی تنه خارج از نوسان بود، نسخه‌های تکیه‌گاه‌دار در انتخاب‌ها اولویت گرفتند؛ "
            "این انتخاب برای راحتی و کاهش نیاز به تعادل است، نه اصلاح وضعیت."
        )
    if emphasis.add_rear_delt:
        lines.append(
            "یک حرکت اضافی برای پشت شانه و کشش کتف در روزهای بالاتنه گنجانده شد؛ "
            "هدف تعادل عمومی است و ادعای اصلاح وضعیت ندارد."
        )
    if emphasis.add_lunge:
        lines.append(
            "یک حرکت تک‌پا در روزهای پایین‌تنه گنجانده شد؛ هدف کار متعادل دو طرف است، نه درمان."
        )
    if emphasis.mobility_break:
        lines.append(
            "یک استراحت حرکتی کوتاه برای گردن و بالاتنه پیشنهاد شده است؛ این توصیهٔ درمانی نیست."
        )

    lines.append(IS_BAND_NOTICE_FA)
    return tuple(lines)


def _is_persian(text: str) -> bool:
    return any("\u0600" <= char <= "\u06ff" for char in text)


def measurement_from_dict(raw: dict) -> PostureMeasurement:
    """Parse one measurement object; kept here so the bridge and API share it."""
    from posture_ai.lab.program.contracts import CoachInputError

    status_value = raw.get("status")
    try:
        status = MeasurementStatus(status_value)
    except ValueError as exc:
        raise CoachInputError("measurement status must be valid or not_assessable") from exc
    return PostureMeasurement(
        measurement_id=str(raw.get("id") or raw.get("measurement_id") or ""),
        status=status,
        value=raw.get("value"),
        unit=str(raw.get("unit") or POSTURE_METRIC_UNIT.get(str(raw.get("id")), "")),
        name_fa=str(raw.get("name_fa") or ""),
        reason=raw.get("reason"),
    )


def fallback_name(measurement_id: str) -> str:
    return POSTURE_METRIC_NAME_FA.get(measurement_id, measurement_id)
