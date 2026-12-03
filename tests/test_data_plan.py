"""Acquisition plan, download checker and expert-dataset skeleton."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "datasets" / "acquisition_plan.json"
SCHEMA = ROOT / "datasets" / "expert" / "schema.json"


def _load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def checker():
    return _load("check_dataset_files", ROOT / "tools" / "check_dataset_files.py")


@pytest.fixture(scope="module")
def expert():
    return _load("init_expert_dataset", ROOT / "tools" / "init_expert_dataset.py")


# --------------------------------------------------------------------------- #
# Plan
# --------------------------------------------------------------------------- #
def test_plan_covers_the_three_priority_sources():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    ids = [item["id"] for item in plan["sources"]]
    assert ids == ["coco_keypoints_2017", "mpii_human_pose", "mendeley_posture_reference"]
    assert [item["priority"] for item in plan["sources"]] == [1, 2, 3]
    for item in plan["sources"]:
        assert item["official_page"].startswith("https://")
        assert item["download_commands"]
        assert item["licence"]["verification"] == "documented_unverified"
        assert "images" in item["licence"] and "annotations" in item["licence"]


def test_plan_states_no_training_and_no_registry_change():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    assert plan["policy"]["training_now"] is False
    assert plan["policy"]["vision_finetune_now"] is False
    assert plan["policy"]["feature_registry_changes"] is False


def test_coco_mapping_uses_all_seventeen_points():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    coco = next(item for item in plan["sources"] if item["id"] == "coco_keypoints_2017")
    assert coco["keypoint_mapping"]["mapped_to_internal"] == 17
    assert coco["keypoint_mapping"]["geometry_features_possible"] == ["F01", "F02", "F03", "L01", "L02"]


def test_mpii_mapping_admits_the_missing_nose():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    mpii = next(item for item in plan["sources"] if item["id"] == "mpii_human_pose")
    assert mpii["keypoint_mapping"]["mapped_to_internal"] == 12
    assert "head_top" in mpii["keypoint_mapping"]["unmapped_source"]
    assert "L01" in mpii["keypoint_mapping"]["blocked_features"]


def test_mendeley_has_no_keypoints_and_no_split():
    plan = json.loads(PLAN.read_text(encoding="utf-8"))
    mendeley = next(item for item in plan["sources"] if item["id"] == "mendeley_posture_reference")
    assert mendeley["keypoint_mapping"]["mapped_to_internal"] == 0
    assert mendeley["split"]["unit"] == "not_applicable"


# --------------------------------------------------------------------------- #
# Checker
# --------------------------------------------------------------------------- #
def test_size_check_uses_a_tolerance(checker):
    assert checker.size_matches(100, 100) is True
    assert checker.size_matches(130, 100) is True
    assert checker.size_matches(200, 100) is False
    assert checker.size_matches(100, None) is None


def test_missing_root_is_reported(checker, tmp_path):
    result = checker.check_source(checker.load_plan(), "coco_keypoints_2017", tmp_path / "nope")
    assert result["verdict"] == "missing_root"


def test_no_files_found_is_reported(checker, tmp_path):
    (tmp_path / "empty").mkdir()
    result = checker.check_source(checker.load_plan(), "coco_keypoints_2017", tmp_path / "empty")
    assert result["verdict"] == "missing_annotations"


def test_coco_structure_is_read_not_guessed(checker, tmp_path):
    annotations = {
        "images": [{"id": 1, "width": 100, "height": 200, "file_name": "a.jpg"}],
        "annotations": [
            {"id": 1, "image_id": 1, "category_id": 1, "keypoints": [10, 10, 2] * 17},
        ],
        "categories": [{"id": 1, "name": "person", "keypoints": ["nose"] * 17}],
        "licenses": [{"id": 1, "name": "Attribution License"}],
    }
    path = tmp_path / "annotations" / "person_keypoints_val2017.json"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(annotations), encoding="utf-8")
    structure = checker.check_coco_keypoints(tmp_path)
    assert structure["found"] is True
    assert structure["images"] == 1
    assert structure["annotations_with_keypoints"] == 1
    assert structure["visible_keypoints"] == 17


def test_unknown_source_is_rejected(checker, tmp_path):
    result = checker.check_source(checker.load_plan(), "does_not_exist", tmp_path)
    assert result["error"] == "unknown_source"


def test_cli_lists_sources(checker, capsys):
    assert checker.main(["--list"]) == 0
    output = capsys.readouterr().out
    assert "coco_keypoints_2017" in output and "mpii_human_pose" in output


# --------------------------------------------------------------------------- #
# Expert dataset skeleton
# --------------------------------------------------------------------------- #
def test_schema_label_fields_are_complete():
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    names = [item["name"] for item in schema["label_fields"]]
    for required in ("sample_id", "subject_code", "view", "image_sha256", "expert_label",
                     "expert_confidence", "expert_limitations", "consent_reference"):
        assert required in names
    assert schema["views"] == ["front", "side", "back"]


def test_init_creates_skeleton_outside_repo(expert, tmp_path):
    root = tmp_path / "expert"
    created = expert.create(root, expert.load_schema())
    assert (root / "labels.csv").is_file()
    assert (root / "consent" / "consent_template_FA.md").is_file()
    assert (root / "captures").is_dir()
    header = (root / "labels.csv").read_text(encoding="utf-8").strip().split(",")
    assert header == expert.header_for(expert.load_schema())
    assert len(created) >= 3


def test_init_refuses_inside_repository(expert):
    with pytest.raises(ValueError):
        expert.create(ROOT / "expert_should_not_exist", expert.load_schema())


def test_dry_run_creates_nothing(expert, tmp_path):
    root = tmp_path / "expert_dry"
    created = expert.create(root, expert.load_schema(), dry_run=True)
    assert created and not root.exists()


def test_validation_accepts_a_good_row(expert, tmp_path):
    root = tmp_path / "expert"
    expert.create(root, expert.load_schema())
    rows = [
        "expert:s001-front-a", "S001", "front", "a", "2026-12-01",
        "captures/S001/front/a1.jpg", "a" * 64, "DR-01", "شانهٔ راست کمی پایین‌تر",
        "medium", "کیفیت نور متوسط؛ عمق قابل ارزیابی نیست", "C-001",
    ]
    with (root / "labels.csv").open("a", encoding="utf-8") as handle:
        handle.write(",".join(rows) + "\n")
    assert expert.validate_labels(root / "labels.csv", expert.load_schema()) == []


def test_validation_catches_bad_values(expert, tmp_path):
    root = tmp_path / "expert"
    expert.create(root, expert.load_schema())
    bad_rows = [
        "expert:s001-front-a", "Ali", "profil", "a", "01/12/2026",
        "captures/S001/front/a1.jpg", "xyz", "DR-01", "", "certain", "", "",
    ]
    with (root / "labels.csv").open("a", encoding="utf-8") as handle:
        handle.write(",".join(bad_rows) + "\n")
    problems = expert.validate_labels(root / "labels.csv", expert.load_schema())
    joined = " | ".join(problems)
    assert "subject_code" in joined
    assert "view" in joined
    assert "expert_confidence" in joined
    assert "image_sha256" in joined
    assert "expert_label is required" in joined


def test_validation_requires_the_right_header(expert, tmp_path):
    root = tmp_path / "expert"
    expert.create(root, expert.load_schema())
    (root / "labels.csv").write_text("a,b,c\n", encoding="utf-8")
    problems = expert.validate_labels(root / "labels.csv", expert.load_schema())
    assert problems and problems[0].startswith("header mismatch")
