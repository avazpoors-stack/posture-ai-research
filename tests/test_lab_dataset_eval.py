"""Dataset evaluation tooling: manifest checks and an offline end-to-end run."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import FixturePoseBackend, synthetic_photo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import run_dataset_eval  # noqa: E402
import validate_dataset  # noqa: E402


def _mini_dataset(root: Path, keypoints_doc: dict) -> Path:
    dataset = root / "mini"
    (dataset / "images").mkdir(parents=True)
    (dataset / "annotations").mkdir(parents=True)
    (dataset / "LICENSE").write_text("CC BY 4.0 test fixture", encoding="utf-8")
    (dataset / "images" / "a.jpg").write_bytes(synthetic_photo())
    (dataset / "images" / "b.jpg").write_bytes(synthetic_photo(grain=60))

    names = [item["name"] for item in keypoints_doc["landmarks"]]
    flat: list[float] = []
    for name in names:
        row = next(item for item in keypoints_doc["landmarks"] if item["name"] == name)
        flat.extend([row["x"] * 1200, row["y"] * 1800, 2])
    payload = {
        "categories": [{"id": 2, "name": "person_pose", "keypoints": names}],
        "images": [
            {"id": 1, "width": 1200, "height": 1800, "file_name": "a.jpg"},
            {"id": 2, "width": 1200, "height": 1800, "file_name": "b.jpg"},
        ],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 2, "keypoints": flat, "num_keypoints": len(names)},
            {"id": 2, "image_id": 2, "category_id": 2, "keypoints": flat, "num_keypoints": len(names)},
        ],
    }
    (dataset / "annotations" / "person_keypoints.json").write_text(json.dumps(payload), encoding="utf-8")
    return dataset


def test_repository_manifest_is_valid():
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "validate_dataset.py")],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "passed" in result.stdout


def test_manifest_without_declared_limits_is_rejected(tmp_path):
    manifest = json.loads((ROOT / "datasets" / "manifest.json").read_text(encoding="utf-8"))
    manifest["datasets"][0]["not_permitted_use_here"] = []
    target = tmp_path / "datasets" / "manifest.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(manifest), encoding="utf-8")
    (target.parent / "licenses").mkdir()
    for entry in manifest["datasets"]:
        (target.parent / entry["license_file"]).write_text("licence text not verified", encoding="utf-8")

    problems = validate_dataset.validate_manifest(target)
    assert any("may not be used for" in item for item in problems)


def test_eval_runs_offline_against_a_fixture_backend(tmp_path, symmetric_landmarks, symmetric_landmarks_path):
    dataset = _mini_dataset(tmp_path, symmetric_landmarks)
    backend = FixturePoseBackend(symmetric_landmarks_path)
    summary = run_dataset_eval.evaluate(dataset, None, tmp_path / "out", pose_backend=backend)

    assert summary["images_processed"] == 2
    assert summary["images_detected"] == 2
    assert summary["detection_rate"] == 1.0
    assert summary["quality_pass_rate"] == 1.0
    assert summary["keypoint_comparisons"] > 0
    assert summary["keypoint_error_normalized_diag"]["mean"] < 0.01
    written = json.loads((tmp_path / "out" / "dataset_eval_summary.json").read_text(encoding="utf-8"))
    assert written["pose_backend"] == "fixture_replay"
    assert (tmp_path / "out" / "dataset_eval_per_image.json").is_file()


def test_eval_requires_annotations(tmp_path):
    with pytest.raises(SystemExit):
        run_dataset_eval.evaluate(tmp_path, None, tmp_path / "out")
