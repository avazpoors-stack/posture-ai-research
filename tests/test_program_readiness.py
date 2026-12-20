"""Phase E4 acceptance: readiness can only subtract, and the cycle loop explains itself.

Two half-loops are tested here:

* sleep/stress chips scale volume by a factor inside 0.8–1.0, never above 1.0, and the
  printed sentence reports the sets that actually survived the rounding;
* three end-of-cycle answers produce increase / hold / light-week, with pain winning
  over everything and the reason written next to the verdict.
"""
from __future__ import annotations

import pytest

from posture_ai.lab.dossier import Dossier, DossierError
from posture_ai.lab.program.contracts import AthleteProfile, Equipment, Experience, Goal
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.readiness import (
    MIN_FACTOR,
    SLEEP_FACTOR,
    STRESS_FACTOR,
    VERDICT_HOLD,
    VERDICT_INCREASE,
    VERDICT_LIGHT,
    CycleDecision,
    ReadinessError,
    decide_next_cycle,
    scale_sets,
    validate_readiness,
)


def _dossier(context: dict) -> Dossier:
    return Dossier.from_dict(
        {
            "schema_version": "1",
            "person": {"person_key": "p_ready", "age_band": "adult_18_39"},
            "goals": {
                "goal": "hypertrophy",
                "experience": "beginner",
                "equipment": "dumbbells",
                "days_per_week": 3,
                "session_minutes": 45,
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


def _total_sets(program) -> int:  # noqa: ANN001
    return sum(item.sets for day in program.days for item in day.exercises)


# --------------------------------------------------------------------------- #
# Readiness: hours slept and the day so far
# --------------------------------------------------------------------------- #
def test_no_answer_means_exactly_the_old_behaviour():
    readiness = validate_readiness({})
    assert readiness.active is False
    assert readiness.factor == 1.0
    assert readiness.lines_fa() == ()
    assert build_program(_profile(), dossier=_dossier({})).readiness_fa == ()


def test_every_factor_stays_inside_the_policy_window():
    for sleep in ("good", "ok", "poor"):
        for stress in ("low", "medium", "high"):
            readiness = validate_readiness({"sleep": sleep, "stress": stress})
            assert MIN_FACTOR <= readiness.factor <= 1.0


def test_the_worst_answer_is_the_floors_and_the_best_is_one():
    # Two bad answers do not compound: the stricter of the two applies, and it can
    # never go below the policy floor.
    worst = validate_readiness({"sleep": "poor", "stress": "high"})
    assert worst.factor == min(SLEEP_FACTOR["poor"], STRESS_FACTOR["high"])
    assert worst.factor >= MIN_FACTOR
    assert validate_readiness({"sleep": "good", "stress": "low"}).factor == 1.0


def test_a_word_outside_the_vocabulary_is_refused_with_a_sentence():
    with pytest.raises(ReadinessError):
        validate_readiness({"sleep": "terrible"})
    with pytest.raises(ReadinessError):
        validate_readiness({"stress": "panic"})
    with pytest.raises(ReadinessError):
        validate_readiness("tired")


def test_the_dossier_boundary_refuses_the_same_word():
    with pytest.raises(DossierError):
        _dossier({"readiness": {"sleep": "terrible"}})


def test_sets_scale_down_and_never_below_one():
    assert scale_sets(4, 0.8) == 3
    assert scale_sets(1, 0.8) == 1
    assert scale_sets(5, 1.0) == 5
    assert scale_sets(4, 1.5) == 4  # a factor above one cannot add work


def test_a_bad_night_reduces_volume_and_says_the_real_number():
    base = build_program(_profile(), dossier=_dossier({}))
    tired = build_program(_profile(), dossier=_dossier({"readiness": {"sleep": "poor", "stress": "high"}}))
    assert _total_sets(tired) < _total_sets(base)
    text = " ".join(tired.readiness_fa)
    assert "خواب بد" in text and "استرس زیاد" in text
    assert "ست از" in text  # the realised count, not the intended factor alone
    assert "افزوده نشد" in text or "اضافه نشد" in text


def test_a_good_night_changes_nothing():
    base = build_program(_profile(), dossier=_dossier({}))
    fresh = build_program(_profile(), dossier=_dossier({"readiness": {"sleep": "good", "stress": "low"}}))
    assert _total_sets(fresh) == _total_sets(base)
    assert fresh.readiness_fa  # still says what it heard
    assert fresh.days[0].as_dict()["exercises"] == base.days[0].as_dict()["exercises"]


def test_the_weaker_factor_wins_when_both_answers_arrive():
    assert STRESS_FACTOR["medium"] == 0.95
    assert validate_readiness({"sleep": "ok", "stress": "medium"}).factor == 0.95


def test_the_sheet_and_the_html_both_carry_the_readiness_line():
    from posture_ai.lab.program.report import render_program_html_fa, render_program_markdown_fa

    program = build_program(_profile(), dossier=_dossier({"readiness": {"sleep": "ok"}}))
    assert "آمادگی امروز" in render_program_markdown_fa(program)
    assert "آمادگی امروز" in render_program_html_fa(program)


def test_the_same_readiness_gives_the_same_program():
    context = {"readiness": {"sleep": "poor", "stress": "low"}}
    first = build_program(_profile(), dossier=_dossier(context))
    second = build_program(_profile(), dossier=_dossier(context))
    assert first.as_dict() == second.as_dict()


# --------------------------------------------------------------------------- #
# The closed loop: three answers in, one verdict out
# --------------------------------------------------------------------------- #
def test_a_complete_cycle_that_felt_easy_is_increased():
    decision = decide_next_cycle(sets_done=30, sets_planned=30, actual_rpe=6)
    assert decision.verdict == VERDICT_INCREASE
    assert decision.explanation_fa
    assert "بیشتر" in " ".join(decision.explanation_fa)


def test_a_complete_cycle_at_the_limit_is_held():
    decision = decide_next_cycle(sets_done=30, sets_planned=30, actual_rpe=9)
    assert decision.verdict == VERDICT_HOLD
    assert "RPE" in " ".join(decision.explanation_fa)


def test_an_unfinished_cycle_is_held_not_pushed():
    decision = decide_next_cycle(sets_done=15, sets_planned=30, actual_rpe=5)
    assert decision.verdict == VERDICT_HOLD
    assert "۸۰" in " ".join(decision.explanation_fa)


def test_a_new_pain_wins_over_an_easy_cycle():
    decision = decide_next_cycle(sets_done=30, sets_planned=30, actual_rpe=5, new_pain=True)
    assert decision.verdict == VERDICT_LIGHT
    assert "درد" in " ".join(decision.explanation_fa)


def test_a_new_pain_wins_over_a_finished_cycle_and_an_unfinished_one():
    for done in (0, 30):
        assert decide_next_cycle(sets_done=done, sets_planned=30, new_pain=True).verdict == VERDICT_LIGHT


def test_the_decision_serialises_without_hiding_its_inputs():
    payload = decide_next_cycle(sets_done=24, sets_planned=30, actual_rpe=7).as_dict()
    assert payload["verdict"] == VERDICT_HOLD
    assert payload["sets_ratio"] == pytest.approx(0.8)
    assert payload["actual_rpe"] == 7
    assert payload["new_pain"] is False
    assert isinstance(payload["explanation_fa"], list)


def test_every_verdict_has_a_label():
    from posture_ai.lab.program.readiness import VERDICT_LABEL_FA

    for verdict in (VERDICT_INCREASE, VERDICT_HOLD, VERDICT_LIGHT):
        assert VERDICT_LABEL_FA[verdict]
        assert isinstance(decide_next_cycle(sets_done=1, sets_planned=1), CycleDecision)


def test_the_scaled_day_still_fits_the_clock_the_validator_measures():
    """A scaled plan must not claim one number of minutes and hold another."""
    from posture_ai.lab.coach.core import CentralCoach
    from posture_ai.lab.program.generator import estimate_session_minutes

    dossier = _dossier({"readiness": {"sleep": "poor", "stress": "high"}}).with_id("dos_clock")
    program = CentralCoach(dossier).plan("hypertrophy").program
    for day in program.days:
        assert day.estimated_minutes == estimate_session_minutes(list(day.exercises))
        assert day.estimated_minutes <= 45


# --------------------------------------------------------------------------- #
# The closed loop reaches the next cycle
# --------------------------------------------------------------------------- #
def _dossier_with(verdict: str | None, *, days: int = 3) -> Dossier:
    context = {"cycle_adjustment": {"verdict": verdict}} if verdict else {}
    payload = {
        "schema_version": "1",
        "person": {"person_key": "p_loop", "age_band": "adult_18_39"},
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
    return Dossier.from_dict(payload).with_id("dos_loop")


def test_the_verdict_vocabulary_is_three_words_and_nothing_else():
    from posture_ai.lab.program.readiness import AdjustmentError, validate_adjustment

    assert validate_adjustment(None) == ""
    assert validate_adjustment({"verdict": "hold"}) == "hold"
    assert validate_adjustment("light_week") == "light_week"
    with pytest.raises(AdjustmentError):
        validate_adjustment({"verdict": "push hard"})


def test_a_bad_verdict_is_refused_at_the_dossier_boundary():
    from posture_ai.lab.program.readiness import AdjustmentError, validate_adjustment

    with pytest.raises(AdjustmentError):
        validate_adjustment({"verdict": "more"})


def test_a_light_week_is_eighty_percent_and_says_why():
    base = build_program(_profile(), dossier=_dossier({}))
    light = build_program(_profile(), dossier=_dossier_with("light_week"))
    assert _total_sets(light) < _total_sets(base)
    text = " ".join(light.adjustment_fa)
    assert "هفتهٔ سبک" in text
    assert "۸۰" in text
    assert "چرخهٔ قبل" in text


def test_hold_keeps_the_volume_but_still_explains_itself():
    base = build_program(_profile(), dossier=_dossier({}))
    hold = build_program(_profile(), dossier=_dossier_with("hold"))
    assert _total_sets(hold) == _total_sets(base)
    assert "تثبیت" in " ".join(hold.adjustment_fa)
    assert hold.adjustment_fa != ()


def test_increase_changes_nothing_by_itself_and_says_what_it_allows():
    base = build_program(_profile(), dossier=_dossier({}))
    increase = build_program(_profile(), dossier=_dossier_with("increase"))
    assert _total_sets(increase) == _total_sets(base)
    assert "بالا می‌رود" in " ".join(increase.adjustment_fa) or "موج" in " ".join(increase.adjustment_fa)


def test_no_verdict_means_no_new_block_at_all():
    program = build_program(_profile(), dossier=_dossier({}))
    assert program.adjustment_fa == ()
    assert "تنظیم چرخهٔ بعد" not in __import__(
        "posture_ai.lab.program.report", fromlist=["render_program_markdown_fa"]
    ).render_program_markdown_fa(program)


def test_the_verdict_stops_the_progress_weeks_but_not_the_deload():
    from posture_ai.lab.coach.core import CentralCoach

    base = CentralCoach(_dossier_with(None)).plan("hypertrophy", weeks=4)
    held = CentralCoach(_dossier_with("hold")).plan("hypertrophy", weeks=4)
    light = CentralCoach(_dossier_with("light_week")).plan("hypertrophy", weeks=4)

    assert base.cycle.weekly_sets[1] > base.cycle.weekly_sets[0]  # the ramp exists
    assert held.cycle.weekly_sets[1] == held.cycle.weekly_sets[0]  # and it is stopped
    assert max(light.cycle.weekly_sets) < max(base.cycle.weekly_sets)
    # Every cycle still ends with a deload week.
    assert held.cycle.plans[-1].is_deload and light.cycle.plans[-1].is_deload


def test_readiness_and_the_verdict_do_not_compound():
    both = build_program(
        _profile(),
        dossier=_dossier({"readiness": {"sleep": "good", "stress": "low"}}),
    )
    light = build_program(_profile(), dossier=_dossier_with("light_week"))
    assert _total_sets(light) < _total_sets(both)
