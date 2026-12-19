"""Central coaching intelligence: one authority for all six goal strategies.

``plan_program(dossier, goal=...)`` is the only entry point a caller needs. It
returns a delivered program (or a documented refusal) together with the safety
verdict, the validation report, the continuity note and the explanation sheet.

The six goal strategies live in ``posture_ai.lab.program.strategies``; they are
capabilities of this coach, not independent coaches. The safety engine
(``posture_ai.lab.program.safety`` via ``coach.safety``) has veto authority that
nothing here can override.
"""
from __future__ import annotations

from posture_ai.lab.coach.brief import CoachingBrief
from posture_ai.lab.coach.continuity import ContinuityReport
from posture_ai.lab.coach.core import CentralCoach, CoachingResult, plan_program
from posture_ai.lab.coach.explanation import Explanation
from posture_ai.lab.coach.history import HistoryRecord, TrainingHistory
from posture_ai.lab.coach.identity import (
    COACH_NAME_FA,
    COACH_NOTICE_FA,
    COACH_TAGLINE_FA,
    COACH_VERSION,
    identity_payload,
)
from posture_ai.lab.coach.profile import CoachProfile, GoalRecord
from posture_ai.lab.coach.safety import SafetyVerdict, SafetyVeto, evaluate
from posture_ai.lab.coach.validation import (
    ProgramValidationError,
    ValidationReport,
    validate_program,
)

__all__ = [
    "COACH_NAME_FA",
    "COACH_NOTICE_FA",
    "COACH_TAGLINE_FA",
    "COACH_VERSION",
    "CentralCoach",
    "CoachProfile",
    "CoachingBrief",
    "CoachingResult",
    "ContinuityReport",
    "Explanation",
    "GoalRecord",
    "HistoryRecord",
    "ProgramValidationError",
    "SafetyVerdict",
    "SafetyVeto",
    "TrainingHistory",
    "ValidationReport",
    "evaluate",
    "identity_payload",
    "plan_program",
    "validate_program",
]
