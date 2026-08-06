import json
from pathlib import Path
from posture_ai.pilot.summary import summarize


def capture(sample_char: str, subject: str, view: str, retake=False):
    return {
        "sample_id": "sha256:" + sample_char * 64,
        "subject_id": subject,
        "capture_session_id": "session_01",
        "view": view,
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
        "retake_required": retake,
        "retake_reasons": ["blur"] if retake else [],
    }


def test_pilot_summary_is_aggregate_and_excludes_subject_ids(tmp_path: Path):
    incoming = tmp_path / "incoming"
    incoming.mkdir()
    (incoming / "one.json").write_text(json.dumps(capture("a", "subject_a", "front")), encoding="utf-8")
    (incoming / "two.json").write_text(json.dumps(capture("b", "subject_b", "back", retake=True)), encoding="utf-8")
    output = tmp_path / "out" / "summary.json"
    summary = summarize(incoming, output, "pilot_001")
    text = output.read_text(encoding="utf-8")
    assert summary["participant_count"] == 2
    assert summary["retake_count"] == 1
    assert summary["retake_reason_counts"] == {"blur": 1}
    assert "subject_a" not in text and "subject_b" not in text
