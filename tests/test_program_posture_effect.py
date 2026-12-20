"""Phase E3 acceptance: a posture proxy changes one named thing, and the sheet says why.

The change must be *specific* (a named exercise choice, an added accessory, a mobility
break), must be justified in the same breath, and must carry a confidence that comes
from the data quality. Low confidence buys a gentle suggestion only — the program is
not rewritten on the strength of one poor photo.
"""
from __future__ import annotations


from posture_ai.lab.program.contracts import (
    AthleteProfile,
    Equipment,
    Experience,
    Goal,
    MeasurementStatus,
    PostureMeasurement,
    PostureSnapshot,
)
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.posture import (
    CONFIDENCE_LABEL_FA,
    Emphasis,
    emphasis_from_signals,
    emphasise_only_gently,
    signal_confidence,
    signals_from_snapshot,
)


def _snapshot(values: dict[str, float], *, quality: str = "q3", view: str = "front") -> PostureSnapshot:
    return PostureSnapshot(
        source="multiview",
        view=view,
        quality_status=quality,
        measurements=tuple(
            PostureMeasurement(metric, MeasurementStatus.VALID, value, "degrees")
            for metric, value in values.items()
        ),
    )


def _profile(**overrides) -> AthleteProfile:
    data = dict(
        goal=Goal.CORRECTIVE,
        experience=Experience.BEGINNER,
        equipment=Equipment.DUMBBELLS,
        days_per_week=3,
        session_minutes=45,
        include_posture_emphasis=True,
    )
    data.update(overrides)
    return AthleteProfile(**data)


# --------------------------------------------------------------------------- #
# Confidence comes from the data, not from the size of the number
# --------------------------------------------------------------------------- #
def test_a_clean_set_of_readings_is_high_confidence():
    snapshot = _snapshot({"F01": 4.0, "F02": 3.0})
    assert signal_confidence(snapshot, signals_from_snapshot(snapshot)) == "high"


def test_one_unreadable_reading_drops_it_to_medium():
    snapshot = PostureSnapshot(
        source="multiview",
        view="front",
        quality_status="q3",
        measurements=(
            PostureMeasurement("F01", MeasurementStatus.VALID, 4.0, "degrees"),
            PostureMeasurement(
                "F02", MeasurementStatus.NOT_ASSESSABLE, None, "degrees", reason="لگن دیده نشد."
            ),
        ),
    )
    assert signal_confidence(snapshot, signals_from_snapshot(snapshot)) == "medium"


def test_an_explicit_low_quality_photo_is_low_confidence():
    snapshot = _snapshot({"F01": 9.0}, quality="q1")
    assert signal_confidence(snapshot, signals_from_snapshot(snapshot)) == "low"


def test_a_large_number_from_a_bad_photo_is_still_low_confidence():
    small = _snapshot({"F01": 0.4}, quality="q1")
    large = _snapshot({"F01": 12.0}, quality="q1")
    assert signal_confidence(small, signals_from_snapshot(small)) == "low"
    assert signal_confidence(large, signals_from_snapshot(large)) == "low"


def test_no_snapshot_is_low_confidence_and_says_nothing_false():
    assert signal_confidence(None, ()) == "low"
    assert set(CONFIDENCE_LABEL_FA) == {"high", "medium", "low"}


# --------------------------------------------------------------------------- #
# Low confidence buys a suggestion, not a rewritten program
# --------------------------------------------------------------------------- #
def test_low_confidence_strips_every_change_except_the_mobility_break():
    emphasis = Emphasis(prefer_supported=True, add_rear_delt=True, add_lunge=True, mobility_break=True)
    gentle = emphasise_only_gently(emphasis, "low")
    assert gentle.prefer_supported is False
    assert gentle.add_rear_delt is False
    assert gentle.add_lunge is False
    assert gentle.mobility_break is True


def test_high_and_medium_confidence_keep_the_change():
    emphasis = Emphasis(add_rear_delt=True)
    for confidence in ("high", "medium"):
        assert emphasise_only_gently(emphasis, confidence).add_rear_delt is True


def test_a_bad_photo_does_not_change_the_selected_exercises():
    good = build_program(_profile(), posture=_snapshot({"F01": 4.0}, quality="q3"))
    bad = build_program(_profile(), posture=_snapshot({"F01": 4.0}, quality="q1"))
    baseline = build_program(_profile(), posture=None)
    def patterns(program):  # noqa: ANN001, ANN202
        return [item.pattern for day in program.days for item in day.exercises]

    # A good photo buys the accessory; a poor one buys only the mobility suggestion,
    # so no extra strength work appears that the baseline did not already have.
    assert patterns(good).count("rear_delt") > patterns(baseline).count("rear_delt")
    assert patterns(bad).count("rear_delt") == patterns(baseline).count("rear_delt")
    assert set(patterns(bad)) <= set(patterns(baseline)) | {"core"}


# --------------------------------------------------------------------------- #
# The change is specific, and the reason travels with it
# --------------------------------------------------------------------------- #
def test_a_shoulder_proxy_adds_a_named_accessory_and_explains_it():
    program = build_program(_profile(), posture=_snapshot({"F01": 4.0}))
    names = {item.name_fa for day in program.days for item in day.exercises}
    assert program.posture_used is True
    assert "پشت شانه" in " ".join(program.posture_fa)
    assert program.corrective_fa
    assert any("تعادل عمومی" in line for line in program.posture_fa)
    assert names  # the program is not empty


def test_the_confidence_and_its_reason_are_written_on_the_sheet():
    program = build_program(_profile(), posture=_snapshot({"F01": 4.0}))
    text = " ".join(program.posture_fa)
    assert "اطمینان این تغییر" in text
    assert any(label in text for label in CONFIDENCE_LABEL_FA.values())


def test_low_confidence_prints_the_gently_wording():
    program = build_program(_profile(), posture=_snapshot({"F01": 4.0}, quality="q1"))
    text = " ".join(program.posture_fa)
    assert "اطمینان کم" in text
    assert "پیشنهاد ملایم" in text
    assert "هیچ حرکتی جایگزین نشد" in text


def test_no_posture_data_keeps_the_old_behaviour_exactly():
    program = build_program(_profile(), posture=None)
    assert program.posture_used is False
    assert any("هیچ اندازه‌گیری پاسچری" in line for line in program.posture_fa)


def test_emphasis_is_still_derived_from_the_bands_not_the_number():
    small = _snapshot({"F01": 1.6})
    large = _snapshot({"F01": 40.0})
    assert emphasis_from_signals(signals_from_snapshot(small)) == emphasis_from_signals(
        signals_from_snapshot(large)
    )


def test_the_posture_block_is_deterministic():
    first = build_program(_profile(), posture=_snapshot({"F01": 4.0}))
    second = build_program(_profile(), posture=_snapshot({"F01": 4.0}))
    assert first.as_dict() == second.as_dict()
