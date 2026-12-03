"""The expert-dataset protocol must agree with the schema, the policy and the doc."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "check_expert_protocol.py"
PROTOCOL = ROOT / "datasets" / "expert" / "protocol.json"
SCHEMA = ROOT / "datasets" / "expert" / "schema.json"
DOC = ROOT / "docs" / "LAB_EXPERT_PROTOCOL_FA.md"


def _module():
    spec = importlib.util.spec_from_file_location("check_expert_protocol", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["check_expert_protocol"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _module()


@pytest.fixture()
def protocol() -> dict:
    return json.loads(PROTOCOL.read_text(encoding="utf-8"))


@pytest.fixture()
def schema() -> dict:
    return json.loads(SCHEMA.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Repository state
# --------------------------------------------------------------------------- #
def test_repository_protocol_passes_all_checks(tool):
    problems, summary = tool.run_checks()
    assert problems == []
    assert summary["phase_1_views"] == ["front"]
    assert summary["geometry_landmarks_covered"] == 11


def test_protocol_is_declared_uncollected(protocol):
    assert protocol["status"] == "designed_not_collected"
    assert protocol["documentation"] == "docs/LAB_EXPERT_PROTOCOL_FA.md"


def test_no_image_is_committed_for_the_expert_dataset():
    expert = ROOT / "datasets" / "expert"
    images = [path for path in expert.rglob("*") if path.suffix.lower() in {".jpg", ".jpeg", ".png"}]
    assert images == []
    assert (expert / "protocol.json").is_file()


# --------------------------------------------------------------------------- #
# Field parity
# --------------------------------------------------------------------------- #
def test_field_parity_holds_for_the_real_files(tool, protocol, schema):
    assert tool.check_field_parity(protocol, schema) == []


def test_missing_record_field_is_reported(tool, protocol, schema):
    protocol["record_fields"] = protocol["record_fields"][:-1]
    problems = tool.check_field_parity(protocol, schema)
    assert any("missing record fields" in problem for problem in problems)


def test_unknown_record_field_is_reported(tool, protocol, schema):
    protocol["record_fields"] = protocol["record_fields"] + ["favourite_colour"]
    problems = tool.check_field_parity(protocol, schema)
    assert any("unknown record fields" in problem for problem in problems)


def test_reordered_record_fields_are_reported(tool, protocol, schema):
    protocol["record_fields"] = list(reversed(protocol["record_fields"]))
    problems = tool.check_field_parity(protocol, schema)
    assert any("order differs" in problem for problem in problems)


# --------------------------------------------------------------------------- #
# Landmarks
# --------------------------------------------------------------------------- #
def test_landmark_guide_covers_every_geometry_landmark(tool, protocol):
    assert tool.check_landmarks(protocol) == []


def test_dropping_a_landmark_is_reported(tool, protocol):
    protocol["annotation"]["landmarks"] = protocol["annotation"]["landmarks"][:-1]
    problems = tool.check_landmarks(protocol)
    assert any("misses geometry landmarks" in problem for problem in problems)


def test_duplicate_coco_index_is_reported(tool, protocol):
    protocol["annotation"]["landmarks"][1]["coco_index"] = 0
    problems = tool.check_landmarks(protocol)
    assert any("coco_index 0 is used by both" in problem for problem in problems)


def test_missing_occlusion_policy_is_reported(tool, protocol):
    del protocol["annotation"]["landmarks"][0]["occluded_policy"]
    problems = tool.check_landmarks(protocol)
    assert any("no occlusion policy" in problem for problem in problems)


def test_state_vocabulary_is_fixed(tool, protocol):
    protocol["annotation"]["states"] = ["visible", "missing"]
    problems = tool.check_landmarks(protocol)
    assert any("states must be" in problem for problem in problems)


def test_zero_fill_rule_must_be_stated(tool, protocol):
    del protocol["annotation"]["never_zero_fill_fa"]
    problems = tool.check_landmarks(protocol)
    assert any("never-zero-fill" in problem for problem in problems)


# --------------------------------------------------------------------------- #
# Scope
# --------------------------------------------------------------------------- #
def test_phase_one_is_front_only(tool, protocol, schema):
    assert tool.check_scope(protocol, schema) == []


def test_adding_side_view_to_phase_one_is_rejected(tool, protocol, schema):
    protocol["phase_1"]["views"] = ["front", "side"]
    problems = tool.check_scope(protocol, schema)
    assert any("front-only" in problem for problem in problems)


def test_a_view_must_be_collected_or_deferred(tool, protocol, schema):
    del protocol["phase_1"]["deferred_views"]["back"]
    problems = tool.check_scope(protocol, schema)
    assert any("neither collected nor explicitly deferred" in problem for problem in problems)


# --------------------------------------------------------------------------- #
# Numbers
# --------------------------------------------------------------------------- #
def test_numbers_track_the_lab_policy(tool, protocol):
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    assert tool.check_numbers(protocol, policy) == []


def test_resolution_below_the_policy_floor_is_reported(tool, protocol):
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    protocol["capture"]["min_resolution"] = {"width": 480, "height": 640}
    problems = tool.check_numbers(protocol, policy)
    assert sum("below the lab q3 floor" in problem for problem in problems) == 2


def test_framing_below_the_policy_floor_is_reported(tool, protocol):
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    protocol["capture"]["body_height_ratio"] = {"min": 0.30, "max": 0.97}
    problems = tool.check_numbers(protocol, policy)
    assert any("lab policy floor" in problem for problem in problems)


def test_too_few_subjects_or_shots_is_reported(tool, protocol):
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    protocol["subjects"]["min_subjects"] = 3
    protocol["subjects"]["shots_per_subject_per_view"] = 1
    protocol["subjects"]["outfits_per_subject"] = 1
    problems = tool.check_numbers(protocol, policy)
    assert any("min_subjects" in problem for problem in problems)
    assert any("two shots" in problem for problem in problems)
    assert any("two outfits" in problem for problem in problems)


def test_missing_qc_check_is_reported(tool, protocol):
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    protocol["qc"]["checks"] = [c for c in protocol["qc"]["checks"] if c["id"] != "rotation"]
    problems = tool.check_numbers(protocol, policy)
    assert any("'rotation'" in problem for problem in problems)


# --------------------------------------------------------------------------- #
# Documentation
# --------------------------------------------------------------------------- #
def test_document_has_every_declared_section(tool, protocol):
    assert tool.check_documentation(protocol) == []


def test_missing_section_is_reported(tool, protocol):
    protocol["doc_sections"] = protocol["doc_sections"] + ["بخش ساختگی"]
    problems = tool.check_documentation(protocol)
    assert any("بخش ساختگی" in problem for problem in problems)


def test_documentation_must_keep_the_disclaimer(tool, protocol, tmp_path, monkeypatch):
    fake = tmp_path / "doc.md"
    fake.write_text("# x\n", encoding="utf-8")
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    protocol["documentation"] = "doc.md"
    protocol["doc_sections"] = []
    problems = tool.check_documentation(protocol)
    assert any("disclaimer" in problem for problem in problems)


def test_forbidden_claim_in_document_is_reported(tool, protocol, tmp_path, monkeypatch):
    fake = tmp_path / "doc.md"
    fake.write_text("ابزار تشخیص پزشکی نیست\nتشخیص قطعی", encoding="utf-8")
    monkeypatch.setattr(tool, "ROOT", tmp_path)
    protocol["documentation"] = "doc.md"
    protocol["doc_sections"] = []
    problems = tool.check_documentation(protocol)
    assert any("forbidden claim" in problem for problem in problems)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #
def test_cli_passes_on_the_repository(tool, capsys):
    assert tool.main([]) == 0
    assert "PASS" in capsys.readouterr().out


def test_cli_json_report(tool, capsys):
    assert tool.main(["--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["problems"] == 0
    assert payload["problems"] == []


def test_cli_reports_unreadable_protocol(tool, monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(tool, "PROTOCOL", tmp_path / "missing.json")
    assert tool.main([]) == 2
    assert "missing file" in capsys.readouterr().err


def test_cli_reports_invalid_json(tool, monkeypatch, capsys, tmp_path):
    broken = tmp_path / "protocol.json"
    broken.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(tool, "PROTOCOL", broken)
    assert tool.main([]) == 2
    assert "invalid JSON" in capsys.readouterr().err


def test_cli_exit_code_for_failed_checks(tool, monkeypatch, protocol, tmp_path):
    broken = tmp_path / "protocol.json"
    protocol["record_fields"] = []
    broken.write_text(json.dumps(protocol), encoding="utf-8")
    monkeypatch.setattr(tool, "PROTOCOL", broken)
    assert tool.main([]) == 4


def test_validator_never_imports_vision_or_training():
    source = TOOL.read_text(encoding="utf-8")
    for forbidden in ("qwen", "transformers", "torch", "mediapipe", "feature_registry"):
        assert forbidden not in source.lower()
