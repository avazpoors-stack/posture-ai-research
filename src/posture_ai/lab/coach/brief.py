"""The brief: every fact one plan is allowed to use, assembled once.

``CoachingBrief`` is the single input to a plan. It is built by ``CentralCoach``
from the canonical profile, the dossier, the safety verdict and the history, and
it is frozen: a strategy receives ``strategy_input`` (a plain value), never the
brief, so it cannot read the safety verdict, the history or the profile object and
cannot mutate anything.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from posture_ai.lab.coach.history import TrainingHistory
from posture_ai.lab.coach.profile import CoachProfile
from posture_ai.lab.coach.safety import SafetyVerdict
from posture_ai.lab.program.contracts import AthleteProfile
from posture_ai.lab.program.strategies import GoalStrategy, StrategyInput

__all__ = ["CoachingBrief"]


@dataclass(frozen=True)
class CoachingBrief:
    profile: CoachProfile
    goal: str
    strategy: GoalStrategy
    athlete: AthleteProfile
    safety: SafetyVerdict
    history: TrainingHistory
    intensity_cap: int
    strategy_input: StrategyInput
    dossier: object = None  # noqa: ANN401 - duck-typed Dossier
    posture: object = None  # noqa: ANN401 - PostureSnapshot | None

    @property
    def person_key(self) -> str:
        return self.profile.person_key

    @property
    def dossier_id(self) -> str:
        return str(getattr(self.dossier, "dossier_id", "") or "")

    @property
    def previous_program_id(self) -> Optional[str]:
        last = self.history.last
        return last.program_id if last else None

    def as_summary(self) -> dict:
        return {
            "person_key": self.person_key,
            "goal": self.goal,
            "strategy": self.strategy.goal,
            "intensity_cap": self.intensity_cap,
            "safety_allowed": self.safety.allowed,
            "history_count": len(self.history.records),
            "dossier_id": self.dossier_id,
            "equipment": self.profile.equipment,
            "days_per_week": self.profile.days_per_week,
            "session_minutes": self.profile.session_minutes,
        }
