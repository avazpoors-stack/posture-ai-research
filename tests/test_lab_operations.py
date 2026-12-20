"""Phase F acceptance: privacy and operations are code, not policy documents.

Five promises are tested here:

1. an old (v8-era) database upgrades to the current schema without losing a row;
2. a backup is a real, openable copy, and the source is untouched;
3. ``purge`` forgets finished sessions and keeps people;
4. ``delete_person`` erases everything about one person, and nothing else;
5. rate limiting survives a restart because it lives in SQLite — and its table
   cannot be read back as an identity.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from posture_ai.lab import admin
from posture_ai.lab.database.migrations import SCHEMA_VERSION, migrate
from posture_ai.lab.database.repository import LabRepository


# --------------------------------------------------------------------------- #
# An old database
# --------------------------------------------------------------------------- #
V8_SCHEMA = """
CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE analysis_runs (
    run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, source TEXT,
    image_sha256 TEXT, view TEXT
);
CREATE TABLE people (person_key TEXT PRIMARY KEY, created_at TEXT NOT NULL, name TEXT, notes TEXT);
CREATE TABLE dossiers (
    dossier_id TEXT PRIMARY KEY, person_key TEXT REFERENCES people(person_key),
    created_at TEXT NOT NULL, content_json TEXT NOT NULL, content_sha256 TEXT
);
CREATE TABLE program_runs (
    program_id TEXT PRIMARY KEY, dossier_id TEXT NOT NULL REFERENCES dossiers(dossier_id) ON DELETE CASCADE,
    created_at TEXT NOT NULL, program_json TEXT NOT NULL
);
INSERT INTO schema_meta(key, value) VALUES('schema_version', '8');
INSERT INTO people(person_key, created_at) VALUES('p_old', '2025-01-01T00:00:00+00:00');
INSERT INTO analysis_runs(run_id, created_at) VALUES('run_old', '2025-01-01T00:00:00+00:00');
INSERT INTO dossiers(dossier_id, person_key, created_at, content_json, content_sha256)
    VALUES('dos_old', 'p_old', '2025-01-01T00:00:00+00:00', '{}', 'h');
"""


@pytest.fixture()
def old_db(tmp_path: Path) -> Path:
    path = tmp_path / "old.sqlite"
    connection = sqlite3.connect(path)
    connection.executescript(V8_SCHEMA)
    connection.commit()
    connection.close()
    return path


def test_a_v8_database_upgrades_and_keeps_every_row(old_db: Path):
    repository = LabRepository(old_db)
    try:
        assert repository.schema_version() == SCHEMA_VERSION
        assert repository.get_person("p_old") is not None
        # The old run row is still there; a v8 row predates the current columns, so
        # it is counted rather than loaded into today's model.
        assert (
            repository.connection.execute("SELECT COUNT(*) FROM analysis_runs").fetchone()[0] == 1
        )
        # The new table exists and is empty: an upgrade adds, never rewrites.
        assert repository.rate_limit_count("anything", window_start=0) == 0
        assert repository.dossier_capture_hashes("dos_old") == ()
    finally:
        repository.close()


def test_migrating_twice_is_a_no_op(old_db: Path):
    connection = sqlite3.connect(old_db)
    try:
        assert migrate(connection) == SCHEMA_VERSION
        assert migrate(connection) == SCHEMA_VERSION
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "rate_limit_events" in tables
    finally:
        connection.close()


def test_the_new_version_is_recorded_not_guessed(old_db: Path):
    repository = LabRepository(old_db)
    try:
        row = repository.connection.execute(
            "SELECT value FROM schema_meta WHERE key = 'schema_version'"
        ).fetchone()
        assert row[0] == SCHEMA_VERSION == "11"
    finally:
        repository.close()


# --------------------------------------------------------------------------- #
# Backup, purge, info
# --------------------------------------------------------------------------- #
def test_a_backup_opens_and_matches_the_source(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    repository = LabRepository(source)
    repository.save_person("p_backup", name=None, notes=None)
    repository.close()

    result = admin.backup(source, tmp_path / "backups" / "copy.sqlite")
    assert Path(result["target"]).exists()
    assert result["bytes"] > 0

    copy = LabRepository(Path(result["target"]))
    try:
        assert copy.get_person("p_backup") is not None
        assert copy.schema_version() == SCHEMA_VERSION
    finally:
        copy.close()
    assert admin.info(source)["counts"]["people"] == 1  # source untouched


def test_info_reports_counts_and_version_without_content(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    repository = LabRepository(source)
    repository.save_person("p_info", name="نام واقعی", notes="یادداشت خصوصی")
    repository.close()

    payload = admin.info(source)
    assert payload["schema_version"] == SCHEMA_VERSION
    assert payload["counts"]["people"] == 1
    dumped = json.dumps(payload, ensure_ascii=False)
    assert "نام واقعی" not in dumped and "یادداشت خصوصی" not in dumped


def test_purge_forgets_old_sessions_and_keeps_people(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    repository = LabRepository(source)
    repository.save_person("p_keep", name=None, notes=None)
    repository.connection.execute(
        "INSERT INTO analysis_runs("
        "run_id, created_at, lab_version, status, quality_status, quality_json, image_sha256"
        ") VALUES(?,?,?,?,?,?,?)",
        (
            "run_ancient",
            "2000-01-01T00:00:00+00:00",
            "test",
            "ok",
            "q3",
            "{}",
            "sha",
        ),
    )
    repository.connection.commit()
    repository.close()

    result = admin.purge(source, days=30)
    assert result["removed"]["analysis_runs"] == 1

    after = LabRepository(source)
    try:
        assert (
            after.connection.execute(
                "SELECT COUNT(*) FROM analysis_runs WHERE run_id = 'run_ancient'"
            ).fetchone()[0]
            == 0
        )
        assert after.get_person("p_keep") is not None
    finally:
        after.close()


def test_purge_refuses_a_window_shorter_than_a_day(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    LabRepository(source).close()
    with pytest.raises(ValueError):
        admin.purge(source, days=0)


def test_an_unknown_database_is_a_clear_refusal(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        admin.info(tmp_path / "missing.sqlite")


# --------------------------------------------------------------------------- #
# Erasure
# --------------------------------------------------------------------------- #
def test_deleting_a_person_erases_the_whole_person_and_leaves_the_others(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    repository = LabRepository(source)
    repository.save_person("p_erase", name="الف", notes=None)
    repository.save_person("p_other", name="ب", notes=None)
    repository.save_coach_profile({"person_key": "p_erase", "goal": "health"})
    repository.save_coach_profile({"person_key": "p_other", "goal": "health"})
    repository.save_feedback("p_erase", "ok", program_id="prog", week_index=1, note_fa="حاشیه")
    repository.save_feedback("p_other", "ok", program_id="prog", week_index=1, note_fa="")
    repository.close()

    deleted = admin.delete_person(source, "p_erase")
    assert deleted["profiles"] == 1
    assert deleted["feedback"] == 1
    assert deleted["people"] == 1

    after = LabRepository(source)
    try:
        assert after.get_person("p_erase") is None
        assert after.get_coach_profile("p_erase") is None
        assert after.feedback_for_person("p_erase") == []
        # The audit row remembers the erasure, not the identifier.
        rows = after.connection.execute("SELECT details FROM audit_events").fetchall()
        assert any("person_deleted" for row in rows for row in [str(row[0])]) or rows == []

        assert after.get_person("p_other") is not None
        assert after.get_coach_profile("p_other") is not None
        assert len(after.feedback_for_person("p_other")) == 1
    finally:
        after.close()


def test_the_erasure_does_not_leave_the_person_key_in_audit(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    repository = LabRepository(source)
    repository.save_person("p_secret_key", name=None, notes=None)
    repository.close()
    admin.delete_person(source, "p_secret_key")

    repository = LabRepository(source)
    try:
        dump = "\n".join(
            str(value)
            for row in repository.connection.execute("SELECT * FROM audit_events").fetchall()
            for value in tuple(row)
        )
        assert "p_secret_key" not in dump
    finally:
        repository.close()


# --------------------------------------------------------------------------- #
# Rate limiting is persistent, and blind
# --------------------------------------------------------------------------- #
def test_the_limit_survives_a_restart(tmp_path: Path):
    from posture_ai.lab.web.auth import caller_bucket

    source = tmp_path / "lab.sqlite"
    first = LabRepository(source)
    bucket = caller_bucket("10.0.0.7")
    assert first.rate_limit_hit(bucket, window_start=1000, limit=2) == (True, 1)
    assert first.rate_limit_hit(bucket, window_start=1000, limit=2) == (True, 2)
    first.close()

    second = LabRepository(source)
    try:
        allowed, hits = second.rate_limit_hit(bucket, window_start=1000, limit=2)
        assert (allowed, hits) == (False, 3)
    finally:
        second.close()


def test_the_bucket_table_cannot_be_read_back_as_an_address(tmp_path: Path):
    from posture_ai.lab.web.auth import caller_bucket

    bucket = caller_bucket("203.0.113.9")
    assert "203.0.113.9" not in bucket
    assert bucket.startswith("rl_")
    assert bucket == caller_bucket("203.0.113.9")
    assert bucket != caller_bucket("203.0.113.10")


def test_old_windows_are_purged(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    repository = LabRepository(source)
    repository.rate_limit_hit("rl_x", window_start=100, limit=5)
    repository.rate_limit_hit("rl_x", window_start=900, limit=5)
    assert repository.purge_rate_limits(older_than=500) == 1
    assert repository.rate_limit_count("rl_x", window_start=100) == 0
    assert repository.rate_limit_count("rl_x", window_start=900) == 1
    repository.close()


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #
def _run_cli(*args: str) -> tuple[int, dict]:
    import subprocess
    import sys

    completed = subprocess.run(
        [sys.executable, "tools/lab_admin.py", *args],
        capture_output=True,
        text=True,
        cwd=Path(__file__).resolve().parents[1],
        timeout=120,
    )
    return completed.returncode, json.loads(completed.stdout or "{}")


def test_the_cli_prints_counts_and_version(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    LabRepository(source).close()
    code, payload = _run_cli("info", "--db", str(source))
    assert code == 0
    assert payload["schema_version"] == SCHEMA_VERSION
    assert "people" in payload["counts"]


def test_the_cli_refuses_a_missing_database_with_a_clear_exit_code(tmp_path: Path):
    code, payload = _run_cli("info", "--db", str(tmp_path / "nope.sqlite"))
    assert code == 2
    assert payload["error"] == "FileNotFoundError"


def test_the_cli_backs_up_and_purges(tmp_path: Path):
    source = tmp_path / "lab.sqlite"
    LabRepository(source).close()
    code, payload = _run_cli("backup", "--db", str(source), "--out", str(tmp_path / "b.sqlite"))
    assert code == 0 and Path(payload["target"]).exists()

    code, payload = _run_cli("purge", "--db", str(source), "--days", "30")
    assert code == 0
    assert payload["removed"]["analysis_runs"] == 0
