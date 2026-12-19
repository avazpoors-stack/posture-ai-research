"""Continuity between the previous program and the one being delivered.

Continuity is not "remember the old file": it is the coach being able to say what
changed, why the new plan is safe to start from the old one, and what the person
should keep doing. The report below is computed from the history row plus the new
program — no goal rule is re-implemented here.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

__all__ = ["ContinuityReport", "compare"]

#: A jump larger than this in weekly working sets deserves an explicit warning.
VOLUME_JUMP_FRACTION = 0.25


@dataclass(frozen=True)
class ContinuityReport:
    previous_program_id: Optional[str] = None
    previous_goal: Optional[str] = None
    goal_changed: bool = False
    same_as_previous: bool = False
    volume_delta_sets: float = 0.0
    volume_delta_fraction: float = 0.0
    notes_fa: tuple[str, ...] = ()
    warnings_fa: tuple[str, ...] = ()

    @property
    def first_program(self) -> bool:
        return self.previous_program_id is None

    def as_dict(self) -> dict[str, Any]:
        return {
            "previous_program_id": self.previous_program_id,
            "previous_goal": self.previous_goal,
            "goal_changed": self.goal_changed,
            "same_as_previous": self.same_as_previous,
            "volume_delta_sets": self.volume_delta_sets,
            "volume_delta_fraction": self.volume_delta_fraction,
            "first_program": self.first_program,
            "notes_fa": list(self.notes_fa),
            "warnings_fa": list(self.warnings_fa),
        }


def compare(
    program,  # noqa: ANN001 - Program
    *,
    previous_program_id: Optional[str],
    previous_goal: Optional[str],
    previous_weekly_sets: Optional[float],
    previous_program_id_of_this: Optional[str] = None,
) -> ContinuityReport:
    """Describe the step from the previous delivered program to this one."""
    notes: list[str] = []
    warnings: list[str] = []
    if previous_program_id is None:
        notes.append("این نخستین برنامهٔ ثبت‌شدهٔ این شخص است؛ نقطهٔ شروع همین امسال ثبت می‌شود.")
        return ContinuityReport(notes_fa=tuple(notes))

    goal_changed = bool(previous_goal and previous_goal != program.goal)
    same_as_previous = bool(previous_program_id_of_this and previous_program_id_of_this == program.program_id)
    total = float(program.total_weekly_sets or 0)
    delta = 0.0
    fraction = 0.0
    if previous_weekly_sets:
        delta = round(total - float(previous_weekly_sets), 1)
        fraction = round(delta / float(previous_weekly_sets), 3)

    if goal_changed:
        notes.append(
            f"هدف از «{previous_goal}» به «{program.goal}» تغییر کرد؛ پرونده، سابقهٔ تمرین و قواعد ایمنی "
            "همان قبلی است و فقط استراتژی برنامه عوض شده است."
        )
    else:
        notes.append("هدف تغییر نکرده است؛ همین مسیر تخصصی با سابقهٔ جدید ادامه پیدا می‌کند.")

    if same_as_previous:
        notes.append("ورودی‌ها از برنامهٔ قبلی تفاوت نداشتند، پس برنامه عیناً همان قبلی است (سقط قطعیت).")
    else:
        notes.append(f"برنامهٔ قبلی این شخص «{previous_goal or '—'}» بود و شناسهٔ آن در سابقه ثبت است.")

    if previous_weekly_sets and fraction > VOLUME_JUMP_FRACTION:
        warnings.append(
            f"حجم هفتگی حدود {(fraction * 100):.0f} درصد بیشتر از برنامهٔ قبلی است؛ هفتهٔ اول را با "
            "همین الگو اما با RPE یک پله پایین‌تر شروع کن."
        )
    elif previous_weekly_sets and delta < 0 and not goal_changed:
        notes.append(
            "حجم هفتگی کمی کمتر از برنامهٔ قبلی است؛ این کاهش عمدی است تا با محدودیت‌های تازه هم‌خوان باشد."
        )
    return ContinuityReport(
        previous_program_id=previous_program_id,
        previous_goal=previous_goal,
        goal_changed=goal_changed,
        same_as_previous=same_as_previous,
        volume_delta_sets=delta,
        volume_delta_fraction=fraction,
        notes_fa=tuple(notes),
        warnings_fa=tuple(warnings),
    )
