#!/usr/bin/env python3
"""Batch the pilot: one folder per person → dossier, program, and one rows file.

    python tools/pilot_batch.py --root ~/pilot-2026
    python tools/pilot_batch.py --root ~/pilot-2026 --weeks 4 --no-save
    python tools/pilot_batch.py --root ~/pilot-2026 --dry-run

Layout it expects (see ``docs/PILOT_PROTOCOL_FA.md``)::

    <root>/meta/p01.json          {"person_key": "p01", "consent": true, ...}
    <root>/raw/p01/s1/*.jpg       one folder per session, two photos in each
    <root>/raw/p01/s2/*.jpg

What it writes, all under ``<root>`` and never inside the repository::

    out/p01/…                     dossier.json, program.md, cycle.md, measurements.jsonl,
                                  landmarks/ (33 points with confidence, no image)
    derived/rows.jsonl            {session, metric, repeat, value, …} — numbers only
    derived/landmarks.jsonl       the same points, tagged with person/session/repeat
    derived/not_assessable.jsonl  every metric that had no value, with its status
    summary.json                  one row per person, plus the skipped list
    skipped.jsonl                 people that were refused, and the reason

The consent rule is enforced here, in code: a person whose metadata does not say
``"consent": true`` is never processed and never counted. Nothing in this tool
uploads anything; the only file worth moving to another machine is
``derived/rows.jsonl``.

Exit codes: 0 success, 2 bad layout or arguments, 3 the root is inside the
repository, 4 nothing was processed.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_pipeline  # noqa: E402 - the one pipeline, called per person

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
PERSON_KEY_RE = re.compile(r"^[a-z0-9_]{1,32}$")


class PersonError(Exception):
    """A person that cannot be processed, with a stable machine reason."""

    def __init__(self, reason: str, message_fa: str) -> None:
        super().__init__(message_fa)
        self.reason = reason
        self.message_fa = message_fa


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab — pilot batch (per-person folders)")
    parser.add_argument("--root", required=True, help="pilot root; everything is written here")
    parser.add_argument("--goal", default="corrective")
    parser.add_argument("--days", type=int, default=3, choices=(2, 3, 4, 5, 6))
    parser.add_argument("--weeks", type=int, default=4, choices=(1, 2, 3, 4, 6, 8))
    parser.add_argument("--db", default="", help="SQLite path (default: <root>/lab.sqlite)")
    parser.add_argument("--no-save", action="store_true", help="do not write to SQLite")
    parser.add_argument("--landmarks", default="", help="replay a landmark JSON instead of pose estimation")
    parser.add_argument("--dry-run", action="store_true", help="list the inventory, run nothing")
    return parser


def guard_root(path: Path) -> Path:
    """Refuse a pilot root inside the repository: images and dossiers never go to Git."""
    resolved = path.expanduser().resolve()
    if resolved == ROOT or ROOT in resolved.parents:
        raise SystemExit(3)
    return resolved


def read_meta(path: Path, folder_key: str) -> dict:
    """Load one person's metadata and enforce the two rules that cannot be waived."""
    if not path.is_file():
        raise PersonError("meta_missing", "متادیتای این نفر نیست؛ بدون آن هیچ عکسی پردازش نمی‌شود.")
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise PersonError("meta_invalid_json", f"متادیتا خوانا نیست: {exc}") from exc
    if not isinstance(meta, dict):
        raise PersonError("meta_not_object", "متادیتا باید یک شیء JSON باشد.")
    if meta.get("consent") is not True:
        raise PersonError("no_consent", "رضایت ثبت‌شده نیست؛ این نفر پردازش نمی‌شود.")
    person_key = str(meta.get("person_key", "")).strip()
    if not PERSON_KEY_RE.match(person_key):
        raise PersonError(
            "bad_person_key", "کلید شخص باید فقط حروف کوچک لاتین، رقم و زیرخط باشد (۱ تا ۳۲ نویسه)."
        )
    if person_key != folder_key:
        raise PersonError("person_key_mismatch", "کلید شخص با نام پوشه یکی نیست.")
    return meta


def sessions_of(person_dir: Path) -> list[tuple[str, list[Path]]]:
    """Every session folder with its photos, in a stable order."""
    sessions: list[tuple[str, list[Path]]] = []
    for session_dir in sorted(item for item in person_dir.iterdir() if item.is_dir()):
        photos = sorted(
            photo for photo in session_dir.iterdir() if photo.is_file() and photo.suffix.lower() in PHOTO_SUFFIXES
        )
        sessions.append((session_dir.name, photos))
    return sessions


def inventory(root: Path) -> list[dict]:
    """Every person folder under ``raw/``, with the metadata path that must exist."""
    raw = root / "raw"
    people: list[dict] = []
    if not raw.is_dir():
        return people
    for person_dir in sorted(item for item in raw.iterdir() if item.is_dir()):
        people.append(
            {
                "person_key": person_dir.name,
                "dir": person_dir,
                "meta": root / "meta" / f"{person_dir.name}.json",
                "sessions": sessions_of(person_dir),
            }
        )
    return people


def _rows_from_measurements(
    source: Path, person_key: str, places: dict[str, tuple[str, int]]
) -> tuple[list[dict], list[dict]]:
    """Split one person's measurements into scored rows and explicit non-values."""
    rows: list[dict] = []
    missing: list[dict] = []
    if not source.is_file():
        return rows, missing
    for line in source.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        place = places.get(str(item.get("photo", "")))
        if place is None:
            continue
        session, repeat = place
        row = {
            "session": f"{person_key}_{session}",
            "metric": str(item.get("metric", "")),
            "repeat": repeat,
            "value": item.get("value"),
            "person": person_key,
            "view": str(item.get("view", "")),
            "quality": str(item.get("quality", "")),
        }
        if item.get("status") == "valid" and isinstance(item.get("value"), (int, float)):
            rows.append(row)
        else:
            row["status"] = str(item.get("status", ""))
            missing.append(row)
    return rows, missing


def _points_from_export(
    folder: Path, person_key: str, places: dict[str, tuple[str, int]]
) -> list[dict]:
    """Flatten the per-photo landmark export into one line per photo."""
    points: list[dict] = []
    if not folder.is_dir():
        return points
    for path in sorted(folder.glob("*.landmarks.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        place = places.get(str(payload.get("photo", "")))
        if place is None:
            continue
        session, repeat = place
        landmarks = payload.get("landmarks") or {}
        points.append(
            {
                "person": person_key,
                "session": f"{person_key}_{session}",
                "repeat": repeat,
                "view": str(payload.get("view", "")),
                "quality": str(payload.get("quality", "")),
                "width": int(landmarks.get("width", 0) or 0),
                "height": int(landmarks.get("height", 0) or 0),
                "points": list(landmarks.get("landmarks") or []),
            }
        )
    points.sort(key=lambda item: (item["session"], item["repeat"]))
    return points


def run_person(person: dict, args: argparse.Namespace, *, root: Path, db: str) -> dict:
    """Run the one pipeline for one person and return what happened, or a refusal."""
    person_key = str(person["person_key"])
    try:
        meta = read_meta(person["meta"], person_key)
    except PersonError as exc:
        return {"person_key": person_key, "status": exc.reason, "message_fa": exc.message_fa}

    sessions: list[tuple[str, list[Path]]] = person["sessions"]
    photos = [photo for _, items in sessions for photo in items]
    if not photos:
        return {"person_key": person_key, "status": "no_photos", "message_fa": "هیچ عکسی در پوشه‌های جلسه پیدا نشد."}

    out_dir = root / "out" / person_key
    out_dir.mkdir(parents=True, exist_ok=True)
    measurements = out_dir / "measurements.jsonl"
    landmark_dir = out_dir / "landmarks"
    argv = [str(photo.resolve()) for photo in photos] + [
        "--person-key",
        person_key,
        "--goal",
        args.goal,
        "--days",
        str(args.days),
        "--weeks",
        str(args.weeks),
        "--out",
        str(out_dir),
        "--measurements",
        str(measurements),
        "--landmarks-out",
        str(landmark_dir),
    ]
    if not args.no_save:
        argv += ["--save", "--db", db]
    if args.landmarks:
        argv += ["--landmarks", args.landmarks]

    with (out_dir / "pipeline.log").open("w", encoding="utf-8") as log:
        with contextlib.redirect_stdout(log), contextlib.redirect_stderr(log):
            code = run_pipeline.main(argv)
    if code != 0:
        return {
            "person_key": person_key,
            "status": f"pipeline_failed_{code}",
            "message_fa": "خط لولهٔ این نفر کامل نشد؛ جزئیات در pipeline.log است.",
        }

    places: dict[str, tuple[str, int]] = {}
    for session_name, items in sessions:
        for index, photo in enumerate(items, start=1):
            places[str(photo.resolve())] = (session_name, index)
    rows, missing = _rows_from_measurements(measurements, person_key, places)
    points = _points_from_export(landmark_dir, person_key, places)

    return {
        "person_key": person_key,
        "status": "ok",
        "sessions": len(sessions),
        "single_photo_sessions": [name for name, items in sessions if len(items) < 2],
        "photos": len(photos),
        "rows": len(rows),
        "not_assessable": len(missing),
        "landmark_files": len(points),
        "age_band": str(meta.get("age_band", "")),
        "_rows": rows,
        "_missing": missing,
        "_points": points,
    }


def _write_jsonl(target: Path, items: list[dict]) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8") as handle:
        for item in items:
            handle.write(json.dumps(item, ensure_ascii=False) + "\n")


def _print_table(summaries: list[dict]) -> None:
    print(f"{'نفر':<12}{'جلسه':>6}{'عکس':>6}{'ردیف':>7}{'بی‌مقدار':>10}  وضعیت")
    for item in summaries:
        print(
            f"{item['person_key']:<12}{item.get('sessions', 0):>6}{item.get('photos', 0):>6}"
            f"{item.get('rows', 0):>7}{item.get('not_assessable', 0):>10}  {item['status']}"
        )


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    root = guard_root(Path(args.root))
    db = args.db or str(root / "lab.sqlite")

    people = inventory(root)
    if not people:
        print(f"no person folder under {root / 'raw'}", file=sys.stderr)
        return 2

    if args.dry_run:
        for person in people:
            counts = ", ".join(f"{name}:{len(items)}" for name, items in person["sessions"])
            print(f"[inventory] {person['person_key']}  {counts or 'بدون جلسه'}")
        print(f"[inventory] {len(people)} نفر · هیچ‌چیز اجرا نشد")
        return 0

    summaries: list[dict] = []
    all_rows: list[dict] = []
    all_missing: list[dict] = []
    all_points: list[dict] = []
    for person in people:
        summary = run_person(person, args, root=root, db=db)
        summaries.append(summary)
        all_rows.extend(summary.pop("_rows", []))
        all_missing.extend(summary.pop("_missing", []))
        all_points.extend(summary.pop("_points", []))
        if summary["status"] == "ok":
            print(f"[ok] {summary['person_key']}: {summary['sessions']} جلسه، {summary['rows']} ردیف")
        else:
            print(f"[skip] {summary['person_key']}: {summary['status']}", file=sys.stderr)

    all_rows.sort(key=lambda item: (item["person"], item["session"], item["metric"], item["repeat"]))
    all_missing.sort(key=lambda item: (item["person"], item["session"], item["metric"], item["repeat"]))
    derived = root / "derived"
    all_points.sort(key=lambda item: (item["person"], item["session"], item["repeat"]))
    _write_jsonl(derived / "rows.jsonl", all_rows)
    _write_jsonl(derived / "not_assessable.jsonl", all_missing)
    _write_jsonl(derived / "landmarks.jsonl", all_points)
    refused = [item for item in summaries if item["status"] != "ok"]
    _write_jsonl(root / "skipped.jsonl", refused)

    (root / "summary.json").write_text(
        json.dumps(
            {
                "people": summaries,
                "skipped": len(refused),
                "rows": len(all_rows),
                "not_assessable": len(all_missing),
                "landmark_photos": len(all_points),
                "next": (
                    "python tools/evaluate_repeatability.py derived/rows.jsonl --write report.md && "
                    "python tools/landmark_audit.py derived/landmarks.jsonl --write landmark_audit.md"
                ),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    _print_table(summaries)
    processed = len(summaries) - len(refused)
    print(f"[derived] {derived / 'rows.jsonl'} — {len(all_rows)} ردیف")
    print(f"[derived] {derived / 'landmarks.jsonl'} — {len(all_points)} عکس با نقاط بدن")
    if processed == 0:
        print("هیچ نفری پردازش نشد؛ skipped.jsonl را ببین.", file=sys.stderr)
        return 4
    print(f"[batch] {processed} نفر از {len(summaries)} نفر پردازش شد")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
