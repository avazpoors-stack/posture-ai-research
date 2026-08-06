import json
from pathlib import Path
from posture_ai.domain.capture_metadata import CaptureMetadata


def test_capture_metadata_example_matches_candidate_contract():
    example = json.loads(Path("examples/capture_metadata.example.json").read_text(encoding="utf-8"))
    capture = CaptureMetadata.from_dict(example)
    assert capture.protocol_version == "0.1"
    assert capture.view.value == "side_left"
    assert "not_real" in capture.subject_id
