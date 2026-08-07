from pathlib import Path
import json
from PIL import Image
from posture_ai.ui.capture_import import import_capture


def metadata():
    return {
        "subject_id": "subject_001", "capture_session_id": "pilot_001_session_001",
        "view": "front", "protocol_version": "0.1", "camera_make_model": "test",
        "lens_mode": "native_standard", "camera_distance_m": 3.0, "lens_height_m": 1.1,
        "operator_id": "operator_01", "retake_index": 0, "tripod_used": True,
        "camera_level_checked": True, "image_width": 1000, "image_height": 1000,
    }


def test_import_stores_image_and_metadata_outside_repository(tmp_path: Path):
    source = tmp_path / "phone.jpg"
    Image.new("RGB", (1234, 987), "white").save(source)
    app_root = tmp_path / "local_app_data"
    path = import_capture(source, metadata(), app_root)
    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["sample_id"].startswith("sha256:")
    assert (record["image_width"], record["image_height"]) == (1234, 987)
    assert (app_root / "images" / "pilot_001_session_001").exists()
    assert not (Path.cwd() / "data" / "pilot_workspace" / "images").exists()
