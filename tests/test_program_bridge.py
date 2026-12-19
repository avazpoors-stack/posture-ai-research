import pytest

from posture_ai.lab.program.contracts import AthleteProfile, CoachInputError, MeasurementStatus
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.bridge import snapshot_from_lab_report
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.report_generator import report_to_dict


def single_image_report(**overrides) -> dict:
    report = {
        "generated_at": "2026-12-13T10:00:00+00:00",
        "quality": {"status": "q2_acceptable"},
        "measurements": [
            {"id": "F01", "name_fa": "شیب خط شانه", "unit": "degrees", "status": "valid", "value": 2.4},
            {"id": "F02", "name_fa": "شیب خط لگن", "unit": "degrees", "status": "not_assessable", "value": None, "reason": "landmark_missing:left_hip"},
            {"id": "B01", "name_fa": "شاخص پشت", "unit": "degrees", "status": "valid", "value": 1.1},
        ],
    }
    report.update(overrides)
    return report


def test_single_image_report_is_mapped_without_inventing_values():
    snapshot_point = snapshot_from_lab_report(single_image_report())
    assert [item.measurement_id for item in snapshot_point.measurements] == ["F01", "F02"]
    assert snapshot_point.get("F01").status is MeasurementStatus.VALID
    assert snapshot_point.get("F02").status is MeasurementStatus.NOT_ASSESSABLE
    assert snapshot_point.get("F02").value is None
    assert snapshot_point.get("B01") is None
    assert snapshot_point.quality_status == "q2_acceptable"
    assert snapshot_point.captured_at.startswith("2026-12-13")


def test_multiview_report_shape_is_supported():
    report = {
        "metrics": [
            {"metric_id": "F01", "name_fa": "شیب خط شانه", "unit": "degrees", "status": "evaluated", "value": 3.2},
            {"metric_id": "S01", "name_fa": "افست سر", "unit": "ratio", "status": "evaluated", "value": 0.1},
            {"metric_id": "F02", "name_fa": "شیب خط لگن", "unit": "degrees", "status": "low_confidence", "value": None, "reason": "few_landmarks"},
        ]
    }
    snapshot_point = snapshot_from_lab_report(report)
    assert [item.measurement_id for item in snapshot_point.measurements] == ["F01", "F02"]
    assert snapshot_point.get("F02").status is MeasurementStatus.NOT_ASSESSABLE
    assert snapshot_point.get("F02").reason


def test_a_number_on_a_not_assessable_measurement_is_refused():
    broken = single_image_report()
    broken["measurements"][1]["value"] = 0.0
    with pytest.raises(CoachInputError):
        snapshot_from_lab_report(broken)


def test_report_without_supported_metrics_is_refused():
    with pytest.raises(CoachInputError):
        snapshot_from_lab_report({"measurements": [{"id": "B01", "status": "valid", "value": 1.0}]})
    with pytest.raises(CoachInputError):
        snapshot_from_lab_report({"not_a_report": True})


def test_the_real_lab_pipeline_feeds_the_program_engine(fixture_pose_backend):
    from conftest import synthetic_photo

    report = analyze_image(
        synthetic_photo(),
        pose_backend=fixture_pose_backend,
        use_vision=False,
        use_silhouette=False,
    )
    payload = report_to_dict(report)
    snapshot_point = snapshot_from_lab_report(payload)
    ids = {item.measurement_id for item in snapshot_point.measurements}
    assert {"F01", "F02", "F03", "L01", "L02"} <= ids
    for item in snapshot_point.measurements:
        if item.status is MeasurementStatus.NOT_ASSESSABLE:
            assert item.value is None
            assert item.reason
    program = build_program(AthleteProfile(), snapshot_point)
    assert program.days
    assert program.program_id.startswith("prog_")
