"""Starting loads and progression, built only from numbers the person gave.

The rule for this module is one sentence long: **a kilogram that the person did
not report is never printed.** No table of "average lifters", no estimate from a
photo, no percentage of a body weight. What the module does:

- takes an optional report per movement pattern — "last time I did 40 kg for 8";
- estimates a one-rep maximum from it with Epley's formula, and *labels it as an
  estimate*;
- proposes a deliberately conservative starting load that leaves at least two
  repetitions in reserve at the session's own target reps;
- rounds down to the smallest plate step that exists in a gym (2.5 kg);
- describes a double progression (reps first, then a small load increase) with a
  ceiling of about 5% per cycle.

Two things switch all of it off: an empty report (then the program speaks in RPE,
as before) and a joint-pain report or a red flag (then no load numbers at all,
because "the knee hurts, so reduce the weight" is advice this project is not
qualified to give automatically).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional

from posture_ai.lab.program.text import fa_digits

#: A reported load outside this range is a typing mistake, not a lift.
MIN_WEIGHT_KG = 0.0
MAX_WEIGHT_KG = 500.0
MIN_REPS = 1
MAX_REPS = 30

#: The smallest change most gyms can actually load.
PLATE_STEP_KG = 2.5
#: Epley's constant: 1RM ~= w * (1 + reps/30). An estimate, and named as one.
EPLEY_DIVISOR = 30.0
#: Repetitions kept in reserve on the first session of a cycle.
RESERVE_REPS = 2
#: Ceiling on how much one cycle may add.
MAX_CYCLE_GAIN = 0.05


class LoadError(ValueError):
    """A reported load that cannot be used; the message is safe to show."""


@dataclass(frozen=True)
class ReportedLoad:
    """One pattern's last known performance."""

    pattern: str
    weight_kg: float
    reps: int


@dataclass(frozen=True)
class PatternLoad:
    """One suggested starting load, with the arithmetic that produced it."""

    pattern: str
    weight_kg: float
    reps: int
    estimated_1rm: float
    lines_fa: tuple[str, ...]


def _number(value: Any, *, field: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise LoadError(f"مقدار «{field}» عدد نیست.") from None
    if number != number or number in (float("inf"), float("-inf")):  # NaN / inf
        raise LoadError(f"مقدار «{field}» عدد معتبر نیست.")
    return number


def validate_loads(raw: Any, patterns: Iterable[str] | None = None) -> tuple[ReportedLoad, ...]:
    """Strict parse for the dossier boundary: a wrong number is refused, not dropped."""
    if raw in (None, (), [], {}):
        return ()
    if not isinstance(raw, (list, tuple)):
        raise LoadError("بخش بار گزارش‌شده باید فهرست باشد.")
    if patterns is None:
        # Default to the library's own vocabulary: a caller cannot bypass the list
        # by forgetting to pass it.
        from posture_ai.lab.program.library import PATTERNS

        patterns = PATTERNS
    allowed = tuple(patterns)
    seen: dict[str, ReportedLoad] = {}
    for item in raw:
        if not isinstance(item, Mapping):
            raise LoadError("هر ردیف بار باید شامل الگو، وزن و تکرار باشد.")
        pattern = str(item.get("pattern") or "").strip()
        if not pattern:
            raise LoadError("الگوی حرکت در ردیف بار خالی است.")
        if pattern not in allowed:
            raise LoadError(f"الگوی حرکت «{pattern}» مجاز نیست.")
        weight = _number(item.get("weight_kg"), field="وزن")
        reps = _number(item.get("reps"), field="تکرار")
        if not MIN_WEIGHT_KG < weight <= MAX_WEIGHT_KG:
            raise LoadError(
                f"وزن گزارش‌شده باید بیشتر از {fa_digits('0')} و حداکثر "
                f"{fa_digits('500')} کیلوگرم باشد."
            )
        if not MIN_REPS <= int(reps) <= MAX_REPS or int(reps) != reps:
            raise LoadError(
                f"تعداد تکرار باید عددی درست بین {fa_digits(str(MIN_REPS))} و "
                f"{fa_digits(str(MAX_REPS))} باشد."
            )
        seen[pattern] = ReportedLoad(pattern=pattern, weight_kg=weight, reps=int(reps))
    return tuple(seen[pattern] for pattern in sorted(seen))


def estimate_1rm(weight_kg: float, reps: int) -> float:
    """Epley's estimate. An estimate, not a measurement — every caller says so."""
    return weight_kg * (1 + reps / EPLEY_DIVISOR)


def _round_down(value: float, step: float = PLATE_STEP_KG) -> float:
    if value <= 0:
        return 0.0
    return round(int(value / step) * step, 2)


def conservative_start(one_rm: float, target_reps: int) -> float:
    """The load that should leave ``RESERVE_REPS`` in reserve at ``target_reps``."""
    effective_reps = max(1, target_reps + RESERVE_REPS)
    return _round_down(one_rm / (1 + effective_reps / EPLEY_DIVISOR))


def plan_load(
    reported: ReportedLoad, *, target_reps: int, label_fa: str
) -> PatternLoad:
    """One pattern's starting load plus the three sentences that explain it."""
    one_rm = estimate_1rm(reported.weight_kg, reported.reps)
    start = conservative_start(one_rm, target_reps)
    ceiling = round(start * (1 + MAX_CYCLE_GAIN), 2)
    lines = (
        f"{label_fa}: از گزارش خودت ({fa_digits(f'{reported.weight_kg:g}')} کیلوگرم × "
        f"{fa_digits(str(reported.reps))}) یک‌تکرار بیشینه حدود "
        f"{fa_digits(f'{one_rm:.1f}')} کیلوگرم برآورد می‌شود؛ این یک تخمین است، نه اندازه‌گیری.",
        f"{label_fa}: شروع محتاطانه {fa_digits(f'{start:g}')} کیلوگرم برای "
        f"{fa_digits(str(target_reps))} تکرار، با دست‌کم {fa_digits(str(RESERVE_REPS))} تکرار "
        "ذخیره؛ اگر آخرین ست راحت‌تر از RPE ۶ بود، این عدد پایین است.",
        f"{label_fa}: پیشرفت دوگانه — اول یک تکرار اضافه، بعد {fa_digits('2.5')} کیلوگرم؛ "
        f"سقف رشد هر چرخه حدود {fa_digits('5')} درصد، یعنی بیشتر از "
        f"{fa_digits(f'{ceiling:g}')} کیلوگرم در این چرخه نرو.",
    )
    return PatternLoad(
        pattern=reported.pattern,
        weight_kg=start,
        reps=target_reps,
        estimated_1rm=round(one_rm, 2),
        lines_fa=lines,
    )


def loads_blocked_fa(reason: str) -> tuple[str, ...]:
    """What the sheet says instead of numbers when loads are switched off."""
    return (
        "بار و پیشرفت عددی در این برنامه نیامد: " + reason + " "
        "شدت جلسه‌ها همان‌جا با RPE نوشته شده و هیچ کیلوگرمی حدس زده نشده است.",
    )


def build_load_lines(
    loads: tuple[ReportedLoad, ...],
    *,
    target_reps_by_pattern: Mapping[str, int],
    label_by_pattern: Mapping[str, str],
    blocked_reason: Optional[str] = None,
) -> tuple[str, ...]:
    """All the load sentences for one program, or the single sentence that says why not."""
    if blocked_reason:
        return loads_blocked_fa(blocked_reason)
    lines: list[str] = []
    for reported in loads:
        target = int(target_reps_by_pattern.get(reported.pattern, 8))
        label = label_by_pattern.get(reported.pattern, reported.pattern)
        lines.extend(plan_load(reported, target_reps=target, label_fa=label).lines_fa)
    return tuple(lines)


__all__ = [
    "EPLEY_DIVISOR",
    "LoadError",
    "MAX_CYCLE_GAIN",
    "MAX_REPS",
    "MAX_WEIGHT_KG",
    "MIN_REPS",
    "MIN_WEIGHT_KG",
    "PLATE_STEP_KG",
    "PatternLoad",
    "RESERVE_REPS",
    "ReportedLoad",
    "build_load_lines",
    "conservative_start",
    "estimate_1rm",
    "loads_blocked_fa",
    "plan_load",
    "validate_loads",
]
