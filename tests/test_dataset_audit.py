"""The dataset audit must be evidence-driven, offline-testable and never optimistic."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "datasets" / "candidates.json"
REPORT = ROOT / "datasets" / "audit_report.json"


def _audit_module():
    spec = importlib.util.spec_from_file_location("audit_datasets", ROOT / "tools" / "audit_datasets.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def audit():
    return _audit_module()


def _candidate(**overrides) -> dict:
    base = {
        "id": "x",
        "title": "X",
        "group": "A",
        "host": {"type": "github", "repo": "o/r", "branch": "main"},
        "url": "https://example.invalid",
        "access": "open",
        "fit_for": ["pose_extraction_evaluation"],
    }
    base.update(overrides)
    return base


def _snapshot(**overrides) -> dict:
    base = {
        "reachable": True,
        "host": "github",
        "payload_files": 12,
        "licence_declared": "CC BY 4.0",
        "license_spdx": "NOASSERTION",
        "has_license_file": True,
    }
    base.update(overrides)
    return base


def test_candidates_file_is_complete(audit):
    payload = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    ids = [item["id"] for item in payload["candidates"]]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 10
    required = {"id", "title", "group", "host", "url", "access", "fit_for", "not_for_fa"}
    for item in payload["candidates"]:
        assert required <= set(item), item["id"]
        assert item["access"] in {
            "open", "request_by_email", "request_form", "request_contract", "external_download"
        }


def test_usable_now_requires_payload_and_readable_licence(audit):
    assert audit.decide(_candidate(), _snapshot())["decision"] == "usable_now"


def test_payload_without_licence_is_not_usable_now(audit):
    decision = audit.decide(_candidate(), _snapshot(licence_declared="no_licence_file"))
    assert decision["decision"] == "usable_after_licence_check"
    assert decision["licence_state"] == "declared_only"


def test_documentation_only_repo_is_reference_only(audit):
    decision = audit.decide(_candidate(), _snapshot(payload_files=0))
    assert decision["decision"] == "reference_only"
    assert any("هیچ فایل داده" in gap for gap in decision["evidence_gaps_fa"])


def test_restrictive_licence_text_raises_a_gap(audit):
    decision = audit.decide(_candidate(), _snapshot(licence_declared="research_only"))
    assert decision["decision"] == "usable_after_licence_check"
    assert any("محدود" in gap for gap in decision["evidence_gaps_fa"])


def test_request_based_access_wins_over_everything(audit):
    decision = audit.decide(_candidate(access="request_by_email"), _snapshot(payload_files=0))
    assert decision["decision"] == "usable_after_request"


def test_seated_datasets_are_rejected(audit):
    decision = audit.decide(_candidate(fit_for=["seated_only"]), _snapshot())
    assert decision["decision"] == "rejected"


def test_future_only_fit_is_reference_only(audit):
    decision = audit.decide(_candidate(fit_for=["motion_analysis_future"]), _snapshot())
    assert decision["decision"] == "reference_only"


def test_unreachable_host_is_manual_check(audit):
    decision = audit.decide(
        _candidate(host={"type": "external", "url": "https://example.invalid"}),
        {"reachable": False, "host": "external", "error": "blocked"},
    )
    assert decision["decision"] == "external_manual_check"
    assert any("دسترسی" in gap for gap in decision["evidence_gaps_fa"])


def test_licence_signature_detection_reads_text_not_metadata():
    text = (
        "Creative Commons Attribution 4.0 International Public License (CC BY 4.0)\n"
        "The dataset is licensed under the Creative Commons Attribution 4.0 International License."
    )
    lowered = " ".join(text.lower().split())
    matched = [
        name
        for name, needles in _audit_module().LICENCE_SIGNATURES
        if any(needle in lowered for needle in needles)
    ]
    assert matched and matched[0] == "CC BY 4.0"


def test_committed_report_matches_candidates(audit):
    if not REPORT.is_file():
        pytest.skip("audit report not generated yet")
    report = json.loads(REPORT.read_text(encoding="utf-8"))
    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    assert report["generated_at"]
    assert [item["id"] for item in report["candidates"]] == [item["id"] for item in candidates["candidates"]]
    for item in report["candidates"]:
        assert item["audit"]["decision"] in audit.DECISION_LABELS_FA
        assert item["audit"]["label_fa"]
        assert item["audit"]["reason_fa"]


def test_markdown_view_lists_every_candidate(audit):
    report = {"candidates": [
        {
            "title": "A",
            "snapshot": {"payload_files": 3, "reachable": True, "licence_declared": "CC BY 4.0"},
            "audit": {"label_fa": "قابل استفادهٔ فوری", "fit_for": ["pose_extraction_evaluation"]},
        },
        {
            "title": "B",
            "snapshot": {"payload_files": 0, "reachable": True, "licence_declared": "MIT"},
            "audit": {"label_fa": "فقط مرجع مفهومی", "fit_for": ["motion_analysis_future"]},
        },
    ]}
    markdown = audit.as_markdown(report)
    assert "| A |" in markdown and "| B |" in markdown
    assert markdown.count("\n") >= 3


def test_offline_build_does_not_claim_availability(audit):
    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    report = audit.build_report(candidates, offline=True)
    assert report["offline"] is True
    for item in report["candidates"]:
        assert item["audit"]["decision"] != "usable_now"
