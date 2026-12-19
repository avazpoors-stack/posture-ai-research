"""Weekly cycles: a plan that lasts longer than seven days.

A single week is the unit the engine builds; a *cycle* is the unit a person
trains. This module adds the second without duplicating the first:

* every week is built by the same ``build_program`` with the same strategy,
  equipment tier, session budget and safety cap;
* the only thing that changes between weeks is the ``WeekPlan`` wave — one extra
  set on the primary lift for the progress weeks, one fewer set, one fewer
  exercise and a lower effort target for the deload;
* effort can never rise above the safety cap, because ``WeekPlan`` refuses a
  positive ``rpe_delta`` and the generator clamps it anyway;
* the cycle's own words (how much volume the peak reaches, how much lighter the
  deload is) are computed from the built weeks, never asserted by hand.

Determinism is kept: the seed is the dossier's, so all weeks of one cycle train
the same exercises, and the ids derive from the dossier plus the week index.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Optional

from posture_ai.lab.program.contracts import Program, WeekPlan
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.text import fa_digits
from posture_ai.lab.program.strategies import GoalStrategy

__all__ = [
    "DEFAULT_WEEKS",
    "MAX_WEEKS",
    "Cycle",
    "build_cycle",
    "week_plans",
]

DEFAULT_WEEKS = 4
MAX_WEEKS = 8

#: Extra sets on the primary lift per progress week. One set: the session budget
#: is fixed, and an engine that cannot fit the extra set holds the peak instead
#: of deleting a movement (which would make the "harder" week shorter).
_RAMP = {index: 1 for index in range(2, MAX_WEEKS + 1)}

_WEEK_LABEL_FA = {
    "base": "هفتهٔ {index} — پایه",
    "progress": "هفتهٔ {index} — پیشرفت",
    "hold": "هفتهٔ {index} — تثبیت",
    "deload": "هفتهٔ {index} — سبک (دلود)",
}


@dataclass(frozen=True)
class Cycle:
    """A whole cycle: several built weeks plus the words that describe them."""

    cycle_id: str
    goal: str
    weeks: tuple[Program, ...]
    plans: tuple[WeekPlan, ...]
    notes_fa: tuple[str, ...]

    @property
    def base(self) -> Program:
        return self.weeks[0]

    @property
    def deload(self) -> Optional[Program]:
        return self.weeks[-1] if self.plans[-1].is_deload else None

    @property
    def weekly_sets(self) -> tuple[int, ...]:
        return tuple(week.total_weekly_sets for week in self.weeks)

    @property
    def peak_sets(self) -> int:
        return max(self.weekly_sets) if self.weekly_sets else 0

    @property
    def retest_fa(self) -> str:
        """What the week *after* the cycle is for — a retest, not a fifth week."""
        if len(self.weeks) == 1:
            return ""
        return (
            "هفتهٔ بعد، هفتهٔ تمرین نیست: همان عکس‌ها و همان فرم را دوباره پر کن تا "
            "چرخهٔ بعد با اعداد تازه ساخته شود؛ اگر هفته‌ای را نیمه‌کاره گذاشتی، همان را تکرار کن."
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "cycle_id": self.cycle_id,
            "goal": self.goal,
            "weeks": [
                {
                    "index": week.week_index,
                    "label_fa": week.week_label_fa,
                    "program_id": week.program_id,
                    "status": week.status.value,
                    "total_weekly_sets": week.total_weekly_sets,
                    "is_deload": plan.is_deload,
                    "note_fa": week.week_note_fa,
                }
                for week, plan in zip(self.weeks, self.plans)
            ],
            "weekly_sets": list(self.weekly_sets),
            "peak_sets": self.peak_sets,
            "notes_fa": list(self.notes_fa),
            "retest_fa": self.retest_fa,
        }


def _clamped_weeks(weeks: int) -> int:
    if isinstance(weeks, bool) or not isinstance(weeks, int):
        raise ValueError("weeks must be an integer")
    return max(1, min(MAX_WEEKS, weeks))


def week_plans(weeks: int, *, hold: bool = False) -> tuple[WeekPlan, ...]:
    """The wave for a cycle of ``weeks`` weeks. The last week is always a deload.

    ``hold`` is the honest answer to a report of "hard" or "pain": the progress
    weeks keep the base volume instead of adding a set. The peak is held, the
    deload stays, and no week gains volume the person said they could not take.
    """
    total = _clamped_weeks(weeks)
    if total == 1:
        return (
            WeekPlan(
                index=1,
                label_fa=_WEEK_LABEL_FA["base"].format(index=fa_digits("1")),
                total_weeks=1,
            ),
        )

    plans: list[WeekPlan] = []
    for index in range(1, total + 1):
        if index == total:
            plans.append(
                WeekPlan(
                    index=index,
                    label_fa=_WEEK_LABEL_FA["deload"].format(index=fa_digits(str(index))),
                    sets_delta=-1,
                    rpe_delta=-2,
                    note_fa="هفتهٔ سبک برای بازیابی: یک حرکت کمتر، یک ست کمتر و دو پله RPE پایین‌تر.",
                    is_deload=True,
                    total_weeks=total,
                )
            )
        elif index == 1:
            plans.append(
                WeekPlan(
                    index=1,
                    label_fa=_WEEK_LABEL_FA["base"].format(index=fa_digits("1")),
                    total_weeks=total,
                )
            )
        elif hold:
            plans.append(
                WeekPlan(
                    index=index,
                    label_fa=_WEEK_LABEL_FA["hold"].format(index=fa_digits(str(index))),
                    total_weeks=total,
                    note_fa=(
                        "چون هفتهٔ قبل سنگین بود یا درد داشتی، حجم این هفته بالا نمی‌رود؛ "
                        "همان حجم را با اجرای تمیزتر تکرار کن."
                    ),
                )
            )
        else:
            plans.append(
                WeekPlan(
                    index=index,
                    label_fa=_WEEK_LABEL_FA["progress"].format(index=fa_digits(str(index))),
                    sets_delta=_RAMP.get(index, 1),
                    total_weeks=total,
                    note_fa="یک ست به حرکت اصلی هر روز اضافه می‌شود؛ اگر فرم افت کرد، همان هفتهٔ قبل را تکرار کن.",
                )
            )
    return tuple(plans)


def _cycle_id(goal: str, base_program_id: str, weeks: int) -> str:
    payload = f"{goal}|{base_program_id}|{weeks}|cycle/1"
    return "cyc_" + hashlib.sha256(payload.encode("utf-8")).hexdigest()[:12]


def _cycle_notes_fa(plans: tuple[WeekPlan, ...], weeks: tuple[Program, ...]) -> tuple[str, ...]:
    """Describe the built cycle with its own numbers."""
    if len(weeks) == 1:
        return ()
    sets = [week.total_weekly_sets for week in weeks]
    base = sets[0]
    peak = max(sets)
    last = weeks[-1]
    total_fa = fa_digits(str(len(weeks)))
    notes = [
        f"این یک چرخهٔ {total_fa} هفته‌ای است: هفتهٔ ۱ پایه، هفته‌های میانی پیشرفت و هفتهٔ "
        f"{total_fa} سبک (دلود).",
    ]
    if peak > base:
        notes.append(
            f"حجم هفتگی از {fa_digits(str(base))} ست در هفتهٔ ۱ به اوج {fa_digits(str(peak))} ست می‌رسد و "
            f"در هفتهٔ سبک {fa_digits(str(last.total_weekly_sets))} ست است."
        )
    else:
        notes.append(
            f"در بودجهٔ زمانی این جلسه، اوج همان {fa_digits(str(peak))} ست هفتهٔ ۱ است؛ "
            "جای ست بیشتر، کیفیت اجرا و تکرار هفته‌های بعد است."
        )
    deload_plan = plans[-1]
    if last.total_weekly_sets < peak:
        drop = round((peak - last.total_weekly_sets) / peak * 100)
        notes.append(
            f"هفتهٔ سبک {fa_digits(str(drop))} درصد کمتر از هفتهٔ اوج است؛ هدفش بازیابی است، نه پیشرفت."
        )
    else:
        notes.append(
            "در این هدف، دلود در تعداد ست تفاوت بزرگی نمی‌سازد؛ افت عمدی در شدت (RPE) و در یک حرکت کمتر است."
        )
    if deload_plan.rpe_delta:
        notes.append(
            "در همهٔ هفته‌ها سقف شدت همان سقف ایمنی است؛ هفتهٔ سبک فقط پایین‌تر می‌رود و هیچ هفته‌ای از آن بالا نمی‌زند."
        )
    notes.append(
        "اگر یک هفته را از دست دادی، به هفتهٔ بعد نپر؛ همان هفته را تکرار کن و بعد جلو برو."
    )
    return tuple(notes)


def build_cycle(
    profile,  # noqa: ANN001 - AthleteProfile
    posture=None,  # noqa: ANN001 - PostureSnapshot | None
    dossier=None,  # noqa: ANN001 - Dossier | None
    *,
    weeks: int = DEFAULT_WEEKS,
    strategy: Optional[GoalStrategy] = None,
    hold: bool = False,
) -> Cycle:
    """Build ``weeks`` programs with one shared wave and one shared identity.

    ``hold`` comes from the person's own feedback (see ``coach.feedback``): a
    report of "hard" or "pain" keeps the peak where it is instead of adding a set.
    """
    plans = week_plans(weeks, hold=hold)
    built: list[Program] = []
    lock: dict[int, tuple[str, ...]] = {}
    for plan in plans:
        built.append(
            build_program(
                profile,
                posture,
                dossier,
                strategy=strategy,
                week=plan,
                lock_days=lock or None,
            )
        )
        if plan.index == 1:
            lock = {
                index: tuple(item.exercise_id for item in day.exercises)
                for index, day in enumerate(built[0].days)
            }
    goal = built[0].goal
    return Cycle(
        cycle_id=_cycle_id(goal, built[0].program_id, len(built)),
        goal=goal,
        weeks=tuple(built),
        plans=plans,
        notes_fa=_cycle_notes_fa(plans, tuple(built)),
    )
