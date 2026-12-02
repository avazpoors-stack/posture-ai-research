"""The evaluation importer: mapping, statuses, hashes, idempotency, dry-run, isolation."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
IMPORTER = ROOT / "tools" / "import_dataset.py"

COCO_NAMES = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
]
LICENCE_TEXT = (
    "Creative Commons Attribution 4.0 International Public License (CC BY 4.0)\n"
    "The dataset is licensed under the Creative Commons Attribution 4.0 International License.\n"
)


def _module():
    spec = importlib.util.spec_from_file_location("import_dataset", IMPORTER)
    module = importlib.util.module_from_spec(spec)
    sys.modules["import_dataset"] = module  # dataclasses need the module registered
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def importer():
    return _module()


def _all_visible(offset: float = 0.0) -> list[float]:
    values: list[float] = []
    for index in range(17):
        values += [100.0 + index * 10 + offset, 200.0 + index * 5, 2]
    return values


def _write_image(path: Path, size=(600, 800), colour=(120, 140, 160)) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)


def _dataset(tmp_path: Path, *, annotations=None, images=None) -> Path:
    root = tmp_path / "ds"
    (root / "annotations").mkdir(parents=True, exist_ok=True)
    (root / "images").mkdir(parents=True, exist_ok=True)
    (root / "LICENSE").write_text(LICENCE_TEXT, encoding="utf-8")
    _write_image(root / "images" / "a.jpg")
    _write_image(root / "images" / "b.jpg")

    default_images = [
        {"id": 1, "width": 600, "height": 800, "file_name": "a.jpg", "license": 0},
        {"id": 2, "width": 600, "height": 800, "file_name": "b.jpg", "license": 0},
    ]
    default_annotations = [
        {"id": 1, "image_id": 1, "category_id": 2, "keypoints": _all_visible(), "num_keypoints": 17, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 0},
        {"id": 2, "image_id": 2, "category_id": 2, "keypoints": _all_visible(), "num_keypoints": 17, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 0},
    ]
    payload = {
        "info": {},
        "licenses": [{"name": "", "id": 0, "url": ""}],
        "categories": [
            {"id": 1, "name": "person_bbox", "keypoints": []},
            {"id": 2, "name": "person_pose", "keypoints": COCO_NAMES},
        ],
        "images": images if images is not None else default_images,
        "annotations": annotations if annotations is not None else default_annotations,
    }
    (root / "annotations" / "person_keypoints.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return root


# --------------------------------------------------------------------------- #
# Mapping
# --------------------------------------------------------------------------- #
def test_keypoint_mapping_uses_declared_coco_order(importer):
    landmarks, missing, invalid, reasons = importer.convert_keypoints(_all_visible(), width=600, height=800)
    assert list(landmarks) == COCO_NAMES
    assert not missing and not invalid and not reasons
    assert landmarks["nose"]["index"] == 0
    assert landmarks["right_ankle"]["index"] == 16
    assert landmarks["nose"]["state"] == "visible"
    assert landmarks["nose"]["x"] == pytest.approx(100 / 600, abs=1e-6)
    assert landmarks["nose"]["y"] == pytest.approx(200 / 800, abs=1e-6)


def test_missing_keypoints_never_become_zero_coordinates(importer):
    values = _all_visible()
    values[0:3] = [0.0, 0.0, 0]  # nose not labelled
    landmarks, missing, invalid, _reasons = importer.convert_keypoints(values, width=600, height=800)
    assert missing == ["nose"]
    assert "x" not in landmarks["nose"] and "y" not in landmarks["nose"]
    assert landmarks["nose"]["state"] == "missing"
    assert landmarks["nose"]["raw"] == [0.0, 0.0, 0]
    assert landmarks["left_eye"]["state"] == "visible"


def test_occluded_points_keep_coordinates(importer):
    values = _all_visible()
    values[5] = 1  # left_eye labelled but not visible (index 1 -> triplet offset 3+2)
    landmarks, missing, invalid, _ = importer.convert_keypoints(values, width=600, height=800)
    assert landmarks["left_eye"]["state"] == "occluded"
    assert landmarks["left_eye"]["x"] == pytest.approx(110 / 600, abs=1e-6)
    assert "left_eye" not in missing and "left_eye" not in invalid


def test_invalid_coordinates_are_flagged_not_clipped(importer):
    values = _all_visible()
    values[0], values[1] = -50.0, 900.0  # outside the 600x800 frame
    landmarks, _missing, invalid, reasons = importer.convert_keypoints(values, width=600, height=800)
    assert invalid == ["nose"]
    assert "coordinate_out_of_frame:nose" in reasons
    assert "x" not in landmarks["nose"]


def test_placeholder_with_visibility_is_invalid(importer):
    values = _all_visible()
    values[0:3] = [0.0, 0.0, 2]
    _landmarks, _missing, invalid, reasons = importer.convert_keypoints(values, width=600, height=800)
    assert invalid == ["nose"]
    assert "placeholder_with_visibility:nose" in reasons


def test_wrong_keypoint_length_is_rejected(importer):
    landmarks, missing, invalid, reasons = importer.convert_keypoints([1.0, 2.0, 2.0], width=10, height=10)
    assert landmarks == {} and missing == [] and invalid == []
    assert reasons == ["keypoint_length:3"]


# --------------------------------------------------------------------------- #
# Statuses
# --------------------------------------------------------------------------- #
def test_status_complete_partial_rejected(importer):
    partial_values = _all_visible()
    partial_values[0:3] = [0.0, 0.0, 0]  # nose missing
    landmarks, missing, invalid, reasons = importer.convert_keypoints(partial_values, width=600, height=800)
    assert importer.sample_status(landmarks, missing, invalid, reasons=reasons)[0] == "partial"

    few = _all_visible()
    for index in range(12):  # keep only 5 usable points
        few[index * 3 : index * 3 + 3] = [0.0, 0.0, 0]
    landmarks, missing, invalid, reasons = importer.convert_keypoints(few, width=600, height=800)
    status, status_reasons = importer.sample_status(landmarks, missing, invalid, reasons=reasons)
    assert status == "rejected"
    assert any(reason.startswith("too_few_usable_keypoints") for reason in status_reasons)


def test_split_is_deterministic_and_bounded(importer):
    first = importer.split_for_image(42, seed=7)
    assert first == importer.split_for_image(42, seed=7)
    assert first in {"train", "validation", "test"}
    counts = {"train": 0, "validation": 0, "test": 0}
    for image_id in range(1, 400):
        counts[importer.split_for_image(image_id)] += 1
    assert counts["train"] > counts["test"]  # 70/15/15 policy


# --------------------------------------------------------------------------- #
# End to end on a small fixture dataset
# --------------------------------------------------------------------------- #
def _fixture_root(tmp_path: Path) -> Path:
    partial = _all_visible()
    partial[0:3] = [0.0, 0.0, 0]
    few = _all_visible()
    for index in range(14):
        few[index * 3 : index * 3 + 3] = [0.0, 0.0, 0]
    out_of_frame = _all_visible()
    out_of_frame[0], out_of_frame[1] = -10.0, 900.0

    annotations = [
        {"id": 10, "image_id": 1, "category_id": 2, "keypoints": _all_visible(), "num_keypoints": 17, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 0},
        {"id": 11, "image_id": 2, "category_id": 2, "keypoints": partial, "num_keypoints": 16, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 0},
        {"id": 12, "image_id": 1, "category_id": 2, "keypoints": few, "num_keypoints": 3, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 0},
        {"id": 13, "image_id": 99, "category_id": 2, "keypoints": _all_visible(), "num_keypoints": 17, "bbox": [0, 0, 1, 1], "area": 1.0, "iscrowd": 0},
        {"id": 14, "image_id": 1, "category_id": 2, "keypoints": out_of_frame, "num_keypoints": 17, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 0},
        {"id": 15, "image_id": 1, "category_id": 2, "keypoints": _all_visible(), "num_keypoints": 17, "bbox": [10, 20, 300, 500], "area": 1.0, "iscrowd": 1},
    ]
    return _dataset(tmp_path, annotations=annotations)


def test_end_to_end_counts_and_hashes(tmp_path, importer):
    root = _fixture_root(tmp_path)
    out = tmp_path / "eval" / "dataset.json"
    db = tmp_path / "lab.sqlite"
    report_path = tmp_path / "report.json"
    code = importer.main([
        "--dataset-root", str(root), "--out", str(out), "--db", str(db), "--report", str(report_path),
    ])
    assert code == 0
    dataset = json.loads(out.read_text(encoding="utf-8"))
    assert dataset["purpose"] == "evaluation_only"
    assert dataset["summary"]["counts"] == {"complete": 1, "partial": 2, "rejected": 3}

    annotation_sha = hashlib.sha256((root / "annotations" / "person_keypoints.json").read_bytes()).hexdigest()
    image_sha = hashlib.sha256((root / "images" / "a.jpg").read_bytes()).hexdigest()
    assert dataset["dataset"]["annotation_sha256"] == annotation_sha

    complete = next(item for item in dataset["samples"] if item["status"] == "complete")
    assert complete["provenance"]["annotation_sha256"] == annotation_sha
    assert complete["provenance"]["image_sha256"] == image_sha
    assert complete["license"] == "CC BY 4.0"
    assert complete["provenance"]["imported_at"] == dataset["generated_at"]
    assert complete["split"] in {"train", "validation", "test"}

    rejected_reasons = {item["sample_id"]: item["reasons"] for item in dataset["samples"] if item["status"] == "rejected"}
    assert "image_record_missing" in rejected_reasons["selfmadehumanpose:13"]
    assert "crowd_annotation" in rejected_reasons["selfmadehumanpose:15"]
    assert any(reason.startswith("too_few_usable_keypoints") for reason in rejected_reasons["selfmadehumanpose:12"])
    out_of_frame = next(item for item in dataset["samples"] if item["sample_id"] == "selfmadehumanpose:14")
    assert out_of_frame["status"] == "partial"
    assert "coordinate_out_of_frame:nose" in out_of_frame["reasons"]

    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["counts"] == dataset["summary"]["counts"]
    assert report["written"] == {"dataset": True, "db_rows": 6}


def test_import_is_idempotent(tmp_path, importer):
    root = _fixture_root(tmp_path)
    out = tmp_path / "eval.json"
    db = tmp_path / "lab.sqlite"
    args = ["--dataset-root", str(root), "--out", str(out), "--db", str(db)]
    assert importer.main(args) == 0
    first = json.loads(out.read_text(encoding="utf-8"))
    assert importer.main(args) == 0
    second = json.loads(out.read_text(encoding="utf-8"))

    assert [item["sample_id"] for item in first["samples"]] == [item["sample_id"] for item in second["samples"]]
    assert len({item["sample_id"] for item in second["samples"]}) == len(second["samples"])
    assert first["samples"] == second["samples"]

    from posture_ai.lab.database import LabRepository

    with LabRepository(db) as repository:
        assert repository.count_dataset_samples() == 6
        stored = {item.sample_id: item for item in repository.list_dataset_samples(limit=20)}
    assert stored["selfmadehumanpose:10"].status == "complete"
    assert stored["selfmadehumanpose:11"].status == "partial"
    assert stored["selfmadehumanpose:13"].status == "rejected"
    assert stored["selfmadehumanpose:10"].annotation_sha256 == second["dataset"]["annotation_sha256"]
    assert stored["selfmadehumanpose:10"].provenance["provenance"]["image_sha256"]


def test_dry_run_writes_nothing(tmp_path, importer):
    root = _fixture_root(tmp_path)
    out = tmp_path / "eval" / "dataset.json"
    db = tmp_path / "lab.sqlite"
    code = importer.main(["--dataset-root", str(root), "--out", str(out), "--db", str(db), "--dry-run"])
    assert code == 0
    assert not out.exists()
    assert not db.exists()


def test_output_inside_repository_is_refused(tmp_path, importer):
    root = _fixture_root(tmp_path)
    forbidden = ROOT / "lab_artifacts" / "should_not_exist.json"
    code = importer.main(["--dataset-root", str(root), "--out", str(forbidden)])
    assert code == 2
    assert not forbidden.exists()


def test_licence_must_be_cc_by(tmp_path, importer):
    root = _fixture_root(tmp_path)
    (root / "LICENSE").write_text("All rights reserved. No redistribution.\n", encoding="utf-8")
    code = importer.main(["--dataset-root", str(root), "--out", str(tmp_path / "x.json")])
    assert code == 3
    assert not (tmp_path / "x.json").exists()


def test_missing_licence_file_stops_import(tmp_path, importer):
    root = _fixture_root(tmp_path)
    (root / "LICENSE").unlink()
    assert importer.main(["--dataset-root", str(root), "--out", str(tmp_path / "y.json")]) == 3


def test_keypoint_order_must_match_coco(tmp_path, importer):
    root = _fixture_root(tmp_path)
    payload = json.loads((root / "annotations" / "person_keypoints.json").read_text(encoding="utf-8"))
    payload["categories"][1]["keypoints"] = list(reversed(COCO_NAMES))
    (root / "annotations" / "person_keypoints.json").write_text(json.dumps(payload), encoding="utf-8")
    assert importer.main(["--dataset-root", str(root), "--out", str(tmp_path / "z.json")]) == 3


def test_no_image_is_copied_next_to_the_output(tmp_path, importer):
    root = _fixture_root(tmp_path)
    out_dir = tmp_path / "eval"
    assert importer.main(["--dataset-root", str(root), "--out", str(out_dir / "dataset.json")]) == 0
    produced = sorted(path.suffix for path in out_dir.iterdir())
    assert produced == [".json"]


def test_importer_stays_away_from_the_vision_and_training_paths():
    source = IMPORTER.read_text(encoding="utf-8")
    for forbidden in ("qwen", "QwenVisionClient", "transformers", "torch", "fine_tune", "feature_registry"):
        assert forbidden not in source
    assert "feature_registry" not in source


def test_lab_isolation_gate_still_passes():
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "check_lab_isolation.py")],
        capture_output=True, text=True, cwd=ROOT,
    )
    assert result.returncode == 0, result.stdout + result.stderr
