"""نگاشت ناهنجاری پاسچر به حرکت اصلاحی — تست‌های قطعیت، ایمنی و ادعانکردن."""

import pytest

from posture_ai.coach.contracts import (
    AthleteProfile,
    Equipment,
    Experience,
    Goal,
    MeasurementStatus,
    PostureMeasurement,
    PostureSnapshot,
)
from posture_ai.coach.corrective import (
    CORRECTIVE_MAP,
    CORRECTIVE_NOTICE_FA,
    prescribe_corrective,
)
from posture_ai.coach.generator import build_program


def snapshot(**values: float) -> PostureSnapshot:
    return PostureSnapshot(
        measurements=tuple(
            PostureMeasurement(
                measurement_id=metric, value=value, status=MeasurementStatus.VALID
            )
            for metric, value in values.items()
        )
    )


def test_every_supported_metric_has_a_mapping():
    assert set(CORRECTIVE_MAP) == {"F01", "F02", "F03", "L01", "L02"}


@pytest.mark.parametrize("metric", sorted(CORRECTIVE_MAP))
def test_bodyweight_users_always_get_an_exercise(metric):
    items = prescribe_corrective(
        {metric}, equipment=Equipment.BODYWEIGHT.value, experience=Experience.BEGINNER.value
    )
    assert len(items) == 1
    assert items[0].metric_id == metric
    assert items[0].equipment == "bodyweight"
    assert items[0].rpe <= 4
    assert items[0].sets == 2


def test_the_mapping_is_deterministic():
    first = prescribe_corrective(
        {"F01", "L01"}, equipment=Equipment.FULL_GYM.value, experience=Experience.ADVANCED.value
    )
    second = prescribe_corrective(
        {"L01", "F01"}, equipment=Equipment.FULL_GYM.value, experience=Experience.ADVANCED.value
    )
    assert first == second


def test_limit_keeps_the_session_short():
    items = prescribe_corrective(
        {"F01", "F02", "F03", "L01", "L02"},
        equipment=Equipment.FULL_GYM.value,
        experience=Experience.ADVANCED.value,
        limit=1,
    )
    assert len(items) == 1


def test_corrective_work_only_appears_for_health_goals():
    posture = snapshot(F01=2.0, L01=0.03)
    corrective = build_program(
        AthleteProfile(goal=Goal.CORRECTIVE, days_per_week=3, session_minutes=60), posture
    )
    health = build_program(
        AthleteProfile(goal=Goal.HEALTH, days_per_week=3, session_minutes=60), posture
    )
    strength = build_program(
        AthleteProfile(goal=Goal.STRENGTH, days_per_week=3, session_minutes=60), posture
    )
    assert corrective.corrective_fa and health.corrective_fa
    assert strength.corrective_fa == ()


def test_a_program_never_claims_correction_or_treatment():
    posture = snapshot(F01=2.0, F02=2.6)
    program = build_program(
        AthleteProfile(goal=Goal.CORRECTIVE, days_per_week=3, session_minutes=60), posture
    )
    assert program.corrective_fa[-1] == CORRECTIVE_NOTICE_FA
    joined = " ".join(program.corrective_fa) + " " + " ".join(program.notes_fa)
    for claim in ("درمان می‌شود", "اصلاح می‌شود", "تضمین"):
        assert claim not in joined


def test_no_posture_means_no_corrective_work():
    program = build_program(AthleteProfile(goal=Goal.CORRECTIVE, days_per_week=3))
    assert program.corrective_fa == ()
    assert all(
        "(اصلاحی)" not in exercise.name_fa
        for day in program.days
        for exercise in day.exercises
    )


def test_disabled_posture_emphasis_also_disables_corrective_work():
    posture = snapshot(F01=2.0)
    program = build_program(
        AthleteProfile(
            goal=Goal.CORRECTIVE, days_per_week=3, include_posture_emphasis=False
        ),
        posture,
    )
    assert program.corrective_fa == ()


def test_corrective_exercise_is_inside_the_published_dict():
    posture = snapshot(F03=0.06)
    program = build_program(
        AthleteProfile(goal=Goal.HEALTH, days_per_week=2, session_minutes=45), posture
    )
    payload = program.as_dict()
    assert isinstance(payload["corrective_fa"], list)
    assert payload["corrective_fa"]


def test_the_app_bridge_carries_the_corrective_lines():
    from posture_ai.coach.badane import to_badane_program

    program = build_program(
        AthleteProfile(goal=Goal.CORRECTIVE, days_per_week=3, session_minutes=60),
        snapshot(F01=2.0),
    )
    payload = to_badane_program(program)
    assert payload["coach"]["correctiveFa"] == list(program.corrective_fa)
