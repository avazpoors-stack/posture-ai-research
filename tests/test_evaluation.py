"""Phase C acceptance: the statistics answer questions, never make promises.

The tests use synthetic numbers on purpose. They pin the arithmetic (a hand
computed Bland–Altman example), the determinism of the bootstrap, and the one
rule that matters most: below 30 paired observations the verdict is
``insufficient_n`` and nothing else.
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from posture_ai.lab.evaluation import (
    MIN_PAIRS,
    VERDICT_DESCRIPTIVE,
    VERDICT_INSUFFICIENT,
    agreement,
    grouped_agreement,
    grouped_repeatability,
    icc21,
    verdict_for,
)

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "evaluation"


def _load_tool(name: str):
    """Import one of the CLI tools from tools/ without making it a package."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- #
# Repeatability
# --------------------------------------------------------------------------- #
def test_identical_repeats_give_a_perfect_icc_and_zero_error():
    rows = [(10.0, 10.0), (12.5, 12.5), (9.25, 9.25), (14.0, 14.0), (11.0, 11.0)]
    result = icc21(rows)
    assert result.icc == pytest.approx(1.0, abs=1e-9)
    assert result.sem == pytest.approx(0.0, abs=1e-12)
    assert result.mdc95 == pytest.approx(0.0, abs=1e-12)


def test_noise_between_people_and_within_one_person_are_separated():
    # Between-people spread is 10x the within-person noise: ICC must be high but
    # strictly below 1, because a second photo does move the number.
    rows = [
        (0.0, 0.4),
        (10.0, 10.4),
        (20.0, 19.6),
        (30.0, 30.4),
        (40.0, 39.6),
        (50.0, 50.4),
    ]
    result = icc21(rows)
    assert 0.95 < result.icc < 1.0
    assert result.sem > 0
    assert result.mdc95 == pytest.approx(1.96 * math.sqrt(2) * result.sem)
    assert result.icc_low <= result.icc <= result.icc_high


def test_pure_noise_does_not_look_repeatable():
    rows = [(1.0, -1.0), (2.0, -2.0), (3.0, -3.0), (4.0, -4.0), (5.0, -5.0), (6.0, -6.0)]
    assert icc21(rows).icc < 0.2


def test_repeatability_is_deterministic():
    rows = [(3.1, 3.4), (4.2, 4.0), (2.9, 3.3), (5.0, 4.8), (3.7, 3.9), (4.4, 4.1)]
    first = icc21(rows)
    second = icc21(rows)
    assert first.as_dict() == second.as_dict()


def test_repeatability_refuses_a_shape_it_cannot_score():
    with pytest.raises(ValueError):
        icc21([(1.0, 1.0)])
    with pytest.raises(ValueError):
        icc21([(1.0,), (2.0,), (3.0,)])
    with pytest.raises(ValueError):
        icc21([(1.0, 2.0), (3.0,), (4.0, 5.0)])


# --------------------------------------------------------------------------- #
# Agreement
# --------------------------------------------------------------------------- #
def test_bland_altman_matches_a_hand_computation():
    pairs = [(4.0, 3.0), (6.0, 4.0), (8.0, 5.0)]  # differences: 1, 2, 3
    result = agreement(pairs)
    assert result.bias == pytest.approx(2.0)
    assert result.sd_diff == pytest.approx(1.0)
    assert result.loa_low == pytest.approx(2.0 - 1.96)
    assert result.loa_high == pytest.approx(2.0 + 1.96)
    assert result.mae == pytest.approx(2.0)
    assert result.rmse == pytest.approx(math.sqrt(14 / 3))
    assert result.bias_low <= result.bias <= result.bias_high


def test_a_constant_offset_is_all_bias_and_no_spread():
    pairs = [(x + 2.5, x) for x in (1.0, 2.0, 3.0, 4.0, 5.0)]
    result = agreement(pairs)
    assert result.bias == pytest.approx(2.5)
    assert result.sd_diff == pytest.approx(0.0, abs=1e-12)
    assert result.loa_low == pytest.approx(result.loa_high)


def test_agreement_refuses_too_few_pairs():
    with pytest.raises(ValueError):
        agreement([(1.0, 1.0), (2.0, 2.0)])


# --------------------------------------------------------------------------- #
# The one rule
# --------------------------------------------------------------------------- #
def test_the_verdict_is_insufficient_below_the_floor():
    assert MIN_PAIRS == 30
    assert verdict_for(1) == VERDICT_INSUFFICIENT
    assert verdict_for(29) == VERDICT_INSUFFICIENT
    assert verdict_for(30) == VERDICT_DESCRIPTIVE
    rows = [(float(index), float(index) + 0.1) for index in range(29)]
    assert icc21(rows).verdict == VERDICT_INSUFFICIENT
    rows = [(float(index), float(index) + 0.1) for index in range(30)]
    assert icc21(rows).verdict == VERDICT_DESCRIPTIVE


def test_grouping_scores_each_metric_separately():
    observations = []
    for session in range(6):
        for repeat in (1, 2):
            observations.append((f"s{session}", "F01", repeat, 3.0 + session * 5 + repeat * 0.1))
            observations.append((f"s{session}", "L01", repeat, 0.01 * session))
    results = grouped_repeatability(observations)
    assert set(results) == {"F01", "L01"}
    assert results["F01"].icc > 0.99
    assert all(result.verdict == VERDICT_INSUFFICIENT for result in results.values())


def test_a_metric_with_a_single_repeat_is_skipped_not_guessed():
    observations = [(f"s{session}", "F02", 1, 1.0) for session in range(5)]
    assert grouped_repeatability(observations) == {}


def test_grouped_agreement_keeps_metrics_apart():
    pairs = [("F01", 3.0 + i, 2.0 + i) for i in range(4)] + [("F02", 1.0, 1.0) for i in range(4)]
    results = grouped_agreement(pairs)
    assert results["F01"].bias == pytest.approx(1.0)
    assert results["F02"].bias == pytest.approx(0.0)


# --------------------------------------------------------------------------- #
# The tools
# --------------------------------------------------------------------------- #
def test_repeatability_tool_replaces_its_section_and_keeps_the_header(tmp_path):
    tool = _load_tool("evaluate_repeatability")
    report = tmp_path / "EVALUATION.md"
    report.write_text("# ارزیابی\n\nمتن دستی.\n", encoding="utf-8")
    rows = FIXTURES / "repeatability_rows.jsonl"

    assert tool.main([str(rows), "--write", str(report), "--label", "ساختگی"]) == 0
    first = report.read_text(encoding="utf-8")
    assert "متن دستی." in first
    assert first.count(tool.BEGIN) == 1 and first.count(tool.END) == 1
    assert "`insufficient_n`" in first
    assert "| F01 | 12 |" in first
    assert "بازهٔ اطمینان ۹۵٪" in first

    # Running again replaces the block rather than appending a second one.
    assert tool.main([str(rows), "--write", str(report), "--label", "ساختگی"]) == 0
    assert report.read_text(encoding="utf-8").count(tool.BEGIN) == 1


def test_agreement_tool_writes_its_own_section_next_to_the_other(tmp_path):
    repeatability = _load_tool("evaluate_repeatability")
    agreement_tool = _load_tool("evaluate_agreement")
    report = tmp_path / "EVALUATION.md"

    repeatability.main(
        [str(FIXTURES / "repeatability_rows.jsonl"), "--write", str(report), "--label", "ساختگی"]
    )
    agreement_tool.main([str(FIXTURES / "agreement_pairs.jsonl"), "--write", str(report), "--label", "ساختگی"])

    text = report.read_text(encoding="utf-8")
    assert text.count(repeatability.BEGIN) == 1
    assert text.count(agreement_tool.BEGIN) == 1
    assert "`insufficient_n`" in text
    assert "| F01 | 12 |" in text


def test_an_empty_input_writes_insufficient_n_instead_of_a_table_of_nothing(tmp_path):
    tool = _load_tool("evaluate_repeatability")
    rows = tmp_path / "empty.jsonl"
    rows.write_text("# no rows\n", encoding="utf-8")
    report = tmp_path / "EVALUATION.md"
    assert tool.main([str(rows), "--write", str(report), "--label", "خالی"]) == 0
    text = report.read_text(encoding="utf-8")
    assert "`insufficient_n`" in text
    assert "| — | ۰ |" in text


def test_the_csv_reader_accepts_the_same_rows(tmp_path):
    tool = _load_tool("evaluate_repeatability")
    csv_path = tmp_path / "rows.csv"
    csv_path.write_text(
        "session,metric,repeat,value\ns1,F01,1,3.0\ns1,F01,2,3.2\ns2,F01,1,5.0\ns2,F01,2,5.1\n",
        encoding="utf-8",
    )
    rows = tool.read_rows(csv_path)
    assert rows[0] == ("s1", "F01", 1, 3.0)
    assert len(rows) == 4


def test_the_image_path_stops_when_no_pose_engine_is_available(tmp_path, monkeypatch):
    """No engine means no numbers: exit 2, not an empty table that looks like data."""
    import posture_ai.lab.pose_engine as pose_engine

    tool = _load_tool("evaluate_repeatability")
    manifest = tmp_path / "pairs.json"
    manifest.write_text(json.dumps({"p1": ["a.jpg", "b.jpg"]}), encoding="utf-8")

    def unavailable(*args, **kwargs):
        raise RuntimeError("no pose runtime")

    monkeypatch.setattr(pose_engine, "create_pose_engine", unavailable)
    with pytest.raises(SystemExit) as excinfo:
        tool.rows_from_images(tmp_path, manifest)
    assert excinfo.value.code == 2


def test_the_committed_report_is_generated_and_says_insufficient(tmp_path):
    text = (ROOT / "docs" / "EVALUATION.md").read_text(encoding="utf-8")
    assert "BEGIN:repeatability" in text and "BEGIN:agreement" in text
    assert "`insufficient_n`" in text
    assert "دادهٔ واقعی در این مخزن نیست" in text
    # No threshold was invented anywhere in the generated file.
    for forbidden in ("آستانهٔ پذیرش", "قبول شد", "تأیید شد"):
        assert forbidden not in text.replace("هیچ آستانهٔ پذیرشی", "")
