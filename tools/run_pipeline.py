#!/usr/bin/env python3
"""Run the one path from the terminal: photos -> dossier -> program.

    python tools/run_pipeline.py photos/*.jpg
    python tools/run_pipeline.py photos/*.jpg --person-key p_01 --goal corrective
    python tools/run_pipeline.py a.jpg b.jpg --out ~/posture-ai-outputs/run --save

Any number of photos is accepted (the soft caps in
``configs/lab_capture_policy.json`` apply, and a duplicate is skipped, not
counted). Each photo gets its own analysis, the accepted ones become one person
dossier, and the program is generated from that dossier — no second form and no
separate posture snapshot.

``--landmarks-out DIR`` writes the 33 points with their per-point confidence — again
geometry only, never the image. ``--measurements FILE`` writes the derived numbers only — one JSONL row per photo
and metric, no image and no name — which is what the statistics tools and the
pilot batch consume.

Nothing is written unless ``--out`` is given; nothing is stored unless ``--save``
is given. Exit codes: 0 success, 2 bad arguments, 3 the output path is inside
the repository, 4 the dossier could not be built.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.capture_set import CaptureLimitReached, CaptureSet, load_capture_policy  # noqa: E402
from posture_ai.lab.dossier import DossierError, dossier_from_capture_set  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend, create_pose_engine, export_landmarks  # noqa: E402
from posture_ai.lab.program import (  # noqa: E402
    render_program_html_fa,
    render_program_markdown_fa,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab — photos to dossier to program")
    parser.add_argument("photos", nargs="+", help="one or more still photos")
    parser.add_argument("--person-key", default="p_cli", help="anonymous key for this person")
    parser.add_argument("--name", default="", help="local display name (never exported)")
    parser.add_argument("--age-band", default="adult_18_39")
    parser.add_argument("--height-cm", type=float, default=None)
    parser.add_argument("--weight-kg", type=float, default=None)
    # The vocabulary comes from the policy, never from a second hard-coded list:
    # a goal that the form cannot offer must not be reachable from the CLI either.
    from posture_ai.lab.program.contracts import Equipment, Goal

    parser.add_argument(
        "--goal",
        default="health",
        choices=tuple(item.value for item in Goal),
    )
    parser.add_argument("--experience", default="beginner", choices=("beginner", "intermediate", "advanced"))
    parser.add_argument("--days", type=int, default=3, choices=(2, 3, 4, 5, 6))
    parser.add_argument("--minutes", type=int, default=45)
    parser.add_argument(
        "--equipment", default="bodyweight", choices=tuple(item.value for item in Equipment)
    )
    parser.add_argument("--red-flag", action="append", default=[], help="reported red flag (repeatable)")
    parser.add_argument("--reported", action="append", default=[], help="reported lab finding (repeatable)")
    parser.add_argument("--out", default="", help="output directory (outside the repository)")
    parser.add_argument(
        "--weeks",
        type=int,
        default=4,
        choices=(1, 2, 3, 4, 6, 8),
        help="length of the cycle (the last week is always a deload)",
    )
    parser.add_argument("--json", action="store_true", help="print the program JSON to stdout")
    parser.add_argument("--save", action="store_true", help="store the dossier and program in SQLite")
    parser.add_argument("--db", default="", help="SQLite path for --save (default: data/lab/posture_lab.sqlite)")
    parser.add_argument("--no-vision", action="store_true", help="skip the optional vision pass")
    parser.add_argument(
        "--landmarks-out",
        default="",
        help="write one landmark JSON per photo (33 points with confidence, no image)",
    )
    parser.add_argument(
        "--measurements",
        default="",
        help="write one JSONL row per photo and metric (numbers only, no image)",
    )
    parser.add_argument(
        "--landmarks",
        default="",
        help="replay a JSON landmark file instead of running pose estimation (tests, re-render)",
    )
    return parser


def _guard_out(path: Path) -> Path:
    resolved = path.expanduser().resolve()
    if ROOT in resolved.parents or resolved == ROOT:
        raise SystemExit(3)
    return resolved


MEASUREMENT_LOG_SCHEMA = 1


def write_measurements(target: Path, capture_set: CaptureSet, path_by_hash: dict[str, str]) -> int:
    """Write the derived numbers: one row per photo and metric.

    The row carries the metric id, the status and the value when it is valid —
    never a substituted zero, and never the image. ``photo`` is the path as it was
    given on the command line, so a caller can join the rows back to its own
    session/repeat inventory without guessing.
    """
    target.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with target.open("w", encoding="utf-8") as handle:
        for entry in capture_set.entries:
            photo = path_by_hash.get(entry.sha256, "")
            if entry.report is None or not photo:
                continue
            for item in entry.report.measurements:
                handle.write(
                    json.dumps(
                        {
                            "schema": MEASUREMENT_LOG_SCHEMA,
                            "photo": photo,
                            "capture_id": entry.capture_id,
                            "view": entry.view,
                            "state": entry.state,
                            "quality": entry.quality_status,
                            "metric": item.measurement_id,
                            "status": item.status.value,
                            "value": item.value,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
                count += 1
    return count


def write_landmarks(target: Path, capture_set: CaptureSet, path_by_hash: dict[str, str]) -> int:
    """Write the 33 points and their confidence, one file per photo.

    This is the artifact a confidence audit needs: the per-point ``visibility``/
    ``presence`` of the pose model, plus which capture and view they came from.
    It carries no image, no name and no claim — a missing point stays missing.
    """
    target.mkdir(parents=True, exist_ok=True)
    count = 0
    for entry in capture_set.entries:
        photo = path_by_hash.get(entry.sha256, "")
        pose = entry.report.pose if entry.report is not None else None
        if not photo or pose is None or not pose.available or pose.landmarks is None:
            continue
        payload = {
            "photo": photo,
            "capture_id": entry.capture_id,
            "view": entry.view,
            "state": entry.state,
            "quality": entry.quality_status,
            "landmarks": export_landmarks(pose.landmarks),
        }
        (target / f"{entry.capture_id}.landmarks.json").write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        count += 1
    return count


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    capture_set = CaptureSet(policy=load_capture_policy())
    skipped: list[str] = []
    path_by_hash: dict[str, str] = {}
    for photo in args.photos:
        path = Path(photo).expanduser()
        if not path.is_file():
            print(f"[skip] not a file: {path.name}", file=sys.stderr)
            skipped.append(path.name)
            continue
        try:
            entry, warnings = capture_set.add(path.read_bytes())
        except CaptureLimitReached as exc:
            print(f"[cap] {exc}", file=sys.stderr)
            break
        path_by_hash[entry.sha256] = str(path)
        for warning in warnings:
            print(f"[warn] {path.name}: {warning}", file=sys.stderr)
        print(f"[add] {path.name} -> {entry.capture_id}")

    if not capture_set.entries:
        print("no readable photo was added", file=sys.stderr)
        return 2

    backend = JsonLandmarkBackend(args.landmarks) if args.landmarks else create_pose_engine()
    summary = capture_set.analyze(pose_backend=backend, vision_factory=None)
    for row in summary["captures"]:
        print(f"[analyse] {row['capture_id']} view={row['view']} state={row['state']}")
        for message in row["messages_fa"]:
            print(f"          · {message}")
    if summary["views_missing"]:
        print(f"[views] still missing: {', '.join(summary['views_missing'])}")
    if args.measurements:
        rows = write_measurements(Path(args.measurements).expanduser(), capture_set, path_by_hash)
        print(f"[measurements] {rows} rows -> {args.measurements}")
    if args.landmarks_out:
        files = write_landmarks(Path(args.landmarks_out).expanduser(), capture_set, path_by_hash)
        print(f"[landmarks] {files} files -> {args.landmarks_out}")

    try:
        dossier = dossier_from_capture_set(
            capture_set,
            person={
                "person_key": args.person_key,
                "name": args.name,
                "age_band": args.age_band,
                "height_cm": args.height_cm,
                "weight_kg": args.weight_kg,
            },
            goals={
                "goal": args.goal,
                "experience": args.experience,
                "days_per_week": args.days,
                "session_minutes": args.minutes,
                "equipment": args.equipment,
                "include_posture_emphasis": True,
            },
            safety={"red_flags": args.red_flag},
            context={"lab_reported": args.reported},
        )
    except DossierError as exc:
        print(f"dossier_error: {exc}", file=sys.stderr)
        return 4

    # Every delivery goes through the one coaching authority: safety, strategy,
    # validation, continuity and the explanation sheet, in that order.
    from posture_ai.lab.coach import plan_program

    repository = None
    db_path = ""
    if args.save:
        from posture_ai.lab.database import LabRepository

        db_path = args.db or str(ROOT / "data" / "lab" / "posture_lab.sqlite")
        repository = LabRepository(db_path)
    try:
        result = plan_program(
            dossier,
            weeks=args.weeks,
            repository=repository,
            persist=bool(repository),
        )
    finally:
        if repository is not None:
            repository.close()
    program = result.program
    print(f"[dossier] id={dossier.dossier_id} sha256={dossier.content_sha256()[:16]}…")
    print(f"[coach] decision={result.decision_id} goal={result.goal} strategy={result.brief.strategy.goal}")
    print(f"[program] id={program.program_id} status={program.status.value} days={len(program.days)}")
    if result.cycle is not None:
        print(
            f"[cycle] id={result.cycle.cycle_id} weeks={len(result.cycle.weeks)} "
            f"sets={list(result.cycle.weekly_sets)} deload={result.cycle.deload.total_weekly_sets}"
        )
    print(f"[validate] ok={result.validation.ok} warnings={len(result.validation.warnings)}")
    if result.continuity.goal_changed:
        print(f"[history] goal changed from {result.continuity.previous_goal} — profile kept")
    if db_path:
        print(f"[saved] {db_path}")

    if args.out:
        out_dir = _guard_out(Path(args.out))
        out_dir.mkdir(parents=True, exist_ok=True)
        markdown = result.explanation.attach_markdown(render_program_markdown_fa(program))
        (out_dir / "dossier.json").write_text(
            json.dumps(dossier.for_export(), ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
        )
        (out_dir / "program.json").write_text(
            json.dumps(program.as_dict(), ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
        )
        (out_dir / "program.md").write_text(markdown, encoding="utf-8")
        (out_dir / "explanation.md").write_text(result.explanation.markdown_fa(), encoding="utf-8")
        (out_dir / "coach.json").write_text(
            json.dumps(result.as_dict(), ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8"
        )
        (out_dir / "program.html").write_text(
            result.explanation.attach_html(render_program_html_fa(program)), encoding="utf-8"
        )
        (out_dir / "analysis.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        if result.cycle is not None:
            # One document for the whole cycle: week 1 carries the sheet, every
            # later week carries its own label and note.
            parts = []
            for week in result.cycle.weeks:
                body = render_program_markdown_fa(week)
                if week.week_index == 1:
                    body = result.explanation.attach_markdown(body)
                parts.append(body)
            (out_dir / "cycle.md").write_text(
                "\n\n---\n\n".join(parts), encoding="utf-8"
            )
            (out_dir / "cycle.json").write_text(
                json.dumps(
                    {
                        "cycle": result.cycle.as_dict(),
                        "notes_fa": list(result.cycle.notes_fa),
                        "weeks": [week.as_dict() for week in result.cycle.weeks],
                    },
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                ),
                encoding="utf-8",
            )
        print(f"[out] {out_dir}")

    if args.json:
        print(json.dumps(program.as_dict(), ensure_ascii=False, indent=2))
    elif not args.out:
        print()
        print(render_program_markdown_fa(program))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
