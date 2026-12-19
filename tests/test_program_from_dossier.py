"""The program engine restored into the lab: deterministic, safe, dossier-driven."""
from __future__ import annotations

import json

import pytest

from posture_ai.lab.dossier import Dossier, metric_row
from posture_ai.lab.program import (
    PROGRAM_NOTICE_FA,
    PROGRAM_VERSION,
    AthleteProfile,
    CoachInputError,
    Equipment,
    Experience,
    Goal,
    ProgramStatus,
    build_program,
    build_program_from_dossier,
    render_program_html_fa,
    render_program_markdown_fa,
)


def _dossier(**overrides) -> Dossier:
    payload = {
        "person": {"person_key": "p_demo", "age_band": "adult_18_39", "height_cm": 178, "weight_kg": 74},
        "goals": {
            "goal": "corrective",
            "experience": "beginner",
            "days_per_week": 3,
            "session_minutes": 45,
            "equipment": "dumbbells",
            "include_posture_emphasis": True,
        },
        "posture": {
            "source": "multiview",
            "metrics": [
                metric_row("F01", status="valid", view="front", value=3.6, unit="degrees", name_fa="اختلاف ارتفاع شانه"),
                metric_row("F03", status="not_assessable", view="front", reason_fa="لگن دیده نشد."),
            ],
            "coverage": {"evaluated": 1, "not_evaluated": 1, "total": 2},
        },
        "safety": {"red_flags": []},
        "context": {},
    }
    payload.update(overrides)
    return Dossier.from_dict(payload)


def test_the_same_dossier_always_builds_the_same_program():
    first = build_program_from_dossier(_dossier())
    second = build_program_from_dossier(_dossier())
    assert first.program_id == second.program_id
    assert first.as_dict() == second.as_dict()
    assert first.program_id.startswith("prog_")


def test_editing_the_dossier_changes_the_program_identity():
    base = build_program_from_dossier(_dossier())
    edited = build_program_from_dossier(
        _dossier(goals={**_dossier().goals.as_dict(), "days_per_week": 4})
    )
    assert base.program_id != edited.program_id


def test_a_ready_program_has_days_and_keeps_the_notice():
    program = build_program_from_dossier(_dossier())
    assert program.status is ProgramStatus.READY
    assert len(program.days) == 3
    assert program.notice_fa == PROGRAM_NOTICE_FA
    assert program.version == PROGRAM_VERSION
    assert program.total_weekly_sets > 0


def test_a_red_flag_withholds_the_program_and_refers():
    program = build_program_from_dossier(_dossier(safety={"red_flags": ["chest_pain"]}))
    assert program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert program.days == ()
    assert program.withheld_reason_fa
    assert program.withheld_actions_fa
    assert program.status_label_fa


def test_an_unassessed_metric_stays_unassessed_in_the_program():
    program = build_program_from_dossier(_dossier())
    statuses = {signal.measurement_id: signal for signal in program.posture_signals}
    assert "F03" not in {item.measurement_id for item in program.posture_signals if item.used_in_program}
    assert statuses  # F01 is present and usable
    dumped = json.dumps(program.as_dict(), ensure_ascii=False)
    assert "None" not in dumped.replace("null", "")


def test_the_dossier_posture_rows_reach_the_engine():
    """The bridge must read the dossier's own vocabulary (``valid``), not only the
    multi-view report's (``evaluated``); otherwise every number is silently lost."""
    program = build_program_from_dossier(_dossier())
    assert program.posture_used is True
    assert any(signal.used_in_program for signal in program.posture_signals)
    assert program.corrective_fa


def test_no_posture_data_still_builds_a_general_program():
    program = build_program_from_dossier(_dossier(posture={"source": "none", "metrics": []}))
    assert program.status is ProgramStatus.READY
    assert program.posture_used is False


def test_the_profile_comes_from_the_dossier_not_from_the_caller():
    program = build_program_from_dossier(
        _dossier(
            goals={
                "goal": "strength",
                "experience": "advanced",
                "days_per_week": 4,
                "session_minutes": 75,
                "equipment": "full_gym",
                "include_posture_emphasis": True,
            }
        )
    )
    assert program.goal == "strength"
    assert program.experience == "advanced"
    assert program.days_per_week == 4
    assert len(program.days) == 4


def test_reported_lab_findings_only_tighten_the_ceiling():
    plain = build_program_from_dossier(_dossier(context={}))
    reported = build_program_from_dossier(_dossier(context={"lab_reported": ["diabetes"]}))
    assert reported.seed == plain.seed
    assert any("پزشک" in line for line in reported.dossier_referral_fa)


def test_the_engine_still_refuses_invalid_profile_input():
    with pytest.raises(CoachInputError):
        build_program(AthleteProfile(goal=Goal.HEALTH, experience=Experience.BEGINNER, days_per_week=9))


def test_the_equipment_choice_is_respected():
    bodyweight = build_program_from_dossier(
        _dossier(goals={**_dossier().goals.as_dict(), "equipment": "bodyweight"})
    )
    for day in bodyweight.days:
        for item in day.exercises:
            assert item.equipment in {"bodyweight", "none", ""}


def test_markdown_and_html_reports_are_persian_and_printable():
    program = build_program_from_dossier(_dossier())
    markdown = render_program_markdown_fa(program)
    html = render_program_html_fa(program)
    assert "# برنامهٔ تمرینی" in markdown
    assert "<table>" in html
    assert PROGRAM_NOTICE_FA in html
    assert "dir=\"rtl\"" in html


def test_a_withheld_program_prints_the_referral_not_a_table():
    program = build_program_from_dossier(_dossier(safety={"red_flags": ["chest_pain"]}))
    html = render_program_html_fa(program)
    assert "<table>" not in html
    assert "برنامه صادر نشد" in html


def test_the_payload_helper_returns_the_same_identity():
    from posture_ai.lab.program import program_from_dossier_payload

    payload = _dossier().as_dict()
    first = program_from_dossier_payload(payload)
    second = program_from_dossier_payload(payload)
    assert first["program_id"] == second["program_id"]
    assert first["status"] == "ready"
    assert first["dossier_sha256"] == _dossier().content_sha256()
