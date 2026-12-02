#!/usr/bin/env python3
"""Analyse one full-body front-view photo with the isolated lab MVP.

Examples
--------
    python tools/run_lab_mvp.py ~/photos/front_01.jpg
    python tools/run_lab_mvp.py ~/photos/front_01.jpg --no-vision --out ~/lab_reports
    python tools/run_lab_mvp.py ~/photos/front_01.jpg --landmarks exported.json

Nothing is written unless ``--out`` is given. The output folder is intended to
live outside the repository: reports contain no image bytes but they are still
participant-linked research data.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from posture_ai.lab.image_service import ImageRejected  # noqa: E402
from posture_ai.lab.overlay import render_overlay_svg  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend, create_pose_engine, export_landmarks  # noqa: E402
from posture_ai.lab.report_generator import render_html_fa, render_markdown_fa, report_to_dict  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab MVP — single-image research analysis")
    parser.add_argument("image", type=Path, help="full-body front-view image")
    parser.add_argument("--no-vision", action="store_true", help="skip the local vision-language model")
    parser.add_argument("--out", type=Path, default=None, help="directory for report.md/report.json/landmarks.json")
    parser.add_argument("--landmarks", type=Path, default=None, help="replay landmarks from a JSON export")
    parser.add_argument("--json", action="store_true", help="print the JSON report instead of Markdown")
    parser.add_argument("--save", action="store_true", help="record the run in the local SQLite database")
    parser.add_argument("--db", type=Path, default=None, help="database path (default: POSTURE_AI_LAB_DB or data/lab)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.image.is_file():
        print(f"image not found: {args.image}", file=sys.stderr)
        return 2
    data = args.image.read_bytes()
    backend = JsonLandmarkBackend(args.landmarks) if args.landmarks else create_pose_engine()
    try:
        report = analyze_image(data, pose_backend=backend, use_vision=not args.no_vision)
    except ImageRejected as exc:
        print(f"image rejected: {exc}", file=sys.stderr)
        return 2

    payload = report_to_dict(report)
    markdown = render_markdown_fa(report)
    print(json.dumps(payload, ensure_ascii=False, indent=2) if args.json else markdown)

    if args.save or args.db is not None:
        from posture_ai.lab.database import LabRepository

        with LabRepository(args.db) as repository:
            run_id = repository.save_report(report)
        print(f"\nrecorded run {run_id} in {repository.path}", file=sys.stderr)

    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "report.md").write_text(markdown, encoding="utf-8")
        (args.out / "report.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if report.pose is not None and report.pose.landmarks is not None:
            (args.out / "landmarks.json").write_text(
                json.dumps(export_landmarks(report.pose.landmarks), ensure_ascii=False, indent=2), encoding="utf-8"
            )
            (args.out / "overlay.svg").write_text(render_overlay_svg(report.pose.landmarks, transparent=False), encoding="utf-8")
            (args.out / "report.html").write_text(
                render_html_fa(report, render_overlay_svg(report.pose.landmarks, transparent=False)), encoding="utf-8"
            )
        print(f"\nwrote report files to {args.out}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
