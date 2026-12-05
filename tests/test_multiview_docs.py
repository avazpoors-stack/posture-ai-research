"""Phase 0 of the multi-view upgrade: the audit and the design must be honest.

These tests protect the two documents that the next phases will be built from:

1. the audit records a baseline (tests + gates) and admits what does not exist;
2. the design names every status, every permanently not-evaluable metric, and the
   "never average views" rule;
3. the documents are wired into the isolation gate, the index and the README;
4. no stray CJK characters sneak into project text.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "docs" / "MULTIVIEW_AUDIT_FA.md"
ARCH = ROOT / "docs" / "MULTIVIEW_ARCHITECTURE_FA.md"
ISOLATION = ROOT / "tools" / "check_lab_isolation.py"
INDEX = ROOT / "docs" / "INDEX_FA.md"
README = ROOT / "README.md"


@pytest.fixture(scope="module")
def audit_text() -> str:
    return AUDIT.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def arch_text() -> str:
    return ARCH.read_text(encoding="utf-8")


def test_documents_exist_and_have_substance(audit_text, arch_text):
    assert AUDIT.is_file() and ARCH.is_file()
    assert len(audit_text) > 3000
    assert len(arch_text) > 6000


# --------------------------------------------------------------------------- #
# The audit
# --------------------------------------------------------------------------- #
def test_audit_records_a_baseline(audit_text):
    assert "baseline" in audit_text.lower() or "Baseline" in audit_text
    assert "pytest" in audit_text
    assert "check_lab_isolation" in audit_text
    assert "bda7477" in audit_text


def test_audit_names_every_module_it_reviewed(audit_text):
    for module in (
        "image_service.py",
        "pose_engine.py",
        "geometry_engine.py",
        "assessment_engine.py",
        "report_generator.py",
        "silhouette_engine.py",
        "web_ui.py",
        "qwen_service.py",
        "database/",
        "overlay.py",
        "synthetic.py",
    ):
        assert module in audit_text, module


def test_audit_admits_what_is_missing(audit_text):
    assert "ندارد" in audit_text
    assert "Completed اعلام نمی‌شوند" in audit_text
    assert "PDF" in audit_text


# --------------------------------------------------------------------------- #
# The design
# --------------------------------------------------------------------------- #
def test_design_defines_the_standard_metric_statuses(arch_text):
    for status in (
        "EVALUATED",
        "NOT_EVALUABLE",
        "LOW_CONFIDENCE",
        "INSUFFICIENT_VISIBILITY",
        "UNSUPPORTED_VIEW",
        "PROCESSING_FAILED",
    ):
        assert status in arch_text, status


def test_design_defines_capture_states(arch_text):
    for state in (
        "NOT_UPLOADED",
        "UPLOADED",
        "QUALITY_CHECKING",
        "ACCEPTED",
        "NEEDS_RETAKE",
        "PROCESSING_FAILED",
    ):
        assert state in arch_text, state


def test_every_unmeasurable_metric_is_permanently_not_evaluable(arch_text):
    for metric in ("K01", "K02", "K03", "K04", "K05", "K06"):
        assert metric in arch_text, metric
    section = arch_text.split("### شاخص‌های غیرقابل‌ارزیابی")[1].split("##")[0]
    for phrase in ("کیفوز", "لوردوز", "اسکولیوز", "چرخش لگن", "اختلاف طول پا", "انحنای ستون فقرات"):
        assert phrase in section, phrase
    assert section.count("NOT_EVALUABLE") >= 1


def test_design_forbids_averaging_views(arch_text):
    assert "میانگین" in arch_text
    assert "هیچ میانگین‌گیری خودکار" in arch_text
    assert "Conflict" in arch_text


def test_design_keeps_the_single_image_core_untouched(arch_text):
    assert "analyze_image" in arch_text
    assert "LabReport" in arch_text
    assert "سازگاری" in arch_text


def test_design_maps_every_error_code_to_a_persian_message(arch_text):
    for code in (
        "feet_not_visible",
        "head_outside_frame",
        "body_too_small_in_frame",
        "pose_landmarks_unavailable",
        "view_mismatch",
        "landmark_estimated_not_observed",
    ):
        assert code in arch_text, code
    assert "پیام کاربر" in arch_text


def test_design_keeps_the_forbidden_scope_out(arch_text):
    for forbidden in ("Video Engine", "Sports Agent", "برنامهٔ تمرینی"):
        assert forbidden in arch_text


def test_design_documents_the_back_view_mirroring_risk(arch_text):
    assert "قرینه" in arch_text  # left/right swap in a back view
    assert "B01" in arch_text and "B02" in arch_text


# --------------------------------------------------------------------------- #
# Wiring
# --------------------------------------------------------------------------- #
def test_isolation_gate_requires_the_new_documents():
    text = ISOLATION.read_text(encoding="utf-8")
    assert "docs/MULTIVIEW_AUDIT_FA.md" in text
    assert "docs/MULTIVIEW_ARCHITECTURE_FA.md" in text


def test_index_and_readme_link_the_documents():
    assert "MULTIVIEW_AUDIT_FA.md" in INDEX.read_text(encoding="utf-8")
    assert "MULTIVIEW_ARCHITECTURE_FA.md" in INDEX.read_text(encoding="utf-8")
    assert "MULTIVIEW_ARCHITECTURE_FA.md" in README.read_text(encoding="utf-8")


# --------------------------------------------------------------------------- #
# Text hygiene
# --------------------------------------------------------------------------- #
CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")


def test_no_cjk_characters_in_project_text():
    offenders = []
    for path in list((ROOT / "docs").glob("*.md")) + list((ROOT / "src").rglob("*.py")) + [
        README,
        ROOT / "CHANGELOG.md",
    ]:
        if CJK.search(path.read_text(encoding="utf-8", errors="ignore")):
            offenders.append(str(path.relative_to(ROOT)))
    assert not offenders, offenders


# --------------------------------------------------------------------------- #
# Phase 4: the reader-facing documents must exist and stay honest
# --------------------------------------------------------------------------- #
GUIDE = ROOT / "docs" / "IMAGE_QUALITY_GUIDE_FA.md"
INTEGRITY = ROOT / "docs" / "SCIENTIFIC_INTEGRITY_FA.md"
UPGRADE = ROOT / "docs" / "UPGRADE_CHANGELOG_FA.md"


def test_phase_four_documents_exist_and_are_indexed():
    index_text = INDEX.read_text(encoding="utf-8")
    for document in (GUIDE, INTEGRITY, UPGRADE):
        assert document.is_file(), document
        assert len(document.read_text(encoding="utf-8")) > 1200
        assert f"({document.name})" in index_text
    isolation = ISOLATION.read_text(encoding="utf-8")
    assert "docs/SCIENTIFIC_INTEGRITY_FA.md" in isolation


def test_quality_guide_covers_every_view_and_what_happens_to_a_bad_image():
    text = GUIDE.read_text(encoding="utf-8")
    for view in ("نمای روبه‌رو", "نمای جانبی", "نمای پشت"):
        assert view in text
    assert "جعل نمی‌شود" in text  # no invented points for a rejected capture
    assert "دوباره" in text  # retake is the remedy
    assert "ویدئو" in text  # the guide says out loud what is not supported


def test_integrity_contract_bounds_every_unsupported_metric():
    text = INTEGRITY.read_text(encoding="utf-8")
    for metric in ("K01", "K02", "K03", "K04", "K05", "K06"):
        assert metric in text
    assert "NOT_EVALUABLE" in text
    assert "میانگین" in text
    assert "تشخیص" in text
    assert "۰٫۷۰" in text  # the observed/estimated boundary is stated


def test_upgrade_changelog_separates_done_work_from_what_is_missing():
    text = UPGRADE.read_text(encoding="utf-8")
    assert "انجام نشده" in text
    for absent in ("ویدئو", "آموزش مدل", "برنامهٔ تمرین"):
        assert absent in text
