#!/usr/bin/env python3
"""Build a rule-based training program from a JSON profile.

Examples
--------
    python tools/run_coach_program.py --profile examples/coach_profile.example.json
    python tools/run_coach_program.py --profile profile.json --posture lab_report.json
    python tools/run_coach_program.py --profile profile.json --json
    python tools/run_coach_program.py --profile profile.json --narrative \
        --out ~/coach-outputs

The program itself never depends on a language model. ``--narrative`` only
rewrites a short summary with the local model configured through
``POSTURE_AI_LLM_*`` environment variables; on any failure the deterministic
template is printed with the reason.

Exit codes: 0 success, 2 bad input, 3 the output path is inside the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.coach.contracts import AthleteProfile, CoachInputError  # noqa: E402
from posture_ai.coach.generator import build_program  # noqa: E402
from posture_ai.coach.lab_bridge import snapshot_from_lab_report  # noqa: E402
from posture_ai.coach.llm import build_narrative, template_narrative  # noqa: E402
from posture_ai.coach.report import render_program_markdown_fa  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Coach v1 — rule-based training program")
    parser.add_argument("--profile", type=Path, required=True, help="profile JSON file")
    parser.add_argument("--posture", type=Path, default=None, help="lab report JSON (optional)")
    parser.add_argument("--out", type=Path, default=None, help="directory for program.md/program.json")
    parser.add_argument("--json", action="store_true", help="print combined JSON instead of Markdown")
    parser.add_argument("--narrative", action="store_true", help="add a short Persian narration")
    parser.add_argument(
        "--template-only",
        action="store_true",
        help="with --narrative, skip the local model and use the deterministic template",
    )
    return parser


def _inside_repository(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        profile_data = json.loads(args.profile.read_text(encoding="utf-8"))
        profile = AthleteProfile.from_dict(profile_data)
        posture = None
        if args.posture is not None:
            report = json.loads(args.posture.read_text(encoding="utf-8"))
            posture = snapshot_from_lab_report(report)
    except (OSError, json.JSONDecodeError, CoachInputError, ValueError) as exc:
        print(f"input rejected: {exc}", file=sys.stderr)
        return 2

    program = build_program(profile, posture)
    markdown = render_program_markdown_fa(program)
    narrative = None
    if args.narrative:
        narrative = (
            template_narrative(program, reason_fa="متن قالبی به‌درخواست کاربر.")
            if args.template_only
            else build_narrative(program)
        )

    if args.json:
        payload = {
            "program": program.as_dict(),
            "markdown": markdown,
            "narrative": None if narrative is None else narrative.as_dict(),
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(markdown)
        if narrative is not None:
            print("## توضیح مربی")
            print()
            print(narrative.summary_fa)
            for note in narrative.notes_fa:
                print(f"- {note}")
            print()
            if narrative.reason_fa:
                print(f"> {narrative.reason_fa}")
            print(f"> منبع: {narrative.source} · نسخهٔ پرسش: {narrative.prompt_version}")

    if args.out is not None:
        if _inside_repository(args.out):
            print("output path is inside the repository; choose a folder outside", file=sys.stderr)
            return 3
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "program.md").write_text(markdown, encoding="utf-8")
        (args.out / "program.json").write_text(
            json.dumps(program.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if narrative is not None:
            (args.out / "narrative.json").write_text(
                json.dumps(narrative.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
            )
        print(f"\nwrote program files to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
