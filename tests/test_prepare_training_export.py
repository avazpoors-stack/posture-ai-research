"""Training-readiness gate: licence policy, blockers, export refusal, no training."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "prepare_training_export.py"
GEOMETRY = (
    "nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)


def _module():
    spec = importlib.util.spec_from_file_location("prepare_training_export", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["prepare_training_export"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _module()


def _sample(index: int, *, split: str = "train", status: str = "complete",
            licence: str = "CC BY 4.0", dataset: str = "selfmadehumanpose",
            image_id: int | None = None, zero: bool = False) -> dict:
    keypoints = {
        name: {
            "index": position,
            "state": "visible",
            "x": 0.0 if zero else round(0.3 + 0.01 * position, 4),
            "y": 0.0 if zero else round(0.4 + 0.01 * position, 4),
        }
        for position, name in enumerate(GEOMETRY)
    }
    return {
        "sample_id": f"{dataset}:{index}",
        "dataset_id": dataset,
        "source_annotation_id": index,
        "source_image_id": image_id if image_id is not None else index,
        "split": split,
        "status": status,
        "reasons": [] if status == "complete" else ["too_few_usable_keypoints"],
        "license": {"name": licence},
        "image": {"file_name": f"{index:06d}.jpg", "width": 800, "height": 1200,
                  "sha256": "a" * 64},
        "keypoints": keypoints,
        "missing_keypoints": [],
        "invalid_keypoints": [],
    }


def _many(count: int, *, split: str = "train", offset: int = 0, **kwargs) -> list[dict]:
    """Unique sample/image ids per split, otherwise the audit correctly reports leakage."""
    return [_sample(offset + index, split=split, **kwargs) for index in range(count)]


def _full_dataset(train: int = 500, validation: int = 100, test: int = 100) -> list[dict]:
    return (
        _many(train, split="train", offset=0)
        + _many(validation, split="validation", offset=100_000)
        + _many(test, split="test", offset=200_000)
    )


# --------------------------------------------------------------------------- #
# Licence policy
# --------------------------------------------------------------------------- #
def test_attribution_and_public_domain_are_training_allowed(tool):
    assert tool.licence_decision_for_training("CC BY 4.0") == (True, "attribution_only")
    assert tool.licence_decision_for_training("Attribution-ShareAlike License") == (True, "attribution_only")
    assert tool.licence_decision_for_training("No known copyright restrictions") == (True, "public_domain_like")


def test_noncommercial_noderivs_and_research_only_are_blocked(tool):
    assert tool.licence_decision_for_training("Attribution-NonCommercial License") == (
        False, "noncommercial_excluded")
    assert tool.licence_decision_for_training("Attribution-NoDerivs License") == (
        False, "no_derivatives_excluded")
    assert tool.licence_decision_for_training("Research only, no redistribution") == (
        False, "research_only_excluded")


def test_unknown_or_missing_licence_is_blocked(tool):
    assert tool.licence_decision_for_training(None) == (False, "unknown_licence_excluded")
    assert tool.licence_decision_for_training("All rights reserved") == (
        False, "unknown_licence_excluded")


def test_licence_is_read_from_dict_string_or_decision(tool):
    assert tool.licence_name({"license": {"name": "CC BY 4.0"}}) == "CC BY 4.0"
    assert tool.licence_name({"license": "CC BY 4.0"}) == "CC BY 4.0"
    assert tool.licence_name({"license": {"decision": "attribution_only"}}) == "attribution_only"
    assert tool.licence_name({}) is None


# --------------------------------------------------------------------------- #
# Sample-level checks
# --------------------------------------------------------------------------- #
def test_complete_licensed_sample_is_usable(tool):
    entry = tool.normalise(_sample(1))
    assert tool.usable_for_training(entry) == (True, "usable")


def test_partial_or_rejected_sample_is_not_usable(tool):
    for status in ("partial", "rejected"):
        entry = tool.normalise(_sample(1, status=status))
        ok, reason = tool.usable_for_training(entry)
        assert ok is False and reason == "status_not_complete"


def test_noncommercial_sample_is_not_usable_for_training(tool):
    entry = tool.normalise(_sample(1, licence="Attribution-NonCommercial License"))
    assert tool.usable_for_training(entry) == (False, "noncommercial_excluded")


def test_missing_geometry_landmark_blocks_the_sample(tool):
    raw = _sample(1)
    del raw["keypoints"]["left_ankle"]
    ok, reason = tool.usable_for_training(tool.normalise(raw))
    assert ok is False and reason == "geometry_landmarks_incomplete"


def test_zero_filled_coordinates_are_detected(tool):
    entry = tool.normalise(_sample(1, zero=True))
    ok, reason = tool.usable_for_training(entry)
    assert ok is False
    assert reason == "all_coordinates_zero_suspected_fill"
    assert len(entry["zero_coordinate_points"]) == len(GEOMETRY)


def test_partial_zero_coordinates_block_the_sample(tool):
    raw = _sample(1)
    raw["keypoints"]["nose"] = {"index": 0, "state": "visible", "x": 0.0, "y": 0.0}
    ok, reason = tool.usable_for_training(tool.normalise(raw))
    assert ok is False and reason == "zero_coordinates_present"


# --------------------------------------------------------------------------- #
# Audit
# --------------------------------------------------------------------------- #
def test_tiny_dataset_is_not_training_ready(tool):
    report = tool.analyse(_many(26) + _many(5, split="validation") + _many(5, split="test"))
    assert report["training_ready"] is False
    assert any(blocker.startswith("insufficient_train_samples:26<500") for blocker in report["blockers"])
    assert report["counts"]["usable_total"] == 36


def test_dataset_at_thresholds_is_ready(tool):
    samples = _full_dataset()
    report = tool.analyse(samples)
    assert report["training_ready"] is True
    assert report["blockers"] == []


def test_missing_test_split_is_a_blocker(tool):
    report = tool.analyse(_many(500) + _many(100, split="validation", offset=100_000))
    assert any(blocker.startswith("insufficient_test_samples") for blocker in report["blockers"])


def test_duplicate_sample_ids_are_a_blocker(tool):
    samples = _full_dataset()
    samples.append(samples[0].copy())
    report = tool.analyse(samples)
    assert any(blocker.startswith("duplicate_sample_ids") for blocker in report["blockers"])


def test_image_in_two_splits_is_a_blocker(tool):
    samples = _full_dataset()
    samples.append(_sample(9000, split="test", image_id=3))
    report = tool.analyse(samples)
    assert any(blocker.startswith("image_id_appears_in_multiple_splits") for blocker in report["blockers"])


def test_no_subject_ids_is_a_warning_and_a_blocker_only_when_required(tool):
    samples = _full_dataset()
    relaxed = tool.analyse(samples)
    assert relaxed["training_ready"] is True
    assert any("no_subject_identifiers" in warning for warning in relaxed["warnings"])

    strict = tool.analyse(samples, require_subject_split=True)
    assert strict["training_ready"] is False
    assert "subject_split_required_but_no_subject_ids" in strict["blockers"]


def test_subject_ids_present_removes_the_warning(tool):
    samples = []
    for index in range(500):
        raw = _sample(index)
        raw["subject_code"] = f"S{index % 12:03d}"
        samples.append(raw)
    report = tool.analyse(samples + _many(100, split="validation") + _many(100, split="test"))
    assert report["warnings"] == []
    assert report["counts"]["subjects"] == 12


def test_noncommercial_samples_are_counted_as_excluded(tool):
    samples = _full_dataset(train=400)
    samples = [_sample(index, licence="Attribution-NonCommercial License") for index in range(300_000, 300_100)] + samples
    report = tool.analyse(samples)
    assert report["counts"]["licence_decisions"]["noncommercial_excluded"] == 100
    assert any("licence" in warning for warning in report["warnings"])


def test_report_carries_the_disclaimer_and_policy(tool):
    report = tool.analyse(_many(10))
    assert "هیچ مدلی آموزش نمی‌دهد" in report["disclaimer_fa"]
    assert report["policy"]["min_train"] == 500
    assert report["policy"]["training_licences_allowed"]


def test_analysis_is_deterministic_apart_from_time(tool):
    samples = _many(30) + _many(30, split="validation")
    first = tool.analyse(samples)
    second = tool.analyse(samples)
    first.pop("generated_at")
    second.pop("generated_at")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


# --------------------------------------------------------------------------- #
# Export and CLI
# --------------------------------------------------------------------------- #
def test_export_writes_usable_rows_only(tool, tmp_path):
    samples = _many(3) + [_sample(99, status="partial")]
    counts = tool.export(samples, tmp_path / "export")
    assert counts["train"] == 3
    rows = (tmp_path / "export" / "train.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(rows) == 3
    assert "keypoints" in json.loads(rows[0])


def test_cli_refuses_export_when_blockers_remain(tool, tmp_path):
    source = tmp_path / "dataset.json"
    source.write_text(json.dumps({"samples": _many(10)}), encoding="utf-8")
    out = tmp_path / "readiness.json"
    code = tool.main(["--input", str(source), "--out", str(out), "--allow-export",
                      "--export-dir", str(tmp_path / "export")])
    assert code == 3
    assert not (tmp_path / "export").exists()
    report = json.loads(out.read_text(encoding="utf-8"))
    assert report["training_ready"] is False


def test_cli_reports_ready_but_withholds_export_without_the_flag(tool, tmp_path):
    samples = _full_dataset()
    source = tmp_path / "dataset.json"
    source.write_text(json.dumps({"samples": samples}), encoding="utf-8")
    code = tool.main(["--input", str(source), "--export-dir", str(tmp_path / "export")])
    assert code == 0
    assert not (tmp_path / "export").exists()


def test_cli_exports_when_ready_and_flagged(tool, tmp_path):
    samples = _full_dataset()
    source = tmp_path / "dataset.json"
    source.write_text(json.dumps({"samples": samples}), encoding="utf-8")
    code = tool.main(["--input", str(source), "--allow-export", "--export-dir", str(tmp_path / "export")])
    assert code == 4
    assert (tmp_path / "export" / "train.jsonl").is_file()


def test_cli_reads_jsonl(tool, tmp_path):
    source = tmp_path / "samples.jsonl"
    source.write_text("\n".join(json.dumps(_sample(index)) for index in range(5)), encoding="utf-8")
    assert tool.main(["--input", str(source), "--dry-run"]) == 0


def test_cli_refuses_paths_inside_the_repository(tool, tmp_path):
    source = tmp_path / "dataset.json"
    source.write_text(json.dumps({"samples": _many(2)}), encoding="utf-8")
    assert tool.main(["--input", str(source), "--out", str(ROOT / "training" / "r.json")]) == 2
    assert not (ROOT / "training" / "r.json").exists()


def test_cli_reports_missing_and_invalid_input(tool, tmp_path):
    assert tool.main(["--input", str(tmp_path / "nope.json")]) == 2
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    assert tool.main(["--input", str(broken)]) == 2


def test_tool_never_imports_a_training_framework():
    source = TOOL.read_text(encoding="utf-8").lower()
    for forbidden in ("import torch", "transformers", "peft", "accelerate", "trainer(", "qwen"):
        assert forbidden not in source
