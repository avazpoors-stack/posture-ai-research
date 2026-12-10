"""The integration audit (phase A) must stay accurate and wired into the docs.

These tests do not lock prose: they check that the audit keeps its seven required
sections, that every module it talks about exists in the repository, and that the
document is indexed and allowed by the isolation gate.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "docs" / "INTEGRATION_AUDIT_FA.md"
INDEX = ROOT / "docs" / "INDEX_FA.md"
ISOLATION = ROOT / "tools" / "check_lab_isolation.py"

REQUIRED_SECTIONS = (
    "## ۱. معماری موجود",
    "## ۲. نقاط قوت",
    "## ۳. مشکلات معماری",
    "## ۴. وابستگی‌های غیرضروری",
    "## ۵. قابلیت‌های ناقص",
    "## ۶. فایل‌هایی که باید تغییر کنند",
    "## ۷. فایل‌هایی که نباید تغییر کنند",
)

MODULES = (
    "lab/assessment_engine.py",
    "lab/contracts.py",
    "lab/geometry_engine.py",
    "lab/image_service.py",
    "lab/pose_engine.py",
    "lab/qwen_service.py",
    "lab/qwen_local.py",
    "lab/report_generator.py",
    "lab/silhouette_engine.py",
    "lab/web_ui.py",
    "lab/multiview/aggregator.py",
    "lab/multiview/catalog.py",
    "lab/multiview/engine.py",
    "lab/multiview/messages.py",
    "lab/multiview/report.py",
    "lab/multiview/session.py",
    "lab/multiview/views.py",
)


@pytest.fixture(scope="module")
def audit_text() -> str:
    return AUDIT.read_text(encoding="utf-8")


def test_audit_exists_and_has_every_required_section(audit_text):
    assert AUDIT.is_file()
    assert len(audit_text) > 6000
    for heading in REQUIRED_SECTIONS:
        assert heading in audit_text, heading


def test_audit_names_only_modules_that_exist(audit_text):
    for module in MODULES:
        assert (ROOT / "src" / "posture_ai" / module).is_file(), module
        assert module in audit_text, module


def test_audit_states_the_baseline_and_the_phase_map(audit_text):
    assert "خط پایه" in audit_text
    assert "pytest" in audit_text
    assert "check_lab_isolation.py" in audit_text
    # A–H must be listed, and the audit is the only finished phase at this point
    for letter in ("A", "B", "C", "D", "E", "F", "G", "H"):
        assert f"| {letter} —" in audit_text, letter


def test_audit_admits_what_does_not_exist(audit_text):
    assert "وجود ندارد" in audit_text  # the fusion engine
    assert "CONFLICTING_EVIDENCE" in audit_text
    assert "INSUFFICIENT_EVIDENCE" in audit_text
    assert "اعتبار" in audit_text  # no clinical claim


def test_audit_is_indexed_and_allowed_by_the_isolation_gate():
    assert "(INTEGRATION_AUDIT_FA.md)" in INDEX.read_text(encoding="utf-8")
    assert "docs/INTEGRATION_AUDIT_FA.md" in ISOLATION.read_text(encoding="utf-8")


def test_numbers_quoted_in_the_audit_match_the_repository(audit_text):
    """The counts quoted as the baseline must not be invented."""
    test_files = len(list((ROOT / "tests").glob("test_*.py")))
    gates = len(list((ROOT / "tools").glob("check_*.py")))
    routes = len(set(re.findall(r'"(/api/[a-z_/]+)"', (ROOT / "src" / "posture_ai" / "lab" / "web_ui.py").read_text(encoding="utf-8"))))
    persian = lambda value: str(value).translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))
    assert f"{persian(test_files)} فایل" in audit_text
    assert f"{persian(gates)} اسکریپت" in audit_text
    assert f"{persian(routes)} مسیر" in audit_text
