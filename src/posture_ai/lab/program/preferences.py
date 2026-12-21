"""What the person asked to emphasise, and which joint they said hurts.

Two small, fixed vocabularies — and two rules that keep them honest:

* a **priority muscle** adds **one set** to the first exercise of that muscle on
  each day, only if the set still fits the session budget. It never adds an
  exercise, never raises effort and never invents a number;
* a **pain area** removes the movement families that load that joint. It does not
  describe a condition, does not replace the red-flag veto, and never empties a day: if there
  is no alternative left, the day keeps its exercise and says so out loud.

The mapping below is deliberately coarse and conservative. A knee that hurts is a
reason to stop lunging, not a reason to stop training.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from posture_ai.lab.program.text import fa_digits

__all__ = [
    "MAX_PRIORITY_MUSCLES",
    "PAIN_AREAS",
    "PAIN_AREAS_LABEL_FA",
    "PAIN_AVOIDED_PATTERNS",
    "PATTERN_LABEL_FA",
    "PRIORITY_MUSCLES",
    "PRIORITY_MUSCLE_LABEL_FA",
    "TrainingPreferences",
    "preferences_lines_fa",
]

#: The ten muscles the exercise library actually tags.
PRIORITY_MUSCLES = (
    "chest",
    "back",
    "shoulders",
    "biceps",
    "triceps",
    "quads",
    "hamstrings",
    "glutes",
    "calves",
    "core",
)

PRIORITY_MUSCLE_LABEL_FA = {
    "chest": "سینه",
    "back": "پشت",
    "shoulders": "سرشانه",
    "biceps": "جلو بازو",
    "triceps": "پشت بازو",
    "quads": "چهارسر ران (جلو پا)",
    "hamstrings": "همسترینگ (پشت پا)",
    "glutes": "سرینی",
    "calves": "ساق",
    "core": "مرکز بدن",
}

#: The joints a person can point at. Not a medical vocabulary: eight places.
PAIN_AREAS = ("knee", "low_back", "shoulder", "elbow", "wrist", "hip", "ankle", "neck")

PAIN_AREAS_LABEL_FA = {
    "knee": "زانو",
    "low_back": "کمر",
    "shoulder": "شانه",
    "elbow": "آرنج",
    "wrist": "مچ دست",
    "hip": "لگن",
    "ankle": "مچ پا",
    "neck": "گردن",
}

#: Movement families that load each joint. Empty means "no family in this library
#: is joint-dominant" — the area is recorded and answered, but no slot is removed.
PAIN_AVOIDED_PATTERNS: dict[str, tuple[str, ...]] = {
    "knee": ("lunge", "leg_extension"),
    "low_back": ("hinge",),
    "shoulder": ("vertical_push", "lateral_raise", "rear_delt"),
    "elbow": ("biceps", "triceps"),
    "wrist": (),
    "hip": ("lunge",),
    "ankle": ("calf",),
    "neck": (),
}

PATTERN_LABEL_FA = {
    "squat": "اسکوات",
    "lunge": "لانج",
    "hinge": "هینج/لیفت",
    "horizontal_push": "پرس افقی",
    "vertical_push": "پرس بالای سر",
    "horizontal_pull": "کشش افقی",
    "vertical_pull": "کشش عمودی",
    "lateral_raise": "نشر جانب",
    "rear_delt": "پشت سرشانه",
    "biceps": "جلو بازو",
    "triceps": "پشت بازو",
    "leg_curl": "پشت پا",
    "leg_extension": "جلو پا",
    "calf": "ساق",
    "core": "مرکز بدن",
}

MAX_PRIORITY_MUSCLES = 2


@dataclass(frozen=True)
class TrainingPreferences:
    """The two optional answers that make a plan *this person's* plan."""

    priority_muscles: tuple[str, ...] = ()
    pain_areas: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        for muscle in self.priority_muscles:
            if muscle not in PRIORITY_MUSCLES:
                raise ValueError(
                    "عضلهٔ اولویت‌دار مجاز نیست: "
                    + str(muscle)
                    + " — مجاز: "
                    + ", ".join(PRIORITY_MUSCLES)
                )
        for area in self.pain_areas:
            if area not in PAIN_AREAS:
                raise ValueError(
                    "ناحیهٔ درد مجاز نیست: "
                    + str(area)
                    + " — مجاز: "
                    + ", ".join(PAIN_AREAS)
                )
        if len(self.priority_muscles) > MAX_PRIORITY_MUSCLES:
            raise ValueError(
                f"حداکثر {MAX_PRIORITY_MUSCLES} عضلهٔ اولویت‌دار می‌توان انتخاب کرد."
            )

    @property
    def active(self) -> bool:
        return bool(self.priority_muscles or self.pain_areas)

    def avoided_patterns(self) -> frozenset[str]:
        patterns: set[str] = set()
        for area in self.pain_areas:
            patterns.update(PAIN_AVOIDED_PATTERNS.get(area, ()))
        return frozenset(patterns)

    @classmethod
    def from_context(cls, context: Any, *, strict: bool = False) -> "TrainingPreferences":
        """Read the two keys from a dossier's context, ignoring everything else.

        ``strict`` is for the boundary (a dossier being built): an unknown code is
        refused there. The engine reads stored data tolerantly, because it has
        already passed that boundary and a stale row must not break a plan.
        """
        if not isinstance(context, dict):
            return cls()
        return cls(
            priority_muscles=_canonical(
                context.get("priority_muscles"), PRIORITY_MUSCLES, strict=strict
            ),
            pain_areas=_canonical(context.get("pain_areas"), PAIN_AREAS, strict=strict),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "priority_muscles": list(self.priority_muscles),
            "priority_labels_fa": [PRIORITY_MUSCLE_LABEL_FA[item] for item in self.priority_muscles],
            "pain_areas": list(self.pain_areas),
            "pain_labels_fa": [PAIN_AREAS_LABEL_FA[item] for item in self.pain_areas],
        }


def _canonical(
    values: Iterable[Any] | None, order: tuple[str, ...], *, strict: bool = False
) -> tuple[str, ...]:
    """De-duplicate and sort into the vocabulary's own order."""
    if values is None:
        return ()
    if isinstance(values, str):
        values = (values,)
    seen = {str(item).strip() for item in values if str(item).strip()}
    unknown = sorted(seen - set(order))
    if unknown and strict:
        raise ValueError(
            "مقدار مجاز نیست: " + "، ".join(unknown) + " — مجاز: " + "، ".join(order)
        )
    return tuple(item for item in order if item in seen)


def preferences_lines_fa(
    preferences: TrainingPreferences,
    *,
    applied: Iterable[str] = (),
    days_trimmed: int = 0,
) -> tuple[str, ...]:
    """What the plan says about these two answers — including what did not apply."""
    lines: list[str] = []
    if preferences.priority_muscles:
        applied_set = set(applied)
        labels = "، ".join(PRIORITY_MUSCLE_LABEL_FA[item] for item in preferences.priority_muscles)
        if applied_set:
            lines.append(
                f"اولویت عضلانی خودت: {labels} — یک ست به اولین حرکت هر روز که این عضله را "
                "می‌آموزد اضافه شد، هر جا که در بودجهٔ زمانی جلسه جا می‌شد."
            )
        else:
            lines.append(
                f"اولویت عضلانی خودت: {labels} — در این برنامه حرکتی برای این عضله نبود؛ "
                "هیچ ست اضافه‌ای ساخته نشد."
            )
        missing = [
            PRIORITY_MUSCLE_LABEL_FA[item]
            for item in preferences.priority_muscles
            if item not in applied_set
        ]
        if applied_set and missing:
            lines.append(
                "برای " + "، ".join(missing) + " در این برنامه حرکتی نبود؛ ست اضافه نگرفت."
            )
    if preferences.pain_areas:
        labels = "، ".join(PAIN_AREAS_LABEL_FA[item] for item in preferences.pain_areas)
        avoided = sorted(preferences.avoided_patterns())
        families = "، ".join(PATTERN_LABEL_FA.get(item, item) for item in avoided)
        if families:
            lines.append(
                f"درد گزارش‌شده: {labels} — حرکت‌های {families} در این برنامه حذف شدند؛ "
                "بقیهٔ بدن تمرین می‌کند."
            )
            if days_trimmed:
                lines.append(
                    f"در {fa_digits(days_trimmed)} روز یکی از این الگوها کنار رفت؛ اگر روز کوتاه شد، "
                    "می‌توانی با نظر خودت حرکت دیگری از همان الگو اضافه کنی."
                )
        else:
            lines.append(
                f"درد گزارش‌شده: {labels} — در این کتابخانه حرکت اختصاصی برای این مفصل نبود؛ "
                "برنامه دست‌نخورده ماند. اگر درد ادامه داشت، پیش از ادامه ارزیابی تازه بگیر."
            )
    return tuple(lines)
