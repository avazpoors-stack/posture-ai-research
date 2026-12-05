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
    assert "نمای جلو" in out
    assert "B01" in out  # listed as not evaluated
    assert "قابل ارزیابی نیست" in out or "نمای لازم موجود نیست" in out


def test_json_mode_is_parseable_and_complete(cli, photo, landmarks, capsys):
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert len(payload["metrics"]) == 15
    assert payload["views"]["front"]["state"] == "ACCEPTED"
    assert payload["coverage"]["evaluated"] == 5
    statuses = {item["metric_id"]: item["status"] for item in payload["metrics"]}
    assert statuses["S01"] == "UNSUPPORTED_VIEW"
    assert statuses["K01"] == "NOT_EVALUABLE"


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
    assert "خلاصه چندنمایی" in markdown or "خلاصه" in markdown
    assert "ارزیابی" in markdown


def test_save_records_the_session(cli, photo, landmarks, tmp_path, capsys):
    db = tmp_path / "lab.sqlite"
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks), "--save", "--db", str(db)]) == 0
    capsys.readouterr()
    from posture_ai.lab.database import LabRepository

    with LabRepository(db) as repository:
        session = repository.connection.execute("SELECT session_id FROM multiview_sessions").fetchone()
        assert session is not None
        metrics = repository.connection.execute(
            "SELECT COUNT(*) FROM multiview_metrics WHERE session_id = ?", (session["session_id"],)
        ).fetchone()[0]
        assert metrics == 15


def test_nothing_is_written_without_flags(cli, photo, landmarks, tmp_path, capsys):
    before = sorted(p.name for p in tmp_path.iterdir())
    assert cli.main(["--front", str(photo), "--landmarks", str(landmarks)]) == 0
    capsys.readouterr()
    assert sorted(p.name for p in tmp_path.iterdir()) == before
