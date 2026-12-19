"""The intake form offers exactly what the engine accepts — and nothing else.

The form used to keep its own lists. They drifted: four goals the dossier refuses
were offered, three real goals were missing, `bands` was offered although no such
equipment tier exists, minors could not say their age, and three safety codes were
sent that the engine did not know — so ticking «بارداری» ended in a generic 500
instead of a refusal.

These tests pin the direction that matters: **policy is the source**. Every option
the form shows builds a dossier, every accepted code is offered, legacy names are
translated instead of crashing, and the safety chips really do what they promise.
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FixturePoseBackend, synthetic_photo  # noqa: E402

from posture_ai.lab.capture_set import CaptureSet  # noqa: E402
from posture_ai.lab.coach import plan_program  # noqa: E402
from posture_ai.lab.dossier import DossierError, SafetySection, dossier_from_capture_set  # noqa: E402
from posture_ai.lab.options import DAYS_PER_WEEK_CHOICES, SESSION_MINUTE_CHOICES, lab_form_options  # noqa: E402
from posture_ai.lab.program.contracts import AgeBand, Equipment, Experience, Goal  # noqa: E402
from posture_ai.lab.program.policy import (  # noqa: E402
    AGE_LABEL_FA,
    EQUIPMENT_LABEL_FA,
    EXPERIENCE_LABEL_FA,
    GOAL_LABEL_FA,
    LEGACY_RED_FLAG_ALIASES,
    RED_FLAGS,
)
from posture_ai.lab.program.vocabulary import REPORTED_CONDITIONS  # noqa: E402

FRONT = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"


@pytest.fixture(scope="module")
def capture_set():
    capture_set = CaptureSet()
    entry, _ = capture_set.add(synthetic_photo())
    capture_set.set_view(entry.capture_id, "front")
    capture_set.analyze(pose_backend=FixturePoseBackend(FRONT))
    return capture_set


def _dossier(capture_set, **overrides):
    person = {"person_key": "p_form", "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72}
    goals = {
        "goal": "health",
        "experience": "beginner",
        "days_per_week": 3,
        "session_minutes": 45,
        "equipment": "dumbbells",
    }
    person.update(overrides.pop("person", {}))
    goals.update(overrides.pop("goals", {}))
    return dossier_from_capture_set(
        capture_set,
        person=person,
        goals=goals,
        safety=overrides.pop("safety", {"red_flags": []}),
        context=overrides.pop("context", {}),
    )


# ---------------------------------------------------------------------------
# the form is the policy
# ---------------------------------------------------------------------------
def test_form_options_come_from_the_policy_tables():
    options = lab_form_options()
    assert [item["value"] for item in options["goals"]] == [goal.value for goal in Goal]
    assert [item["value"] for item in options["equipment"]] == [item.value for item in Equipment]
    assert [item["value"] for item in options["experience"]] == [item.value for item in Experience]
    assert [item["value"] for item in options["age_bands"]] == [item.value for item in AgeBand]
    assert [item["value"] for item in options["red_flags"]] == list(RED_FLAGS)
    assert {item["value"] for item in options["reported"]} == set(REPORTED_CONDITIONS) - {"none"}
    assert list(options["days_per_week"]) == list(DAYS_PER_WEEK_CHOICES)
    assert list(options["session_minutes"]) == list(SESSION_MINUTE_CHOICES)
    for key, labels in (
        ("goals", GOAL_LABEL_FA),
        ("experience", EXPERIENCE_LABEL_FA),
        ("equipment", EQUIPMENT_LABEL_FA),
        ("age_bands", AGE_LABEL_FA),
    ):
        for item in options[key]:
            assert item["label_fa"].startswith(labels[item["value"]]), (key, item)


def test_conditional_flags_say_they_need_clearance():
    options = lab_form_options()
    conditional = [item for item in options["red_flags"] if item["severity"] == "conditional"]
    assert conditional
    for item in conditional:
        assert "تأییدیهٔ پزشک" in item["hint_fa"]
    for item in options["red_flags"]:
        if item["severity"] == "absolute":
            assert "صادر نمی‌شود" in item["hint_fa"]


def test_the_form_can_express_a_minor_and_says_what_happens():
    options = lab_form_options()
    minors = [item for item in options["age_bands"] if item["value"] == "under_18"]
    assert minors and "صادر نمی‌شود" in minors[0]["label_fa"]


@pytest.mark.parametrize("goal", [goal.value for goal in Goal])
def test_every_offered_goal_builds_a_dossier_and_a_program(capture_set, goal):
    dossier = _dossier(capture_set, goals={"goal": goal})
    result = plan_program(dossier, persist=False)
    assert result.goal == goal
    assert result.program.goal == goal
    assert result.validation.ok


@pytest.mark.parametrize("equipment", [item.value for item in Equipment])
def test_every_offered_equipment_tier_is_accepted(capture_set, equipment):
    dossier = _dossier(capture_set, goals={"equipment": equipment})
    result = plan_program(dossier, persist=False)
    assert result.program.equipment == equipment


@pytest.mark.parametrize("code", list(RED_FLAGS))
def test_every_offered_red_flag_is_screened_not_ignored(capture_set, code):
    dossier = _dossier(capture_set, safety={"red_flags": [code]})
    result = plan_program(dossier, persist=False)
    assert result.program.status.value == "withheld_for_safety"
    assert result.program.days == ()
    assert result.brief.safety.veto is True


def test_a_conditional_flag_with_clearance_gets_a_conservative_program(capture_set):
    dossier = dossier_from_capture_set(
        capture_set,
        person={"person_key": "p_clear", "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
        goals={
            "goal": "strength",
            "experience": "beginner",
            "days_per_week": 3,
            "session_minutes": 45,
            "equipment": "dumbbells",
        },
        safety={"red_flags": ["recent_surgery_or_fracture"], "medical_clearance": True},
    )
    result = plan_program(dossier, persist=False)
    assert result.brief.safety.allowed is True
    assert result.brief.safety.conservative is True
    assert result.validation.ok


# ---------------------------------------------------------------------------
# legacy names are translated, unknown names are refused with a sentence
# ---------------------------------------------------------------------------
def test_every_legacy_flag_name_maps_to_a_real_flag():
    for legacy, canonical in LEGACY_RED_FLAG_ALIASES.items():
        assert canonical in RED_FLAGS, legacy
        assert legacy not in RED_FLAGS, "an alias must not shadow a canonical code"


def test_a_legacy_flag_is_translated_instead_of_breaking_the_program(capture_set):
    dossier = _dossier(capture_set, safety={"red_flags": ["pregnancy"]})
    assert dossier.safety.red_flags == ("pregnancy_or_postpartum",)
    result = plan_program(dossier, persist=False)
    assert result.program.status.value == "withheld_for_safety"


def test_an_unknown_flag_is_refused_with_a_readable_sentence():
    with pytest.raises(DossierError) as excinfo:
        SafetySection.from_dict({"red_flags": ["made_up_flag"]})
    message = str(excinfo.value)
    assert "made_up_flag" in message
    assert "فرم" in message


def test_the_dossier_never_stores_a_free_text_flag():
    with pytest.raises(DossierError):
        SafetySection(red_flags=("whatever i typed",))


# ---------------------------------------------------------------------------
# the page itself: no stale lists, no dead options
# ---------------------------------------------------------------------------
def test_the_served_page_carries_the_policy_options_and_no_stale_codes():
    from posture_ai.lab.web_ui import PAGE

    assert "__LAB_OPTIONS__" not in PAGE
    match = re.search(r"const LAB_OPTIONS = (\{.*?\});", PAGE, re.S)
    assert match, "the page must receive the options payload"
    payload = json.loads(match.group(1))

    for stale in ("endurance", "weight_loss", "mobility", "sport", "bands", "teen_13_17"):
        assert f'value="{stale}"' not in PAGE, stale
    assert [goal["value"] for goal in payload["goals"]] == [goal.value for goal in Goal]
    assert "under_18" in {item["value"] for item in payload["age_bands"]}


def test_the_page_no_longer_hardcodes_the_safety_chips():
    from posture_ai.lab.web_ui import PAGE

    assert "const ONE_RED_FLAGS = [" not in PAGE
    assert "LAB_OPTIONS.red_flags.map" in PAGE
    assert "LAB_OPTIONS.reported.map" in PAGE
    assert "chest_pain', 'درد قفسه" not in PAGE


def test_the_options_endpoint_returns_the_same_vocabulary():
    from posture_ai.lab.options import lab_form_options as build_options

    payload = build_options()
    assert [goal["value"] for goal in payload["goals"]] == [goal.value for goal in Goal]
    assert len(payload["red_flags"]) == len(RED_FLAGS)
