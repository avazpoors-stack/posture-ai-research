import pytest
from posture_ai.domain.capture_metadata import CaptureMetadata, CaptureMetadataError


def valid_capture():
    return {
        "sample_id": "sha256:" + "a" * 64,
        "subject_id": "participant_001",
        "capture_session_id": "session_001",
        "view": "side_left",
        "protocol_version": "0.1",
        "camera_distance_m": 3.0,
        "lens_height_m": 1.1,
        "operator_id": "operator_01",
        "retake_index": 0,
        "captured_at": "2026-08-06T12:00:00Z",
        "tripod_used": True,
        "camera_level_checked": True,
        "lens_mode": "native_standard",
        "image_width": 3024,
        "image_height": 4032,
    }


def test_candidate_capture_metadata_is_accepted():
    capture = CaptureMetadata.from_dict(valid_capture())
    assert capture.view.value == "side_left"
    assert capture.camera_distance_m == 3.0

@pytest.mark.parametrize(("field", "value", "error"), [
    ("view", "side", "unsupported_capture_view"),
    ("lens_mode", "ultrawide", "unsupported_lens_mode"),
    ("camera_distance_m", 1.5, "camera_distance_outside_candidate_range"),
    ("tripod_used", False, "camera_setup_not_confirmed"),
])
def test_candidate_protocol_rejects_nonconforming_capture(field, value, error):
    raw = valid_capture()
    raw[field] = value
    with pytest.raises(CaptureMetadataError, match=error):
        CaptureMetadata.from_dict(raw)
