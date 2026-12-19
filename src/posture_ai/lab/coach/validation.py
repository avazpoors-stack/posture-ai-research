"""Validation of every program before it is delivered.

The central coach never hands a program to the person (or the database) without
running these checks. Two kinds of finding exist:

* **errors** — a guarantee of the system is broken (a strategy escaped the
  equipment tier, an effort ceiling was exceeded, a withheld program carries
  training days). Delivery must not happen; the coach raises
  ``ProgramValidationError``. Errors are bugs, never user input problems.
* **warnings** — the program is deliverable but the reader deserves a note (a big
  volume jump, a session trimmed to fit, no posture data). They are attached to the
  explanation sheet.

The validator reads only shared policy and the brief; it never re-implements a
goal rule, so adding a strategy cannot weaken it.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from posture_ai.lab.program.library import EXERCISES
from posture_ai.lab.program.policy import (
    AGE_RPE_CAP,
    EQUIPMENT_CAPABILITIES,
    EXPERIENCE_MAX_EXERCISES,
    GOAL_RPE_CAP,
)
from posture_ai.lab.program.contracts import ProgramStatus
from posture_ai.lab.program.generator import estimate_session_minutes

__all__ = [
    "MAX_EXERCISES_PER_DAY",
    "ProgramValidationError",
    "ValidationReport",
    "validate_program",
]

#: One exercise is allowed above the experience cap for a corrective addition.
MAX_EXERCISES_PER_DAY = 9
#: Upper bound on sets for any single exercise in this product.
MAX_SETS_PER_EXERCISE = 6
#: A session may run this many minutes over the request before it is an error.
SESSION_TOLERANCE_MINUTES = 5

_EXERCISE_IDS = {exercise.id for exercise in EXERCISES}


class ProgramValidationError(RuntimeError):
    """A generated program broke a guarantee; it must not be delivered."""

    def __init__(self, errors: tuple[str, ...]) -> None:
        self.errors = tuple(errors)
        super().__init__("program validation failed: " + "; ".join(self.errors))


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    checks: tuple[str, ...] = field(default_factory=tuple)

    @property
    def ok(self) -> bool:
        return not self.errors

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "checks": list(self.checks),
        }


def validate_program(program, brief) -> ValidationReport:  # noqa: ANN001
    """Check every structural, safety and tier guarantee of one program."""
    errors: list[str] = []
    warnings: list[str] = []
    checks: list[str] = []
    profile = brief.profile
    goal = brief.goal
    caps = EQUIPMENT_CAPABILITIES[profile.equipment]

    checks.append("status_matches_safety")
    if brief.safety.veto:
        if program.status is not ProgramStatus.WITHHELD_FOR_SAFETY:
            errors.append("a vetoed request produced a program that is not withheld")
        if program.days:
            errors.append("a withheld program carries training days")
        if not program.withheld_reason_fa:
            errors.append("a withheld program has no stated reason")
        if not program.withheld_actions_fa:
            errors.append("a withheld program has no referral action")
        return ValidationReport(tuple(errors), tuple(warnings), tuple(checks))

    if program.status is ProgramStatus.WITHHELD_FOR_SAFETY:
        errors.append("a program was withheld although safety allowed it")
        return ValidationReport(tuple(errors), tuple(warnings), tuple(checks))

    checks.append("identity_is_consistent")
    if program.goal != goal:
        errors.append(f"program goal {program.goal!r} does not match the requested {goal!r}")
    if program.equipment != profile.equipment:
        errors.append("program equipment does not match the profile")
    if program.days_per_week != profile.days_per_week:
        errors.append("program days_per_week does not match the profile")
    if not program.notice_fa:
        errors.append("program has no notice")

    checks.append("days_exist")
    if not program.days:
        errors.append("a ready program has no training day")
        return ValidationReport(tuple(errors), tuple(warnings), tuple(checks))
    if len(program.days) != profile.days_per_week:
        errors.append(
            f"a {profile.days_per_week}-day request produced {len(program.days)} day(s)"
        )

    age_cap = AGE_RPE_CAP[profile.age_band]
    goal_cap = GOAL_RPE_CAP[goal]
    max_exercises = min(MAX_EXERCISES_PER_DAY, EXPERIENCE_MAX_EXERCISES[profile.experience] + 1)
    seen_day_names: set[str] = set()

    checks.append("exercises_are_library_and_tier")
    checks.append("effort_within_caps")
    checks.append("session_fits_time")
    for day in program.days:
        if day.name_fa in seen_day_names:
            errors.append(f"duplicate day name: {day.name_fa}")
        seen_day_names.add(day.name_fa)
        if len(day.exercises) > max_exercises:
            errors.append(f"day {day.name_fa} has {len(day.exercises)} exercises")
        seen_ids: set[str] = set()
        for item in day.exercises:
            if item.exercise_id not in _EXERCISE_IDS:
                errors.append(f"unknown exercise: {item.exercise_id}")
            if item.exercise_id in seen_ids:
                errors.append(f"exercise repeated inside one day: {item.exercise_id}")
            seen_ids.add(item.exercise_id)
            if item.equipment not in caps:
                errors.append(
                    f"exercise {item.exercise_id} needs {item.equipment}, tier is {profile.equipment}"
                )
            if not 1 <= item.sets <= MAX_SETS_PER_EXERCISE:
                errors.append(f"exercise {item.exercise_id} has {item.sets} sets")
            if item.rpe > goal_cap or item.rpe > age_cap or item.rpe > brief.intensity_cap:
                errors.append(
                    f"exercise {item.exercise_id} asks RPE {item.rpe} above the ceiling "
                    f"({min(goal_cap, age_cap, brief.intensity_cap)})"
                )
            if item.rest_seconds < 0:
                errors.append(f"exercise {item.exercise_id} has negative rest")
        # The validator recomputes the clock instead of trusting the stored field:
        # a program that claims to fit must actually fit.
        computed = estimate_session_minutes(list(day.exercises))
        if abs(computed - int(day.estimated_minutes or 0)) > 2:
            errors.append(
                f"day {day.name_fa} reports {day.estimated_minutes} minutes but the plan needs {computed}"
            )
        if computed > profile.session_minutes + SESSION_TOLERANCE_MINUTES:
            errors.append(
                f"day {day.name_fa} needs {computed} minutes for a "
                f"{profile.session_minutes}-minute session"
            )
        elif computed > profile.session_minutes:
            warnings.append(
                f"روز «{day.name_fa}» کمی بیشتر از زمان درخواستی برآورد شده است؛ در صورت خستگی یک حرکت آخر را حذف کن."
            )

    if not profile.include_posture_emphasis and program.posture_used:
        errors.append("posture was used although the profile turned emphasis off")

    checks.append("posture_claims_are_honest")
    if program.posture_used and not any(signal.used_in_program for signal in program.posture_signals):
        errors.append("program claims posture use without a used signal")
    if any(signal.used_in_program for signal in program.posture_signals) and not program.posture_used:
        warnings.append("سیگنال پاسچر در انتخاب حرکت استفاده شد؛ پرچم استفاده در خلاصه روشن نیست.")

    checks.append("volume_is_reported")
    if not program.weekly_volume:
        warnings.append("حجم هفتگی هر گروه عضلانی گزارش نشده است.")

    return ValidationReport(tuple(errors), tuple(warnings), tuple(checks))
