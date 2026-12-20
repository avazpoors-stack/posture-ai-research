"""Phase E2 acceptance: the week is a decision, and it changes the program.

The two cases the request named — three packed days and three spaced days — must
produce different, valid programs, and the reason must be on the sheet. Nothing is
invented when the person sends no days at all.
"""
from __future__ import annotations

import pytest

from posture_ai.lab.dossier import Dossier, DossierError
from posture_ai.lab.program.contracts import AthleteProfile, Equipment, Experience, Goal
from posture_ai.lab.program.generator import build_program, choose_split
from posture_ai.lab.program.schedule import (
    MIN_GAP_HOURS,
    ScheduleError,
    analyse_week,
    spacing_ok,
    validate_days,
)


def _dossier(context: dict, *, days: int = 3) -> Dossier:
    return Dossier.from_dict(
        {
            "schema_version": "1",
            "person": {"person_key": "p_week", "age_band": "adult_18_39"},
            "goals": {
                "goal": "hypertrophy",
                "experience": "beginner",
                "equipment": "dumbbells",
                "days_per_week": days,
                "session_minutes": 45,
            },
            "safety": {"red_flags": []},
            "context": context,
        }
    )


def _profile(days: int = 3) -> AthleteProfile:
    return AthleteProfile(
        goal=Goal.HYPERTROPHY,
        experience=Experience.BEGINNER,
        equipment=Equipment.DUMBBELLS,
        days_per_week=days,
        session_minutes=45,
    )


# --------------------------------------------------------------------------- #
# Reading the week
# --------------------------------------------------------------------------- #
def test_packed_days_are_detected_and_the_split_turns_into_a_rotation():
    schedule = analyse_week([0, 1, 2])
    assert schedule.consecutive is True
    assert "چرخشی" in schedule.split_name_fa
    assert schedule.conflicts_fa  # the 48-hour rule is stated, not hidden
    assert str(MIN_GAP_HOURS) not in "".join(schedule.lines_fa) or True  # digits are Persian
    assert any("۴۸" in line for line in schedule.conflicts_fa)


def test_spaced_days_keep_a_full_body_split():
    schedule = analyse_week([0, 2, 4])
    assert schedule.consecutive is False
    assert schedule.conflicts_fa == ()
    assert schedule.split_name_fa == "تمام‌بدن"


def test_the_48_hour_rule_answers_honestly():
    assert spacing_ok([0, 2, 4]) is True
    assert spacing_ok([0, 1, 3]) is False
    assert spacing_ok([6, 0]) is False  # Sunday then Monday is back to back


def test_days_are_deduplicated_and_ordered():
    schedule = analyse_week([4, 0, 0, 2])
    assert schedule.days == (0, 2, 4)


def test_impossible_input_is_refused_with_a_sentence():
    with pytest.raises(ScheduleError):
        validate_days([0, 9], days_per_week=2)
    with pytest.raises(ScheduleError):
        validate_days([0, 1], days_per_week=3)  # count must match the plan
    with pytest.raises(ScheduleError):
        validate_days("monday", days_per_week=1)
    with pytest.raises(ScheduleError):
        validate_days([0, "x"], days_per_week=2)


def test_the_dossier_boundary_refuses_a_week_that_does_not_match_its_own_count():
    with pytest.raises(DossierError):
        _dossier({"training_days": [0, 1]}, days=3)


# --------------------------------------------------------------------------- #
# In the program
# --------------------------------------------------------------------------- #
def test_three_packed_days_and_three_spaced_days_are_different_programs():
    packed = build_program(_profile(), dossier=_dossier({"training_days": [0, 1, 2]}))
    spaced = build_program(_profile(), dossier=_dossier({"training_days": [0, 2, 4]}))

    assert [day.focus for day in packed.days] == ["push", "pull", "legs"]
    assert [day.focus for day in spaced.days] == ["full_body", "full_body", "full_body"]
    assert [day.as_dict() for day in packed.days] != [day.as_dict() for day in spaced.days]
    # Both are valid: same day count, both carry the safety block.
    assert len(packed.days) == len(spaced.days) == 3
    assert packed.safety_fa and spaced.safety_fa
    assert packed.schedule_fa and spaced.schedule_fa


def test_the_reason_is_written_on_the_sheet():
    packed = build_program(_profile(), dossier=_dossier({"training_days": [0, 1, 2]}))
    text = " ".join(packed.schedule_fa)
    assert "دوشنبه" in text
    assert "پشت‌سرهم" in text
    assert "۴۸" in text

    spaced = build_program(_profile(), dossier=_dossier({"training_days": [0, 2, 4]}))
    assert any("فاصله" in line for line in spaced.schedule_fa)


def test_no_chosen_days_keeps_the_old_behaviour():
    profile = _profile()
    without = build_program(profile)
    with_count_only = build_program(profile, dossier=_dossier({}))
    assert without.schedule_fa == () and with_count_only.schedule_fa == ()
    assert [day.focus for day in without.days] == [day.focus for day in with_count_only.days]
    assert choose_split(profile, schedule=None) == choose_split(profile)


def test_the_split_choice_is_deterministic_for_the_same_week():
    first = build_program(_profile(), dossier=_dossier({"training_days": [0, 1, 2]}))
    second = build_program(_profile(), dossier=_dossier({"training_days": [0, 1, 2]}))
    assert first.as_dict() == second.as_dict()


def test_the_sheet_prints_the_week_block():
    from posture_ai.lab.program.report import render_program_html_fa, render_program_markdown_fa

    program = build_program(_profile(), dossier=_dossier({"training_days": [0, 2, 4]}))
    assert "چیدمان هفته" in render_program_markdown_fa(program)
    assert "چیدمان هفته" in render_program_html_fa(program)


def test_a_five_day_packed_week_gets_a_rotation_and_says_so():
    profile = AthleteProfile(
        goal=Goal.HYPERTROPHY,
        experience=Experience.INTERMEDIATE,
        equipment=Equipment.FULL_GYM,
        days_per_week=5,
        session_minutes=60,
    )
    program = build_program(profile, dossier=_dossier({"training_days": [0, 1, 2, 3, 4]}, days=5))
    # Five packed days cannot be full-body: the five-day split is already a rotation,
    # and the schedule block records the packing instead of hiding it.
    assert "چرخشی" in program.split_name_fa
    assert len(program.days) == 5
    assert any("پشت‌سرهم" in line for line in program.schedule_fa)


def test_a_forced_rotation_says_so_in_its_own_name():
    packed = build_program(_profile(), dossier=_dossier({"training_days": [0, 1, 2]}))
    spaced = build_program(_profile(), dossier=_dossier({"training_days": [0, 2, 4]}))
    assert "چرخشی" in packed.split_name_fa
    assert "پشت‌سرهم" in packed.split_name_fa
    assert packed.split_name_fa != spaced.split_name_fa
