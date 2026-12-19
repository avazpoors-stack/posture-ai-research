"""Bridge from Coach v1 output to the «بدنه» (Badane) app content schema.

The Badane app (Flutter) ships offline JSON content:

* ``assets/content/exercises.json`` — ``id``, ``nameFa``, ``muscle``,
  ``equipment``, ``corrective``, ``tipFa``;
* ``assets/content/programs.json`` — ``id``, ``name``, ``level``,
  ``location``, ``daysPerWeek``, ``focus``, ``sessions[].exercises[]`` with
  ``exerciseId``, ``sets``, ``reps`` (int), ``restSec`` (int).

Coach v1 speaks a richer dialect: Persian rep ranges ("۸–۱۲"), time holds and
distance carries, RPE, technique notes and a safety status.  This module
translates a finished :class:`~posture_ai.coach.contracts.Program` into the
Badane shape **without inventing data**:

* ``reps`` is the lower bound of the Persian range (the app needs an integer);
  the original range travels as ``repsLabel`` so nothing is lost;
* ``unitFa`` is ``متر`` / ``ثانیه`` for distance/time work and empty for reps;
* exercise names and notes are embedded per item, so the app can render a
  program even before its catalog is updated;
* a withheld program exports with ``sessions: []`` and the reasons in the
  ``coach`` block — it is never turned into a fake workout.

The module is pure data; it measures nothing and calls no model.
"""
from __future__ import annotations

import re
from typing import Any, Iterable, Sequence

from posture_ai.coach.contracts import Program
from posture_ai.coach.library import EXERCISES, Exercise
from posture_ai.coach.policy import GOAL_LABEL_FA

BADANE_CONTENT_SCHEMA = "badane.content/1"

#: Coach muscle codes → the Persian labels already used by Badane.
BADANE_MUSCLE_LABEL_FA: dict[str, str] = {
    "quads": "پا",
    "glutes": "باسن",
    "hamstrings": "پشت ران",
    "chest": "سینه",
    "shoulders": "سرشانه",
    "back": "پشت",
    "biceps": "جلو بازو",
    "triceps": "سه‌سرو",
    "calves": "ساق",
    "core": "میان‌تنه",
}

#: Coach equipment tiers → Badane equipment labels.
BADANE_EQUIPMENT_LABEL_FA: dict[str, str] = {
    "bodyweight": "بدون وسیله",
    "dumbbells": "دمبل",
    "barbell": "هالتر",
    "machines": "دستگاه",
}

#: A few bodyweight entries actually need a band or a pull-up bar; label them
#: honestly instead of calling them «بدون وسیله».
_SPECIAL_EQUIPMENT_FA: dict[str, str] = {
    "bw_band_row": "کش",
    "bw_band_pulldown": "کش",
    "bw_band_leg_extension": "کش",
    "bw_hanging_hold": "میله بارفیکس",
    "bw_hanging_knee_raise": "میله بارفیکس",
}

_LEVELS = {
    "beginner": "beginner",
    "intermediate": "intermediate",
    "advanced": "advanced",
}

#: Home-friendly tiers stay «خانه»; barbell and machine work is «باشگاه».
_LOCATION_FA = {
    "bodyweight": "خانه",
    "dumbbells": "خانه",
    "barbell": "باشگاه",
    "machines": "باشگاه",
    "full_gym": "باشگاه",
}

_UNIT_FA = {"reps": "", "time": "ثانیه", "distance": "متر"}

_EXERCISE_BY_ID: dict[str, Exercise] = {item.id: item for item in EXERCISES}

_DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789",
)
_NUMBER = re.compile(r"\d+")


def target_reps(reps_fa: str) -> int:
    """Return an integer target for the app from a Persian rep label.

    The lower bound of a range is used (e.g. «۸–۱۲» → ۸): it is the value the
    app pre-fills and the one the user can always complete.  Labels without a
    number (should not happen in the library) fall back to 10.
    """
    numbers = [int(match) for match in _NUMBER.findall(str(reps_fa).translate(_DIGITS))]
    if not numbers:
        return 10
    return max(1, min(numbers))


def _equipment_label_fa(exercise: Exercise) -> str:
    special = _SPECIAL_EQUIPMENT_FA.get(exercise.id)
    if special:
        return special
    return BADANE_EQUIPMENT_LABEL_FA[exercise.equipment]


def to_badane_exercise(exercise: Exercise) -> dict[str, Any]:
    """One row for Badane's ``exercises.json``."""
    return {
        "id": exercise.id,
        "nameFa": exercise.name_fa,
        "muscle": BADANE_MUSCLE_LABEL_FA[exercise.muscle],
        "equipment": _equipment_label_fa(exercise),
        "corrective": False,
        "tipFa": "؛ ".join(exercise.cues[:2]) if exercise.cues else exercise.name_fa,
        # Extra fields are ignored by the current Flutter model; they document
        # the coach metadata for a later UI pass.
        "pattern": exercise.pattern,
        "measure": exercise.measure,
        "difficulty": exercise.difficulty,
    }


def to_badane_catalog(
    exercises: Sequence[Exercise] = EXERCISES,
) -> list[dict[str, Any]]:
    """The full coach library in Badane's exercise schema."""
    return [to_badane_exercise(item) for item in exercises]


def merge_badane_catalog(
    existing: Iterable[dict[str, Any]],
    catalog: Iterable[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[str]]:
    """Keep the app's current exercises and append the coach ones.

    Legacy entries (the 28 hand-written movements, including mobility and
    corrective drills) win on ID conflicts, so old programs keep working.
    Returns the merged list plus the IDs that were added.
    """
    merged = [dict(item) for item in existing]
    seen = {str(item.get("id", "")) for item in merged}
    added: list[str] = []
    for item in catalog:
        exercise_id = str(item.get("id", ""))
        if not exercise_id or exercise_id in seen:
            continue
        seen.add(exercise_id)
        merged.append(dict(item))
        added.append(exercise_id)
    return merged, added


def _session_code(index: int) -> str:
    return chr(ord("A") + index)


def _exercise_row(item: Any) -> dict[str, Any]:
    exercise = _EXERCISE_BY_ID.get(item.exercise_id)
    return {
        "exerciseId": item.exercise_id,
        "sets": int(item.sets),
        "reps": target_reps(item.reps_fa),
        "restSec": int(item.rest_seconds),
        # Badane's model reads the five keys above; these carry the rest of
        # the coach contract for the UI without breaking the parser.
        "repsLabel": item.reps_fa,
        "unitFa": _UNIT_FA.get(exercise.measure, "") if exercise else "",
        "rpe": int(item.rpe),
        "nameFa": item.name_fa,
        "noteFa": item.note_fa,
    }


def to_badane_program(program: Program) -> dict[str, Any]:
    """Convert a finished coach program into Badane's ``WorkoutProgram`` shape."""
    sessions = []
    for index, day in enumerate(program.days):
        sessions.append(
            {
                "id": _session_code(index),
                "name": day.name_fa,
                "focusFa": day.focus_label_fa,
                "estimatedMinutes": int(day.estimated_minutes),
                "exercises": [_exercise_row(item) for item in day.exercises],
            }
        )

    goal_label = GOAL_LABEL_FA.get(program.goal, program.goal)
    data: dict[str, Any] = {
        "id": program.program_id,
        "name": "برنامهٔ مربی — " + goal_label,
        "level": _LEVELS.get(program.experience, "all"),
        "location": _LOCATION_FA.get(program.equipment, "هرجا"),
        "daysPerWeek": int(program.days_per_week),
        "focus": program.split_name_fa,
        "sessions": sessions,
        "coach": {
            "schema": BADANE_CONTENT_SCHEMA,
            "status": program.status.value,
            "version": program.version,
            "noticeFa": program.notice_fa,
            "warmupFa": list(program.warmup_fa),
            "progressionFa": list(program.progression_fa),
            "safetyFa": list(program.safety_fa),
            "postureNotesFa": list(program.posture_fa),
            "postureUsed": bool(program.posture_used),
            "correctiveFa": list(program.corrective_fa),
            "dossierFa": list(program.dossier_fa),
            "dossierReferralFa": list(program.dossier_referral_fa),
            "talentFa": list(program.talent_fa),
            "weeklyVolume": [
                {"muscle": item.muscle, "labelFa": item.label_fa, "sets": item.sets}
                for item in program.weekly_volume
            ],
            "totalWeeklySets": program.total_weekly_sets,
            "withheldReasonsFa": list(program.withheld_reason_fa),
            "withheldActionsFa": list(program.withheld_actions_fa),
            "limitationsFa": list(program.limitations_fa),
            "notesFa": list(program.notes_fa),
        },
    }
    if program.is_withheld:
        # Safety first: an empty session list is the only honest workout here.
        data["sessions"] = []
        data["name"] = "برنامه صادر نشد"
    return data


def to_badane_bundle(
    program: Program,
    exercises: Sequence[Exercise] = EXERCISES,
) -> dict[str, Any]:
    """A single JSON document the app can ingest in one step."""
    return {
        "schema": BADANE_CONTENT_SCHEMA,
        "program": to_badane_program(program),
        "exercises": to_badane_catalog(exercises),
    }
