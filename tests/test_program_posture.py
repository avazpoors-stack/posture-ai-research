import pytest

from posture_ai.lab.program.contracts import (
    AthleteProfile,
    CoachInputError,
    MeasurementStatus,
    PostureMeasurement,
    PostureSnapshot,
)
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.posture import (
    emphasis_from_signals,
    classify_band,
    signals_from_snapshot,
)


def measurement(metric_id="F01", value=5.0, status=MeasurementStatus.VALID, reason=None):
    return PostureMeasurement(metric_id, status, value, "degrees", "شاخص آزمایشی", reason)


def snapshot(*items) -> PostureSnapshot:
    return PostureSnapshot(measurements=tuple(items), source="test", quality_status="q2_acceptable")


def test_bands_are_display_bands_with_explicit_boundaries():
    assert classify_band("F01", 1.49) == "within_capture_noise"
    assert classify_band("F01", 1.5) == "minor_proxy_difference"
    assert classify_band("F01", 2.99) == "minor_proxy_difference"
    assert classify_band("F01", 3.0) == "noticeable_proxy_difference"
    assert classify_band("F03", 0.049) == "minor_proxy_difference"
    assert classify_band("F03", 0.05) == "noticeable_proxy_difference"


def test_the_sign_is_ignored_because_a_photo_cannot_explain_it():
    assert classify_band("F01", -5.0) == classify_band("F01", 5.0)


def test_missing_measurement_stays_missing():
    values = signals_from_snapshot(
        snapshot(measurement(status=MeasurementStatus.NOT_ASSESSABLE, value=None, reason="landmark_missing:left_hip"))
    )
    assert len(values) == 1
    assert values[0].band == "no_valid_measurement"
    assert values[0].value is None
    assert values[0].used_in_program is False


def test_emphasis_flags_follow_the_metric():
    shoulder = signals_from_snapshot(snapshot(measurement("F01", 4.0)))
    assert emphasis_from_signals(shoulder).add_rear_delt is True

    hip = signals_from_snapshot(snapshot(measurement("F02", 4.0)))
    assert emphasis_from_signals(hip).add_lunge is True

    trunk = signals_from_snapshot(snapshot(measurement("F03", 0.06)))
    assert emphasis_from_signals(trunk).prefer_supported is True

    head = signals_from_snapshot(snapshot(measurement("L01", 0.06)))
    assert emphasis_from_signals(head).mobility_break is True


def test_program_reports_a_used_posture_signal_without_corrective_claims():
    program = build_program(
        AthleteProfile(days_per_week=4, session_minutes=60),
        snapshot(measurement("F01", 5.2)),
    )
    assert program.posture_used is True
    text = " ".join(program.posture_fa)
    assert "باند نمایشی" in text
    assert "ادعای اصلاح وضعیت ندارد" in text or "نه اصلاح وضعیت" in text
    assert "آستانهٔ بالینی نیستند" in text


def test_not_assessable_posture_is_not_used_and_says_so():
    program = build_program(
        AthleteProfile(days_per_week=3),
        snapshot(
            measurement("F01", None, MeasurementStatus.NOT_ASSESSABLE, "landmark_missing:left_shoulder"),
            measurement("F02", None, MeasurementStatus.NOT_ASSESSABLE, "landmark_missing:left_hip"),
        ),
    )
    assert program.posture_used is False
    text = " ".join(program.posture_fa)
    assert "قابل ارزیابی نبود" in text
    assert "استفاده نشد" in text
    assert any(signal.value is None for signal in program.posture_signals)


def test_no_snapshot_means_the_program_is_posture_free():
    program = build_program(AthleteProfile())
    assert program.posture_used is False
    assert "هیچ اندازه‌گیری پاسچری" in " ".join(program.posture_fa)


def test_user_can_turn_posture_emphasis_off():
    program = build_program(
        AthleteProfile(include_posture_emphasis=False, days_per_week=4),
        snapshot(measurement("F01", 6.0)),
    )
    assert program.posture_used is False
    assert all(signal.used_in_program for signal in program.posture_signals) is False


def test_invalid_measurements_are_rejected():
    with pytest.raises(CoachInputError):
        PostureMeasurement("F01", MeasurementStatus.VALID, None, "degrees")
    with pytest.raises(CoachInputError):
        PostureMeasurement("F01", MeasurementStatus.NOT_ASSESSABLE, 3.0, "degrees", "dummy")
    with pytest.raises(CoachInputError):
        PostureMeasurement("F01", MeasurementStatus.NOT_ASSESSABLE, None, "degrees", None)


def test_duplicate_measurement_ids_are_rejected():
    with pytest.raises(CoachInputError):
        PostureSnapshot(measurements=(measurement("F01"), measurement("F01", 2.0)))


def test_unsupported_metric_is_reported_not_reinterpreted():
    values = signals_from_snapshot(snapshot(measurement("B01", 4.0)))
    assert values[0].band == "no_valid_measurement"
    assert values[0].value == 4.0
    assert "پشتیبانی نمی‌شود" in (values[0].reason or "")


def test_snapshot_round_trips_through_dict():
    original = snapshot(measurement("F01", 2.5), measurement("F02", None, MeasurementStatus.NOT_ASSESSABLE, "landmark_missing"))
    restored = PostureSnapshot.from_dict(original.as_dict())
    assert [item.status for item in restored.measurements] == [item.status for item in original.measurements]
    assert restored.get("F02").value is None
