"""پروندهٔ هوش مصنوعی — اعتبارسنجی، اثر ایمن بر برنامه و انتقال به اپ."""

import pytest

from posture_ai.coach.badane import to_badane_program
from posture_ai.coach.contracts import AthleteProfile, Goal
from posture_ai.coach.dossier import Dossier
from posture_ai.coach.generator import build_program


def program(*, dossier=None, **overrides):
    values = dict(goal=Goal.HEALTH, days_per_week=3, session_minutes=60)
    values.update(overrides)
    return build_program(AthleteProfile(**values), dossier=dossier)


def test_unknown_values_are_dropped_not_guessed():
    dossier = Dossier.from_dict(
        {
            "labs": {"blood_group": "Z+", "reported_conditions": ["anemia", "made_up"]},
            "anthropometrics": {"height_cm": "175"},
        }
    )
    assert dossier.labs.blood_group == "نامعلوم"
    assert dossier.labs.reported_conditions == ("anemia",)
    assert dossier.anthropometrics.height_cm == 175.0


def test_empty_dossier_is_ignored():
    empty = Dossier.from_dict({})
    assert empty.is_empty
    assert program(dossier=empty).program_id == program().program_id
    assert program(dossier=empty).dossier_fa == ()


def test_reported_medical_findings_lower_the_intensity_ceiling():
    dossier = Dossier.from_dict({"labs": {"reported_conditions": ["anemia"]}})
    with_dossier = program(dossier=dossier)
    without = program()
    assert with_dossier.days[0].exercises[0].rpe <= without.days[0].exercises[0].rpe
    assert all(
        exercise.rpe <= 4 for day in with_dossier.days for exercise in day.exercises
    )


def test_reported_findings_produce_a_referral_not_a_new_exercise():
    dossier = Dossier.from_dict({"labs": {"reported_conditions": ["diabetes"]}})
    result = program(dossier=dossier)
    assert result.dossier_referral_fa
    assert "پزشک" in " ".join(result.dossier_referral_fa)
    # ارجاع، تمرین اضافه نمی‌کند.
    assert len(result.days) == 3


def test_child_screening_flags_route_to_professional_review():
    dossier = Dossier.from_dict(
        {"child": {"items": ["poor_balance", "frequent_falling", "not_a_real_item"]}}
    )
    result = program(dossier=dossier)
    assert dossier.child.items == ("poor_balance", "frequent_falling")
    assert any("کودک" in line for line in result.dossier_referral_fa)


def test_dossier_notes_use_persian_digits_and_no_latin_numbers():
    dossier = Dossier.from_dict(
        {
            "anthropometrics": {"height_cm": 175, "weight_kg": 82.5, "arm_span_cm": 176},
            "nutrition": {"meals_per_day": 4, "note": "کم‌آبی"},
        }
    )
    result = program(dossier=dossier)
    joined = " ".join(result.dossier_fa)
    assert "۱۷۵" in joined and "۴ وعده" in joined
    assert not any(char.isdigit() and char.isascii() for char in joined)


def test_same_dossier_gives_the_same_program_and_a_different_one_gives_another():
    first = program(dossier=Dossier.from_dict({"labs": {"blood_group": "O+"}}))
    second = program(dossier=Dossier.from_dict({"labs": {"blood_group": "O+"}}))
    other = program(dossier=Dossier.from_dict({"labs": {"blood_group": "A-"}}))
    assert first.program_id == second.program_id
    assert first.program_id != other.program_id


def test_dossier_is_part_of_the_published_payload_and_the_app_bridge():
    dossier = Dossier.from_dict({"labs": {"blood_group": "B+", "note": "آهن پایین"}})
    result = program(dossier=dossier)
    payload = result.as_dict()
    assert payload["dossier_fa"] == list(result.dossier_fa)
    bridge = to_badane_program(result)["coach"]
    assert bridge["dossierFa"] == list(result.dossier_fa)


def test_dossier_never_claims_a_diagnosis():
    dossier = Dossier.from_dict(
        {
            "labs": {"reported_conditions": ["anemia", "thyroid"]},
            "child": {"items": ["asymmetry"]},
        }
    )
    result = program(dossier=dossier)
    text = " ".join(result.dossier_fa + result.dossier_referral_fa + result.notes_fa)
    for claim in ("تشخیص داده شد", "تشخیص می‌دهد که", "درمان قطعی"):
        assert claim not in text


def test_anthropometrics_bmi_matches_the_formula():
    dossier = Dossier.from_dict({"anthropometrics": {"height_cm": 200, "weight_kg": 100}})
    assert dossier.anthropometrics.bmi == pytest.approx(25.0)


def test_llm_prompt_gets_dossier_tags_without_numbers():
    from posture_ai.coach.llm.prompts import build_user_prompt, program_facts

    dossier = Dossier.from_dict(
        {
            "labs": {"blood_group": "O+", "reported_conditions": ["anemia"]},
            "anthropometrics": {"height_cm": 178, "weight_kg": 84},
            "child": {"items": ["poor_balance"]},
        }
    )
    result = program(dossier=dossier)
    tags = program_facts(result)["dossier_fa"]
    assert "پروندهٔ سلامت کاربر ثبت شده است" in tags
    assert "ارجاع به پزشک یا متخصص لازم است" in tags
    prompt = build_user_prompt(result)
    # قاعدهٔ «رقم ننویس» با پرونده نباید شکسته شود.
    assert not any(char.isdigit() for char in prompt)


def test_vendor_script_ships_dossier_module():
    """اگر dossier.py در بستهٔ بدنه نباشد، سرور اپ با ImportError بالا نمی‌آید."""
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "tools" / "vendor_coach_for_badane.py"
    spec = importlib.util.spec_from_file_location("_vendor", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert "dossier.py" in module.CORE_MODULES
