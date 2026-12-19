"""The six goal strategies and the one registry that resolves them.

``strategy_for(goal)`` is the only way the rest of the code obtains a strategy.
Anything unknown raises, so a typo can never silently fall back to a default
goal and produce a program the person did not ask for.
"""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
)
from posture_ai.lab.program.strategies.corrective import STRATEGY as _CORRECTIVE
from posture_ai.lab.program.strategies.fat_loss import STRATEGY as _FAT_LOSS
from posture_ai.lab.program.strategies.general_fitness import STRATEGY as _GENERAL_FITNESS
from posture_ai.lab.program.strategies.health import STRATEGY as _HEALTH
from posture_ai.lab.program.strategies.hypertrophy import STRATEGY as _HYPERTROPHY
from posture_ai.lab.program.strategies.strength import STRATEGY as _STRENGTH

__all__ = [
    "GoalStrategy",
    "Prescription",
    "STRATEGIES",
    "StrategyAssessment",
    "StrategyInput",
    "strategy_for",
]

STRATEGIES: dict[str, GoalStrategy] = {
    _HEALTH.goal: _HEALTH,
    _CORRECTIVE.goal: _CORRECTIVE,
    _GENERAL_FITNESS.goal: _GENERAL_FITNESS,
    _FAT_LOSS.goal: _FAT_LOSS,
    _HYPERTROPHY.goal: _HYPERTROPHY,
    _STRENGTH.goal: _STRENGTH,
}

#: The order the UI offers them in: health first, performance last.
STRATEGY_ORDER = ("health", "corrective", "general_fitness", "fat_loss", "hypertrophy", "strength")


class UnknownGoalError(ValueError):
    """Raised when a goal has no strategy; never guessed."""


def strategy_for(goal) -> GoalStrategy:  # noqa: ANN001 - Goal | str
    key = getattr(goal, "value", goal)
    key = str(key)
    if key not in STRATEGIES:
        raise UnknownGoalError(f"no strategy for goal: {key}")
    return STRATEGIES[key]
