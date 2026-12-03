"""Suite: sufficiency and uncertainty of the geometry agreement numbers."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "geometry_uncertainty.py"


def _module():
    spec = importlib.util.spec_from_file_location("geometry_uncertainty", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["geometry_uncertainty"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _module()


def _report(values: dict[str, list[float]], *, considered: int | None = None,
            blocked: int = 0, mismatch: int = 0) -> dict:
    length = max((len(v) for v in values.values()), default=0)
    samples = []
    for index in range(length):
        metrics = {}
        for metric, series in values.items():
            if index < len(series):
                delta = series[index]
                metrics[metric] = {"abs_delta": delta, "delta": delta}
        sample_id = f"coco:validation:{index}"
        samples.append(
            {
                "sample_id": sample_id,
                "extraction_status": "ok",
                "metrics": metrics if metrics else {},
            }
        )
    compared = length
    return {
        "tool_version": "geometry-agreement/1.0",
        "samples": samples,
        "counts": {
            "considered": considered if considered is not None else compared + blocked + mismatch,
            "compared": compared,
            "extraction_blocked": blocked,
            "person_mismatch": mismatch,
            "scale_outliers_reported": 0,
        },
        "blocked_reasons": {"no_pose_detected": blocked} if blocked else {},
    }


# --------------------------------------------------------------------------- #
# Percentile / bootstrap
# --------------------------------------------------------------------------- #
def test_percentile_matches_linear_interpolation(tool):
    values = [1.0, 2.0, 3.0, 4.0]
    assert tool.percentile(values, 0) == 1.0
    assert tool.percentile(values, 100) == 4.0
    assert tool.percentile(values, 50) == pytest.approx(2.5)
    assert tool.percentile([], 50) is None


def test_bootstrap_is_deterministic_and_brackets_the_median(tool):
    values = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0]
    first = tool.bootstrap_median_ci(values)
    second = tool.bootstrap_median_ci(values)
    assert first == second
    median = 5.5
    assert first["low"] <= median <= first["high"]
    assert first["half_width"] > 0
    assert first["level"] == 95.0


def test_bootstrap_of_constant_series_has_zero_width(tool):
    ci = tool.bootstrap_median_ci([3.0] * 10)
    assert ci["half_width"] == 0


def test_bootstrap_of_empty_series_is_none(tool):
    assert tool.bootstrap_median_ci([]) is None


# --------------------------------------------------------------------------- #
# Required pairs
# --------------------------------------------------------------------------- #
def test_required_pairs_scales_with_the_square_of_the_ratio(tool):
    assert tool.estimate_required_pairs(pairs=100, half_width=4.0, tolerance=2.0) == 400
    assert tool.estimate_required_pairs(pairs=100, half_width=1.0, tolerance=2.0) == 100
    assert tool.estimate_required_pairs(pairs=100, half_width=0.0, tolerance=2.0) is None
    assert tool.estimate_required_pairs(pairs=0, half_width=2.0, tolerance=2.0) is None


# --------------------------------------------------------------------------- #
# Per-metric summary
# --------------------------------------------------------------------------- #
def test_five_pairs_are_never_presented_as_an_estimate(tool):
    entry = tool.summarise_metric("F01", [1.0, 2.0, 3.0, 4.0, 90.0], tolerance=2.0, resamples=200)
    assert entry["pairs"] == 5
    assert entry["verdict"] == "insufficient_n"
    assert entry["median_abs_delta"] == 3.0
    assert entry["ci"] is not None


def test_large_low_variance_series_fits_tolerance(tool):
    values = [1.0 + (index % 3) * 0.01 for index in range(200)]
    entry = tool.summarise_metric("F01", values, tolerance=2.0, resamples=300)
    assert entry["pairs"] == 200
    assert entry["verdict"] == "ci_within_tolerance"
    assert entry["ci"]["half_width"] <= 2.0


def test_large_high_variance_series_needs_more_pairs(tool):
    values = [float(index % 100) for index in range(200)]
    entry = tool.summarise_metric("F01", values, tolerance=0.5, resamples=300)
    assert entry["verdict"] == "ci_exceeds_tolerance"
    assert entry["required_pairs_for_tolerance"] > 200


def test_empty_metric_is_no_data(tool):
    entry = tool.summarise_metric("L01", [], tolerance=0.05)
    assert entry["verdict"] == "no_data"
    assert entry["median_abs_delta"] is None
    assert entry["ci"] is None


def test_person_mismatch_is_excluded_from_the_pair_count(tool):
    report = {
        "samples": [
            {"sample_id": "a", "extraction_status": "ok", "person_match": "matched",
             "metrics": {"F01": {"abs_delta": 4.0}}},
            {"sample_id": "b", "extraction_status": "ok", "person_match": "person_mismatch",
             "metrics": {"F01": {"abs_delta": 74.0}}},
        ]
    }
    assert tool.extract_deltas(report)["F01"] == [4.0]
    assert tool.excluded_samples(report) == {"excluded_person_mismatch": 1}


def test_blocked_extraction_never_contributes_a_pair(tool):
    report = {
        "samples": [
            {"sample_id": "a", "extraction_status": "no_pose_detected", "metrics": {}},
            {"sample_id": "b", "extraction_status": "ok", "person_match": "matched",
             "metrics": {"F01": {"abs_delta": 2.0}}},
        ]
    }
    assert tool.extract_deltas(report)["F01"] == [2.0]


def test_missing_values_are_skipped_not_zero_filled(tool):
    report = {
        "samples": [
            {"sample_id": "a", "metrics": {"F01": {"abs_delta": 4.0}}},
            {"sample_id": "b", "metrics": {"F01": {"abs_delta": None}}},
            {"sample_id": "c", "metrics": {"F01": {}}},
            {"sample_id": "d", "metrics": {}},
        ]
    }
    assert tool.extract_deltas(report)["F01"] == [4.0]


# --------------------------------------------------------------------------- #
# Failure strata and analysis
# --------------------------------------------------------------------------- #
def test_failure_strata_computes_rates_and_reasons(tool):
    strata = tool.failure_strata([_report({"F01": [1.0, 2.0]}, considered=10, blocked=7, mismatch=1)])
    assert strata["considered"] == 10
    assert strata["compared"] == 2
    assert strata["extraction_blocked"] == 7
    assert strata["comparable_rate"] == 0.2
    assert strata["extraction_failure_rate"] == 0.7
    assert strata["blocked_reasons"] == {"no_pose_detected": 7}


def test_failure_strata_of_empty_report_is_safe(tool):
    strata = tool.failure_strata([{"samples": [], "counts": {}}])
    assert strata["considered"] == 0
    assert strata["comparable_rate"] is None


def test_analysis_merges_multiple_reports(tool):
    first = _report({"F01": [1.0, 2.0]}, considered=10, blocked=8)
    second = _report({"F01": [3.0, 4.0, 5.0]}, considered=5)
    result = tool.analyse([first, second], resamples=200)
    assert result["metrics"]["F01"]["pairs"] == 5
    assert result["failure_strata"]["considered"] == 15
    assert result["inputs"]["reports"] == 2


def test_analysis_overall_verdict_for_five_pairs(tool):
    result = tool.analyse([_report({"F01": [1.0, 2.0, 3.0, 4.0, 5.0]})], resamples=200)
    assert result["overall_verdict"] == "insufficient_n"
    assert "۵" not in result["overall_verdict_fa"]  # wording stays metric-agnostic
    assert result["disclaimer_fa"]


def test_analysis_overall_verdict_without_data(tool):
    result = tool.analyse([_report({})], resamples=200)
    assert result["overall_verdict"] == "no_data"


def test_analysis_is_reproducible(tool):
    """Same input, same seed -> same numbers (the timestamp is the only variable)."""
    report = _report({"F01": [float(i) for i in range(40)]})
    first = tool.analyse([report], resamples=500, seed=7)
    second = tool.analyse([report], resamples=500, seed=7)
    first.pop("generated_at")
    second.pop("generated_at")
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


# --------------------------------------------------------------------------- #
# Markdown and CLI
# --------------------------------------------------------------------------- #
def test_markdown_contains_all_metrics_and_disclaimer(tool):
    result = tool.analyse([_report({"F01": [1.0, 2.0, 3.0]})], resamples=200)
    text = tool.render_markdown(result)
    for metric in ("F01", "F02", "F03", "L01", "L02"):
        assert f"| {metric} |" in text
    assert result["disclaimer_fa"] in text
    assert "insufficient_n" in text


def test_cli_writes_outside_repo(tool, tmp_path):
    source = tmp_path / "agreement.json"
    source.write_text(json.dumps(_report({"F01": [1.0, 2.0, 3.0, 4.0]})), encoding="utf-8")
    out = tmp_path / "out" / "uncertainty.json"
    markdown = tmp_path / "out" / "uncertainty.md"
    assert tool.main(["--input", str(source), "--out", str(out), "--markdown", str(markdown),
                      "--resamples", "200"]) == 0
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["overall_verdict"] == "insufficient_n"
    assert "عدم‌قطعیت" in markdown.read_text(encoding="utf-8")


def test_cli_refuses_repository_paths(tool, tmp_path):
    source = tmp_path / "agreement.json"
    source.write_text(json.dumps(_report({"F01": [1.0]})), encoding="utf-8")
    code = tool.main(["--input", str(source), "--out", str(ROOT / "lab_artifacts" / "u.json")])
    assert code == 2
    assert not (ROOT / "lab_artifacts" / "u.json").exists()


def test_cli_rejects_tiny_resample_counts(tool, tmp_path):
    source = tmp_path / "agreement.json"
    source.write_text(json.dumps(_report({"F01": [1.0]})), encoding="utf-8")
    assert tool.main(["--input", str(source), "--resamples", "10"]) == 2


def test_cli_reports_missing_or_invalid_input(tool, tmp_path):
    missing = tmp_path / "nope.json"
    assert tool.main(["--input", str(missing)]) == 2
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps({"not": "a report"}), encoding="utf-8")
    assert tool.main(["--input", str(invalid)]) == 2


def test_cli_dry_run_writes_nothing(tool, tmp_path):
    source = tmp_path / "agreement.json"
    source.write_text(json.dumps(_report({"F01": [1.0, 2.0]})), encoding="utf-8")
    out = tmp_path / "out" / "u.json"
    assert tool.main(["--input", str(source), "--out", str(out), "--dry-run"]) == 0
    assert not out.exists()


def test_tool_never_imports_vision_or_training():
    source = TOOL.read_text(encoding="utf-8")
    for forbidden in ("qwen", "transformers", "torch", "feature_registry", "mediapipe"):
        assert forbidden not in source.lower()
