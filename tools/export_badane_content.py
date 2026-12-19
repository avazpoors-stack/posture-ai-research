#!/usr/bin/env python3
"""Export a Coach v1 program in the «بدنه» app content format.

Examples
--------
    python tools/export_badane_content.py \
        --profile examples/coach_profile.example.json --out ~/badane-export

    # merge the coach library into the app's current exercises.json
    python tools/export_badane_content.py \
        --profile profile.json --out ~/badane-export \
        --merge-exercises /path/to/Badane-app/app/assets/content/exercises.json

Output (written outside the repository on purpose):

* ``programs.json`` — a one-item list in Badane's ``WorkoutProgram`` shape
  (or ``[]`` when the program was withheld for safety);
* ``exercises.json`` — the coach catalog (optionally merged with the app's);
* ``withheld.json`` — only when the program was withheld;
* ``manifest.json`` — counts and the coach version, no timestamps.

Exit codes: 0 success, 2 bad input, 3 output path inside the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.coach import COACH_VERSION  # noqa: E402
from posture_ai.coach.badane import (  # noqa: E402
    BADANE_CONTENT_SCHEMA,
    merge_badane_catalog,
    to_badane_catalog,
    to_badane_program,
)
from posture_ai.coach.contracts import AthleteProfile, CoachInputError  # noqa: E402
from posture_ai.coach.generator import build_program  # noqa: E402
from posture_ai.coach.lab_bridge import snapshot_from_lab_report  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export a Coach v1 program for the Badane (بدنه) app"
    )
    parser.add_argument("--profile", type=Path, required=True, help="profile JSON file")
    parser.add_argument("--posture", type=Path, default=None, help="lab report JSON (optional)")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument(
        "--merge-exercises",
        type=Path,
        default=None,
        help="existing Badane exercises.json to merge (legacy rows win)",
    )
    return parser


def _inside_repository(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def _write(path: Path, payload) -> None:
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if _inside_repository(args.out):
        print(
            "خروجی نباید داخل مخزن نوشته شود؛ مسیری بیرون از ریپو بدهید (قانون دادهٔ پژوهشی).",
            file=sys.stderr,
        )
        return 3

    try:
        profile_data = json.loads(args.profile.read_text(encoding="utf-8"))
        profile = AthleteProfile.from_dict(profile_data)
    except (OSError, json.JSONDecodeError, CoachInputError) as exc:
        print(f"پروفایل نامعتبر است: {exc}", file=sys.stderr)
        return 2

    snapshot = None
    if args.posture is not None:
        try:
            snapshot = snapshot_from_lab_report(
                json.loads(args.posture.read_text(encoding="utf-8"))
            )
        except (OSError, json.JSONDecodeError, CoachInputError, ValueError) as exc:
            print(f"گزارش پاسچر نامعتبر است: {exc}", file=sys.stderr)
            return 2

    program = build_program(profile, posture=snapshot)
    exported = to_badane_program(program)

    catalog = to_badane_catalog()
    added: list[str] = []
    if args.merge_exercises is not None:
        try:
            existing = json.loads(args.merge_exercises.read_text(encoding="utf-8"))
            if not isinstance(existing, list):
                raise ValueError("exercises.json must be a JSON list")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"فهرست حرکات اپ نامعتبر است: {exc}", file=sys.stderr)
            return 2
        catalog, added = merge_badane_catalog(existing, catalog)

    args.out.mkdir(parents=True, exist_ok=True)
    if program.is_withheld:
        _write(args.out / "programs.json", [])
        _write(
            args.out / "withheld.json",
            {
                "schema": BADANE_CONTENT_SCHEMA,
                "id": program.program_id,
                "status": program.status.value,
                "reasonsFa": list(program.withheld_reason_fa),
                "actionsFa": list(program.withheld_actions_fa),
                "noticeFa": program.notice_fa,
            },
        )
    else:
        _write(args.out / "programs.json", [exported])

    _write(args.out / "exercises.json", catalog)
    _write(
        args.out / "manifest.json",
        {
            "schema": BADANE_CONTENT_SCHEMA,
            "coach_version": COACH_VERSION,
            "program_status": program.status.value,
            "program_id": program.program_id,
            "days": len(exported["sessions"]),
            "exercises": len(catalog),
            "legacy_exercises_kept": args.merge_exercises is not None,
            "added_exercise_ids": added,
            "notice_fa": program.notice_fa,
        },
    )

    if program.is_withheld:
        print("برنامه به دلیل ایمنی صادر نشد؛ withheld.json نوشته شد.")
        for reason in program.withheld_reason_fa:
            print(" - " + reason)
    else:
        print(
            f"{len(exported['sessions'])} جلسه و {len(catalog)} حرکت در {args.out} نوشته شد."
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
