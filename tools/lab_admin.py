#!/usr/bin/env python3
"""Command line over ``posture_ai.lab.admin``.

    python tools/lab_admin.py info      --db data/lab/posture_lab.sqlite
    python tools/lab_admin.py backup    --db ... --out backups/lab-2026-12-01.sqlite
    python tools/lab_admin.py purge     --db ... --days 90
    python tools/lab_admin.py delete-person --db ... --person p_demo

Every command prints one JSON object and exits non-zero on a refusal, so a cron job
or a Makefile target can depend on it. No command prints a name or a note.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from posture_ai.lab import admin  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lab_admin", description="Lab database operations")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("info", help="row counts and schema version").add_argument("--db", required=True)

    backup_parser = sub.add_parser("backup", help="consistent copy of the database")
    backup_parser.add_argument("--db", required=True)
    backup_parser.add_argument("--out", required=True)

    purge_parser = sub.add_parser("purge", help="forget finished sessions older than N days")
    purge_parser.add_argument("--db", required=True)
    purge_parser.add_argument("--days", type=int, required=True)

    delete_parser = sub.add_parser("delete-person", help="erase one person completely")
    delete_parser.add_argument("--db", required=True)
    delete_parser.add_argument("--person", required=True)

    args = parser.parse_args(argv)
    try:
        if args.command == "info":
            payload = admin.info(args.db)
        elif args.command == "backup":
            payload = admin.backup(args.db, args.out)
        elif args.command == "purge":
            payload = admin.purge(args.db, days=args.days)
        else:
            payload = admin.delete_person(args.db, args.person)
    except (FileNotFoundError, ValueError) as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
