"""The dossier contract: shape, rules, hashing, privacy and the program hand-off."""
from __future__ import annotations

import json

import pytest

from posture_ai.lab.dossier import (
    DOSSIER_SCHEMA_VERSION,
    CaptureRef,
    Dossier,
    DossierError,
    GoalSection,
    PersonSection,
    SafetySection,
    dossier_from_capture_set,
    metric_row,
)


def _payload(**overrides) -> dict:
    payload = {
        "person": {"person_key": "p_demo", "name": "نمونه", "age_band": "adult_18_39", "height_cm": 178, "weight_kg": 74},
        "goals": {"goal": "health", "experience": "beginner", "days_per_week": 3, "session_minutes": 45, "equipment": "bodyweight"},
        "captures": [
            {
                "capture_id": "cap1",
                "sha256": "a" * 64,
                "view": "front",
                "view_source": "auto",
                "state": "accepted",
                "quality_status": "pass",
                "is_representative": True,
            }
        ],
        "posture": {
            "source": "single",
            "metrics": [
                metric_row("F01", status="valid", view="front", value=2.4, unit="degrees", name_fa="اختلاف ارتفاع شانه"),
                metric_row("F02", status="not_assessable", view="front", reason_fa="لگن دیده نشد."),
            ],
            "coverage": {"evaluated": 1, "not_evaluated": 1, "total": 2},
        },
        "safety": {"red_flags": [], "medical_clearance": False},
        "context": {"lab_reported": ["vitamin_d_low"], "talent_interests": ["strength"]},
    }
    payload.update(overrides)
    return payload


def test_a_dossier_round_trips_through_json():
    dossier = Dossier.from_dict(_payload())
    again = Dossier.from_dict(json.loads(json.dumps(dossier.as_dict(), ensure_ascii=False)))
    assert again.canonical_json() == dossier.canonical_json()
    assert again.content_sha256() == dossier.content_sha256()


def test_a_valid_metric_needs_a_number_and_an_unassessed_one_must_not_have_one():
    with pytest.raises(DossierError):
        metric_row("F01", status="valid", value=None)
    with pytest.raises(DossierError):
        metric_row("F02", status="not_assessable", value=4.5)
    row = metric_row("F02", status="not_assessable", reason_fa="دیده نشد")
    assert row["value"] is None


def test_an_unknown_metric_state_is_refused():
    with pytest.raises(DossierError):
        metric_row("F01", status="probably_fine", value=1.0)


def test_the_hash_changes_when_one_field_changes():
    base = Dossier.from_dict(_payload())
    edited = Dossier.from_dict(_payload(goals={**_payload()["goals"], "days_per_week": 4}))
    assert base.content_sha256() != edited.content_sha256()


def test_ids_and_timestamps_do_not_change_the_content_hash():
    base = Dossier.from_dict(_payload()).with_id("dos_a").with_timestamps(created_at="x", updated_at="y")
    other = Dossier.from_dict(_payload()).with_id("dos_b").with_timestamps(created_at="p", updated_at="q")
    assert base.content_sha256() == other.content_sha256()


def test_an_unsupported_schema_version_is_refused():
    payload = {**_payload(), "schema_version": "99"}
    with pytest.raises(DossierError):
        Dossier.from_dict(payload)


def test_the_display_name_is_hidden_in_exports_by_default():
    dossier = Dossier.from_dict(_payload())
    assert dossier.for_export()["person"]["name"] == ""
    assert dossier.for_export()["person"]["person_key"] == "p_demo"
    assert dossier.for_export(show_name=True)["person"]["name"] == "نمونه"


def test_goal_validation_is_explicit():
    with pytest.raises(DossierError):
        GoalSection(goal="be_a_champion")
    with pytest.raises(DossierError):
        GoalSection(days_per_week=9)
    with pytest.raises(DossierError):
        GoalSection(session_minutes=37)


def test_the_person_key_is_required():
    with pytest.raises(DossierError):
        PersonSection(person_key="")


def test_capture_rows_carry_a_hash_not_an_image():
    payload = _payload(captures=[{"capture_id": "cap1", "sha256": "a" * 64, "view": "front"}])
    dossier = Dossier.from_dict(payload)
    assert dossier.captures[0].sha256 == "a" * 64
    dumped = json.dumps(dossier.as_dict(), ensure_ascii=False)
    assert "base64" not in dumped and "image_bytes" not in dumped


def test_a_short_or_wrong_hash_is_refused():
    with pytest.raises(DossierError):
        CaptureRef.from_dict({"capture_id": "cap1", "sha256": "abc", "view": "front"})


def test_reported_conditions_drive_the_intensity_ceiling_only_downward():
    plain = Dossier.from_dict(_payload(context={}))
    conservative = Dossier.from_dict(_payload(context={"lab_reported": ["vitamin_d_low"]}))
    referred = Dossier.from_dict(_payload(context={"lab_reported": ["diabetes"]}))
    assert plain.rpe_cap_delta() == 0
    assert conservative.rpe_cap_delta() == -1
    assert referred.rpe_cap_delta() == -2
    assert referred.referral_fa()


def test_the_notes_are_reader_facing_persian_without_codes():
    dossier = Dossier.from_dict(_payload())
    notes = " ".join(dossier.notes_fa())
    assert "آنتروپومتری" in notes
    assert "vitamin_d_low" not in notes
    assert any("\u0600" <= char <= "\u06ff" for char in notes)


def test_a_red_flag_produces_a_referral_line():
    dossier = Dossier.from_dict(_payload(safety={"red_flags": ["chest_pain"], "medical_clearance": False}))
    assert any("پرچم قرمز" in line for line in dossier.referral_fa())


def test_schema_version_is_part_of_the_document():
    dossier = Dossier.from_dict(_payload())
    assert dossier.schema_version == DOSSIER_SCHEMA_VERSION
    assert dossier.as_dict()["schema_version"] == "1"


def test_dossier_from_capture_set_needs_no_posture_and_says_so():
    dossier = dossier_from_capture_set(
        None,
        person={"person_key": "p_x"},
        now="2026-12-01T00:00:00+00:00",
    )
    assert dossier.posture["source"] == "none"
    assert dossier.posture["metrics"] == []
    assert dossier.is_empty is True
    assert dossier.dossier_id.startswith("dos_")
