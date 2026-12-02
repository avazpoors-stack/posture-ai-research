"""Minimal, forward-only schema migration for the lab SQLite database."""
from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_VERSION = "1"
SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def _current_version(connection: sqlite3.Connection) -> str | None:
    try:
        row = connection.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    except sqlite3.OperationalError:
        return None
    return row[0] if row else None


def migrate(connection: sqlite3.Connection) -> str:
    """Apply the schema if needed; safe to call on every connection."""
    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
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
