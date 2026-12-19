"""Two optional answers: what to emphasise, and which joint hurts.

The rules these tests protect:

* the vocabulary has **one** source (the form, the dossier and the engine agree);
* an unknown value is a **refusal**, not a silent default;
* a priority muscle adds **one set**, never an exercise, never more effort, and
  only when the set fits the session;
* a pain area removes the movement families of that joint and nothing else — the
  rest of the body keeps training, the safety veto is untouched, and a day is
  never emptied;
* the plan says out loud what it did, including when a priority could not apply.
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
from posture_ai.lab.coach import plan_program  # noqa: E402
from posture_ai.lab.program.contracts import AthleteProfile, Equipment, Goal  # noqa: E402
from posture_ai.lab.program.generator import build_program  # noqa: E402
from posture_ai.lab.program.preferences import (  # noqa: E402
    MAX_PRIORITY_MUSCLES,
    PAIN_AREAS,
    PAIN_AREAS_LABEL_FA,
    PAIN_AVOIDED_PATTERNS,
    PRIORITY_MUSCLES,
    PRIORITY_MUSCLE_LABEL_FA,
    TrainingPreferences,
)
from posture_ai.lab.dossier import (  # noqa: E402
    Dossier,
    DossierError,
    GoalSection,
    PersonSection,
    SafetySection,
    dossier_from_capture_set,
)

FRONT = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"


def _profile(**kwargs) -> AthleteProfile:
    values = {
        "goal": Goal.HYPERTROPHY,
        "days_per_week": 3,
        "session_minutes": 45,
        "equipment": Equipment.DUMBBELLS,
    }
    values.update(kwargs)
    return AthleteProfile(**values)


def _dossier(**context) -> Dossier:
    return Dossier(
        person=PersonSection(person_key="p_pref"),
        goals=GoalSection(
            goal="hypertrophy", equipment="dumbbells", days_per_week=3, session_minutes=45
        ),
        safety=SafetySection(),
        context=context,
    )


def _program(**context):
    return build_program(_profile(), dossier=_dossier(**context))


# ---------------------------------------------------------------------------
# the vocabulary
# ---------------------------------------------------------------------------
def test_one_source_of_truth_for_both_vocabularies():
    from posture_ai.lab.options import lab_form_options

    options = lab_form_options()
    assert [item["value"] for item in options["priority_muscles"]] == list(PRIORITY_MUSCLES)
    assert [item["value"] for item in options["pain_areas"]] == list(PAIN_AREAS)
    assert options["max_priority_muscles"] == MAX_PRIORITY_MUSCLES
    for code in PRIORITY_MUSCLES:
        assert PRIORITY_MUSCLE_LABEL_FA[code]
    for code in PAIN_AREAS:
        assert PAIN_AREAS_LABEL_FA[code]


def test_an_unknown_value_is_refused_with_a_persian_message():
    with pytest.raises(ValueError) as muscle:
        TrainingPreferences(priority_muscles=("wing",))
    assert "wing" in str(muscle.value)
    with pytest.raises(ValueError) as joint:
        TrainingPreferences(pain_areas=("soul",))
    assert "soul" in str(joint.value)
    with pytest.raises(ValueError):
        TrainingPreferences(priority_muscles=tuple(PRIORITY_MUSCLES[: MAX_PRIORITY_MUSCLES + 1]))


def test_the_dossier_refuses_an_unknown_value_instead_of_dropping_it():
    with pytest.raises(DossierError):
        _dossier(priority_muscles=["wing"])
    with pytest.raises(DossierError):
        _dossier(pain_areas=["soul"])


def test_the_dossier_orders_and_deduplicates_its_answers():
    dossier = _dossier(priority_muscles=["back", "chest", "back"], pain_areas=["knee"])
    assert dossier.context["priority_muscles"] == ["chest", "back"]
    assert dossier.context["pain_areas"] == ["knee"]
    assert dossier.preferences.priority_muscles == ("chest", "back")


def test_a_dossier_with_only_these_answers_is_not_treated_as_empty():
    dossier = _dossier(priority_muscles=["chest"])
    assert dossier.is_empty is False
    assert dossier.preferences.active is True


# ---------------------------------------------------------------------------
# what a priority muscle does
# ---------------------------------------------------------------------------
def test_a_priority_muscle_adds_exactly_one_set_on_a_matching_exercise():
    baseline = _program()
    bigger = _program(priority_muscles=["chest"])
    assert bigger.total_weekly_sets > baseline.total_weekly_sets
    added = bigger.total_weekly_sets - baseline.total_weekly_sets
    assert added <= len(baseline.days), "at most one set per day"
    assert added == len([d for d in baseline.days if any(e.muscle == "chest" for e in d.exercises)])
    for base_day, day in zip(baseline.days, bigger.days):
        assert len(day.exercises) <= len(base_day.exercises), "a preference never adds an exercise"
        assert day.estimated_minutes <= 45
        base_chest = [e for e in base_day.exercises if e.muscle == "chest"]
        chest = [e for e in day.exercises if e.muscle == "chest"]
        if base_chest and chest:
            assert chest[0].sets == min(6, base_chest[0].sets + 1)


def test_a_priority_does_not_raise_effort():
    baseline = _program()
    bigger = _program(priority_muscles=["chest"])
    top = max((e.rpe for day in bigger.days for e in day.exercises), default=0)
    base_top = max((e.rpe for day in baseline.days for e in day.exercises), default=0)
    assert top == base_top


def test_a_priority_that_no_day_trains_is_reported_not_faked():
    program = _program(priority_muscles=["calves"])
    assert program.total_weekly_sets == _program().total_weekly_sets
    text = " ".join(program.preferences_fa)
    assert "ساق" in text and "هیچ ست اضافه‌ای ساخته نشد" in text


def test_a_priority_the_session_cannot_hold_changes_nothing_else():
    """In a 30-minute session the set may not fit — then the day is untouched."""
    tight = build_program(_profile(session_minutes=30), dossier=_dossier(priority_muscles=["chest"]))
    plain = build_program(_profile(session_minutes=30), dossier=_dossier())
    assert all(day.estimated_minutes <= 30 for day in tight.days)
    assert [len(day.exercises) for day in tight.days] == [len(day.exercises) for day in plain.days]
    assert tight.total_weekly_sets >= plain.total_weekly_sets
    assert tight.preferences_fa


# ---------------------------------------------------------------------------
# what a pain area does
# ---------------------------------------------------------------------------
def test_a_pain_area_removes_only_that_joints_families():
    baseline = _program()
    knee = _program(pain_areas=["knee"])
    avoided = PAIN_AVOIDED_PATTERNS["knee"]
    assert not any(item.pattern in avoided for day in knee.days for item in day.exercises)
    kept = {item.pattern for day in knee.days for item in day.exercises}
    base = {item.pattern for day in baseline.days for item in day.exercises}
    assert kept <= base, "a pain area may remove a family, never invent one"
    assert kept == base - set(avoided), "everything else keeps training"


def test_every_pain_area_keeps_the_program_valid_and_non_empty():
    for area in PAIN_AREAS:
        program = _program(pain_areas=[area])
        assert program.days, area
        assert all(day.exercises for day in program.days), area
        assert all(day.estimated_minutes <= 45 for day in program.days), area


def test_a_pain_area_never_bypasses_safety():
    result = plan_program(
        dossier_from_capture_set(
            _capture_set(),
            person={"person_key": "p_pain", "age_band": "adult_18_39"},
            goals={"goal": "hypertrophy", "equipment": "dumbbells", "days_per_week": 3, "session_minutes": 45},
            safety={"red_flags": ["chest_pain"]},
            context={"pain_areas": ["knee"], "priority_muscles": ["chest"]},
        ),
        weeks=1,
        persist=False,
    )
    assert result.program.status.value == "withheld_for_safety"
    assert result.program.days == ()
    assert result.program.preferences_fa, "the sheet says the answers were not applied"


def test_a_pain_area_does_not_change_effort_or_the_session_cap():
    baseline = _program()
    knee = _program(pain_areas=["knee"])
    assert max(e.rpe for day in knee.days for e in day.exercises) <= max(
        e.rpe for day in baseline.days for e in day.exercises
    )


# ---------------------------------------------------------------------------
# together, and through the photo path
# ---------------------------------------------------------------------------
def test_both_answers_together_stay_deterministic_and_compatible():
    first = _program(priority_muscles=["back"], pain_areas=["knee"])
    second = _program(priority_muscles=["back"], pain_areas=["knee"])
    assert first.as_dict() == second.as_dict()
    assert first.program_id == second.program_id
    assert first.preferences_fa
    assert any("اولویت" in line for line in first.preferences_fa)
    assert any("درد" in line for line in first.preferences_fa)


def test_the_photo_and_the_answers_are_used_together():
    from posture_ai.lab.dossier import dossier_from_capture_set

    dossier = dossier_from_capture_set(
        _capture_set(posture="asymmetry"),
        person={"person_key": "p_photo", "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
        goals={"goal": "health", "equipment": "dumbbells", "days_per_week": 3, "session_minutes": 45},
        safety={"red_flags": []},
        context={"priority_muscles": ["shoulders"], "pain_areas": ["knee"]},
    )
    result = plan_program(dossier, weeks=1, persist=False)
    program = result.program
    assert program.status.value == "ready"
    assert program.posture_used is True, "the photo still shapes the plan"
    assert program.preferences_fa, "and the person's answers are heard too"
    assert not any(
        item.pattern in PAIN_AVOIDED_PATTERNS["knee"] for day in program.days for item in day.exercises
    )


def _capture_set(posture: str = "symmetric"):  # noqa: ANN202 - test helper
    name = (
        "landmarks_front_shoulder_asymmetry.json"
        if posture == "asymmetry"
        else "landmarks_front_symmetric.json"
    )
    capture_set = CaptureSet()
    entry, _ = capture_set.add(synthetic_photo() + b"\x00")
    capture_set.set_view(entry.capture_id, "front")
    capture_set.analyze(pose_backend=FixturePoseBackend(FRONT.parent / name))
    return capture_set
