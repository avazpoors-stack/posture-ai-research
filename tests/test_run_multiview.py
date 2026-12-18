"""The multi-view command-line tool: one session, three optional captures.

The tool must be usable before any UI exists, and it must refuse to write
reports into the repository (they can be participant-linked) and never invent a
view that was not supplied.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FIXTURES, synthetic_photo  # noqa: E402

TOOL = ROOT / "tools" / "run_multiview.py"


@pytest.fixture(scope="module")
def cli():
    spec = importlib.util.spec_from_file_location("run_multiview", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_multiview"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def photo(tmp_path) -> Path:
    path = tmp_path / "front.jpg"
    path.write_bytes(synthetic_photo())
    return path


@pytest.fixture
def landmarks() -> Path:
    return FIXTURES / "landmarks_front_symmetric.json"


# --------------------------------------------------------------------------- #
# Arguments
# --------------------------------------------------------------------------- #
def test_no_view_arguments_is_an_argument_error(cli, capsys):
    assert cli.main([]) == 2
    assert "at least one" in capsys.readouterr().err


def test_missing_file_is_reported(cli, tmp_path, capsys):
    assert cli.main(["--front", str(tmp_path / "nope.jpg")]) == 2
    assert "not found" in capsys.readouterr().err


def test_output_inside_the_repository_is_refused(cli, photo, capsys, tmp_path):
    assert cli.main(["--front", str(photo), "--out", str(ROOT / "lab_reports")]) == 3
    assert "refused" in capsys.readouterr().err
    assert not (ROOT / "lab_reports").exists()


# --------------------------------------------------------------------------- #
# One view
# --------------------------------------------------------------------------- #
def test_front_only_prints_a_summary_and_marks_the_rest_unsupported(cli, photo, landmarks, capsys):
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks)]) == 0
    out = capsys.readouterr().out
    assert "شاخص ارزیابی شد" in out
    assert "نمای روبه‌رو" in out  # the app's own word for the front view
    assert "B01" in out  # listed as not evaluated, with its reason
    assert "قابل ارزیابی نیست" in out or "نمای لازم موجود نیست" in out
    assert "چرا" not in out or "دلیل" not in out  # the block is labelled, not the code
    for code in ("NOT_EVALUABLE", "UNSUPPORTED_VIEW", "landmark_", "view_mismatch"):
        assert code not in out, code


def test_json_mode_is_parseable_and_complete(cli, photo, landmarks, capsys):
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fused"] is True
    assert len(payload["metrics"]) == 15
    assert payload["views"]["front"]["state"] == "ACCEPTED"
    assert payload["coverage"]["evaluated"] == 5
    assert payload["counts"]["total"] == 15
    statuses = {item["metric_id"]: item["status"] for item in payload["metrics"]}
    assert statuses["S01"] == "UNSUPPORTED_VIEW"
    assert statuses["K01"] == "NOT_EVALUABLE"
    # every finding carries the reader's label, not only the code
    for item in payload["metrics"]:
        assert item["status_label_fa"]
        assert item["source_views"] == ([] if item["value"] is None else item["source_views"])


def test_three_arguments_produce_three_entries(cli, photo, landmarks, capsys):
    assert cli.main(
        ["--front", str(photo), "--side", str(photo), "--back", str(photo), "--landmarks", str(landmarks), "--json"]
    ) == 0
    payload = json.loads(capsys.readouterr().out)
    assert set(payload["views"]) == {"front", "side", "back"}
    # the same front-like landmarks cannot satisfy the side and back slots
    assert payload["views"]["front"]["state"] == "ACCEPTED"
    assert payload["views"]["side"]["state"] == "NEEDS_RETAKE"
    assert payload["views"]["back"]["state"] == "NEEDS_RETAKE"


# --------------------------------------------------------------------------- #
# Writing
# --------------------------------------------------------------------------- #
def test_out_writes_summary_files_outside_the_repository(cli, photo, landmarks, tmp_path, capsys):
    out = tmp_path / "reports"
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks), "--out", str(out)]) == 0
    capsys.readouterr()
    payload = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert payload["coverage"]["total"] == 15
    markdown = (out / "summary.md").read_text(encoding="utf-8")
    assert "خلاصه" in markdown
    assert "چرا ارزیابی نشد" in markdown
    assert "ابزار پزشکی نیست" in markdown
    html = (out / "report.html").read_text(encoding="utf-8")
    assert "data-mv-figure=" in html and 'dir="rtl"' in html


def test_save_records_the_session(cli, photo, landmarks, tmp_path, capsys):
    db = tmp_path / "lab.sqlite"
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks), "--save", "--db", str(db)]) == 0
    capsys.readouterr()
    from posture_ai.lab.database import LabRepository

    with LabRepository(db) as repository:
        session = repository.connection.execute("SELECT session_id FROM multiview_sessions").fetchone()
        assert session is not None
        rows = repository.connection.execute(
            "SELECT metric_id, status FROM multiview_metrics WHERE session_id = ?", (session["session_id"],)
        ).fetchall()
        assert len(rows) == 15
        statuses = {row["metric_id"]: row["status"] for row in rows}
        # stored in the document's vocabulary, not an older one
        assert statuses["F01"] == "ASSESSED"
        assert statuses["K01"] == "NOT_EVALUABLE"
        assert statuses["S01"] == "UNSUPPORTED_VIEW"


def test_nothing_is_written_without_flags(cli, photo, landmarks, tmp_path, capsys):
    before = sorted(p.name for p in tmp_path.iterdir())
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks)]) == 0
    capsys.readouterr()
    assert sorted(p.name for p in tmp_path.iterdir()) == before
