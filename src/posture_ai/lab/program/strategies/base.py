"""The six goal strategies: one interface, six specialised rule sets.

A *goal strategy* owns only what is genuinely specific to one training goal:

* what it looks at during assessment (``assess``),
* how many sets / which repetition range / which RPE and rest it prescribes
  (``prescribe``),
* how it re-orders candidate exercises (``bias``),
* how it words progression (``progression``).

Everything shared — the safety screen, the equipment tiers, the exercise
library, difficulty limits, the session time budget, warm-ups, volume
accounting, posture bands, the notice and the validation — stays in the shared
modules and is never copied into a strategy. A strategy therefore cannot loosen
safety, invent an exercise, or see the safety verdict: it only receives a
``StrategyInput`` with the facts it is allowed to reason about.

``CentralCoach`` (``posture_ai.lab.coach``) selects exactly one strategy per
plan. Switching the goal swaps the strategy and leaves the person, the shared
profile, the safety policies and the delivery machinery untouched.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Sequence, runtime_checkable

__all__ = [
    "GoalStrategy",
    "Prescription",
    "StrategyAssessment",
    "StrategyInput",
    "prescribe_from_tables",
]


@dataclass(frozen=True)
class StrategyInput:
    """Everything a strategy is allowed to know — no safety verdict, no history."""

    goal: str
    experience: str
    session_minutes: int
    days_per_week: int
    equipment: str
    age_band: str
    conservative: bool
    include_posture_emphasis: bool
    #: True when the posture snapshot has at least one usable signal.
    posture_available: bool = False
    #: The highest RPE this person may reach (shared policy, already computed).
    intensity_cap: int = 6
    #: Dossier context, already reduced to facts (never a clinical claim).
    reported_findings: tuple[str, ...] = ()


@dataclass(frozen=True)
class Prescription:
    """Sets, repetitions, effort and rest for one exercise role."""

    sets: int
    reps_fa: str
    rpe: int
    rest_seconds: int


@dataclass(frozen=True)
class StrategyAssessment:
    """What the strategy decided to look at, and why."""

    goal: str
    label_fa: str
    #: One sentence the reader sees in the explanation sheet.
    focus_fa: str
    #: Which part of the dossier/assessment this goal actually uses.
    uses_posture: bool
    uses_corrective_mapping: bool
    #: Muscles this goal puts first (labels, not treatment targets).
    priority_muscles: tuple[str, ...]
    #: Evidence lines: what was read and what was deliberately ignored.
    evidence_fa: tuple[str, ...]
    #: What this goal does *not* claim, in one sentence.
    limits_fa: str

    def as_dict(self) -> dict:
        return {
            "goal": self.goal,
            "label_fa": self.label_fa,
            "focus_fa": self.focus_fa,
            "uses_posture": self.uses_posture,
            "uses_corrective_mapping": self.uses_corrective_mapping,
            "priority_muscles": list(self.priority_muscles),
            "evidence_fa": list(self.evidence_fa),
            "limits_fa": self.limits_fa,
        }


@runtime_checkable
class GoalStrategy(Protocol):
    """The whole surface a goal strategy is allowed to touch."""

    goal: str
    label_fa: str
    summary_fa: str

    def assess(self, data: StrategyInput) -> StrategyAssessment: ...

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription: ...

    def bias(
        self,
        pool: Sequence,  # noqa: ANN401 - library.Exercise, imported lazily
        pattern: str,
        data: StrategyInput,
    ) -> list: ...

    def progression(self, data: StrategyInput) -> tuple[str, ...]: ...

    def wants_corrective(self, data: StrategyInput) -> bool: ...

    def wants_posture(self, data: StrategyInput) -> bool: ...


def prescribe_from_tables(goal: str, kind: str, experience: str) -> Prescription:
    """The shared prescription skeleton; a strategy only supplies its goal.

    Sets, repetition ranges, effort and rest live in ``policy`` per goal and are
    *data*. Keeping the lookup here means no strategy re-implements the same
    three-branch logic — a strategy with a genuinely different structure can still
    override ``prescribe``.
    """
    from posture_ai.lab.program.policy import (
        COMPOUND_REPS_FA,
        COMPOUND_RPE,
        COMPOUND_SETS,
        CORE_SETS,
        ISOLATION_REPS_FA,
        ISOLATION_SETS,
        REST_SECONDS,
    )

    if kind == "core":
        return Prescription(
            sets=CORE_SETS[experience],
            reps_fa="۱۰–۱۵",
            rpe=6,
            rest_seconds=REST_SECONDS[goal]["core"],
        )
    if kind == "isolation":
        return Prescription(
            sets=ISOLATION_SETS[experience],
            reps_fa=ISOLATION_REPS_FA[goal],
            rpe=8,
            rest_seconds=REST_SECONDS[goal]["isolation"],
        )
    return Prescription(
        sets=COMPOUND_SETS[goal][experience],
        reps_fa=COMPOUND_REPS_FA[goal][experience],
        rpe=COMPOUND_RPE[goal][experience],
        rest_seconds=REST_SECONDS[goal]["compound"],
    )
