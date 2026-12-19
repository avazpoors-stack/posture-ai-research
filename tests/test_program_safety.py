import pytest

from posture_ai.lab.program.contracts import (
    AgeBand,
    AthleteProfile,
    CoachInputError,
    ProgramStatus,
)
from posture_ai.lab.program.generator import build_program


def profile(**overrides) -> AthleteProfile:
    values = dict(days_per_week=4, session_minutes=60)
    values.update(overrides)
    return AthleteProfile(**values)


def test_absolute_flag_withholds_the_program():
    program = build_program(profile(red_flags=("chest_pain",)))
    assert program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert program.days == ()
    assert program.weekly_volume == ()
    assert program.total_weekly_sets == 0
    assert program.withheld_reason_fa
    assert program.withheld_actions_fa
    assert program.safety_fa


def test_absolute_flag_cannot_be_cleared_by_a_checkbox():
    program = build_program(profile(red_flags=("chest_pain",), medical_clearance=True))
    assert program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert program.days == ()


def test_conditional_flag_needs_clearance():
    program = build_program(profile(red_flags=("recent_surgery_or_fracture",)))
    assert program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert any("جراحی" in item for item in program.withheld_reason_fa)


def test_clearance_produces_a_conservative_program():
    cleared = build_program(profile(red_flags=("recent_surgery_or_fracture",), medical_clearance=True))
    assert cleared.status is ProgramStatus.READY
    rpe_values = [exercise.rpe for day in cleared.days for exercise in day.exercises]
    assert max(rpe_values) <= 6
    assert any("RPE ۶" in item for item in cleared.safety_fa)


def test_under_18_is_withheld_with_guardian_guidance():
    program = build_program(profile(age_band=AgeBand.UNDER_18))
    assert program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert any("۱۸" in item or "سرپرست" in item for item in program.withheld_reason_fa + program.withheld_actions_fa)


def test_sixty_plus_uses_the_age_rpe_ceiling():
    program = build_program(profile(age_band=AgeBand.ADULT_60_PLUS))
    assert program.status is ProgramStatus.READY
    values = [exercise.rpe for day in program.days for exercise in day.exercises]
    assert max(values) <= 7
    assert any("۶۰ سال" in item for item in program.safety_fa)


def test_unknown_flag_is_rejected():
    with pytest.raises(CoachInputError):
        profile(red_flags=("unknown_flag",))


def test_duplicate_flags_are_rejected():
    with pytest.raises(CoachInputError):
        profile(red_flags=("chest_pain", "chest_pain"))


@pytest.mark.parametrize("days", [1, 7, 0])
def test_days_outside_the_supported_range_are_rejected(days):
    with pytest.raises(CoachInputError):
        profile(days_per_week=days)


@pytest.mark.parametrize("minutes", [10, 33, 120])
def test_unsupported_session_lengths_are_rejected(minutes):
    with pytest.raises(CoachInputError):
        profile(session_minutes=minutes)


def test_every_program_carries_stop_rules():
    program = build_program(profile())
    text = " ".join(program.safety_fa)
    assert "قفسهٔ سینه" in text
    assert "نفس را حبس نکن" in text
    assert any("مشورت" in item for item in program.safety_fa)


def test_withheld_program_does_not_use_posture_for_selection():
    from posture_ai.lab.program.contracts import MeasurementStatus, PostureMeasurement, PostureSnapshot

    snapshot = PostureSnapshot(
        measurements=(
            PostureMeasurement("F01", MeasurementStatus.VALID, 5.0, "degrees", "شیب خط شانه"),
        )
    )
    program = build_program(profile(red_flags=("chest_pain",)), snapshot)
    assert program.posture_used is False
    assert all(signal.used_in_program is False for signal in program.posture_signals)
    assert any("هیچ دادهٔ پاسچری" in item or "صادر نشد" in item for item in program.posture_fa)
