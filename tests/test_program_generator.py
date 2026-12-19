import json

import pytest

from posture_ai.lab.program.contracts import AthleteProfile, Equipment, Experience, Goal
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.policy import EQUIPMENT_CAPABILITIES
from posture_ai.lab.program.report import render_program_markdown_fa


def profile(**overrides) -> AthleteProfile:
    values = dict(
        goal=Goal.HYPERTROPHY,
        experience=Experience.BEGINNER,
        days_per_week=3,
        session_minutes=60,
        equipment=Equipment.FULL_GYM,
    )
    values.update(overrides)
    return AthleteProfile(**values)


def test_same_request_builds_an_identical_program():
    first = build_program(profile())
    second = build_program(profile())
    assert first.program_id == second.program_id
    assert first.as_dict() == second.as_dict()


def test_days_match_the_requested_week():
    for days in range(2, 7):
        program = build_program(profile(days_per_week=days))
        assert len(program.days) == days
        assert program.days_per_week == days
        assert all(day.exercises for day in program.days)


def test_sessions_fit_the_requested_time():
    for equipment in Equipment:
        for days in (2, 4, 6):
            for minutes in (30, 45, 60, 90):
                program = build_program(
                    profile(equipment=equipment, days_per_week=days, session_minutes=minutes)
                )
                for day in program.days:
                    assert day.estimated_minutes <= minutes, (equipment, days, minutes, day.name_fa)


def test_equipment_is_never_outside_the_user_tier():
    for equipment in Equipment:
        capabilities = EQUIPMENT_CAPABILITIES[equipment.value]
        program = build_program(profile(equipment=equipment))
        for day in program.days:
            for exercise in day.exercises:
                assert exercise.equipment in capabilities


def test_bodyweight_tier_uses_bodyweight_only():
    program = build_program(profile(equipment=Equipment.BODYWEIGHT, days_per_week=4))
    items = [exercise for day in program.days for exercise in day.exercises]
    assert items
    assert {exercise.equipment for exercise in items} == {"bodyweight"}


def test_dumbbell_tier_prefers_dumbbell_variants():
    program = build_program(profile(equipment=Equipment.DUMBBELLS, days_per_week=3))
    items = [exercise for day in program.days for exercise in day.exercises]
    assert any(exercise.equipment == "dumbbells" for exercise in items)


def test_beginner_sets_stay_bounded():
    program = build_program(profile(experience=Experience.BEGINNER))
    for day in program.days:
        for exercise in day.exercises:
            assert 2 <= exercise.sets <= 3, exercise


def test_core_is_present_in_a_standard_hypertrophy_week():
    program = build_program(profile(goal=Goal.HYPERTROPHY, experience=Experience.INTERMEDIATE))
    for day in program.days:
        assert any(exercise.muscle == "core" for exercise in day.exercises), day.name_fa


def test_weekly_volume_sums_primary_sets():
    program = build_program(profile(days_per_week=4))
    assert sum(row.sets for row in program.weekly_volume) == program.total_weekly_sets
    assert program.total_weekly_sets > 0


def test_markdown_contains_required_sections():
    program = build_program(profile())
    markdown = render_program_markdown_fa(program)
    assert markdown.startswith("# برنامهٔ تمرینی")
    assert "## ۲. وضعیت ایمنی" in markdown
    assert "## ۳. برنامهٔ هفتگی" in markdown
    assert "## ۷. بافت پاسچر" in markdown
    assert "ابزار پزشکی نیست" in markdown
    assert program.program_id in markdown


def test_program_dict_is_json_serializable():
    payload = build_program(profile()).as_dict()
    encoded = json.dumps(payload, ensure_ascii=False)
    assert "برنامه" in encoded
    assert payload["status"] == "ready"


def test_every_goal_and_experience_builds_a_program():
    for goal in Goal:
        for experience in Experience:
            for equipment in Equipment:
                program = build_program(
                    profile(goal=goal, experience=experience, equipment=equipment, session_minutes=45)
                )
                assert program.days
                assert all(day.exercises for day in program.days)


def test_short_sessions_are_trimmed_not_stretched():
    program = build_program(profile(session_minutes=30, days_per_week=2))
    assert all(len(day.exercises) >= 2 for day in program.days)
    assert all(day.estimated_minutes <= 30 for day in program.days)


@pytest.mark.parametrize("minutes", [30, 45, 60, 75, 90])
def test_session_lengths_are_supported(minutes):
    program = build_program(profile(session_minutes=minutes))
    assert program.session_minutes == minutes
    assert program.days


def test_health_goals_come_first_in_the_taxonomy():
    """نرم‌افزار سلامت‌محور است: ترتیب نمایش از سلامت به عملکرد می‌رود."""
    assert [goal.value for goal in Goal][:2] == ["health", "corrective"]


@pytest.mark.parametrize("goal", [Goal.HEALTH, Goal.CORRECTIVE])
def test_health_goals_build_a_program_within_their_rpe_ceiling(goal):
    program = build_program(profile(goal=goal))
    assert not program.is_withheld
    assert len(program.days) == 3
    for day in program.days:
        assert day.exercises
        for exercise in day.exercises:
            assert exercise.rpe <= 6


def test_corrective_goal_keeps_load_low():
    corrective = build_program(profile(goal=Goal.CORRECTIVE, experience=Experience.ADVANCED))
    strength = build_program(profile(goal=Goal.STRENGTH, experience=Experience.ADVANCED))
    first_corrective = corrective.days[0].exercises[0]
    first_strength = strength.days[0].exercises[0]
    assert first_corrective.sets <= first_strength.sets
    assert first_corrective.rpe < first_strength.rpe
    assert first_corrective.rest_seconds <= first_strength.rest_seconds
