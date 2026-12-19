#!/usr/bin/env python3
"""Agreement of the proxies with a reference, per metric.

Input is one row per comparison::

    {"metric": "F01", "measured": 3.4, "reference": 2.9}

The reference is whatever the study protocol says it is — for landmarks, points
placed on the image by a person following that protocol. This tool computes the
bias, the spread, the Bland–Altman limits, MAE and RMSE; it does not decide what
counts as acceptable, and it never enables a metric.

Usage::

    python tools/evaluate_agreement.py pairs.jsonl [--write docs/EVALUATION.md]
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.evaluation import MIN_PAIRS, grouped_agreement  # noqa: E402 - path set above

DEFAULT_REPORT = ROOT / "docs" / "EVALUATION.md"
BEGIN = "<!-- BEGIN:agreement (generated) -->"
END = "<!-- END:agreement -->"


def read_pairs(path: Path) -> list[tuple[str, float, float]]:
    pairs: list[tuple[str, float, float]] = []
    if path.suffix == ".csv":
        with path.open(encoding="utf-8", newline="") as handle:
            for item in csv.DictReader(handle):
                pairs.append((item["metric"], float(item["measured"]), float(item["reference"])))
        return pairs
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        item = json.loads(line)
        pairs.append((item["metric"], float(item["measured"]), float(item["reference"])))
    return pairs


def render(results, *, source: str, minimum: int = MIN_PAIRS) -> str:
    lines = [
        BEGIN,
        "",
        "### توافق با مرجع (خودکار)",
        "",
        f"منبع داده: {source} — این بخش با `tools/evaluate_agreement.py` ساخته شده و "
        "دستی ویرایش نمی‌شود.",
        "",
        f"کف جفت‌مشاهده برای هر حکمی {minimum} است؛ زیر آن فقط `insufficient_n` نوشته می‌شود.",
        "",
        "| شاخص | n | بایاس | بازهٔ اطمینان ۹۵٪ بایاس | انحراف معیار تفاضل | حدود توافق | MAE | RMSE | حکم |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    if not results:
        lines.append("| — | ۰ | — | — | — | — | — | — | `insufficient_n` |")
    for metric, result in results.items():
        lines.append(
            f"| {metric} | {result.n} | {result.bias:+.3f} | "
            f"{result.bias_low:+.3f} – {result.bias_high:+.3f} | {result.sd_diff:.3f} | "
            f"{result.loa_low:+.3f} – {result.loa_high:+.3f} | {result.mae:.3f} | "
            f"{result.rmse:.3f} | `{result.verdict}` |"
        )
    lines += [
        "",
        "بایاس، جهت خطا را نشان می‌دهد و حدود توافق، پهنای خطای معمول بین دو روش را. "
        "هیچ آستانهٔ پذیرشی در این گزارش نیست و هیچ شاخصی با آن فعال نمی‌شود.",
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
    parser.add_argument("pairs", type=Path)
    parser.add_argument("--write", type=Path, default=DEFAULT_REPORT)
    parser.add_argument("--no-write", action="store_true")
    parser.add_argument("--label", default="fixture")
    args = parser.parse_args(argv)

    results = grouped_agreement(read_pairs(args.pairs))
    block = render(results, source=f"ردیف‌های {args.label}")
    if not args.no_write:
        write_report(args.write, block)
        print(f"wrote {args.write}")
    print(block)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
