"""Reference-vs-extracted geometry comparison: pure pieces and the driver."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "compare_landmark_geometry.py"


def _module():
    spec = importlib.util.spec_from_file_location("compare_landmark_geometry", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["compare_landmark_geometry"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _module()


def _sample(x_offset: float = 0.0, *, status: str = "complete") -> dict:
    """A symmetric figure with the eleven geometry landmarks, shifted horizontally."""
    coords = {
        "nose": (0.50, 0.20),
        "left_ear": (0.46, 0.21),
        "right_ear": (0.54, 0.21),
        "left_shoulder": (0.40, 0.30),
        "right_shoulder": (0.60, 0.30),
        "left_hip": (0.43, 0.55),
        "right_hip": (0.57, 0.55),
        "left_knee": (0.44, 0.72),
        "right_knee": (0.56, 0.72),
        "left_ankle": (0.45, 0.92),
        "right_ankle": (0.55, 0.92),
    }
    keypoints = {
        name: {
            "index": index,
            "state": "visible",
            "x": round(x + x_offset, 4),
            "y": y,
            "raw": [round((x + x_offset) * 600, 2), round(y * 800, 2), 2],
            "visibility": 2,
        }
        for index, (name, (x, y)) in enumerate(coords.items())
    }
    return {
        "sample_id": "selfmadehumanpose:1",
        "status": status,
        "split": "train",
        "image": {"file_name": "a.jpg", "width": 600, "height": 800},
        "keypoints": keypoints,
        "bbox": [0.35 * 600, 0.15 * 800, 0.3 * 600, 0.8 * 800],
    }


def _write_image(tmp_path: Path) -> Path:
    images = tmp_path / "images"
    images.mkdir(exist_ok=True)
    Image.new("RGB", (600, 800), (140, 150, 165)).save(images / "a.jpg")
    return images


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #
def test_reference_landmarks_skip_missing_points(tool):
    sample = _sample()
    sample["keypoints"]["nose"] = {"index": 0, "state": "missing", "raw": [0, 0, 0]}
    landmarks = tool.reference_landmark_set(sample)
    assert landmarks is not None
    assert landmarks.get("nose") is None
    assert landmarks.get("left_shoulder").x == pytest.approx(0.40)
    assert landmarks.get("left_shoulder").visibility == 1.0


def test_reference_landmarks_require_image_size(tool):
    sample = _sample()
    sample["image"] = {"file_name": "a.jpg"}
    assert tool.reference_landmark_set(sample) is None


def test_bbox_helpers(tool):
    sample = _sample()
    box = tool.reference_bbox(sample)
    assert box == pytest.approx((210.0, 120.0, 390.0, 760.0))
    landmarks = tool.reference_landmark_set(sample)
    ext = tool.bbox_from_landmarks(landmarks, min_visibility=0.6)
    assert ext is not None
    assert ext[0] == pytest.approx(0.40 * 600)
    assert tool.bbox_iou(box, ext) > 0.3
    assert tool.bbox_iou(box, (0, 0, 1, 1)) == 0.0


def test_measurement_map_and_compare(tool):
    sample = _sample()
    landmarks = tool.reference_landmark_set(sample)
    reference = tool.measurement_map(landmarks, min_visibility=0.6)
    assert set(reference) == {"F01", "F02", "F03", "L01", "L02"}
    assert reference["F01"]["value"] == pytest.approx(0.0, abs=1e-6)

    shifted_sample = _sample()
    for name in ("left_shoulder", "right_shoulder"):
        shifted_sample["keypoints"][name]["x"] = round(shifted_sample["keypoints"][name]["x"] + 0.05, 4)
    shifted = tool.reference_landmark_set(shifted_sample)
    extracted = tool.measurement_map(shifted, min_visibility=0.6)
    comparison = tool.compare_measurements(reference, extracted)
    assert comparison["F03"]["abs_delta"] > 0
    assert comparison["F03"]["delta"] == pytest.approx(
        comparison["F03"]["extracted"] - comparison["F03"]["reference"], abs=1e-4
    )
    assert comparison["F01"]["abs_delta"] == pytest.approx(0.0, abs=1e-6)


def test_compare_reports_missing_side_without_zero(tool):
    sample = _sample()
    reference = tool.measurement_map(tool.reference_landmark_set(sample), min_visibility=0.6)
    comparison = tool.compare_measurements(reference, {})
    assert comparison["F01"]["extracted"] is None
    assert comparison["F01"]["delta"] is None
    assert comparison["F01"]["abs_delta"] is None


def test_aggregate_statistics_and_empty_case(tool):
    pairs = [
        {"F01": {"abs_delta": 2.0}, "F02": {"abs_delta": None}, "F03": {"abs_delta": 0.1}},
        {"F01": {"abs_delta": 4.0}, "F02": {"abs_delta": None}, "F03": {"abs_delta": 0.3}},
    ]
    summary = tool.aggregate(pairs)
    assert summary["F01"]["pairs"] == 2
    assert summary["F01"]["mean_abs_delta"] == 3.0
    assert summary["F01"]["median_abs_delta"] == 3.0
    assert summary["F02"]["pairs"] == 0 and summary["F02"]["mean_abs_delta"] is None
    assert tool.aggregate([])["F01"]["pairs"] == 0


def test_keypoint_errors_are_diagonal_normalised(tool):
    sample = _sample()
    reference = tool.reference_landmark_set(sample)
    shifted = tool.reference_landmark_set(_sample(x_offset=0.1))
    errors = tool.keypoint_errors(reference, shifted)
    expected = (0.1 * 600) / (600**2 + 800**2) ** 0.5
    assert errors["nose"] == pytest.approx(expected, abs=1e-5)


def test_markdown_has_every_metric(tool):
    result = {
        "summary": {metric: {"pairs": 1, "median_abs_delta": 1.0, "mean_abs_delta": 1.0,
                             "p90_abs_delta": 1.0, "max_abs_delta": 1.0} for metric in tool.METRIC_IDS},
        "keypoint_error": {"mean": 0.01, "median": 0.01, "p90": 0.02},
        "disclaimer_fa": "پراکسی غیرتشخیصی",
    }
    markdown = tool.to_markdown(result)
    for metric in tool.METRIC_IDS:
        assert metric in markdown
    assert "پراکسی غیرتشخیصی" in markdown


# --------------------------------------------------------------------------- #
# Driver with a stubbed extraction (no MediaPipe needed)
# --------------------------------------------------------------------------- #
def _run_with(monkeypatch, tool, tmp_path, estimate_factory, *, status="complete", min_bbox_iou=0.3):
    images = _write_image(tmp_path)
    monkeypatch.setattr(tool, "extract_landmarks", lambda path: estimate_factory())
    dataset = {"samples": [_sample(status=status)]}
    return tool.run(dataset, images, status=status, limit=None, min_bbox_iou=min_bbox_iou)


def test_run_matches_identical_landmarks(tool, monkeypatch, tmp_path):
    from posture_ai.lab.contracts import PoseEstimate

    sample = _sample()
    reference = tool.reference_landmark_set(sample)
    result = _run_with(monkeypatch, tool, tmp_path, lambda: PoseEstimate(
        backend="stub", landmarks=reference, status="ok"
    ))
    assert result["counts"] == {
        "considered": 1, "compared": 1, "extraction_blocked": 0,
        "person_mismatch": 0, "scale_outliers_reported": 0,
    }
    assert result["summary"]["F01"]["max_abs_delta"] == pytest.approx(0.0, abs=1e-6)
    assert result["keypoint_error"]["n"] == 11


def test_run_separates_a_different_person(tool, monkeypatch, tmp_path):
    from posture_ai.lab.contracts import PoseEstimate

    other = tool.reference_landmark_set(_sample(x_offset=0.45))
    result = _run_with(monkeypatch, tool, tmp_path, lambda: PoseEstimate(
        backend="stub", landmarks=other, status="ok"
    ))
    assert result["counts"]["compared"] == 0
    assert result["counts"]["person_mismatch"] == 1
    assert result["samples"][0]["person_match"] == "person_mismatch"


def test_run_counts_blocked_extraction(tool, monkeypatch, tmp_path):
    from posture_ai.lab.contracts import PoseEstimate

    result = _run_with(monkeypatch, tool, tmp_path, lambda: PoseEstimate(
        backend="stub", landmarks=None, status="no_pose_detected", reason="no_pose_detected"
    ))
    assert result["counts"]["extraction_blocked"] == 1
    assert result["blocked_reasons"] == {"no_pose_detected": 1}
    assert result["summary"]["F01"]["pairs"] == 0


# --------------------------------------------------------------------------- #
# CLI guards
# --------------------------------------------------------------------------- #
def test_cli_refuses_output_inside_repository(tool, tmp_path):
    dataset = tmp_path / "dataset.json"
    dataset.write_text(json.dumps({"samples": []}), encoding="utf-8")
    images = _write_image(tmp_path)
    code = tool.main([
        "--dataset", str(dataset), "--images", str(images),
        "--out", str(ROOT / "lab_artifacts" / "should_not_exist.json"),
    ])
    assert code == 2
    assert not (ROOT / "lab_artifacts" / "should_not_exist.json").exists()


def test_cli_dry_run_writes_nothing(tool, tmp_path, monkeypatch):
    dataset = tmp_path / "dataset.json"
    dataset.write_text(json.dumps({"samples": []}), encoding="utf-8")
    images = _write_image(tmp_path)
    out = tmp_path / "out" / "result.json"
    monkeypatch.setattr(tool, "extract_landmarks", lambda path: None)
    assert tool.main(["--dataset", str(dataset), "--images", str(images), "--out", str(out), "--dry-run"]) == 0
    assert not out.exists()


def test_tool_has_no_vision_or_training_dependency():
    source = TOOL.read_text(encoding="utf-8")
    for forbidden in ("qwen", "transformers", "torch", "feature_registry", "fine_tune"):
        assert forbidden not in source
