"""Deterministic, rule-based training program for one posture dossier.

This package is the program half of the one-path pipeline (plan phase 0). It was
restored from the earlier coach engine and kept *inside* ``posture_ai.lab`` so the
isolation gate still sees one self-contained package.

What the package guarantees:

* it never opens an image, measures a body or calls a model;
* posture numbers arrive through an explicit ``PostureSnapshot`` computed by the
  lab (single-image or multi-view), and a missing metric stays missing;
* the same dossier always produces the same ``program_id`` and the same days;
* a safety screen can withhold the whole program and return a referral instead;
* no output claims to identify a condition, correct one, or treat one.
"""
from __future__ import annotations

from typing import TYPE_CHECKING, Optional

from posture_ai.lab.program.constants import PROGRAM_NOTICE_FA, PROGRAM_VERSION
from posture_ai.lab.program.contracts import (
    AgeBand,
    AthleteProfile,
    CoachInputError,
    Equipment,
    Experience,
    Goal,
    MeasurementStatus,
    PostureMeasurement,
    PostureSnapshot,
    Program,
    ProgramDay,
    ProgramExercise,
    ProgramStatus,
)
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.report import render_program_html_fa, render_program_markdown_fa

if TYPE_CHECKING:  # pragma: no cover - typing only
    from posture_ai.lab.dossier import Dossier

__all__ = [
    "AgeBand",
    "AthleteProfile",
    "CoachInputError",
    "Equipment",
    "Experience",
    "Goal",
    "MeasurementStatus",
    "PROGRAM_NOTICE_FA",
    "PROGRAM_VERSION",
    "PostureMeasurement",
    "PostureSnapshot",
    "Program",
    "ProgramDay",
    "ProgramExercise",
    "ProgramStatus",
    "build_program",
    "build_program_from_dossier",
    "program_from_dossier_payload",
    "render_program_html_fa",
    "render_program_markdown_fa",
]

def _enum(value: object, enum_type, default, field_name: str):  # noqa: ANN001, ANN401
    if value in (None, ""):
        return default
    try:
        return enum_type(value)
    except ValueError as exc:
        allowed = "، ".join(item.value for item in enum_type)
        raise CoachInputError(f"{field_name} باید یکی از این‌ها باشد: {allowed}") from exc


def profile_from_dossier(dossier: "Dossier") -> AthleteProfile:
    """Turn the dossier's goals, person and safety sections into a profile.

    Only declared fields are read: an empty field falls back to the engine's
    documented default instead of guessing.
    """
    goals = dossier.goals
    person = dossier.person
    return AthleteProfile(
        goal=_enum(goals.goal, Goal, Goal.GENERAL_FITNESS, "هدف"),
        experience=_enum(goals.experience, Experience, Experience.BEGINNER, "سابقه"),
        days_per_week=int(goals.days_per_week),
        session_minutes=int(goals.session_minutes),
        equipment=_enum(goals.equipment, Equipment, Equipment.BODYWEIGHT, "تجهیزات"),
        age_band=_enum(person.age_band, AgeBand, AgeBand.ADULT_18_39, "بازهٔ سنی"),
        red_flags=tuple(dossier.safety.red_flags),
        medical_clearance=bool(dossier.safety.medical_clearance),
        include_posture_emphasis=bool(goals.include_posture_emphasis),
    )


def snapshot_from_dossier(dossier: "Dossier") -> Optional[PostureSnapshot]:
    """Posture metrics from the dossier, without reinterpretation."""
    from posture_ai.lab.program.bridge import snapshot_from_lab_report

    metrics = [dict(item) for item in dossier.posture.get("metrics", ())]
    if not metrics:
        return None
    return snapshot_from_lab_report({"metrics": metrics})


def build_program_from_dossier(dossier: "Dossier") -> Program:
    """Engine-level helper: dossier in, program (or referral) out, without the coach.

    Deterministic by construction: the profile and the posture snapshot are pure
    functions of the dossier, and the dossier's content hash is part of the
    program identity, so editing one dossier field changes the program.

    This is *not* a delivery path: it runs neither the safety veto coordination,
    nor the pre-delivery validation, nor the explanation. Anything that reaches a
    person (HTTP, CLI, notebook) must call ``posture_ai.lab.coach.plan_program``.
    """
    return build_program(
        profile_from_dossier(dossier),
        snapshot_from_dossier(dossier),
        dossier=dossier,
    )


def program_from_dossier_payload(payload: dict, *, goal: Optional[str] = None) -> dict:
    """JSON in, JSON out — through the central coach, never around it."""
    from posture_ai.lab.coach import plan_program
    from posture_ai.lab.dossier import Dossier

    dossier = Dossier.from_dict(payload)
    result = plan_program(dossier, goal=goal, persist=False)
    program = result.program
    return {
        "program": program.as_dict(),
        "program_id": program.program_id,
        "status": program.status.value,
        "markdown": render_program_markdown_fa(program),
        "html": render_program_html_fa(program),
        "dossier_sha256": dossier.content_sha256(),
        "coach": {
            "decision_id": result.decision_id,
            "goal": result.goal,
            "strategy": result.brief.strategy.goal,
            "validation": result.validation.as_dict(),
            "explanation": result.explanation.as_dict(),
        },
    }
