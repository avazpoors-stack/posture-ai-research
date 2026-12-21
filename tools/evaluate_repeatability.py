#!/usr/bin/env python3
"""Repeatability of the display proxies (F01, F02, L01, L02).

Input is long-form rows — one row per photo per metric::

    {"session": "s01", "metric": "F01", "repeat": 1, "value": 3.4}

Read from JSON Lines (``.jsonl``) or comma-separated (``.csv``) files. The rows
are produced by photographing one person twice in one session; this tool only
does the arithmetic and writes the report. It never invents a value, never
collects data and never edits the registry.

Verdicts are the two the library allows: ``insufficient_n`` under 30 pairs, and
``descriptive_only`` above it. Neither one enables a feature.

Usage::

    python tools/evaluate_repeatability.py rows.jsonl [--write docs/EVALUATION.md]
    python tools/evaluate_repeatability.py --images DIR --pairs DIR/pairs.json
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.evaluation import (  # noqa: E402 - path set above
    MIN_PAIRS,
    grouped_repeatability,
)

DEFAULT_REPORT = ROOT / "docs" / "EVALUATION.md"
BEGIN = "<!-- BEGIN:repeatability (generated) -->"
END = "<!-- END:repeatability -->"


def read_rows(path: Path) -> list[tuple[str, str, int, float]]:
    """Read the four fields this tool needs, from JSONL or CSV."""
    rows: list[tuple[str, str, int, float]] = []
    if path.suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as handle:
            for item in csv.DictReader(handle):
                rows.append((item["session"], item["metric"], int(item["repeat"]), float(item["value"])))
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = json.loads(line)
        rows.append((item["session"], item["metric"], int(item["repeat"]), float(item["value"])))
    return rows


def rows_from_images(image_dir: Path, manifest: Path, *, view: str = "front") -> list[tuple[str, str, int, float]]:
    """Analyse the photos named in a manifest and read the metrics off the report.

    The manifest is a JSON object ``{"pair_id": ["a.jpg", "b.jpg"], ...}``. Every
    photo goes through the same pipeline the app uses, so the number here is the
    number a person would see. If no pose engine is installed the tool stops with
    exit code 2 instead of writing an empty table that could be mistaken for a
    result.
    """
    from posture_ai.lab.pose_engine import create_pose_engine

    try:
        engine = create_pose_engine()
    except Exception as exc:  # pragma: no cover - depends on the local runtime
        print(
            "موتور نقاط بدن در دسترس نیست؛ بدون آن هیچ عددی ساخته نمی‌شود. "
            f"({type(exc).__name__})",
            file=sys.stderr,
        )
        raise SystemExit(2) from exc

    from posture_ai.lab.assessment_engine import analyze_image
    from posture_ai.lab.report_generator import report_to_dict

    manifest_map = json.loads(manifest.read_text(encoding="utf-8"))
    rows: list[tuple[str, str, int, float]] = []
    for pair_id, names in sorted(manifest_map.items()):
        for index, name in enumerate(names, start=1):
            image_bytes = (image_dir / name).read_bytes()
            report = analyze_image(image_bytes, pose_backend=engine, use_vision=False, use_silhouette=False)
            for item in report_to_dict(report)["measurements"]:
                if item["status"] == "valid" and item["value"] is not None:
                    rows.append((f"{pair_id}:{view}", str(item["id"]), index, float(item["value"])))
    return rows


def render(results, *, source: str, minimum: int = MIN_PAIRS) -> str:
    lines = [
        BEGIN,
        "",
        "### تکرارپذیری (خودکار)",
        "",
        f"منبع داده: {source} — این بخش با `tools/evaluate_repeatability.py` ساخته شده و "
        "دستی ویرایش نمی‌شود.",
        "",
        f"کف جفت‌مشاهده برای هر حکمی {minimum} است؛ زیر آن فقط `insufficient_n` نوشته می‌شود.",
        "",
        "| شاخص | n | ICC(2,1) | بازهٔ اطمینان ۹۵٪ | SEM | MDC95 | حکم |",
        "|---|---|---|---|---|---|---|",
    ]
    if not results:
        lines.append("| — | ۰ | — | — | — | — | `insufficient_n` |")
    for metric, result in results.items():
        lines.append(
            f"| {metric} | {result.n} | {result.icc:.3f} | "
            f"{result.icc_low:.3f} – {result.icc_high:.3f} | {result.sem:.3f} | "
            f"{result.mdc95:.3f} | `{result.verdict}` |"
        )
    lines += [
        "",
        "این اعداد **توصیفی**‌اند: هیچ آستانه‌ای از آن‌ها ساخته نشده، هیچ شاخصی را فعال "
        "نمی‌کنند و جای پروتکل منتشرشده را نمی‌گیرند.",
        "",
        END,
    ]
    return "\n".join(lines)


def write_report(path: Path, block: str) -> None:
    text = path.read_text(encoding="utf-8") if path.exists() else "# ارزیابی اندازه‌گیری\n"
    if BEGIN in text and END in text:
        before = text[: text.index(BEGIN)]
        after = text[text.index(END) + len(END) :]
        text = before + block + after
    else:
        text = text.rstrip() + "\n\n" + block + "\n"
    path.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rows", type=Path, nargs="?", help="JSONL or CSV rows")
    parser.add_argument("--images", type=Path, help="directory holding the paired photos")
    parser.add_argument("--pairs", type=Path, help="manifest of pairs for --images")
    parser.add_argument("--write", type=Path, default=DEFAULT_REPORT, help="report file to update")
    parser.add_argument("--no-write", action="store_true", help="print only")
    parser.add_argument("--label", default="fixture", help="how the data source is named in the report")
    args = parser.parse_args(argv)

    if args.images:
        if not args.pairs:
            parser.error("--images needs --pairs")
        rows = rows_from_images(args.images, args.pairs)
        source = f"عکس‌های {args.label}"
    elif args.rows:
        rows = read_rows(args.rows)
        source = f"ردیف‌های {args.label}"
    else:
        parser.error("give a rows file, or --images with --pairs")

    results = grouped_repeatability(rows)
    block = render(results, source=source)
    if not args.no_write:
        write_report(args.write, block)
        print(f"wrote {args.write}")
    print(block)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
