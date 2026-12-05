#!/usr/bin/env python3
"""Analyse up to three still captures (front / side / back) as one session.

    python tools/run_multiview.py --front f.jpg --side s.jpg --back b.jpg
    python tools/run_multiview.py --front f.jpg --json
    python tools/run_multiview.py --front f.jpg --side s.jpg \
        --out ~/posture-ai-outputs/multiview --save --db ~/lab.sqlite

Every argument is optional, but at least one image is required. A view that is
missing is reported as ``UNSUPPORTED_VIEW`` — it is never inferred from another
picture. Nothing is written unless ``--out`` or ``--save`` is given.

Exit codes: 0 success (even when nothing could be evaluated), 2 bad arguments,
3 the output path is inside the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.multiview import (  # noqa: E402
    STATE_LABEL_FA,
    ViewName,
    aggregate,
    analyze_view,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend, create_pose_engine  # noqa: E402

VIEW_BY_ARG = {"front": ViewName.FRONT, "side": ViewName.SIDE, "back": ViewName.BACK}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab — multi-view research analysis")
    for name in VIEW_BY_ARG:
        parser.add_argument(f"--{name}", type=Path, default=None, help=f"{name} view image")
    parser.add_argument("--landmarks", type=Path, default=None, help="replay landmarks from one JSON export (same pose for every view)")
    parser.add_argument("--out", type=Path, default=None, help="directory for summary.json/summary.md (outside the repository)")
    parser.add_argument("--json", action="store_true", help="print the JSON payload instead of the Persian summary")
    parser.add_argument("--save", action="store_true", help="record the session in the local SQLite database")
    parser.add_argument("--db", type=Path, default=None, help="database path")
    return parser


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def _print_report(report) -> None:
    print(report.summary_fa)
    print()
    for view, item in report.views.items():
        print(f"- {view.label_fa}: {STATE_LABEL_FA[item.state]}")
        for message in item.messages_fa:
            print(f"    · {message}")
    print()
    print("شاخص‌های ارزیابی‌شده:")
    evaluated = report.evaluated_metrics
    if not evaluated:
        print("  (هیچ شاخصی ارزیابی نشد)")
    for metric in evaluated:
        print(f"  {metric.metric_id}  {metric.name_fa} = {metric.value} {metric.unit}")
    blocked = report.blocked_metrics
    print()
    print("ارزیابی‌نشده‌ها:")
    for metric in blocked:
        print(f"  {metric.metric_id}  {metric.name_fa} — {metric.status.label_fa}")
    if report.conflicts:
        print()
        print("تعارض بین نماها:")
        for conflict in report.conflicts:
            print(f"  {conflict.note_fa}")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    paths = {name: getattr(args, name) for name in VIEW_BY_ARG if getattr(args, name) is not None}
    if not paths:
        print("at least one of --front/--side/--back is required", file=sys.stderr)
        return 2
    for name, path in paths.items():
        if not path.is_file():
            print(f"{name} image not found: {path}", file=sys.stderr)
            return 2
    if args.out is not None and _inside_repo(args.out):
        print("refused: reports inside the repository can hold participant data; use a path outside", file=sys.stderr)
        return 3

    backend = JsonLandmarkBackend(args.landmarks) if args.landmarks else create_pose_engine()
    views = {}
    for name, path in paths.items():
        views[VIEW_BY_ARG[name]] = analyze_view(path.read_bytes(), VIEW_BY_ARG[name], pose_backend=backend)

    report = aggregate(views)
    payload = report.as_dict()

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_report(report)

    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "summary.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (args.out / "summary.md").write_text(
            "\n".join(
                [
                    "# گزارش چندنمایی — خلاصه",
                    "",
                    report.summary_fa,
                    "",
                    "| شاخص | وضعیت | مقدار | نما |",
                    "|---|---|---|---|",
                    *[
                        f"| {item.name_fa} | {item.status.label_fa} | "
                        f"{'—' if item.value is None else item.value} | "
                        f"{'، '.join(view.label_fa for view in item.source_views) or '—'} |"
                        for item in report.metrics
                    ],
                ]
            ),
            encoding="utf-8",
        )
        print(f"\nwrote summary files to {args.out}", file=sys.stderr)

    if args.save or args.db is not None:
        from posture_ai.lab.database import LabRepository

        with LabRepository(args.db) as repository:
            session_id = repository.save_multiview_report(report)
            print(f"\nrecorded session {session_id} in {repository.path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
