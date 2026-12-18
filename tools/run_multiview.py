#!/usr/bin/env python3
"""Analyse up to three still captures (front / side / back) as one session.

    python tools/run_multiview.py --front f.jpg --side s.jpg --back b.jpg
    python tools/run_multiview.py --front f.jpg --json
    python tools/run_multiview.py --front f.jpg --side s.jpg \
        --out ~/posture-ai-outputs/multiview --save --db ~/lab.sqlite

Every argument is optional, but at least one image is required. A view that is
missing is reported as ``UNSUPPORTED_VIEW`` — it is never inferred from another
picture. Nothing is written unless ``--out`` or ``--save`` is given.

The tool reads the same fused evidence and the same document as the page and the
database writer: ``--json`` prints what ``/api/multiview/report`` returns, and
``--out`` writes that JSON, a Persian Markdown table and the printable HTML.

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
    ViewName,
    analyze_view,
    build_unified_report,
    fuse,
    render_unified_html_fa,
    view_evidence_from_report,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend, create_pose_engine  # noqa: E402

VIEW_BY_ARG = {"front": ViewName.FRONT, "side": ViewName.SIDE, "back": ViewName.BACK}
SESSION_ID = "cli"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab — multi-view research analysis")
    for name in VIEW_BY_ARG:
        parser.add_argument(f"--{name}", type=Path, default=None, help=f"{name} view image")
    parser.add_argument(
        "--landmarks",
        type=Path,
        default=None,
        help="replay landmarks from one JSON export (same pose for every view)",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="directory for summary.json, summary.md and report.html (outside the repository)",
    )
    parser.add_argument("--json", action="store_true", help="print the JSON payload instead of the Persian report")
    parser.add_argument("--save", action="store_true", help="record the session in the local SQLite database")
    parser.add_argument("--db", type=Path, default=None, help="database path")
    return parser


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def _payload(fusion, document, views) -> dict:
    """The same shape ``/api/multiview/report`` returns, so the two cannot drift."""
    return {
        "session_id": document.session_id,
        "summary_fa": document.summary_fa,
        "views": {
            view.value: {"state": report.state.value, "state_label_fa": report.state.label_fa}
            for view, report in views.items()
        },
        "metrics": [finding.as_dict() for finding in fusion.findings],
        "counts": dict(fusion.counts),
        "coverage": {
            "evaluated": len(document.assessed),
            "not_evaluated": len(document.not_assessed),
            "total": len(document.metrics),
        },
        "conflicts": [record.as_dict() for record in fusion.conflicts],
        "fused": True,
    }


def _print_report(document) -> None:
    print(document.summary_fa)
    print()
    # A limitation belongs to the metric that carries it; repeating the whole list
    # under a view heading would bury the one capture-level sentence that matters.
    metric_limits = {line for metric in document.metrics for line in metric.limitations_fa}
    for row in document.views:
        print(f"- {row['label_fa']}: {row['state_fa']} — {row['note_fa']}")
        for note in row.get("notes_fa") or ():
            if note not in metric_limits and note != row["note_fa"]:
                print(f"    · {note}")
    print()
    print("شاخص‌های ارزیابی‌شده:")
    if not document.assessed:
        print("  (هیچ شاخصی ارزیابی نشد)")
    for metric in document.assessed:
        print(f"  {metric.metric_id}  {metric.name_fa} = {metric.value_fa} — {metric.view_fa}")
    print()
    print("ارزیابی‌نشده‌ها:")
    for metric in document.not_assessed:
        print(f"  {metric.metric_id}  {metric.name_fa} — {metric.status.label_fa}")
        if metric.why_fa:
            print(f"      {metric.why_fa}")
        for candidate in metric.candidates_fa:
            print(f"      {candidate}")
    if document.conflicts:
        print()
        print("تعارض بین نماها (میانگین گرفته نشد):")
        for conflict in document.conflicts:
            print(f"  {conflict.note_fa}")


def _markdown(document) -> str:
    lines = [
        "# گزارش چندنمایی — خلاصه",
        "",
        document.summary_fa,
        "",
        "| شاخص | وضعیت | مقدار | نما | چرا ارزیابی نشد |",
        "|---|---|---|---|---|",
    ]
    for metric in document.metrics:
        value = metric.value_fa or "—"
        why = metric.why_fa or "—"
        lines.append(
            f"| {metric.name_fa} | {metric.status.label_fa} | {value} | "
            f"{metric.view_fa or '—'} | {why} |"
        )
    if document.conflicts:
        lines += ["", "## تعارض بین نماها (میانگین گرفته نشد)", ""]
        for conflict in document.conflicts:
            lines.append(f"- {conflict.note_fa}")
    lines += ["", "> این گزارش خروجی یک نمونهٔ پژوهشی است و ابزار پزشکی نیست."]
    return "\n".join(lines) + "\n"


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

    evidences = [view_evidence_from_report(report, session_id=SESSION_ID) for report in views.values()]
    fusion = fuse(evidences)
    document = build_unified_report(fusion, views, session_id=SESSION_ID)
    payload = _payload(fusion, document, views)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        _print_report(document)

    if args.out is not None:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "summary.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        (args.out / "summary.md").write_text(_markdown(document), encoding="utf-8")
        (args.out / "report.html").write_text(render_unified_html_fa(document), encoding="utf-8")
        print(f"\nwrote summary.json, summary.md and report.html to {args.out}", file=sys.stderr)

    if args.save or args.db is not None:
        from posture_ai.lab.database import LabRepository

        with LabRepository(args.db) as repository:
            session_id = repository.save_unified_report(fusion, document, views)
            print(f"\nrecorded session {session_id} in {repository.path}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
