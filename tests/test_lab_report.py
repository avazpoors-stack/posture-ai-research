import json

from conftest import OkVisionTransport, synthetic_photo
from posture_ai.lab import LAB_NOTICE_FA
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.contracts import LabStatus
from posture_ai.lab.qwen_service import QwenVisionClient
from posture_ai.lab.report_generator import render_markdown_fa, report_to_dict


def _client(transport):
    return QwenVisionClient(transport=transport)


def test_geometry_only_report_when_vision_is_absent(fixture_pose_backend):
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False)
    assert report.status is LabStatus.COMPLETED_GEOMETRY_ONLY
    assert any(item.is_valid for item in report.measurements)
    assert report.provenance["vision_status"] == "not_requested"
    assert report.provenance["measurement_source"] == "geometry_engine_only"
    assert LAB_NOTICE_FA in render_markdown_fa(report)


def test_vision_observations_are_added_but_numbers_stay_from_geometry(fixture_pose_backend, ok_vision_transport):
    report = analyze_image(
        synthetic_photo(),
        pose_backend=fixture_pose_backend,
        vision_client=_client(ok_vision_transport),
    )
    assert report.status is LabStatus.COMPLETED_WITH_VISION
    assert report.vision is not None and report.vision.status == "ok"
    sources = {item.source.value for item in report.observations}
    assert {"vision_model", "geometry_engine", "protocol"} <= sources
    assert report.provenance["vision_model"] == "qwen3-vl:4b"


def test_model_cannot_inject_measurements(fixture_pose_backend):
    transport = OkVisionTransport(
        {
            "image_description": "فرد ایستاده است.",
            "posture_observations": [
                {"region": "shoulder", "observation": "اختلاف شانه 7 درجه است."},
                {"region": "trunk", "observation": "تنه صاف دیده می‌شود."},
            ],
            "shoulder_tilt_deg": 42.0,
        }
    )
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, vision_client=_client(transport))
    assert "numeric_claim_rejected" in report.vision.rejected_claims
    assert "unexpected_field:shoulder_tilt_deg" in report.vision.rejected_claims

    values = {item.measurement_id: item for item in report.measurements}
    assert values["F01"].value is not None
    assert values["F01"].value != 7.0
    assert values["F01"].value != 42.0

    payload = report_to_dict(report)
    assert "shoulder_tilt_deg" not in json.dumps(payload["measurements"], ensure_ascii=False)


def test_low_quality_image_blocks_measurements(fixture_pose_backend):
    report = analyze_image(
        synthetic_photo(width=320, height=420),
        pose_backend=fixture_pose_backend,
        use_vision=False,
    )
    assert report.status is LabStatus.NOT_ASSESSABLE
    assert all(not item.is_valid for item in report.measurements)
    assert all(item.reason == "capture_quality_below_q2_measurement_blocked" for item in report.measurements)
    markdown = render_markdown_fa(report)
    assert "غیرقابل ارزیابی" in markdown


def test_cropped_feet_force_retake(symmetric_landmarks, tmp_path, symmetric_landmarks_path):
    from conftest import FixturePoseBackend

    payload = dict(symmetric_landmarks)
    payload["landmarks"] = [item for item in symmetric_landmarks["landmarks"] if not item["name"].endswith("ankle")]
    path = tmp_path / "cropped.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    report = analyze_image(synthetic_photo(), pose_backend=FixturePoseBackend(path), use_vision=False)
    assert report.status is LabStatus.RETAKE_REQUIRED
    assert "feet_not_visible" in report.quality.reasons
    assert all(not item.is_valid for item in report.measurements)


def test_unavailable_pose_backend_is_reported_not_faked():
    from posture_ai.lab.pose_engine import UnavailableBackend

    report = analyze_image(synthetic_photo(), pose_backend=UnavailableBackend("pose_model_file_missing"), use_vision=False)
    assert report.status is LabStatus.RETAKE_REQUIRED
    assert report.pose is not None and report.pose.status == "unavailable"
    assert any("موتور استخراج" in item or "نقاط بدن" in item for item in report.not_assessable)
    assert "pose_backend_unavailable" in report.quality.reasons


def test_report_is_json_serializable(fixture_pose_backend, ok_vision_transport):
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, vision_client=_client(ok_vision_transport))
    payload = report_to_dict(report)
    text = json.dumps(payload, ensure_ascii=False)
    assert json.loads(text)["status"] == "completed_with_vision"
    assert payload["disclaimer_fa"] == LAB_NOTICE_FA
    assert payload["image"]["stored"] is False
    assert all(item["provenance"] == "geometry_engine" for item in payload["measurements"])
    assert payload["vision"]["rejected_claims"] == []


def test_markdown_contains_required_sections(fixture_pose_backend):
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False)
    markdown = render_markdown_fa(report)
    for heading in (
        "## ۱. کیفیت تصویر",
        "## ۲. شاخص‌های هندسی",
        "## ۳. مشاهدات",
        "## ۴. موارد غیرقابل ارزیابی",
        "## ۵. محدودیت‌ها",
        "## ۶. ردیابی فنی",
    ):
        assert heading in markdown
    assert "پراکسی" in markdown or "proxy" in markdown.lower()
