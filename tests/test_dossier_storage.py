"""SQLite v7: dossiers and programs are stored, reloaded, cascaded — never images."""
from __future__ import annotations

import json
import sqlite3

import pytest

from posture_ai.lab.database import LabRepository
from posture_ai.lab.database.migrations import SCHEMA_VERSION, migrate
from posture_ai.lab.dossier import Dossier, metric_row
from posture_ai.lab.program import build_program_from_dossier


def _dossier(dossier_id: str = "dos_test", *, person_key: str = "p_test") -> Dossier:
    payload = {
        "person": {"person_key": person_key, "name": "نام محلی", "age_band": "adult_18_39", "height_cm": 170, "weight_kg": 65},
        "goals": {"goal": "health", "experience": "beginner", "days_per_week": 3, "session_minutes": 45, "equipment": "bodyweight"},
        "captures": [
            {
                "capture_id": "cap_a",
                "sha256": "c" * 64,
                "view": "front",
                "view_source": "auto",
                "state": "accepted",
                "quality_status": "pass",
                "is_representative": True,
            },
            {
                "capture_id": "cap_b",
                "sha256": "d" * 64,
                "view": "front",
                "view_source": "auto",
                "state": "accepted",
                "quality_status": "pass",
                "is_representative": False,
            },
        ],
        "posture": {
            "source": "single",
            "metrics": [metric_row("F01", status="valid", view="front", value=1.8, unit="degrees", name_fa="شانه")],
            "coverage": {"evaluated": 1, "not_evaluated": 0, "total": 1},
        },
        "safety": {"red_flags": []},
        "context": {},
    }
    return Dossier.from_dict(payload).with_id(dossier_id)


def test_schema_version_is_eight():
    assert SCHEMA_VERSION == "8"


def test_an_old_database_is_migrated_without_losing_rows():
    """Build a v6-shaped database, then open it with the current code."""
    connection = sqlite3.connect(":memory:")
    connection.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        INSERT INTO schema_meta(key, value) VALUES('schema_version', '6');
        CREATE TABLE analysis_runs (run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, lab_version TEXT NOT NULL,
            status TEXT NOT NULL, quality_status TEXT NOT NULL, quality_json TEXT NOT NULL,
            image_sha256 TEXT NOT NULL);
        INSERT INTO analysis_runs VALUES('run_old','2026-01-01','lab','ok','Q3_GOOD','{}','abc');
        CREATE TABLE multiview_sessions (session_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
            lab_version TEXT NOT NULL, summary_json TEXT, coverage_json TEXT);
        """
    )
    version = migrate(connection)
    assert version == "8"
    assert connection.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0] == 1
    columns = {row[1] for row in connection.execute("PRAGMA table_info(multiview_sessions)")}
    assert "dossier_id" in columns
    tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"people", "dossiers", "dossier_captures", "program_runs"} <= tables


def test_a_dossier_is_saved_and_reloaded_identically():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        loaded = repository.get_dossier(dossier.dossier_id)
        assert loaded is not None
        assert loaded.content_sha256() == dossier.content_sha256()
        assert loaded.person.person_key == "p_test"
        assert loaded.captures[1].sha256 == "d" * 64


def test_the_name_stays_in_the_local_row_but_not_in_the_index():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        assert repository.get_person("p_test")["name"] == "نام محلی"
        index = repository.list_dossiers()
        assert index and "name" not in index[0]


def test_saving_twice_updates_one_row():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        repository.save_dossier(dossier)
        assert repository.count("dossiers") == 1
        assert len(repository.dossier_capture_hashes(dossier.dossier_id)) == 2


def test_a_program_is_stored_and_reloaded_with_the_same_id():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        program = build_program_from_dossier(dossier)
        repository.save_program(dossier.dossier_id, program, inputs_sha256=dossier.content_sha256())
        stored = repository.get_program(program.program_id)
        assert stored is not None
        assert stored["status"] == "ready"
        assert stored["program"]["program_id"] == program.program_id
        assert [row["program_id"] for row in repository.list_programs(dossier.dossier_id)] == [program.program_id]


def test_deleting_a_dossier_cascades_to_captures_and_programs():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        program = build_program_from_dossier(dossier)
        repository.save_program(dossier.dossier_id, program)
        assert repository.delete_dossier(dossier.dossier_id) is True
        assert repository.get_dossier(dossier.dossier_id) is None
        assert repository.dossier_capture_hashes(dossier.dossier_id) == ()
        assert repository.get_program(program.program_id) is None
        assert repository.delete_dossier(dossier.dossier_id) is False


def test_no_column_of_the_new_tables_can_hold_an_image():
    with LabRepository(":memory:") as repository:
        for table in ("dossiers", "dossier_captures", "program_runs", "people"):
            columns = [row[1].lower() for row in repository.connection.execute(f"PRAGMA table_info({table})")]
            assert not any("blob" in name or "image" in name or "base64" in name for name in columns), table


def test_the_stored_json_is_the_canonical_dossier():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        row = repository.connection.execute(
            "SELECT content_json, content_sha256 FROM dossiers WHERE dossier_id = ?", (dossier.dossier_id,)
        ).fetchone()
        assert json.loads(row[0])["person"]["person_key"] == "p_test"
        assert row[1] == dossier.content_sha256()


def test_a_missing_dossier_is_none_not_an_error():
    with LabRepository(":memory:") as repository:
        assert repository.get_dossier("dos_missing") is None
        assert repository.get_program("prog_missing") is None
        assert repository.list_programs("dos_missing") == []


def test_the_deletion_is_audited():
    with LabRepository(":memory:") as repository:
        dossier = _dossier()
        repository.save_dossier(dossier)
        repository.delete_dossier(dossier.dossier_id)
        events = [row[0] for row in repository.connection.execute("SELECT event FROM audit_events")]
        assert "dossier_saved" in events and "dossier_deleted" in events
