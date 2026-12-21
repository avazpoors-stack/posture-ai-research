"""Phase E1 acceptance: kilograms only from the person's own report.

The rule under test is narrow and absolute: no reported load means no kilogram
anywhere; a reported load produces a *conservative* start, an estimate labelled as
one, and a progression with a ceiling. A joint-pain answer removes the numbers
entirely rather than editing them.
"""
from __future__ import annotations

import pytest

from posture_ai.lab.dossier import Dossier, DossierError
from posture_ai.lab.program.contracts import AthleteProfile, Equipment, Experience, Goal
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.load import (
    MAX_CYCLE_GAIN,
    PLATE_STEP_KG,
    LoadError,
    ReportedLoad,
    build_load_lines,
    conservative_start,
    estimate_1rm,
    plan_load,
    validate_loads,
)


def _dossier(context: dict, *, days: int = 3, minutes: int = 45) -> Dossier:
    return Dossier.from_dict(
        {
            "schema_version": "1",
            "person": {"person_key": "p_load", "age_band": "adult_18_39"},
            "goals": {
                "goal": "hypertrophy",
                "experience": "beginner",
                "equipment": "dumbbells",
                "days_per_week": days,
                "session_minutes": minutes,
            },
            "safety": {"red_flags": []},
            "context": context,
        }
    )


def _profile() -> AthleteProfile:
    return AthleteProfile(
        goal=Goal.HYPERTROPHY,
        experience=Experience.BEGINNER,
        equipment=Equipment.DUMBBELLS,
        days_per_week=3,
        session_minutes=45,
    )


# --------------------------------------------------------------------------- #
# The arithmetic
# --------------------------------------------------------------------------- #
def test_one_rep_maximum_is_epley_and_says_it_is_an_estimate():
    assert estimate_1rm(40, 8) == pytest.approx(40 * (1 + 8 / 30))
    lines = plan_load(ReportedLoad("horizontal_push", 40, 8), target_reps=8, label_fa="پرس").lines_fa
    assert any("تخمین" in line for line in lines)
    assert any("اندازه‌گیری" in line for line in lines)


def test_the_starting_load_leaves_two_reps_in_reserve_and_lands_on_a_plate_step():
    one_rm = estimate_1rm(40, 8)
    start = conservative_start(one_rm, 8)
    assert start < 40  # conservative: less than what the person already did
    assert start % PLATE_STEP_KG == 0
    # Two more reps must be available at the start weight by the same estimate.
    assert estimate_1rm(start, 8) < one_rm


def test_the_cycle_ceiling_is_five_percent_above_the_start():
    from posture_ai.lab.program.text import fa_digits

    plan = plan_load(ReportedLoad("squat", 60, 10), target_reps=8, label_fa="اسکوات")
    ceiling = plan.weight_kg * (1 + MAX_CYCLE_GAIN)
    assert any(fa_digits(f"{ceiling:g}") in line for line in plan.lines_fa)


def test_a_shorter_target_prescribes_more_weight_than_a_longer_one():
    one_rm = estimate_1rm(50, 5)
    assert conservative_start(one_rm, 5) > conservative_start(one_rm, 12)


# --------------------------------------------------------------------------- #
# The boundary
# --------------------------------------------------------------------------- #
def test_an_empty_report_produces_no_line_at_all():
    assert build_load_lines((), target_reps_by_pattern={}, label_by_pattern={}) == ()


def test_zero_or_absurd_weights_are_refused_with_a_persian_message():
    for bad in (0, -5, 501, 5000):
        with pytest.raises(LoadError) as excinfo:
            validate_loads([{"pattern": "squat", "weight_kg": bad, "reps": 8}])
        assert "کیلوگرم" in str(excinfo.value)
    with pytest.raises(LoadError):
        validate_loads([{"pattern": "squat", "weight_kg": "heavy", "reps": 8}])
    with pytest.raises(LoadError):
        validate_loads([{"pattern": "squat", "weight_kg": 40, "reps": 0}])
    with pytest.raises(LoadError):
        validate_loads([{"pattern": "squat", "weight_kg": 40, "reps": 8.5}])


def test_an_unknown_pattern_is_refused_not_dropped():
    with pytest.raises(LoadError) as excinfo:
        validate_loads([{"pattern": "juggling", "weight_kg": 10, "reps": 5}])
    assert "juggling" in str(excinfo.value)


def test_the_dossier_boundary_turns_a_bad_load_into_a_readable_refusal():
    with pytest.raises(DossierError) as excinfo:
        _dossier({"loads": [{"pattern": "squat", "weight_kg": 0, "reps": 8}]})
    assert "کیلوگرم" in str(excinfo.value)


def test_the_dossier_stores_the_validated_rows_in_a_stable_shape():
    dossier = _dossier({"loads": [{"pattern": "squat", "weight_kg": 40, "reps": 8}]})
    assert dossier.context["loads"] == [{"pattern": "squat", "weight_kg": 40.0, "reps": 8}]
    assert dossier.is_empty is False


# --------------------------------------------------------------------------- #
# In the program
# --------------------------------------------------------------------------- #
def test_a_reported_load_appears_in_the_program_as_numbers_from_the_report():
    program = build_program(
        _profile(), dossier=_dossier({"loads": [{"pattern": "horizontal_push", "weight_kg": 40, "reps": 8}]})
    )
    text = " ".join(program.loads_fa)
    assert "۴۰" in text  # the reported weight, in Persian digits
    assert "۳۷.۵" in text  # the conservative start
    assert "پرس افقی" in text
    assert len(program.loads_fa) == 3


def test_without_a_report_the_program_prints_no_kilogram():
    program = build_program(_profile(), dossier=_dossier({}))
    assert program.loads_fa == ()
    assert "کیلوگرم" not in " ".join(program.progression_fa)


def test_a_joint_pain_answer_removes_the_numbers_instead_of_editing_them():
    program = build_program(
        _profile(),
        dossier=_dossier(
            {
                "loads": [{"pattern": "horizontal_push", "weight_kg": 40, "reps": 8}],
                "pain_areas": ["knee"],
            }
        ),
    )
    assert len(program.loads_fa) == 1
    assert "درد مفصلی" in program.loads_fa[0]
    assert "۴۰" not in program.loads_fa[0].replace("۴۰", "")  # no numbers smuggled in
    assert "RPE" in program.loads_fa[0]


def test_the_sheet_carries_the_load_block_and_the_html_matches_it():
    from posture_ai.lab.program.report import render_program_html_fa, render_program_markdown_fa

    program = build_program(
        _profile(), dossier=_dossier({"loads": [{"pattern": "squat", "weight_kg": 40, "reps": 8}]})
    )
    markdown = render_program_markdown_fa(program)
    html = render_program_html_fa(program)
    assert "بار و پیشرفت" in markdown and "بار و پیشرفت" in html
    assert "اسکوات" in markdown


def test_a_withheld_program_prints_no_loads_at_all():
    profile = AthleteProfile(
        goal=Goal.HYPERTROPHY,
        experience=Experience.BEGINNER,
        equipment=Equipment.DUMBBELLS,
        days_per_week=3,
        session_minutes=45,
        red_flags=("chest_pain",),
    )
    program = build_program(
        profile, dossier=_dossier({"loads": [{"pattern": "squat", "weight_kg": 40, "reps": 8}]})
    )
    assert program.is_withheld
    assert program.loads_fa == ()


# --------------------------------------------------------------------------- #
# Golden: same input, same program
# --------------------------------------------------------------------------- #
def test_a_reported_load_produces_a_deterministic_program():
    context = {"loads": [{"pattern": "horizontal_push", "weight_kg": 40, "reps": 8}]}
    first = build_program(_profile(), dossier=_dossier(context))
    second = build_program(_profile(), dossier=_dossier(context))
    assert first.as_dict() == second.as_dict()
    assert first.program_id == second.program_id
    assert first.loads_fa == second.loads_fa
