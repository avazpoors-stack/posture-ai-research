"""Tests for the Badane (app) export bridge."""
from __future__ import annotations

from posture_ai.coach.badane import (
    BADANE_CONTENT_SCHEMA,
    BADANE_EQUIPMENT_LABEL_FA,
    BADANE_MUSCLE_LABEL_FA,
    merge_badane_catalog,
    target_reps,
    to_badane_bundle,
    to_badane_catalog,
    to_badane_program,
)
from posture_ai.coach.contracts import (
    AthleteProfile,
    AgeBand,
    Equipment,
    Experience,
    Goal,
    ProgramStatus,
)
from posture_ai.coach.generator import build_program
from posture_ai.coach.library import EXERCISES


def _profile(**overrides) -> AthleteProfile:
    data = dict(
        goal=Goal.HYPERTROPHY,
        experience=Experience.BEGINNER,
        days_per_week=3,
        session_minutes=60,
        equipment=Equipment.DUMBBELLS,
        age_band=AgeBand.ADULT_18_39,
    )
    data.update(overrides)
    return AthleteProfile(**data)


def _program(**overrides):
    return build_program(_profile(**overrides))


def test_target_reps_reads_persian_range_and_units():
    assert target_reps("۸–۱۲") == 8
    assert target_reps("۱۲–۱۵ هر طرف") == 12
    assert target_reps("۲۰–۳۰ متر") == 20
    assert target_reps("۳۰ ثانیه") == 30
    assert target_reps("بدون عدد") == 10


def test_catalog_has_every_library_exercise_once():
    catalog = to_badane_catalog()
    ids = [item["id"] for item in catalog]
    assert len(catalog) == len(EXERCISES)
    assert len(ids) == len(set(ids))
    assert {item["muscle"] for item in catalog} <= set(BADANE_MUSCLE_LABEL_FA.values())
    assert {item["equipment"] for item in catalog} <= set(
        BADANE_EQUIPMENT_LABEL_FA.values()
    ) | {"کش", "میله بارفیکس"}


def test_catalog_rows_match_the_flutter_schema():
    required = {"id", "nameFa", "muscle", "equipment", "corrective", "tipFa"}
    for row in to_badane_catalog():
        assert required <= set(row)
        assert row["corrective"] is False
        assert row["tipFa"]
        assert isinstance(row["id"], str) and row["id"]


def test_program_converts_to_workout_program_shape():
    program = _program()
    data = to_badane_program(program)

    assert data["id"] == program.program_id
    assert data["daysPerWeek"] == program.days_per_week == len(data["sessions"])
    assert data["level"] == "beginner"
    assert data["location"] in {"خانه", "باشگاه", "هرجا"}
    assert data["name"].startswith("برنامهٔ مربی")
    assert data["coach"]["schema"] == BADANE_CONTENT_SCHEMA
    assert data["coach"]["status"] == "ready"
    assert data["coach"]["noticeFa"] == program.notice_fa

    catalog_ids = {row["id"] for row in to_badane_catalog()}
    for session in data["sessions"]:
        assert session["id"] in {"A", "B", "C", "D", "E", "F"}
        assert session["exercises"], "a ready session must not be empty"
        for item in session["exercises"]:
            assert item["exerciseId"] in catalog_ids
            assert isinstance(item["reps"], int) and item["reps"] >= 1
            assert isinstance(item["sets"], int) and item["sets"] >= 1
            assert isinstance(item["restSec"], int) and item["restSec"] >= 0
            assert item["repsLabel"]
            assert item["nameFa"]
            assert item["unitFa"] in {"", "ثانیه", "متر"}


def test_time_and_distance_exercises_carry_a_unit():
    program = _program()
    measures = {item.id: item.measure for item in EXERCISES}
    expected = {"time": "ثانیه", "distance": "متر", "reps": ""}
    for session in to_badane_program(program)["sessions"]:
        for row in session["exercises"]:
            assert row["unitFa"] == expected[measures[row["exerciseId"]]]


def test_withheld_program_exports_no_sessions():
    program = _program(red_flags=("chest_pain",))
    assert program.status is ProgramStatus.WITHHELD_FOR_SAFETY

    data = to_badane_program(program)
    assert data["sessions"] == []
    assert data["name"] == "برنامه صادر نشد"
    assert data["coach"]["status"] == "withheld_for_safety"
    assert data["coach"]["withheldReasonsFa"]
    assert data["coach"]["withheldActionsFa"]


def test_merge_keeps_legacy_rows_and_adds_new_ids():
    legacy = [
        {"id": "squat", "nameFa": "اسکوات", "muscle": "پا",
         "equipment": "بدون وسیله", "corrective": False, "tipFa": "قدیمی"},
        {"id": "bw_squat", "nameFa": "نسخهٔ قدیمی", "muscle": "پا",
         "equipment": "بدون وسیله", "corrective": False, "tipFa": "قدیمی"},
    ]
    merged, added = merge_badane_catalog(legacy, to_badane_catalog())

    assert merged[0]["id"] == "squat"
    assert merged[1]["nameFa"] == "نسخهٔ قدیمی", "legacy rows win on ID conflicts"
    assert "bw_squat" not in added
    assert "db_goblet_squat" in added
    assert len(merged) == len({row["id"] for row in merged})
    assert {row["id"] for row in merged} >= {row["id"] for row in to_badane_catalog()}


def test_bundle_contains_program_and_catalog():
    bundle = to_badane_bundle(_program())
    assert bundle["schema"] == BADANE_CONTENT_SCHEMA
    assert bundle["program"]["id"]
    assert len(bundle["exercises"]) == len(EXERCISES)
