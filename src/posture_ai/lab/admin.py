"""The four operations an operator actually needs, with honest output.

``backup`` copies with SQLite's own API, ``purge`` forgets finished sessions older
than N days, ``delete-person`` erases one person completely, ``info`` says what is in
the file and which schema version it carries. Every function returns a plain dict and
prints nothing; ``tools/lab_admin.py`` is the thin command line on top.

Nothing here decides policy: the retention window is the caller's number, and the
erasure list is the repository's, so the CLI and the server cannot drift apart.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from posture_ai.lab.database.repository import LabRepository


def _open(db: str | Path) -> LabRepository:
    path = Path(db)
    if not path.exists():
        raise FileNotFoundError(f"database not found: {path}")
    return LabRepository(path)


def info(db: str | Path) -> dict[str, Any]:
    """Row counts and the schema version, without reading any personal content."""
    with _open(db) as repository:
        tables = [
            row[0]
            for row in repository.connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name"
            ).fetchall()
        ]
        counts = {}
        for table in tables:
            if table.startswith("sqlite_"):
                continue
            counts[table] = int(
                repository.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            )
        return {
            "schema_version": repository.schema_version(),
            "path": str(Path(db)),
            "counts": counts,
        }


def backup(db: str | Path, out: str | Path) -> dict[str, Any]:
    """A consistent copy; the source file is never modified."""
    with _open(db) as repository:
        target = repository.backup_to(out)
        return {"source": str(Path(db)), "target": str(target), "bytes": target.stat().st_size}


def purge(db: str | Path, *, days: int) -> dict[str, Any]:
    """Delete finished sessions older than ``days``; keep people and their records."""
    if int(days) < 1:
        raise ValueError("days must be at least 1")
    with _open(db) as repository:
        removed = repository.purge_older_than(int(days))
        return {"days": int(days), "removed": removed}


def delete_person(db: str | Path, person_key: str) -> dict[str, Any]:
    """Erase one person and everything that belongs to them."""
    with _open(db) as repository:
        return repository.delete_person(person_key)


__all__ = ["backup", "delete_person", "info", "purge"]
