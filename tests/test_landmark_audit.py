"""The 33-point confidence audit: honest about what was exported and what was not."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import landmark_audit  # noqa: E402
import run_pipeline  # noqa: E402
from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.pose_engine import BLAZEPOSE_NAMES  # noqa: E402

LANDMARKS = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"


def _point(name: str, x: float, y: float, visibility: float) -> dict:
    return {"name": name, "x": x, "y": y, "z": 0.0, "visibility": visibility, "presence": 1.0}


def _photo(session: str, repeat: int, points: list[dict], *, width: int = 1000, height: int = 1500) -> dict:
    return {
        "person": "p01",
        "session": session,
        "repeat": repeat,
        "view": "front",
        "quality": "",
        "width": width,
        "height": height,
        "points": points,
    }


def _write(path: Path, photos: list[dict]) -> Path:
    path.write_text("\n".join(json.dumps(photo) for photo in photos) + "\n", encoding="utf-8")
    return path


def test_every_one_of_the_33_points_appears_with_an_honest_zero(tmp_path: Path) -> None:
    photos = [
        _photo("p01_s1", 1, [_point("nose", 0.5, 0.1, 0.99), _point("left_hip", 0.4, 0.6, 0.9)]),
        _photo("p01_s1", 2, [_point("nose", 0.5, 0.1, 0.98), _point("left_hip", 0.4, 0.6, 0.92)]),
    ]
    result = landmark_audit.audit(photos)
    assert len(result["points"]) == len(BLAZEPOSE_NAMES) == 33
    by_name = {row["name"]: row for row in result["points"]}
    assert by_name["nose"]["in_export"] == 2
    assert by_name["nose"]["detection"] == 1.0
    assert by_name["left_heel"]["in_export"] == 0
    assert by_name["left_heel"]["detection"] == 0.0
    assert by_name["left_heel"]["median_visibility"] is None
    assert result["verdict"] == "insufficient_n"


def test_jitter_is_measured_in_pixels_across_repeats() -> None:
    photos = [
        _photo("p01_s1", 1, [_point("nose", 0.500, 0.100, 0.99)]),
        _photo("p01_s1", 2, [_point("nose", 0.510, 0.100, 0.99)]),
    ]
    result = landmark_audit.audit(photos)
    nose = {row["name"]: row for row in result["points"]}["nose"]
    # 0.01 normalized on a 1000 px wide image is 10 px
    assert nose["jitter_px"] == pytest.approx(10.0)


def test_a_low_visibility_point_counts_as_missed() -> None:
    photos = [
        _photo("p01_s1", 1, [_point("left_ankle", 0.4, 0.95, 0.20)]),
        _photo("p01_s1", 2, [_point("left_ankle", 0.4, 0.95, 0.90)]),
    ]
    row = {item["name"]: item for item in landmark_audit.audit(photos)["points"]}["left_ankle"]
    assert row["detection"] == 0.5
    assert row["median_visibility"] == pytest.approx(0.90)


def test_thirty_sessions_is_the_floor_for_a_verdict() -> None:
    photos = [
        _photo(f"p{index:02d}_s1", 1, [_point("nose", 0.5, 0.1, 0.99)]) for index in range(30)
    ]
    assert landmark_audit.audit(photos)["verdict"] == "descriptive_only"
    assert landmark_audit.audit(photos[:-1])["verdict"] == "insufficient_n"


def test_reliable_points_need_both_presence_and_steadiness() -> None:
    steady = [_photo(f"p{index:02d}_s1", 1, [_point("nose", 0.5, 0.1, 0.99)]) for index in range(3)]
    shaky = [
        _photo("p09_s1", 1, [_point("nose", 0.5, 0.1, 0.99)]),
        _photo("p09_s1", 2, [_point("nose", 0.6, 0.1, 0.99)]),
    ]
    result = landmark_audit.audit(steady + shaky)
    assert "nose" not in result["reliable_points"]
    assert landmark_audit.audit(steady)["reliable_points"] == ["nose"]


def test_markdown_names_the_verdict_and_the_floor(tmp_path: Path) -> None:
    photos = [_photo("p01_s1", 1, [_point("nose", 0.5, 0.1, 0.99)])]
    report = landmark_audit.render_markdown(landmark_audit.audit(photos))
    assert "`insufficient_n`" in report
    assert "۳۳ نقطه" in report
    assert "نقاط قابل اتکا" in report


def test_cli_writes_both_outputs(tmp_path: Path) -> None:
    source = _write(tmp_path / "landmarks.jsonl", [_photo("p01_s1", 1, [_point("nose", 0.5, 0.1, 0.99)])])
    report = tmp_path / "audit.md"
    payload = tmp_path / "audit.json"
    assert landmark_audit.main([str(source), "--write", str(report), "--json", str(payload)]) == 0
    assert "insufficient_n" in report.read_text(encoding="utf-8")
    assert json.loads(payload.read_text(encoding="utf-8"))["photos"] == 1


def test_empty_landmark_file_is_an_error(tmp_path: Path) -> None:
    source = tmp_path / "landmarks.jsonl"
    source.write_text("\n", encoding="utf-8")
    assert landmark_audit.main([str(source)]) == 2


def test_run_pipeline_exports_landmarks_without_images(tmp_path: Path) -> None:
    photo = tmp_path / "front.jpg"
    photo.write_bytes(synthetic_photo())
    folder = tmp_path / "landmarks"
    code = run_pipeline.main(
        [
            str(photo),
            "--person-key",
            "p_cli",
            "--landmarks",
            str(LANDMARKS),
            "--no-vision",
            "--landmarks-out",
            str(folder),
        ]
    )
    assert code == 0
    files = sorted(folder.glob("*.landmarks.json"))
    assert len(files) == 1
    payload = json.loads(files[0].read_text(encoding="utf-8"))
    assert payload["photo"] == str(photo)
    assert payload["landmarks"]["landmarks"]
    assert all("visibility" in item for item in payload["landmarks"]["landmarks"])
    assert not (folder / "front.jpg").exists()
