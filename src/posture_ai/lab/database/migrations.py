"""Minimal, forward-only schema migration for the lab SQLite database."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = "11"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def _current_version(connection: sqlite3.Connection) -> str | None:
    try:
        row = connection.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


V2_COLUMNS = {
    "silhouette_backend": "TEXT",
    "silhouette_status": "TEXT",
    "stage_quality_json": "TEXT",
}

V3_COLUMNS = {
    "annotation_sha256": "TEXT",
    "status": "TEXT",
    "provenance_json": "TEXT",
}


V4_COLUMNS = {
    "occlusion_json": "TEXT",
}

# v5: a run can be tagged with the view it came from. Old rows stay NULL.
V5_COLUMNS = {
    "view": "TEXT",
}

# v6: a saved metric keeps the confidence, both conflicting candidates and the
# reader's own sentence, so a stored session reads like the printed document.
V6_METRIC_COLUMNS = {
    "confidence": "TEXT",
    "candidates_json": "TEXT",
    "why_fa": "TEXT",
}


def _columns(connection: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in connection.execute(f"PRAGMA table_info({table})").fetchall()}


def _upgrade_to_v2(connection: sqlite3.Connection) -> None:
    """Add the per-stage columns without touching existing rows or image data."""
    existing = _columns(connection, "analysis_runs")
    for name, kind in V2_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE analysis_runs ADD COLUMN {name} {kind}")


def _upgrade_to_v3(connection: sqlite3.Connection) -> None:
    """dataset_samples gains annotation hash, status and provenance (v3)."""
    existing = _columns(connection, "dataset_samples")
    for name, kind in V3_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE dataset_samples ADD COLUMN {name} {kind}")


def _upgrade_to_v4(connection: sqlite3.Connection) -> None:
    """analysis_runs gains the occlusion record (v4): observed/estimated/missing."""
    existing = _columns(connection, "analysis_runs")
    for name, kind in V4_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE analysis_runs ADD COLUMN {name} {kind}")


def _upgrade_to_v5(connection: sqlite3.Connection) -> None:
    """analysis_runs gains the view tag (v5); multi-view tables live in schema.sql."""
    existing = _columns(connection, "analysis_runs")
    for name, kind in V5_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE analysis_runs ADD COLUMN {name} {kind}")


def _upgrade_to_v6(connection: sqlite3.Connection) -> None:
    """multiview_metrics gains confidence, candidates and the reader sentence (v6)."""
    existing = _columns(connection, "multiview_metrics")
    for name, kind in V6_METRIC_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE multiview_metrics ADD COLUMN {name} {kind}")


V7_TABLES = ("people", "dossiers", "dossier_captures", "program_runs")
V8_TABLES = ("coach_profiles", "coach_decisions")
V8_PROGRAM_COLUMNS = ("goal", "strategy", "decision_id")
#: name → SQL type. ``week_index`` is an integer so ordering and grouping are cheap.
V9_PROGRAM_COLUMNS = {"cycle_id": "TEXT", "week_index": "INTEGER NOT NULL DEFAULT 1"}


def _upgrade_to_v7(connection: sqlite3.Connection) -> None:
    """Dossier/program tables (v7) plus one optional column on saved sessions.

    The tables themselves come from ``schema.sql`` (``CREATE TABLE IF NOT
    EXISTS``); this function only has to add the column that an older database
    cannot have. Nothing is dropped and no row is rewritten.
    """
    existing = _columns(connection, "multiview_sessions")
    if "dossier_id" not in existing:
        connection.execute("ALTER TABLE multiview_sessions ADD COLUMN dossier_id TEXT")
    missing = [name for name in V7_TABLES if not _columns(connection, name)]
    if missing:  # a database whose schema script predates v7 and was never re-run
        raise RuntimeError(f"schema v7 tables missing: {', '.join(missing)}")


def _upgrade_to_v8(connection: sqlite3.Connection) -> None:
    """Central-coaching tables, plus three optional columns on program_runs.

    Additive only: an older database keeps every row, and a program written before
    v8 simply has no goal/strategy/decision recorded.
    """
    missing = [name for name in V8_TABLES if not _columns(connection, name)]
    if missing:
        raise RuntimeError(f"schema v8 tables missing: {', '.join(missing)}")
    existing = _columns(connection, "program_runs")
    for column in V8_PROGRAM_COLUMNS:
        if column not in existing:
            connection.execute(f"ALTER TABLE program_runs ADD COLUMN {column} TEXT")


def _upgrade_to_v9(connection: sqlite3.Connection) -> None:
    """Cycle columns: which cycle a program belongs to and which week it is.

    Additive: a program written before v9 is simply a one-week cycle.
    """
    existing = _columns(connection, "program_runs")
    for column, sql_type in V9_PROGRAM_COLUMNS.items():
        if column not in existing:
            connection.execute(f"ALTER TABLE program_runs ADD COLUMN {column} {sql_type}")


V10_FEEDBACK_SQL = """
CREATE TABLE IF NOT EXISTS session_feedback (
    feedback_id TEXT PRIMARY KEY,
    person_key  TEXT NOT NULL,
    program_id  TEXT,
    week_index  INTEGER NOT NULL DEFAULT 1,
    occurred_at TEXT NOT NULL,
    felt        TEXT NOT NULL,
    note_fa     TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedback_person
    ON session_feedback(person_key, created_at);
"""


def _upgrade_to_v10(connection: sqlite3.Connection) -> None:
    """Session feedback: what the person says actually happened.

    Additive and idempotent. Feedback belongs to a person, not to a dossier: it
    must outlive a deleted photo set and disappear with the person.
    """
    connection.executescript(V10_FEEDBACK_SQL)


V11_RATE_LIMIT_SQL = """
CREATE TABLE IF NOT EXISTS rate_limit_events (
    bucket       TEXT NOT NULL,
    window_start INTEGER NOT NULL,
    hits         INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (bucket, window_start)
);
CREATE INDEX IF NOT EXISTS idx_rate_limit_window
    ON rate_limit_events(window_start);
"""


def _upgrade_to_v11(connection: sqlite3.Connection) -> None:
    """Persistent rate limiting, so a restart cannot refill a spent budget.

    Additive and idempotent, exactly like v10: an old database gains one empty table
    and keeps every row it had. There is no personal data in it — the bucket is a
    salted hash of the caller's identity, never the identity itself — and rows are
    meant to be purged by ``lab_admin purge``.
    """
    connection.executescript(V11_RATE_LIMIT_SQL)


def migrate(connection: sqlite3.Connection) -> str:
    """Apply the schema if needed; safe to call on every connection."""
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    _upgrade_to_v2(connection)
    _upgrade_to_v3(connection)
    _upgrade_to_v4(connection)
    _upgrade_to_v5(connection)
    _upgrade_to_v6(connection)
    _upgrade_to_v7(connection)
    _upgrade_to_v8(connection)
    _upgrade_to_v9(connection)
    _upgrade_to_v10(connection)
    _upgrade_to_v11(connection)
    current = _current_version(connection)
    if current == SCHEMA_VERSION:
        return current
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES('schema_version', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (SCHEMA_VERSION,),
    )
    connection.execute(
        "INSERT INTO schema_meta(key, value) VALUES('applied_at', datetime('now')) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value"
    )
    connection.commit()
    return SCHEMA_VERSION
