import json
from pathlib import Path
from posture_ai.domain.capture_metadata import CaptureMetadata


def test_capture_contract_accepts_technical_clothing_observations_only():
    raw = json.loads(Path("examples/capture_metadata.example.json").read_text(encoding="utf-8"))
    capture = CaptureMetadata.from_dict(raw)
    assert capture.clothing_fit == "regular"
    assert capture.ear_visibility == "left_only"
    assert capture.landmark_obscuration == ()
    assert not hasattr(capture, "gender")
    assert not hasattr(capture, "sex_at_birth")
