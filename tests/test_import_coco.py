"""COCO importer: licence decisions, view heuristic, filters, idempotency."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "import_coco.py"
COCO_NAMES = [
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
]


def _module():
    spec = importlib.util.spec_from_file_location("import_coco", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["import_coco"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def coco():
    return _module()


def _figure(width: int, height: int, *, shoulder_half: float = 0.12, tilt: float = 0.0) -> list[float]:
    """Front-view-ish figure in pixel coordinates."""
    cx = width / 2
    points = {
        "nose": (cx, height * 0.12),
        "left_eye": (cx - 12, height * 0.11),
        "right_eye": (cx + 12, height * 0.11),
        "left_ear": (cx - 25, height * 0.12),
        "right_ear": (cx + 25, height * 0.12),
        "left_shoulder": (cx - shoulder_half * width, height * 0.24),
        "right_shoulder": (cx + shoulder_half * width, height * 0.24 + tilt),
        "left_elbow": (cx - shoulder_half * width, height * 0.40),
        "right_elbow": (cx + shoulder_half * width, height * 0.40 + tilt),
        "left_wrist": (cx - shoulder_half * width, height * 0.52),
        "right_wrist": (cx + shoulder_half * width, height * 0.52 + tilt),
        "left_hip": (cx - shoulder_half * width * 0.9, height * 0.55),
        "right_hip": (cx + shoulder_half * width * 0.9, height * 0.55 + tilt),
        "left_knee": (cx - shoulder_half * width * 0.8, height * 0.74),
        "right_knee": (cx + shoulder_half * width * 0.8, height * 0.74),
        "left_ankle": (cx - shoulder_half * width * 0.7, height * 0.94),
        "right_ankle": (cx + shoulder_half * width * 0.7, height * 0.94),
    }
    values: list[float] = []
    for name in COCO_NAMES:
        x, y = points[name]
        values += [round(x, 2), round(y, 2), 2]
    return values


def _dataset(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "annotations").mkdir(exist_ok=True)
    payload = {
        "info": {},
        "licenses": [
            {"id": 1, "name": "Attribution-NonCommercial-ShareAlike License"},
            {"id": 4, "name": "Attribution License"},
            {"id": 6, "name": "Attribution-NoDerivs License"},
            {"id": 7, "name": "No known copyright restrictions"},
        ],
        "images": [
            {"id": 1, "width": 400, "height": 800, "file_name": "front.jpg", "license": 4},
            {"id": 2, "width": 400, "height": 800, "file_name": "nc.jpg", "license": 1},
            {"id": 3, "width": 400, "height": 800, "file_name": "nd.jpg", "license": 6},
            {"id": 4, "width": 900, "height": 600, "file_name": "wide.jpg", "license": 7},
            {"id": 5, "width": 400, "height": 800, "file_name": "multi.jpg", "license": 4},
        ],
        "annotations": [
            {"id": 101, "image_id": 1, "category_id": 1, "keypoints": _figure(400, 800),
             "num_keypoints": 17, "bbox": [120, 80, 160, 690], "iscrowd": 0},
            {"id": 102, "image_id": 2, "category_id": 1, "keypoints": _figure(400, 800),
             "num_keypoints": 17, "bbox": [120, 80, 160, 690], "iscrowd": 0},
            {"id": 103, "image_id": 3, "category_id": 1, "keypoints": _figure(400, 800),
             "num_keypoints": 17, "bbox": [120, 80, 160, 690], "iscrowd": 0},
            {"id": 104, "image_id": 4, "category_id": 1,
             "keypoints": _figure(900, 600, shoulder_half=0.04), "num_keypoints": 17,
             "bbox": [380, 60, 140, 500], "iscrowd": 0},
            {"id": 105, "image_id": 5, "category_id": 1, "keypoints": _figure(400, 800),
             "num_keypoints": 17, "bbox": [60, 80, 120, 690], "iscrowd": 0},
            {"id": 106, "image_id": 5, "category_id": 1, "keypoints": _figure(400, 800),
             "num_keypoints": 17, "bbox": [240, 80, 120, 690], "iscrowd": 0},
        ],
        "categories": [{"id": 1, "name": "person", "keypoints": COCO_NAMES, "skeleton": []}],
    }
    (root / "annotations" / "person_keypoints_val2017.json").write_text(json.dumps(payload), encoding="utf-8")
    return root


# --------------------------------------------------------------------------- #
# Licence policy
# --------------------------------------------------------------------------- #
def test_licence_policy_excludes_noncommercial_and_noderivs(coco):
    policy = coco.licence_policy([
        {"id": 1, "name": "Attribution-NonCommercial-ShareAlike License"},
        {"id": 4, "name": "Attribution License"},
        {"id": 6, "name": "Attribution-NoDerivs License"},
        {"id": 7, "name": "No known copyright restrictions"},
        {"id": 8, "name": "United States Government Work"},
    ])
    assert policy[1]["allowed"] is False and policy[1]["reason"] == "noncommercial_excluded"
    assert policy[6]["allowed"] is False and policy[6]["reason"] == "no_derivatives_excluded"
    assert policy[4]["allowed"] is True and policy[4]["reason"] == "attribution_only"
    assert policy[7]["allowed"] is True
    assert policy[8]["allowed"] is True


def test_unknown_licence_id_is_not_allowed(coco):
    decision = coco.licence_decision(coco.licence_policy([{"id": 4, "name": "Attribution License"}]), None)
    assert decision["allowed"] is False
    assert decision["reason"] == "licence_id_unknown"


def test_share_alike_is_reported(coco):
    policy = coco.licence_policy([{"id": 5, "name": "Attribution-ShareAlike License"}])
    assert policy[5]["allowed"] is True and policy[5]["share_alike"] is True


# --------------------------------------------------------------------------- #
# View heuristic
# --------------------------------------------------------------------------- #
def test_front_like_figure_is_detected(coco):
    landmarks, _missing, _invalid, _reasons = coco.convert_keypoints(_figure(400, 800), width=400, height=800)
    view = coco.view_heuristic(landmarks, 400, 800, [120, 80, 160, 690])
    assert view["label"] == "front_like"
    assert view["shoulder_tilt"] == pytest.approx(0.0, abs=1e-6)


def test_collapsed_shoulders_are_not_front_like(coco):
    landmarks, _m, _i, _r = coco.convert_keypoints(_figure(900, 600, shoulder_half=0.04), width=900, height=600)
    view = coco.view_heuristic(landmarks, 900, 600, [380, 60, 140, 500])
    assert view["label"] == "side_or_other"
    assert any("collapsed" in reason for reason in view["reasons"])


def test_tilted_shoulders_are_not_front_like(coco):
    landmarks, _m, _i, _r = coco.convert_keypoints(_figure(400, 800, tilt=120), width=400, height=800)
    view = coco.view_heuristic(landmarks, 400, 800, [120, 80, 160, 690])
    assert view["label"] == "unknown"
    assert any("shoulder_tilt_out_of_range" in reason for reason in view["reasons"])


def test_incomplete_geometry_cannot_be_labelled(coco):
    values = _figure(400, 800)
    values[0:3] = [0.0, 0.0, 0]  # nose missing
    landmarks, _m, _i, _r = coco.convert_keypoints(values, width=400, height=800)
    view = coco.view_heuristic(landmarks, 400, 800, [120, 80, 160, 690])
    assert view["label"] == "unknown"
    assert view["reasons"] == ["geometry_landmarks_incomplete"]


# --------------------------------------------------------------------------- #
# End to end
# --------------------------------------------------------------------------- #
def test_import_filters_licence_view_and_multi_person(coco, tmp_path):
    root = _dataset(tmp_path / "coco")
    samples, report = coco.run(root, splits=["val2017"], view_filter="front_like", max_persons=1)
    ids = [sample["sample_id"] for sample in samples]
    assert ids == ["coco:validation:101"]
    assert report["licence_excluded"]["noncommercial_excluded"] == 1
    assert report["licence_excluded"]["no_derivatives_excluded"] == 1
    assert report["splits"]["val2017"]["excluded_multi_person"] == 2
    assert report["splits"]["val2017"]["excluded_view"] == 1
    sample = samples[0]
    assert sample["status"] == "complete"
    assert sample["view"]["label"] == "front_like"
    assert sample["provenance"]["annotation_sha256"]
    assert sample["license"]["name"] == "Attribution License"


def test_view_filter_can_be_disabled(coco, tmp_path):
    root = _dataset(tmp_path / "coco")
    samples, report = coco.run(root, splits=["val2017"], view_filter=None, max_persons=None)
    assert len(samples) == 4  # everything except the two excluded licences
    assert report["view_counts"]["side_or_other"] == 1


def test_cli_writes_jsonl_and_manifest_outside_repo(coco, tmp_path, capsys):
    root = _dataset(tmp_path / "coco")
    out = tmp_path / "eval" / "samples.jsonl"
    manifest = tmp_path / "eval" / "manifest.json"
    code = coco.main([
        "--root", str(root), "--out", str(out), "--manifest", str(manifest),
        "--view", "front_like", "--max-persons", "1",
    ])
    assert code == 0
    lines = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert [item["sample_id"] for item in lines] == ["coco:validation:101"]
    payload = json.loads(manifest.read_text(encoding="utf-8"))
    assert payload["mapping"]["pairs"][0]["target_name"] == "nose"
    assert "مجوز هر تصویر" in payload["notes_fa"]


def test_cli_refuses_paths_inside_repository(coco, tmp_path):
    root = _dataset(tmp_path / "coco")
    code = coco.main(["--root", str(root), "--out", str(ROOT / "lab_artifacts" / "coco.jsonl")])
    assert code == 2
    assert not (ROOT / "lab_artifacts" / "coco.jsonl").exists()


def test_cli_dry_run_writes_nothing(coco, tmp_path):
    root = _dataset(tmp_path / "coco")
    out = tmp_path / "eval" / "samples.jsonl"
    assert coco.main(["--root", str(root), "--out", str(out), "--dry-run"]) == 0
    assert not out.exists()


def test_cli_reports_missing_annotations(coco, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    code = coco.main(["--root", str(empty), "--out", str(tmp_path / "x.jsonl")])
    assert code == 2


def test_cli_is_idempotent(coco, tmp_path):
    root = _dataset(tmp_path / "coco")
    out = tmp_path / "eval" / "samples.jsonl"
    args = ["--root", str(root), "--out", str(out), "--view", "front_like", "--max-persons", "1"]
    assert coco.main(args) == 0
    first = out.read_text(encoding="utf-8")
    assert coco.main(args) == 0
    assert out.read_text(encoding="utf-8") == first
    sample_ids = [json.loads(line)["sample_id"] for line in first.splitlines()]
    assert len(sample_ids) == len(set(sample_ids))


def test_importer_never_touches_vision_or_registry():
    source = TOOL.read_text(encoding="utf-8")
    for forbidden in ("qwen", "transformers", "torch", "feature_registry", "fine_tune"):
        assert forbidden not in source
