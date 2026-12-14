"""پروندهٔ هوش مصنوعی — دادهٔ ساختاریافته‌ای که موتور و مدل زبانی را هدایت می‌کند.

ایدهٔ اصلی: بخش‌های بستهٔ برنامه (آنتروپومتری، آزمایش خون، تغذیه، پرسشنامهٔ
کودک) عدد و فرم نیستند که کنار اپ بمانند؛ یک **پرونده** می‌سازند که:

1. ورودی ساختاریافتهٔ ساخت برنامه است (سقف شدت، ملاحظه‌های ایمنی، ارجاع)؛
2. متن کوتاهِ بدون عددِ آن به مدل زبانی داده می‌شود تا روایت مربی دقیق‌تر
   باشد و از قیدهای ایمنی بیرون نزند.

قاعده‌های ایمنی (غیرقابل‌مذاکره):

* این ماژول **تشخیص نمی‌دهد**. هر «یافتهٔ پزشکی» فقط اگر خودِ کاربر/پزشک
  گزارش کرده باشد در پرونده می‌آید (``reported``)، وگرنه «نامعلوم» می‌ماند.
* مقدار خام آزمایشگاه تفسیر نمی‌شود؛ فقط برچسب گزارش‌شده اثر دارد.
* هر یافتهٔ جدی، ارجاع به متخصص تولید می‌کند، نه تمرین تازه.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Optional

from posture_ai.coach.text import fa_digits

__all__ = [
    "BLOOD_GROUPS",
    "REPORTED_CONDITIONS",
    "CHILD_SCREENING_ITEMS",
    "Anthropometrics",
    "ChildScreening",
    "Dossier",
    "LabSummary",
    "NutritionNotes",
    "DOSSIER_NOTICE_FA",
]

DOSSIER_NOTICE_FA = (
    "این پرونده «گزارش خودت» است، نه تشخیص. هر تصمیم درمانی/دارویی جای خودش را "
    "دارد و اپ هیچ بیماری‌ای را تشخیص نمی‌دهد."
)

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "نامعلوم")

#: یافته‌هایی که **پزشک/آزمایشگاه** گزارش کرده است — نه استنباط اپ.
REPORTED_CONDITIONS = {
    "anemia": "کم‌خونی گزارش‌شده",
    "vitamin_d_low": "ویتامین D پایین گزارش‌شده",
    "iron_low": "فریتین/آهن پایین گزارش‌شده",
    "thyroid": "اختلال تیروئید گزارش‌شده",
    "diabetes": "قند خون بالا/دیابت گزارش‌شده",
    "kidney": "مشکل کلیوی گزارش‌شده",
    "none": "هیچ‌کدام",
}

#: پرسشنامهٔ رشد حرکتی کودک — «بله» یعنی نیاز به ارزیابی حرفه‌ای بررسی شود.
CHILD_SCREENING_ITEMS = {
    "delayed_walking": "راه‌افتادن دیرتر از هم‌سن‌ها",
    "poor_balance": "تعادل ضعیف در بازی‌های معمول",
    "cannot_hop": "ناتوانی در لی‌لی کردن/جهیدن یک‌پا",
    "frequent_falling": "زمین‌خوردن مکرر بی‌دلیل",
    "asymmetry": "نامتقارنی واضح در حرکت یک طرف بدن",
    "fine_motor": "مشکل در مهارت‌های ظریف (قاشق، مداد)",
}

_REFERRED_CONDITIONS = {"anemia", "thyroid", "diabetes", "kidney"}
_CONSERVATIVE_CONDITIONS = {"anemia", "vitamin_d_low", "iron_low", "thyroid", "diabetes", "kidney"}


def _as_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _clean_list(values: Any, allowed: Iterable[str]) -> tuple[str, ...]:
    allowed_set = set(allowed)
    if not isinstance(values, (list, tuple)):
        return ()
    result: list[str] = []
    for item in values:
        key = str(item).strip()
        if key in allowed_set and key not in result:
            result.append(key)
    return tuple(result)


@dataclass(frozen=True)
class Anthropometrics:
    """اندازه‌های بدنی — همان‌هایی که صفحهٔ آنتروپومتری می‌پرسد."""

    height_cm: float = 0.0
    weight_kg: float = 0.0
    shoulder_cm: float = 0.0
    arm_span_cm: float = 0.0
    arm_length_cm: float = 0.0
    upper_body_cm: float = 0.0
    lower_body_cm: float = 0.0

    @property
    def bmi(self) -> Optional[float]:
        if self.height_cm <= 0 or self.weight_kg <= 0:
            return None
        meters = self.height_cm / 100
        return self.weight_kg / (meters * meters)

    def summary_fa(self) -> str:
        parts: list[str] = []
        if self.height_cm > 0:
            parts.append(f"قد {fa_digits(f'{self.height_cm:.0f}')} سانتی‌متر")
        if self.weight_kg > 0:
            parts.append(f"وزن {fa_digits(f'{self.weight_kg:.1f}')} کیلوگرم")
        bmi = self.bmi
        if bmi is not None:
            parts.append(f"شاخص تودهٔ بدنی {fa_digits(f'{bmi:.1f}')}")
        if self.arm_span_cm > 0 and self.height_cm > 0:
            parts.append(f"نسبت بازا به قد {fa_digits(f'{self.arm_span_cm / self.height_cm:.2f}')}")
        if self.upper_body_cm > 0 and self.lower_body_cm > 0:
            ratio = fa_digits(f"{self.upper_body_cm / self.lower_body_cm:.2f}")
            parts.append(f"نسبت بالاتنه به پایین‌تنه {ratio}")
        return "، ".join(parts)

    @classmethod
    def from_dict(cls, data: Any) -> "Anthropometrics":
        if not isinstance(data, dict):
            return cls()
        return cls(
            height_cm=_as_float(data.get("height_cm")),
            weight_kg=_as_float(data.get("weight_kg")),
            shoulder_cm=_as_float(data.get("shoulder_cm")),
            arm_span_cm=_as_float(data.get("arm_span_cm")),
            arm_length_cm=_as_float(data.get("arm_length_cm")),
            upper_body_cm=_as_float(data.get("upper_body_cm")),
            lower_body_cm=_as_float(data.get("lower_body_cm")),
        )

    def as_dict(self) -> dict[str, float]:
        return {
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "shoulder_cm": self.shoulder_cm,
            "arm_span_cm": self.arm_span_cm,
            "arm_length_cm": self.arm_length_cm,
            "upper_body_cm": self.upper_body_cm,
            "lower_body_cm": self.lower_body_cm,
        }


@dataclass(frozen=True)
class LabSummary:
    """خلاصهٔ آزمایش خون: گروه خونی + یافته‌های **گزارش‌شده**."""

    blood_group: str = "نامعلوم"
    reported_conditions: tuple[str, ...] = ()
    note: str = ""

    def labels_fa(self) -> tuple[str, ...]:
        return tuple(
            REPORTED_CONDITIONS[key]
            for key in self.reported_conditions
            if key in REPORTED_CONDITIONS and key != "none"
        )

    def summary_fa(self) -> str:
        parts = [f"گروه خونی {self.blood_group}"]
        labels = self.labels_fa()
        if labels:
            parts.append("یافته‌های گزارش‌شده: " + "، ".join(labels))
        return "؛ ".join(parts)

    @classmethod
    def from_dict(cls, data: Any) -> "LabSummary":
        if not isinstance(data, dict):
            return cls()
        blood = str(data.get("blood_group", "نامعلوم"))
        if blood not in BLOOD_GROUPS:
            blood = "نامعلوم"
        return cls(
            blood_group=blood,
            reported_conditions=_clean_list(data.get("reported_conditions"), REPORTED_CONDITIONS),
            note=str(data.get("note", ""))[:300],
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "blood_group": self.blood_group,
            "reported_conditions": list(self.reported_conditions),
            "note": self.note,
        }


@dataclass(frozen=True)
class ChildScreening:
    """پرسشنامهٔ رشد حرکتی کودک — فقط برای زیر ۱۸ سال معنی دارد."""

    items: tuple[str, ...] = ()
    note: str = ""

    @property
    def needs_review(self) -> bool:
        return len(self.items) > 0

    def labels_fa(self) -> tuple[str, ...]:
        return tuple(
            CHILD_SCREENING_ITEMS[key] for key in self.items if key in CHILD_SCREENING_ITEMS
        )

    def summary_fa(self) -> str:
        labels = self.labels_fa()
        if not labels:
            return "پرسشنامهٔ رشد حرکتی: بدون نکتهٔ گزارش‌شده"
        return "پرسشنامهٔ رشد حرکتی: " + "، ".join(labels)

    @classmethod
    def from_dict(cls, data: Any) -> "ChildScreening":
        if not isinstance(data, dict):
            return cls()
        return cls(
            items=_clean_list(data.get("items"), CHILD_SCREENING_ITEMS),
            note=str(data.get("note", ""))[:300],
        )

    def as_dict(self) -> dict[str, Any]:
        return {"items": list(self.items), "note": self.note}


@dataclass(frozen=True)
class NutritionNotes:
    """یادداشت تغذیه — بدون محاسبهٔ کالری و بدون رژیم درمانی."""

    meals_per_day: int = 0
    restrictions: tuple[str, ...] = ()
    note: str = ""

    def summary_fa(self) -> str:
        parts: list[str] = []
        if self.meals_per_day > 0:
            parts.append(f"{fa_digits(str(self.meals_per_day))} وعده در روز")
        if self.restrictions:
            parts.append("محدودیت‌ها: " + "، ".join(self.restrictions[:4]))
        if self.note:
            parts.append(self.note)
        return "؛ ".join(parts) if parts else "بدون یادداشت تغذیه"

    @classmethod
    def from_dict(cls, data: Any) -> "NutritionNotes":
        if not isinstance(data, dict):
            return cls()
        restrictions = data.get("restrictions")
        return cls(
            meals_per_day=_as_int(data.get("meals_per_day")),
            restrictions=tuple(str(item)[:40] for item in restrictions)[:6]
            if isinstance(restrictions, (list, tuple))
            else (),
            note=str(data.get("note", ""))[:300],
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "meals_per_day": self.meals_per_day,
            "restrictions": list(self.restrictions),
            "note": self.note,
        }


@dataclass(frozen=True)
class Dossier:
    """پروندهٔ هوش مصنوعی — همان چیزی که به موتور و مدل زبانی داده می‌شود."""

    anthropometrics: Anthropometrics = field(default_factory=Anthropometrics)
    labs: LabSummary = field(default_factory=LabSummary)
    child: ChildScreening = field(default_factory=ChildScreening)
    nutrition: NutritionNotes = field(default_factory=NutritionNotes)

    # ---------- ورودی/خروجی ----------
    @classmethod
    def from_dict(cls, data: Any) -> "Dossier":
        if not isinstance(data, dict):
            return cls()
        return cls(
            anthropometrics=Anthropometrics.from_dict(data.get("anthropometrics")),
            labs=LabSummary.from_dict(data.get("labs")),
            child=ChildScreening.from_dict(data.get("child")),
            nutrition=NutritionNotes.from_dict(data.get("nutrition")),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "anthropometrics": self.anthropometrics.as_dict(),
            "labs": self.labs.as_dict(),
            "child": self.child.as_dict(),
            "nutrition": self.nutrition.as_dict(),
        }

    @property
    def is_empty(self) -> bool:
        return (
            self.anthropometrics == Anthropometrics()
            and self.labs == LabSummary()
            and self.child == ChildScreening()
            and self.nutrition == NutritionNotes()
        )

    # ---------- اثر بر برنامه ----------
    def rpe_cap_delta(self) -> int:
        """سقف شدت را سخت‌تر می‌کند (هیچ‌وقت شل نمی‌کند)."""
        reported = set(self.labs.reported_conditions)
        if reported & _REFERRED_CONDITIONS:
            return -2
        if reported & _CONSERVATIVE_CONDITIONS:
            return -1
        if self.child.needs_review:
            return -1
        return 0

    def referral_fa(self) -> tuple[str, ...]:
        """ارجاع‌ها — این‌ها تمرین نیستند، مسیر درست اقدام‌اند."""
        lines: list[str] = []
        reported = set(self.labs.reported_conditions)
        if reported & _REFERRED_CONDITIONS:
            lines.append(
                "پروندهٔ تو یافتهٔ گزارش‌شدهٔ پزشکی دارد؛ پیش از شروع برنامهٔ سنگین "
                "با پزشک خودت هماهنگ کن. اپ تشخیص نمی‌دهد و فقط همان گزارش را منتقل می‌کند."
            )
        if self.child.needs_review:
            lines.append(
                "در پرسشنامهٔ رشد حرکتی کودک، موردی علامت خورده است. مسیر درست، "
                "ارزیابی توسط کاردرمانگر/فیزیوتراپیست کودک است؛ این برنامه جای آن را نمی‌گیرد."
            )
        return tuple(lines)

    def notes_fa(self) -> tuple[str, ...]:
        lines: list[str] = []
        anthropometry = self.anthropometrics.summary_fa()
        if anthropometry:
            lines.append("آنتروپومتری (خودگزارش): " + anthropometry)
        lines.append("آزمایش خون (خودگزارش): " + self.labs.summary_fa())
        if not self.child == ChildScreening():
            lines.append(self.child.summary_fa())
        nutrition = self.nutrition.summary_fa()
        if nutrition != "بدون یادداشت تغذیه":
            lines.append("تغذیه (خودگزارش): " + nutrition)
        return tuple(lines)

    def with_conservative_flag(self) -> "Dossier":
        """نسخهٔ محافظه‌کار — برای مسیرهایی که لازم است بدون تغییر داده صریح باشد."""
        return replace(self)
