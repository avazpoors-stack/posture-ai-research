#!/usr/bin/env python3
"""Confidence audit of the 33 body points across a pilot's captures.

    python tools/landmark_audit.py ~/pilot-2026/derived/landmarks.jsonl
    python tools/landmark_audit.py landmarks.jsonl --write landmark_audit.md

Input is the file ``tools/pilot_batch.py`` writes: one JSON line per photo, each
carrying the exported landmarks with per-point ``visibility`` and ``presence``.
No image is read, nothing is uploaded, and nothing here trains anything.

For every one of the 33 BlazePose points it reports:

* **detection** — share of photos where the point came back at or above the
  visibility floor (a point that is absent from the export counts as missed);
* **median visibility** — the model's own confidence, when the point was there;
* **jitter** — mean pixel distance between repeated photos of the same session,
  which is the part of the variation that a program would see as noise.

The verdict follows the same rule as ``docs/EVALUATION.md``: below 30 sessions
there is no verdict, only ``insufficient_n``. Above it the report is descriptive.

Usage note for Colab: only this JSONL file needs to go there. It is geometry, not
a photograph.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.pose_engine import BLAZEPOSE_NAMES  # noqa: E402

#: Same floor as the repeatability report: no verdict below this many sessions.
MIN_SESSIONS = 30
#: A point is "detected" in a photo when the model is at least this sure.
DEFAULT_MIN_VISIBILITY = 0.5
#: A point is called reliable only when it is both present and steady.
RELIABLE_DETECTION = 0.95
RELIABLE_JITTER_PX = 12.0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Posture AI lab — 33-point confidence audit")
    parser.add_argument("landmarks", help="derived/landmarks.jsonl from pilot_batch")
    parser.add_argument("--write", default="", help="write the Persian markdown report here")
    parser.add_argument("--json", default="", help="write the audit as JSON here")
    parser.add_argument("--min-visibility", type=float, default=DEFAULT_MIN_VISIBILITY)
    return parser


def read_photos(path: Path) -> list[dict]:
    photos: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            photos.append(json.loads(line))
    return photos


def _point_of(photo: dict, name: str) -> dict | None:
    for item in photo.get("points") or []:
        if item.get("name") == name:
            return item
    return None


def _distance_px(first: dict, second: dict, width: float, height: float) -> float:
    return math.hypot((first["x"] - second["x"]) * width, (first["y"] - second["y"]) * height)


def _jitter(items: list[tuple[dict, dict]]) -> float:
    distances: list[float] = []
    for index, (point, photo) in enumerate(items):
        width = float(photo.get("width") or 0)
        height = float(photo.get("height") or 0)
        if not width or not height:
            continue
        for other, _ in items[index + 1 :]:
            distances.append(_distance_px(point, other, width, height))
    return statistics.fmean(distances) if distances else 0.0


def audit(photos: list[dict], *, min_visibility: float = DEFAULT_MIN_VISIBILITY) -> dict:
    """Per-point detection, confidence and jitter, plus the honest verdict."""
    sessions = sorted({str(photo.get("session", "")) for photo in photos})
    rows: list[dict] = []
    for name in BLAZEPOSE_NAMES:
        seen: list[float] = []
        visible: list[float] = []
        per_session: dict[str, list[tuple[dict, dict]]] = {}
        for photo in photos:
            point = _point_of(photo, name)
            if point is None:
                continue
            confidence = float(point.get("visibility", 0.0) or 0.0)
            seen.append(confidence)
            if confidence >= min_visibility:
                visible.append(confidence)
                per_session.setdefault(str(photo.get("session", "")), []).append((point, photo))
        jitters = [
            _jitter(items) for items in per_session.values() if len(items) >= 2
        ]
        rows.append(
            {
                "name": name,
                "in_export": len(seen),
                "detection": (len(visible) / len(photos)) if photos else 0.0,
                "median_visibility": statistics.median(visible) if visible else None,
                "jitter_px": statistics.median(jitters) if jitters else None,
                "sessions": len(per_session),
            }
        )
    reliable = [
        row["name"]
        for row in rows
        if row["detection"] >= RELIABLE_DETECTION
        and (row["jitter_px"] is None or row["jitter_px"] <= RELIABLE_JITTER_PX)
    ]
    return {
        "photos": len(photos),
        "sessions": len(sessions),
        "min_visibility": min_visibility,
        "verdict": "insufficient_n" if len(sessions) < MIN_SESSIONS else "descriptive_only",
        "min_sessions": MIN_SESSIONS,
        "reliable_points": reliable,
        "points": rows,
    }


def render_markdown(result: dict) -> str:
    lines = [
        "# اطمینان ۳۳ نقطهٔ بدن",
        "",
        f"- عکس‌ها: {result['photos']} · جلسه‌ها: {result['sessions']} · آستانهٔ دیده‌شدن: "
        f"{result['min_visibility']}",
        f"- حکم: `{result['verdict']}` (کف حکم {result['min_sessions']} جلسه)",
        "",
        "| نقطه | در خروجی | دیده‌شدن | میانهٔ اطمینان | نوسان (px) | جلسه‌ها |",
        "|---|---|---|---|---|---|",
    ]
    ordered = sorted(
        result["points"],
        key=lambda row: (row["detection"], -(row["jitter_px"] or 0.0), row["name"]),
    )
    for row in ordered:
        visibility = "—" if row["median_visibility"] is None else f"{row['median_visibility']:.3f}"
        jitter = "—" if row["jitter_px"] is None else f"{row['jitter_px']:.1f}"
        lines.append(
            f"| {row['name']} | {row['in_export']} | {row['detection']:.2f} | {visibility} | "
            f"{jitter} | {row['sessions']} |"
        )
    lines += [
        "",
        "## نقاط قابل اتکا در این مجموعه",
        "",
        ("، ".join(result["reliable_points"]) if result["reliable_points"] else "هیچ نقطه‌ای"),
        "",
        "معیار: دیده‌شدن ≥ ۰٫۹۵ و نوسان ≤ ۱۲ پیکسل. نقطه‌ای که در جدول «۰٫۰۰» دارد در",
        "خروجی نبوده است، نه اینکه مقدار صفر گرفته باشد.",
        "",
        f"این گزارش **{result['verdict']}** است: هیچ شاخصی را فعال نمی‌کند و جای پروتکل",
        "منتشرشده را نمی‌گیرد.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    source = Path(args.landmarks).expanduser()
    photos = read_photos(source)
    if not photos:
        print("no photo in the landmark file", file=sys.stderr)
        return 2
    result = audit(photos, min_visibility=args.min_visibility)
    print(render_markdown(result))
    if args.write:
        Path(args.write).expanduser().write_text(render_markdown(result), encoding="utf-8")
        print(f"[report] {args.write}")
    if args.json:
        Path(args.json).expanduser().write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"[json] {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
