"""تحلیل اختصاصی کیفوز/زانوی ضربدری/افتادگی شانه — صادق، بدون عدد ساختگی."""
from __future__ import annotations

from posture_ai.lab.program.contracts import (
    AthleteProfile,
    Goal,
    MeasurementStatus,
    PostureMeasurement,
    PostureSnapshot,
)
from posture_ai.lab.program.dedicated import PATTERN_LABELS_FA, analyze_dedicated, dedicated_notes_fa
from posture_ai.lab.program.generator import build_program


def snapshot(*, f01=None, quality: str = "good") -> PostureSnapshot:
    measurements = []
    if f01 is None:
        measurements.append(
            PostureMeasurement(
                measurement_id="F01",
                status=MeasurementStatus.NOT_ASSESSABLE,
                reason="یکی از شانه‌ها در کادر نبود",
            )
        )
    else:
        measurements.append(
            PostureMeasurement(measurement_id="F01", status=MeasurementStatus.VALID, value=f01)
        )
    return PostureSnapshot(measurements=tuple(measurements), quality_status=quality)


def test_all_three_patterns_always_get_a_card_in_a_fixed_order():
    findings = analyze_dedicated(snapshot(f01=2.5))
    assert [item.pattern for item in findings] == ["kyphosis", "knee_valgus", "shoulder_drop"]
    assert [item.label_fa for item in findings] == [
        PATTERN_LABELS_FA["kyphosis"],
        PATTERN_LABELS_FA["knee_valgus"],
        PATTERN_LABELS_FA["shoulder_drop"],
    ]


def test_kyphosis_and_knock_knee_never_produce_a_number():
    """ادعای اندازه‌گیری چیزی که اندازه‌گیری نشده، بدترین نوع ضرر برای کاربر است."""
    for item in analyze_dedicated(snapshot(f01=9.0)):
        if item.pattern in {"kyphosis", "knee_valgus"}:
            assert item.status == "not_measurable"
            assert not item.measured
            assert item.value_text_fa == ""
            assert "درجه" not in item.detail_fa
            assert "ارزیابی حضوری" in item.action_fa


def test_shoulder_drop_uses_the_measured_tilt_and_never_names_a_side():
    findings = {item.pattern: item for item in analyze_dedicated(snapshot(f01=-4.2))}
    drop = findings["shoulder_drop"]
    assert drop.measured
    assert "۴.۲" in drop.value_text_fa
    # سمت پایین‌تر عمداً گفته نمی‌شود (قرینه‌سازی دوربین).
    assert "راست" not in drop.detail_fa and "چپ" not in drop.detail_fa
    assert "سمت پایین‌تر" in drop.detail_fa


def test_unreadable_shoulder_measurement_gets_an_honest_card():
    findings = {item.pattern: item for item in analyze_dedicated(snapshot())}
    drop = findings["shoulder_drop"]
    assert drop.status == "not_measurable"
    assert "قابل ارزیابی نبود" in drop.detail_fa
    assert "عکس تازه" in drop.action_fa


def test_without_any_snapshot_nothing_is_claimed():
    findings = analyze_dedicated(None)
    assert all(not item.measured for item in findings)
    assert all(item.value_text_fa == "" for item in findings)
    details = {item.pattern: item.detail_fa for item in findings}
    assert "عکسی تحلیل نشده" in details["shoulder_drop"]
    assert "سنجیده نمی‌شود" in details["kyphosis"]
    assert "نیاز دارد" in details["knee_valgus"]


def test_notes_are_persian_digits_and_have_no_diagnosis_claim():
    lines = dedicated_notes_fa(snapshot(f01=3.6))
    joined = " ".join(lines)
    assert "افتادگی شانه" in joined and "کیفوز" in joined and "زانوی ضربدری" in joined
    assert "۳.۶" in joined
    assert not any(char.isdigit() and char.isascii() for char in joined)
    for claim in ("تشخیص داده شد", "درمان قطعی", "بیماری"):
        assert claim not in joined


def test_program_carries_the_dedicated_analysis_only_when_a_capture_exists():
    without = build_program(AthleteProfile(goal=Goal.HEALTH))
    assert not any("کیفوز" in line for line in without.posture_fa)

    with_capture = build_program(AthleteProfile(goal=Goal.HEALTH), posture=snapshot(f01=4.8))
    joined = " ".join(with_capture.posture_fa)
    assert "کیفوز" in joined and "زانوی ضربدری" in joined and "افتادگی شانه" in joined
    assert "۴.۸" in joined


def test_dedicated_analysis_does_not_change_safety_or_intensity():
    """تحلیل اختصاصی گزارش است، نه مجوز بالا بردن شدت."""
    plain = build_program(AthleteProfile(goal=Goal.HEALTH))
    with_capture = build_program(AthleteProfile(goal=Goal.HEALTH), posture=snapshot(f01=4.8))
    plain_caps = {exercise.rpe for day in plain.days for exercise in day.exercises}
    capture_caps = {exercise.rpe for day in with_capture.days for exercise in day.exercises}
    assert max(capture_caps) <= max(plain_caps)
