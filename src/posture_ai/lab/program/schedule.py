"""Week layout: which days, how far apart, and why the split looks like that.

"Three days a week" is two different programs. Monday–Wednesday–Friday lets every
muscle recover; Monday–Tuesday–Wednesday loads the same muscle again before it has
rebuilt. The difference is not cosmetic, so this module reads the chosen weekdays
and changes the split when the days are packed together:

- any two consecutive training days, and the split becomes a rotation where no
  muscle is trained on back-to-back days (push/pull/legs or upper/lower);
- at least one rest day between every pair, and the split may stay full-body;
- fewer than two days of gap between two sessions that train the same muscle is
  reported as a **conflict with the reason**, never silently accepted.

Day numbering is the person's own week: 0 = Monday … 6 = Sunday. The module does
not invent days when none are given — it returns "not specified" and the caller
keeps the count-only behaviour it had before.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional

from posture_ai.lab.program.text import fa_digits

DAY_NAMES_FA = ("دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه")

#: Two sessions that load the same muscle need this many hours between them.
MIN_GAP_HOURS = 48
HOURS_PER_DAY = 24


class ScheduleError(ValueError):
    """An impossible week; the message is safe to show."""


@dataclass(frozen=True)
class WeekSchedule:
    """The chosen days and what they force the split to be."""

    days: tuple[int, ...]
    split_name_fa: str
    consecutive: bool
    conflicts_fa: tuple[str, ...]
    lines_fa: tuple[str, ...]
    rotation_fa: tuple[str, ...] = ()


def _parse_days(raw: Iterable[object]) -> tuple[int, ...]:
    days: set[int] = set()
    for item in raw:
        try:
            value = int(str(item))
        except (TypeError, ValueError):
            raise ScheduleError("روز هفته باید عدد باشد (۰ = دوشنبه).") from None
        if not 0 <= value <= 6:
            raise ScheduleError("روز هفته باید بین ۰ و ۶ باشد.")
        days.add(value)
    return tuple(sorted(days))


def validate_days(raw: object, *, days_per_week: int) -> tuple[int, ...]:
    """Strict parse for the dossier boundary: the count must match the plan."""
    if raw in (None, (), []):
        return ()
    if not isinstance(raw, (list, tuple)):
        raise ScheduleError("روزهای تمرین باید فهرست باشند.")
    days = _parse_days(raw)
    if len(days) != days_per_week:
        raise ScheduleError(
            f"تعداد روزهای انتخاب‌شده ({fa_digits(str(len(days)))}) با تعداد روز تمرین در هفته "
            f"({fa_digits(str(days_per_week))}) یکی نیست."
        )
    return days


def _gaps(days: tuple[int, ...]) -> tuple[int, ...]:
    """Calendar gaps between consecutive sessions, wrapping around the week."""
    if len(days) < 2:
        return ()
    gaps = [days[index + 1] - days[index] for index in range(len(days) - 1)]
    gaps.append(7 - days[-1] + days[0])
    return tuple(gaps)


def analyse_week(days: Iterable[int], *, days_per_week: Optional[int] = None) -> WeekSchedule:
    """Read the week and decide what the split has to be, with the reason attached."""
    chosen = _parse_days(days)
    if not chosen:
        return WeekSchedule(
            days=(),
            split_name_fa="",
            consecutive=False,
            conflicts_fa=(),
            lines_fa=(),
        )
    if days_per_week is not None and len(chosen) != days_per_week:
        raise ScheduleError("تعداد روزها با تعداد روز تمرین در هفته یکی نیست.")

    gaps = _gaps(chosen)
    consecutive = bool(gaps) and min(gaps) == 1
    conflicts: list[str] = []
    if consecutive:
        conflicts.append(
            "دو جلسه پشت‌سرهم داری؛ اگر همان عضله در هر دو تمرین بیاید، فرصت بازسازی "
            f"{fa_digits(str(MIN_GAP_HOURS))} ساعته‌اش را ندارد."
        )

    names = "، ".join(DAY_NAMES_FA[day] for day in chosen)
    rotation: tuple[str, ...] = ()
    if consecutive:
        split = "چرخشی فشاری/کششی/پا"
        rotation = (
            "چون روزها پشت‌سرهم‌اند، هر روز یک الگوی متفاوت می‌گیرد تا هیچ عضله‌ای دو روز "
            "پیوسته بار نگیرد.",
            "روزهای سنگین یک عضله دست‌کم یک روز کامل فاصله دارند.",
        )
    elif len(chosen) >= 4:
        split = "بالا/پایین"
        rotation = (
            f"روزها با فاصله‌اند و {fa_digits(str(len(chosen)))} جلسه در هفته داری؛ تقسیم "
            "بالا/پایین، حجم هر عضله را در دو جلسه پخش می‌کند.",
        )
    else:
        split = "تمام‌بدن"
        rotation = (
            "روزها به‌اندازهٔ کافی از هم دورند؛ هر جلسه تمام‌بدن است و هر عضله در روز بعد "
            "استراحت کامل دارد.",
        )

    smallest = min(gaps) if gaps else 0
    lines = (
        f"روزهای انتخاب‌شده: {names} — کمترین فاصله بین دو جلسه "
        f"{fa_digits(str(smallest))} روز است.",
        f"نوع تقسیم با همین الگو انتخاب شد: {split}.",
    )
    return WeekSchedule(
        days=chosen,
        split_name_fa=split,
        consecutive=consecutive,
        conflicts_fa=tuple(conflicts),
        lines_fa=lines + rotation,
        rotation_fa=rotation,
    )


def spacing_ok(days: Iterable[int]) -> bool:
    """True when every pair of sessions is at least 48 hours apart."""
    chosen = _parse_days(days)
    gaps = _gaps(chosen)
    return all(gap * HOURS_PER_DAY >= MIN_GAP_HOURS for gap in gaps)


__all__ = [
    "DAY_NAMES_FA",
    "HOURS_PER_DAY",
    "MIN_GAP_HOURS",
    "ScheduleError",
    "WeekSchedule",
    "analyse_week",
    "spacing_ok",
    "validate_days",
]
