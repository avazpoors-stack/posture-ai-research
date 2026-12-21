"""The one vocabulary the intake form is allowed to show.

The web page used to carry its own hard-written lists of goals, equipment and
safety flags. They drifted from the policy tables: four goals the dossier refuses
were still offered, three real goals were not, `bands` was offered although no
such tier exists, and three safety codes were sent that the engine did not know —
so ticking «بارداری» broke program creation instead of refusing it.

This module builds the form options **from the policy tables**, so the screen can
only offer what the engine accepts. A test compares the two directions: every
option is accepted, and every accepted code is offered.
"""
from __future__ import annotations

from typing import Any

from posture_ai.lab.program.contracts import AgeBand, Equipment, Experience, Goal
from posture_ai.lab.program.policy import (
    AGE_LABEL_FA,
    EQUIPMENT_LABEL_FA,
    EXPERIENCE_LABEL_FA,
    GOAL_LABEL_FA,
    RED_FLAGS,
    RED_FLAG_SEVERITY_FA,
)
from posture_ai.lab.program.library import PATTERNS
from posture_ai.lab.program.readiness import (
    SLEEP_CHOICES,
    SLEEP_LABEL_FA,
    STRESS_CHOICES,
    STRESS_LABEL_FA,
)
from posture_ai.lab.program.schedule import DAY_NAMES_FA
from posture_ai.lab.program.preferences import (
    MAX_PRIORITY_MUSCLES,
    PATTERN_LABEL_FA,
    PAIN_AREAS,
    PAIN_AREAS_LABEL_FA,
    PRIORITY_MUSCLES,
    PRIORITY_MUSCLE_LABEL_FA,
)
from posture_ai.lab.program.vocabulary import REPORTED_CONDITIONS

__all__ = [
    "DAYS_PER_WEEK_CHOICES",
    "SESSION_MINUTE_CHOICES",
    "lab_form_options",
]

#: Fixed by ``AthleteProfile`` — the form cannot invent new values.
DAYS_PER_WEEK_CHOICES = (2, 3, 4, 5, 6)
SESSION_MINUTE_CHOICES = (30, 45, 60, 75, 90)

_GOAL_ORDER = tuple(goal.value for goal in Goal)
_EXPERIENCE_ORDER = tuple(item.value for item in Experience)
_EQUIPMENT_ORDER = tuple(item.value for item in Equipment)
_AGE_ORDER = tuple(item.value for item in AgeBand)


#: The form says out loud what the safety rule does, instead of hiding the option.
_LABEL_SUFFIX_FA = {"under_18": " — برنامه صادر نمی‌شود"}


def _labeled(values: tuple[str, ...], labels: dict[str, str]) -> list[dict[str, str]]:
    return [
        {"value": value, "label_fa": labels[value] + _LABEL_SUFFIX_FA.get(value, "")}
        for value in values
        if value in labels
    ]


def lab_form_options() -> dict[str, Any]:
    """Everything the intake form may offer, in the order it should appear."""
    return {
        "goals": _labeled(_GOAL_ORDER, GOAL_LABEL_FA),
        "experience": _labeled(_EXPERIENCE_ORDER, EXPERIENCE_LABEL_FA),
        "equipment": _labeled(_EQUIPMENT_ORDER, EQUIPMENT_LABEL_FA),
        "age_bands": _labeled(_AGE_ORDER, AGE_LABEL_FA),
        "days_per_week": list(DAYS_PER_WEEK_CHOICES),
        "session_minutes": list(SESSION_MINUTE_CHOICES),
        "red_flags": [
            {
                "value": code,
                "label_fa": entry["label_fa"],
                "severity": entry["severity"],
                "hint_fa": RED_FLAG_SEVERITY_FA.get(entry["severity"], ""),
            }
            for code, entry in RED_FLAGS.items()
        ],
        "reported": [
            {"value": code, "label_fa": label}
            for code, label in REPORTED_CONDITIONS.items()
            if code != "none"
        ],
        # The two optional answers that make the plan this person's plan. They are
        # not safety inputs and not medical terms: eight joints, ten muscles.
        "priority_muscles": _labeled(PRIORITY_MUSCLES, PRIORITY_MUSCLE_LABEL_FA),
        "max_priority_muscles": MAX_PRIORITY_MUSCLES,
        "pain_areas": _labeled(PAIN_AREAS, PAIN_AREAS_LABEL_FA),
        # Phase E: the two numbers/shapes the person may send. Both optional, and the
        # engine prints no kilogram that did not come from `loads`.
        "load_patterns": _labeled(PATTERNS, PATTERN_LABEL_FA),
        "load_limits": {"min_weight_kg": 0.0, "max_weight_kg": 500.0, "min_reps": 1, "max_reps": 30},
        "readiness": {
            "sleep": _labeled(SLEEP_CHOICES, SLEEP_LABEL_FA),
            "stress": _labeled(STRESS_CHOICES, STRESS_LABEL_FA),
        },
        "cycle_questions": [
            {"value": "sets_done", "label_fa": "چند ست از برنامه انجام شد؟"},
            {"value": "actual_rpe", "label_fa": "آخرین ست چقدر سخت بود؟ (RPE)"},
            {"value": "new_pain", "label_fa": "درد تازه‌ای شروع شد؟"},
        ],
        "training_days": [
            {"value": index, "label_fa": name} for index, name in enumerate(DAY_NAMES_FA)
        ],
        "defaults": {
            "goal": "health",
            "experience": "beginner",
            "equipment": "dumbbells",
            "age_band": "adult_18_39",
            "days_per_week": 3,
            "session_minutes": 45,
        },
    }
