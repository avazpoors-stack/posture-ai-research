"""A cycle is N weeks of one plan — and every week honours the same rules.

The wave is the only thing that may change between weeks: a deload is allowed to
be lighter, a progress week is allowed to carry one more set on the primary
lift, and no week is ever allowed to rise above the safety cap or the session
budget. These tests check the built objects, the stored rows and the refusal
path, and they check that the shared engine is still the only builder.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FixturePoseBackend, synthetic_photo  # noqa: E402

from posture_ai.lab.capture_set import CaptureSet  # noqa: E402
from posture_ai.lab.coach import CentralCoach, plan_program  # noqa: E402
from posture_ai.lab.database import LabRepository  # noqa: E402
from posture_ai.lab.dossier import dossier_from_capture_set  # noqa: E402
from posture_ai.lab.program.contracts import AthleteProfile, Equipment, Goal  # noqa: E402
from posture_ai.lab.program.cycle import MAX_WEEKS, build_cycle, week_plans  # noqa: E402
from posture_ai.lab.program.text import fa_digits  # noqa: E402

FRONT = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_shoulder_asymmetry.json"


def make_dossier(*, goal: str = "hypertrophy", red_flags: tuple[str, ...] = ()):
    """A real dossier, built from a real capture set — no hand-made shortcuts."""
    capture_set = CaptureSet()
    entry, _ = capture_set.add(synthetic_photo() + b"\x00")
    capture_set.set_view(entry.capture_id, "front")
    capture_set.analyze(pose_backend=FixturePoseBackend(FRONT))
    return dossier_from_capture_set(
        capture_set,
        person={"person_key": "p_cycle", "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
        goals={
            "goal": goal,
            "experience": "beginner",
            "days_per_week": 3,
            "session_minutes": 45,
            "equipment": "dumbbells",
            "include_posture_emphasis": True,
        },
        safety={"red_flags": list(red_flags)},
    )


def _profile(goal: Goal = Goal.HYPERTROPHY) -> AthleteProfile:
    return AthleteProfile(
        goal=goal,
        days_per_week=3,
        session_minutes=45,
        equipment=Equipment.DUMBBELLS,
    )


@pytest.fixture
def repo():
    return LabRepository(":memory:")


@pytest.fixture
def coach(repo):
    return CentralCoach(make_dossier(), repository=repo, now="2026-12-01T09:00:00+00:00")


# ---------------------------------------------------------------------------
# the wave itself
# ---------------------------------------------------------------------------
def test_week_one_of_a_cycle_is_the_plain_single_week_plan():
    """The identity rule: adding weeks must not change the first week."""
    plain = build_cycle(_profile(), weeks=1)
    four = build_cycle(_profile(), weeks=4)
    assert plain.base.program_id == four.base.program_id
    assert plain.base.days == four.base.days
    assert plain.weekly_sets == (four.weekly_sets[0],)
    assert plain.cycle_id != four.cycle_id


def test_every_program_id_of_a_cycle_is_distinct():
    cycle = build_cycle(_profile(), weeks=6)
    assert len({week.program_id for week in cycle.weeks}) == 6
    assert len({week.program_id for week in build_cycle(_profile(Goal.STRENGTH), weeks=6).weeks}) == 6


def test_every_progress_week_is_at_least_as_hard_as_the_base_week():
    cycle = build_cycle(_profile(Goal.HYPERTROPHY), weeks=4)
    base = cycle.base.total_weekly_sets
    assert cycle.weekly_sets[1] > base, "a progress week must add volume"
    assert cycle.weekly_sets[2] >= base
    assert cycle.peak_sets > base


def test_the_deload_is_lighter_in_sets_and_in_effort():
    cycle = build_cycle(_profile(Goal.HYPERTROPHY), weeks=4)
    deload = cycle.deload
    assert deload is not None
    assert deload.total_weekly_sets < cycle.peak_sets, "the deload must drop volume"
    peak_rpe = max(
        (item.rpe for week in cycle.weeks[:-1] for day in week.days for item in day.exercises),
        default=0,
    )
    deload_rpe = max((item.rpe for day in deload.days for item in day.exercises), default=0)
    assert deload_rpe <= peak_rpe
    assert deload_rpe < 8, "the deload keeps effort low"


def test_the_deload_never_adds_an_exercise():
    for goal in Goal:
        cycle = build_cycle(_profile(goal), weeks=4)
        deload, base = cycle.deload, cycle.base
        assert len(deload.days) <= len(base.days)
        base_ids = {item.exercise_id for day in base.days for item in day.exercises}
        deload_ids = {item.exercise_id for day in deload.days for item in day.exercises}
        assert deload_ids <= base_ids, "the deload trains a subset of the base week"


def test_the_wave_only_ever_moves_effort_down():
    for plan in week_plans(6):
        assert plan.rpe_delta <= 0
        assert -2 <= plan.sets_delta <= 2
        assert plan.is_deload == (plan.index == plan.total_weeks and plan.total_weeks > 1)


def test_a_cycle_is_deterministic_and_shares_the_exercises():
    first = build_cycle(_profile(), weeks=4)
    second = build_cycle(_profile(), weeks=4)
    assert first.as_dict() == second.as_dict()
    base_ids = {item.exercise_id for day in first.base.days for item in day.exercises}
    for week in first.weeks:
        ids = {item.exercise_id for day in week.days for item in day.exercises}
        assert ids <= base_ids, "a week may drop an exercise, never invent one"


def test_week_plans_bounds_and_words():
    assert len(week_plans(1)) == 1
    assert len(week_plans(MAX_WEEKS)) == MAX_WEEKS
    assert len(week_plans(99)) == MAX_WEEKS
    with pytest.raises(ValueError):
        week_plans("four")
    labels = [plan.label_fa for plan in week_plans(4)]
    assert "پایه" in labels[0]
    assert "پیشرفت" in labels[1]
    assert "سبک" in labels[3]
    assert fa_digits("4") in labels[3], "Persian digits are used"
    assert "4" not in "".join(labels), "no Latin digit leaks into a label"


# ---------------------------------------------------------------------------
# the coach: one cycle, one decision, every week validated
# ---------------------------------------------------------------------------
def test_the_coach_delivers_a_cycle_and_stores_every_week(coach, repo):
    result = coach.plan(weeks=4)
    assert result.cycle is not None
    assert len(result.cycle.weeks) == 4
    assert result.program is result.cycle.base
    assert result.validation.ok, result.validation.errors
    rows = repo.programs_for_person(result.profile.person_key, include_weeks=True)
    assert len(rows) == 4
    assert len({row["cycle_id"] for row in rows}) == 1
    assert sorted(int(row["week_index"]) for row in rows) == [1, 2, 3, 4]
    deliveries = repo.programs_for_person(result.profile.person_key)
    assert len(deliveries) == 1, "a cycle is one delivery"
    assert deliveries[0]["program_id"] == result.program.program_id


def test_a_cycle_writes_one_decision_and_one_goal_record(coach, repo):
    result = coach.plan(weeks=4)
    assert len(repo.decisions_for_person(result.profile.person_key)) == 1
    profile = repo.get_coach_profile(result.profile.person_key)
    assert len(profile["goals"]) == 1
    assert profile["goals"][0]["program_id"] == result.program.program_id


def test_every_week_respects_the_session_budget(coach):
    result = coach.plan(weeks=6)
    budget = result.profile.session_minutes
    for week in result.cycle.weeks:
        assert max(day.estimated_minutes for day in week.days) <= budget
        assert week.total_weekly_sets > 0
        top = max((item.rpe for day in week.days for item in day.exercises), default=0)
        assert top <= 8, "no week pushes effort past the safety cap"


def test_the_sheet_names_the_cycle_and_its_numbers(coach):
    result = coach.plan(weeks=4)
    assert result.explanation.cycle_fa
    assert any("۴ هفته" in line for line in result.explanation.cycle_fa)
    sheet = result.explanation.attach_markdown("# برنامه")
    assert "چرخهٔ هفتگی" in sheet
    tail = sheet.split("چرخهٔ هفتگی", 1)[1]
    assert "dl" not in tail[:400], "no English jargon leaks into the sheet"


@pytest.mark.parametrize("weeks", [1, 2, 3, 4, 6, 8])
def test_every_cycle_length_delivers_or_refuses_as_a_whole(coach, weeks):
    result = coach.plan(weeks=weeks)
    if weeks == 1:
        assert result.cycle is None
        return
    assert len(result.cycle.weeks) == weeks
    assert all(week.status is result.program.status for week in result.cycle.weeks)
    assert len({week.program_id for week in result.cycle.weeks}) == weeks


def test_a_safety_refusal_is_kept_for_every_week_of_the_cycle(repo):
    result = plan_program(
        make_dossier(goal="hypertrophy", red_flags=("chest_pain",)),
        weeks=6,
        repository=repo,
        persist=False,
    )
    assert result.program.status.value == "withheld_for_safety"
    assert result.program.days == ()
    assert result.cycle is not None
    assert all(week.status.value == "withheld_for_safety" for week in result.cycle.weeks)
    assert all(week.days == () for week in result.cycle.weeks)
    assert result.brief.safety.veto


def test_a_cycle_length_cannot_be_used_as_a_safety_switch():
    """There is no argument that raises a cap or skips the safety brief."""
    import inspect

    parameters = inspect.signature(CentralCoach.plan).parameters
    assert set(parameters) == {"self", "goal", "weeks", "persist"}
    assert parameters["weeks"].default >= 1
    assert parameters["weeks"].kind is inspect.Parameter.KEYWORD_ONLY
    for name in dir(CentralCoach):
        lowered = name.lower()
        assert "override" not in lowered and "bypass" not in lowered


def test_the_shared_engine_is_still_the_only_builder():
    """A cycle calls ``build_program``; it does not reimplement a single rule."""
    import inspect

    import posture_ai.lab.program.cycle as cycle_module

    source = inspect.getsource(cycle_module)
    assert "build_program(" in source
    assert "_prescribe" not in source and "_fit_to_time" not in source
    assert "MAX_SETS_PER_EXERCISE" not in source
    assert "Goal." not in source, "the cycle module names no goal"
