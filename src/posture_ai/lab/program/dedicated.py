"""تحلیل اختصاصی سه ناهنجاری پرتکرار: کیفوز، زانوی ضربدری، افتادگی شانه.

ایده: کاربر انتظار دارد برای این سه مورد «تحلیل» ببیند. تحلیل درست یعنی
سه چیز روشن باشد:

1. **چه چیزی واقعاً اندازه‌گیری شد** — و با چه پراکسی‌ای؛
2. **چه چیزی اندازه‌گیری نشد** — با دلیل فنی صریح، نه سکوت؛
3. **قدم بعدی چیست** — تمرین متعادل‌کننده یا ارزیابی حرفه‌ای.

آنچه این ماژول انجام نمی‌دهد: تشخیص بیماری، رتبه‌بندی شدت بالینی، یا ساختن
عدد از هوا. کیفوز زاویهٔ ستون فقرات است و از عکس دوبعدی سنجیده نمی‌شود
(همان چیزی که کاتالوگ آزمایشگاه هم صریح می‌گوید: K01/K06 قابل ارزیابی
نیستند). زانوی ضربدری هم به شاخص زانو/مچ نیاز دارد که در این نسخه محاسبه
نمی‌شود. پس این دو، «تحلیل اختصاصی» با پاسخ صادقانه می‌گیرند، نه عدد ساختگی.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from posture_ai.lab.program.contracts import PostureSnapshot
from posture_ai.lab.program.posture import classify_band
from posture_ai.lab.program.policy import BAND_LABEL_FA
from posture_ai.lab.program.text import fa_number

__all__ = [
    "DedicatedFinding",
    "PATTERN_LABELS_FA",
    "analyze_dedicated",
    "dedicated_notes_fa",
]

PATTERN_LABELS_FA = {
    "kyphosis": "کیفوز (قوز پشتی)",
    "knee_valgus": "زانوی ضربدری",
    "shoulder_drop": "افتادگی شانه",
}

#: دلیل فنیِ «اندازه‌گیری نشد» — کوتاه، صادق، بدون وعدهٔ تشخیص.
_KYPHOSIS_REASON_FA = (
    "کیفوز یک زاویهٔ ستون فقرات است؛ از یک عکس دوبعدی سنجیده نمی‌شود. "
    "آنچه در نمای جانبی داریم افست افقی سر و شانه است (شاخص نمایشی)، نه انحنای مهره‌ها."
)
_KNEE_REASON_FA = (
    "زانوی ضربدری به فاصلهٔ زانوها نسبت به مچ‌ها در حالت ایستادهٔ کنترل‌شده نیاز دارد. "
    "این نسخه شاخص زانو را محاسبه نمی‌کند، پس هیچ عددی برای آن نمی‌سازیم."
)
_SPECIALIST_ACTION_FA = (
    "قدم درست، ارزیابی حضوری توسط فیزیوتراپیست یا متخصص است؛ برنامهٔ تمرینی "
    "جای آن ارزیابی را نمی‌گیرد."
)
_TRAINING_ACTION_FA = (
    "در برنامه، کار متعادل دو طرف و تقویت پشت شانه در حد تعادل عمومی گنجانده می‌شود؛ "
    "این کار ادعای اصلاح وضعیت ندارد."
)


@dataclass(frozen=True)
class DedicatedFinding:
    """یک کارت تحلیل اختصاصی."""

    pattern: str
    label_fa: str
    #: ``proxy`` یعنی پراکسی اندازه‌گیری شد؛ ``not_measurable`` یعنی صادقانه نه.
    status: str
    detail_fa: str
    action_fa: str
    value_text_fa: str = ""

    @property
    def measured(self) -> bool:
        return self.status == "proxy"

    def as_dict(self) -> dict[str, object]:
        return {
            "pattern": self.pattern,
            "label_fa": self.label_fa,
            "status": self.status,
            "value_text_fa": self.value_text_fa,
            "detail_fa": self.detail_fa,
            "action_fa": self.action_fa,
        }


def _shoulder_drop(snapshot: PostureSnapshot) -> DedicatedFinding:
    """افتادگی شانه — تنها موردی که با شاخص موجود واقعاً پراکسی دارد.

    از F01 (شیب خط شانه) استفاده می‌کند. **سمت پایین‌تر عمداً گفته نمی‌شود**:
    در یک عکس، قرینه‌سازی دوربین یا چرخش بدن سمت را جابه‌جا می‌کند و قاعدهٔ
    موجود موتور هم به همین دلیل علامت را نادیده می‌گیرد.
    """
    measurement = snapshot.get("F01")
    if measurement is None or not measurement.is_valid:
        return DedicatedFinding(
            pattern="shoulder_drop",
            label_fa=PATTERN_LABELS_FA["shoulder_drop"],
            status="not_measurable",
            detail_fa=(
                "شیب خط شانه در عکس ارسالی قابل ارزیابی نبود (کیفیت عکس یا دیده‌نشدن "
                "هر دو شانه). بدون آن، هیچ عددی برای افتادگی شانه ساخته نمی‌شود."
            ),
            action_fa="یک عکس تازهٔ روبه‌رو با هر دو شانهٔ کامل و قامت ایستاده بگیر.",
        )
    value = abs(float(measurement.value or 0.0))
    band = classify_band("F01", value)
    band_label = BAND_LABEL_FA.get(band, band)
    return DedicatedFinding(
        pattern="shoulder_drop",
        label_fa=PATTERN_LABELS_FA["shoulder_drop"],
        status="proxy",
        value_text_fa=f"{fa_number(value, digits=1)} درجه",
        detail_fa=(
            f"اختلاف ارتفاع دو شانه در تصویر {fa_number(value, digits=1)} درجه است "
            f"(باند نمایشی: {band_label}). سمت پایین‌تر از یک عکس گفته نمی‌شود، چون "
            "قرینه‌سازی دوربین یا چرخش بدن آن را جابه‌جا می‌کند."
        ),
        action_fa=_TRAINING_ACTION_FA,
    )


def _not_measurable(pattern: str, reason: str) -> DedicatedFinding:
    return DedicatedFinding(
        pattern=pattern,
        label_fa=PATTERN_LABELS_FA[pattern],
        status="not_measurable",
        detail_fa=reason,
        action_fa=_SPECIALIST_ACTION_FA,
    )


def analyze_dedicated(
    snapshot: Optional[PostureSnapshot],
) -> tuple[DedicatedFinding, ...]:
    """تحلیل اختصاصی سه مورد — همیشه سه کارت، حتی وقتی عددی نداریم.

    ترتیب ثابت است (کیفوز، زانوی ضربدری، افتادگی شانه) تا رابط کاربری و
    تست‌ها روی ترتیب تکیه کنند.
    """
    shoulder = (
        _shoulder_drop(snapshot)
        if snapshot is not None
        else DedicatedFinding(
            pattern="shoulder_drop",
            label_fa=PATTERN_LABELS_FA["shoulder_drop"],
            status="not_measurable",
            detail_fa="هیچ عکسی تحلیل نشده است؛ بدون تصویر، هیچ اندازه‌ای ادعا نمی‌شود.",
            action_fa="برای تحلیل شانه، یک عکس روبه‌رو با هر دو شانه در کادر بگیر.",
        )
    )
    return (
        _not_measurable("kyphosis", _KYPHOSIS_REASON_FA),
        _not_measurable("knee_valgus", _KNEE_REASON_FA),
        shoulder,
    )


def dedicated_notes_fa(snapshot: Optional[PostureSnapshot]) -> tuple[str, ...]:
    """خط‌های فارسیِ کارت‌ها برای گزارش/برنامه — بدون هیچ ادعای تشخیصی."""
    lines: list[str] = []
    for finding in analyze_dedicated(snapshot):
        if finding.measured:
            lines.append(f"{finding.label_fa}: {finding.value_text_fa} — {finding.detail_fa}")
        else:
            lines.append(f"{finding.label_fa}: اندازه‌گیری نشد — {finding.detail_fa}")
        lines.append(f"قدم بعدی برای {finding.label_fa}: {finding.action_fa}")
    return tuple(lines)
