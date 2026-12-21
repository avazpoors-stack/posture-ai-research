"""Phase E4 acceptance, route level: the cycle answers become a decision over HTTP.

The endpoint stores nothing and invents nothing; it reads three numbers the person
typed and returns a verdict plus the sentence explaining the difference.
"""
from __future__ import annotations

import json

import pytest

from posture_ai.lab.image_service import ImageRejected
from posture_ai.lab.web.coach_routes import coach_next_cycle


def test_an_easy_finished_cycle_is_increased():
    payload = coach_next_cycle("p_cycle", {"sets_done": 30, "sets_planned": 30, "actual_rpe": 6})
    decision = payload["decision"]
    assert decision["verdict"] == "increase"
    assert payload["person_key"] == "p_cycle"
    assert decision["explanation_fa"]
    json.dumps(payload, ensure_ascii=False)


def test_a_new_pain_makes_it_a_light_week_whatever_else_is_said():
    payload = coach_next_cycle(
        "p_cycle", {"sets_done": 30, "sets_planned": 30, "actual_rpe": 5, "new_pain": True}
    )
    assert payload["decision"]["verdict"] == "light_week"
    assert payload["decision"]["new_pain"] is True


def test_a_missing_person_is_refused():
    with pytest.raises(ImageRejected) as excinfo:
        coach_next_cycle("", {"sets_done": 1, "sets_planned": 1})
    assert str(excinfo.value.args[0]) == "missing_person"


@pytest.mark.parametrize(
    "body",
    [
        {"sets_done": 0, "sets_planned": 0},
        {"sets_done": -3, "sets_planned": 10},
        {"sets_done": 5, "sets_planned": 10, "actual_rpe": 12},
        {"sets_done": 5, "sets_planned": 10, "actual_rpe": "hard"},
        {"sets_done": "many", "sets_planned": 10},
    ],
)
def test_impossible_answers_are_refused_with_one_readable_code(body):
    with pytest.raises(ImageRejected) as excinfo:
        coach_next_cycle("p_cycle", body)
    assert str(excinfo.value.args[0]) == "invalid_cycle"


def test_an_empty_rpe_is_allowed_and_means_unknown():
    payload = coach_next_cycle("p_cycle", {"sets_done": 10, "sets_planned": 10, "actual_rpe": ""})
    assert payload["decision"]["actual_rpe"] is None
