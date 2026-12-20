"""Readiness today, and what the last cycle should change.

Two small closed loops, both conservative by construction:

- **Today.** Two answers — sleep and stress — can only ever *reduce* the volume of
  the coming sessions (factor 0.8–1.0). Nothing here adds work, and a missing
  answer means 1.0, which is exactly the behaviour before this module existed.
- **Next cycle.** Three answers at the end of a cycle — how many sets were done,
  how hard it actually felt, and whether a new joint started to hurt — decide
  between *increase*, *hold* and *light week*. A new pain stops the increase
  entirely, and the reason is written next to the decision.

The factors are policy, not physiology: they are visible in
``configs/lab_quality_policy.json``-style constants below, they are always printed
with the plan, and no combination of answers can raise volume above what the plan
already asked for.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional

from posture_ai.lab.program.text import fa_digits

SLEEP_CHOICES = ("good", "ok", "poor")
STRESS_CHOICES = ("low", "medium", "high")

SLEEP_LABEL_FA = {
    "good": "خواب خوب",
    "ok": "خواب معمولی",
    "poor": "خواب بد",
}
STRESS_LABEL_FA = {
    "low": "استرس کم",
    "medium": "استرس متوسط",
    "high": "استرس زیاد",
}
SLEEP_FACTOR = {"good": 1.0, "ok": 0.95, "poor": 0.85}
STRESS_FACTOR = {"low": 1.0, "medium": 0.95, "high": 0.90}

#: The floor is a promise: no answer can take more than a fifth of the volume away
#: silently — if the day is that bad, the honest answer is a rest day, not 40% sets.
MIN_FACTOR = 0.80

VERDICT_INCREASE = "increase"
VERDICT_HOLD = "hold"
VERDICT_LIGHT = "light_week"

VERDICT_LABEL_FA = {
    VERDICT_INCREASE: "افزایش تدریجی",
    VERDICT_HOLD: "تثبیت",
    VERDICT_LIGHT: "هفتهٔ سبک",
}


class ReadinessError(ValueError):
    """An answer outside the two-word vocabulary; the message is safe to show."""


@dataclass(frozen=True)
class Readiness:
    """What today allows, and the sentence that must travel with it."""

    sleep: str = ""
    stress: str = ""
    factor: float = 1.0

    @property
    def active(self) -> bool:
        return bool(self.sleep or self.stress)

    def lines_fa(self, *, sets_before: int = 0, sets_after: int = 0) -> tuple[str, ...]:
        """The two sentences that must travel with any scaled plan.

        ``sets_before``/``sets_after`` are the realised numbers, not the factor: a
        3-set exercise cannot lose exactly 15% of a set, and the printed sentence
        says what actually happened rather than what was intended.
        """
        if not self.active:
            return ()
        parts = []
        if self.sleep:
            parts.append(SLEEP_LABEL_FA[self.sleep])
        if self.stress:
            parts.append(STRESS_LABEL_FA[self.stress])
        percent = fa_digits(f"{self.factor * 100:.0f}")
        if self.factor >= 1.0:
            return (
                "آمادگی امروز: " + "، ".join(parts) + " — حجم برنامه همان برنامهٔ اصلی است "
                "(ضریب ۱۰۰ درصد).",
            )
        realised = ""
        if sets_before and sets_after and sets_after < sets_before:
            realised = (
                f" در عمل {fa_digits(str(sets_after))} ست از {fa_digits(str(sets_before))} ست "
                "برنامهٔ اصلی ماند."
            )
        return (
            "آمادگی امروز: " + "، ".join(parts) + f" — حجم این جلسه‌ها با ضریب {percent} درصد "
            "برنامهٔ اصلی کم شد و هیچ چیزی اضافه نشد." + realised,
            "این ضریب فقط از پاسخ خودت آمده؛ اگر بدنت آماده بود، جلسه را با همان برنامهٔ کامل انجام بده.",
        )


def validate_readiness(raw: Any) -> Readiness:
    """Strict parse for the dossier boundary: two words, both optional."""
    if raw in (None, {}, ()):
        return Readiness()
    if not isinstance(raw, Mapping):
        raise ReadinessError("بخش آمادگی باید شامل خواب و استرس باشد.")
    sleep = str(raw.get("sleep") or "").strip()
    stress = str(raw.get("stress") or "").strip()
    if sleep and sleep not in SLEEP_CHOICES:
        raise ReadinessError("گزینهٔ خواب مجاز نیست: یکی از خوب/معمولی/بد را انتخاب کن.")
    if stress and stress not in STRESS_CHOICES:
        raise ReadinessError("گزینهٔ استرس مجاز نیست: یکی از کم/متوسط/زیاد را انتخاب کن.")
    factor = 1.0
    if sleep:
        factor = min(factor, SLEEP_FACTOR[sleep])
    if stress:
        factor = min(factor, STRESS_FACTOR[stress])
    return Readiness(sleep=sleep, stress=stress, factor=max(MIN_FACTOR, round(factor, 3)))


def scale_sets(sets: int, factor: float) -> int:
    """Scale one exercise's sets down, never below one and never above the plan."""
    if factor >= 1.0:
        return sets
    scaled = int(sets * factor)
    return max(1, min(sets, scaled))


#: The whole cycle's volume multiplier for a verdict. ``hold`` keeps the wave as it
#: is (the cycle builder already stops the ramp); only ``light_week`` scales down.
VERDICT_FACTOR = {VERDICT_INCREASE: 1.0, VERDICT_HOLD: 1.0, VERDICT_LIGHT: 0.80}


class AdjustmentError(ValueError):
    """A verdict outside the three-word vocabulary; the message is safe to show."""


def validate_adjustment(raw: Any) -> str:
    """Read the verdict the person is carrying into the next cycle."""
    if raw in (None, "", {}):
        return ""
    if isinstance(raw, Mapping):
        raw = raw.get("verdict")
    verdict = str(raw or "").strip()
    if not verdict:
        return ""
    if verdict not in VERDICT_FACTOR:
        raise AdjustmentError(
            "نتیجهٔ چرخه باید یکی از افزایش، تثبیت یا هفتهٔ سبک باشد."
        )
    return verdict


def adjustment_lines_fa(verdict: str, *, factor: float) -> tuple[str, ...]:
    """What the sheet says about a cycle that starts from a verdict."""
    if not verdict:
        return ()
    label = VERDICT_LABEL_FA[verdict]
    if verdict == VERDICT_LIGHT:
        percent = fa_digits(f"{factor * 100:.0f}")
        return (
            f"این چرخه از پاسخ پایان چرخهٔ قبل ساخته شد: {label}. حجم هر هفته به {percent} "
            "درصد برنامهٔ پایه کم شد و حجم در هفته‌های پیشرفت بالا نمی‌رود.",
            "هفتهٔ سبک یعنی بدن هنوز پاسخ نداده؛ بعد از تمام شدن این چرخه، همان سه سؤال را "
            "دوباره جواب بده تا تصمیم بعدی از دادهٔ خودت بیاید.",
        )
    if verdict == VERDICT_HOLD:
        return (
            f"این چرخه از پاسخ پایان چرخهٔ قبل ساخته شد: {label}. حجم پایه همان می‌ماند و "
            "هفته‌های پیشرفت ست اضافه نمی‌کنند.",
            "تثبیت یعنی اجرای تمیزتر با همان حجم، نه حجم بیشتر.",
        )
    return (
        f"این چرخه از پاسخ پایان چرخهٔ قبل ساخته شد: {label}. چرخهٔ قبل کامل و راحت‌تر از "
        "انتظار انجام شده بود، پس موج حجم می‌تواند بالا برود.",
        "سقف شدت و سقف ست هر حرکت همان است که بود؛ افزایش از آن‌ها عبور نمی‌کند.",
    )


@dataclass(frozen=True)
class CycleDecision:
    """What the next cycle should do, and why it differs from this one."""

    verdict: str
    label_fa: str
    sets_ratio: float
    actual_rpe: Optional[int]
    new_pain: bool
    explanation_fa: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "label_fa": self.label_fa,
            "sets_ratio": round(self.sets_ratio, 3),
            "actual_rpe": self.actual_rpe,
            "new_pain": self.new_pain,
            "explanation_fa": list(self.explanation_fa),
        }


def decide_next_cycle(
    *,
    sets_done: int,
    sets_planned: int,
    actual_rpe: Optional[float] = None,
    new_pain: bool = False,
) -> CycleDecision:
    """Three answers in, one verdict out — with the reason written down.

    The order of the checks is the priority order: pain first, then whether the
    cycle was actually completed, then how hard it felt. Ties resolve downward,
    because the cost of an easy week is a week and the cost of an injury is longer.
    """
    planned = max(1, int(sets_planned))
    done = max(0, int(sets_done))
    ratio = min(1.0, done / planned)
    rpe = None if actual_rpe is None else float(actual_rpe)

    if new_pain:
        return CycleDecision(
            verdict=VERDICT_LIGHT,
            label_fa=VERDICT_LABEL_FA[VERDICT_LIGHT],
            sets_ratio=ratio,
            actual_rpe=None if rpe is None else int(round(rpe)),
            new_pain=True,
            explanation_fa=(
                "درد تازه گزارش شده است؛ چرخهٔ بعد سبک می‌شود و افزایش حجم متوقف می‌ماند.",
                "درد تازه یعنی بدن هنوز پاسخ نداده؛ افزودن حجم در این نقطه فقط ریسک است.",
            ),
        )
    if ratio < 0.8:
        return CycleDecision(
            verdict=VERDICT_HOLD,
            label_fa=VERDICT_LABEL_FA[VERDICT_HOLD],
            sets_ratio=ratio,
            actual_rpe=None if rpe is None else int(round(rpe)),
            new_pain=False,
            explanation_fa=(
                f"کمتر از {fa_digits('80')} درصد ست‌های برنامه انجام شده؛ چرخهٔ بعد همان حجم "
                "تکرار می‌شود، نه بیشتر.",
                "حجم وقتی بالا می‌رود که چرخهٔ قبل کامل انجام شده باشد.",
            ),
        )
    if rpe is not None and rpe >= 9:
        return CycleDecision(
            verdict=VERDICT_HOLD,
            label_fa=VERDICT_LABEL_FA[VERDICT_HOLD],
            sets_ratio=ratio,
            actual_rpe=int(round(rpe)),
            new_pain=False,
            explanation_fa=(
                f"RPE واقعی {fa_digits(str(int(round(rpe))))} گزارش شده؛ حجم همان می‌ماند.",
                "سختی نزدیک سقف یعنی ظرفیت فعلی مصرف شده است.",
            ),
        )
    if rpe is not None and rpe <= 6 and ratio >= 0.95:
        return CycleDecision(
            verdict=VERDICT_INCREASE,
            label_fa=VERDICT_LABEL_FA[VERDICT_INCREASE],
            sets_ratio=ratio,
            actual_rpe=int(round(rpe)),
            new_pain=False,
            explanation_fa=(
                "چرخه کامل و راحت‌تر از انتظار انجام شده؛ چرخهٔ بعد کمی حجم بیشتر می‌گیرد.",
                "افزایش فقط روی حرکات اصلی و در سقف سیاست اعمال می‌شود، نه روی همه‌چیز.",
            ),
        )
    return CycleDecision(
        verdict=VERDICT_HOLD,
        label_fa=VERDICT_LABEL_FA[VERDICT_HOLD],
        sets_ratio=ratio,
        actual_rpe=None if rpe is None else int(round(rpe)),
        new_pain=False,
        explanation_fa=(
            "چرخه انجام شد ولی سختی‌اش در محدودهٔ معمول بود؛ حجم همان می‌ماند.",
            "تثبیت، انتخاب پیش‌فرض است وقتی داده کافی برای افزایش نیست.",
        ),
    )


__all__ = [
    "MIN_FACTOR",
    "Readiness",
    "ReadinessError",
    "SLEEP_CHOICES",
    "SLEEP_FACTOR",
    "SLEEP_LABEL_FA",
    "STRESS_CHOICES",
    "STRESS_FACTOR",
    "STRESS_LABEL_FA",
    "VERDICT_HOLD",
    "VERDICT_INCREASE",
    "VERDICT_LABEL_FA",
    "VERDICT_LIGHT",
    "AdjustmentError",
    "VERDICT_FACTOR",
    "adjustment_lines_fa",
    "validate_adjustment",
    "CycleDecision",
    "decide_next_cycle",
    "scale_sets",
    "validate_readiness",
]
