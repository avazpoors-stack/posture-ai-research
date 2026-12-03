#!/usr/bin/env python3
"""How much evidence do we actually have? Uncertainty layer for the geometry report.

`compare_landmark_geometry.py` answers "what is the difference per sample".
This tool answers the question that must come next, before any threshold is
discussed: **is the number of comparable pairs enough to estimate the typical
difference, and how many more pairs would be needed?**

Method (descriptive only):

* per metric, collect the absolute deltas that exist — nothing is imputed and
  no missing value is replaced by zero;
* percentile bootstrap of the **median** with a fixed seed (deterministic);
* a sample-size estimate from the usual ``half_width ∝ 1/sqrt(n)`` relation,
  reported as *indicative*, not as a power calculation;
* explicit verdict ``insufficient_n`` below 30 pairs, so a five-pair table can
  never be presented as an estimate.

No threshold is tuned here and no clinical claim is made.

    python tools/geometry_uncertainty.py \
        --input /tmp/geometry_agreement/geometry_agreement.json \
        --out /tmp/geometry_agreement/uncertainty.json
"""
from __future__ import annotations

import argparse
import json
import math
import random
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

ROOT = Path(__file__).resolve().parents[1]
TOOL_VERSION = "geometry-uncertainty/1.0"
ANGLE_METRICS = ("F01", "F02", "L02")
RATIO_METRICS = ("F03", "L01")
METRICS = ANGLE_METRICS + RATIO_METRICS
MIN_PAIRS_FOR_ESTIMATE = 30
DEFAULT_TOLERANCE_DEG = 2.0
DEFAULT_TOLERANCE_RATIO = 0.05
BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 20261201
DISCLAIMER_FA = (
    "این اعداد عدم‌قطعیت توافق هندسه را نشان می‌دهند، نه اعتبار وضعیت بدن؛ "
    "پراکسی غیرتشخیصی و بدون ادعای بالینی."
)


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
def load_report(path: Path) -> dict:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if "samples" not in payload:
        raise ValueError(f"{path}: not a geometry agreement report")
    return payload


def usable_sample(sample: dict) -> bool:
    """Only matched extractions count; a known-different person is not a pair.

    The comparison tool already excludes person mismatches from its own summary,
    so including them here would inflate the pair count and hide a known defect.
    """
    if sample.get("extraction_status") not in (None, "ok"):
        return False
    return sample.get("person_match") in (None, "matched")


def extract_deltas(report: dict) -> dict[str, list[float]]:
    """Absolute deltas per metric, skipping pairs where the metric is unknown."""
    values: dict[str, list[float]] = {metric: [] for metric in METRICS}
    for sample in report.get("samples", []):
        if not usable_sample(sample):
            continue
        metrics = sample.get("metrics") or {}
        for metric in METRICS:
            entry = metrics.get(metric) or {}
            delta = entry.get("abs_delta")
            if delta is None:
                continue
            values[metric].append(float(delta))
    return values


def excluded_samples(report: dict) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sample in report.get("samples", []):
        if usable_sample(sample):
            continue
        reason = sample.get("person_match") if sample.get("person_match") not in (None, "matched") else sample.get("extraction_status")
        key = f"excluded_{reason or 'unknown'}"
        counts[key] = counts.get(key, 0) + 1
    return counts


def merge_deltas(reports: Iterable[dict]) -> dict[str, list[float]]:
    merged: dict[str, list[float]] = {metric: [] for metric in METRICS}
    for report in reports:
        for metric, values in extract_deltas(report).items():
            merged[metric].extend(values)
    return merged


# --------------------------------------------------------------------------- #
# Statistics
# --------------------------------------------------------------------------- #
def percentile(sorted_values: list[float], percent: float) -> Optional[float]:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return sorted_values[0]
    position = (len(sorted_values) - 1) * percent / 100.0
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return sorted_values[int(position)]
    weight = position - lower
    return sorted_values[lower] * (1 - weight) + sorted_values[upper] * weight


def bootstrap_median_ci(
    values: list[float],
    *,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
    level: float = 95.0,
) -> Optional[dict]:
    """Percentile bootstrap CI of the median; deterministic for a fixed seed."""
    if not values:
        return None
    rng = random.Random(seed)
    medians = []
    for _ in range(resamples):
        draw = [values[rng.randrange(len(values))] for _ in range(len(values))]
        medians.append(statistics.median(draw))
    medians.sort()
    tail = (100.0 - level) / 2.0
    low = percentile(medians, tail)
    high = percentile(medians, 100.0 - tail)
    return {
        "level": level,
        "low": round(low, 4),
        "high": round(high, 4),
        "half_width": round((high - low) / 2.0, 4),
        "resamples": resamples,
        "seed": seed,
    }


def tolerance_for(metric: str, tolerance_deg: float, tolerance_ratio: float) -> float:
    return tolerance_deg if metric in ANGLE_METRICS else tolerance_ratio


def estimate_required_pairs(*, pairs: int, half_width: Optional[float], tolerance: float) -> Optional[int]:
    """Indicative n from half_width ∝ 1/sqrt(n); never a power calculation."""
    if not pairs or half_width is None or half_width <= 0 or tolerance <= 0:
        return None
    return max(pairs, math.ceil(pairs * (half_width / tolerance) ** 2))


def summarise_metric(
    metric: str,
    values: list[float],
    *,
    tolerance: float,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    ordered = sorted(values)
    pairs = len(ordered)
    entry: dict = {
        "metric": metric,
        "unit": "deg" if metric in ANGLE_METRICS else "ratio",
        "pairs": pairs,
        "tolerance": tolerance,
        "median_abs_delta": round(statistics.median(ordered), 4) if ordered else None,
        "mean_abs_delta": round(statistics.fmean(ordered), 4) if ordered else None,
        "sd": round(statistics.stdev(ordered), 4) if pairs > 1 else None,
        "mad": round(statistics.median([abs(v - statistics.median(ordered)) for v in ordered]), 4)
        if ordered else None,
        "p90": round(percentile(ordered, 90), 4) if ordered else None,
        "max": round(ordered[-1], 4) if ordered else None,
        "ci": None,
        "required_pairs_for_tolerance": None,
        "verdict": "no_data",
        "verdict_fa": "هیچ جفت قابل مقایسه‌ای برای این شاخص وجود ندارد.",
    }
    if not ordered:
        return entry

    ci = bootstrap_median_ci(ordered, resamples=resamples, seed=seed)
    entry["ci"] = ci
    required = estimate_required_pairs(
        pairs=pairs, half_width=ci["half_width"] if ci else None, tolerance=tolerance
    )
    entry["required_pairs_for_tolerance"] = required

    if pairs < MIN_PAIRS_FOR_ESTIMATE:
        entry["verdict"] = "insufficient_n"
        entry["verdict_fa"] = (
            f"با {pairs} جفت نمی‌شود میانه را تخمین زد؛ حداقل {MIN_PAIRS_FOR_ESTIMATE} جفت لازم است."
        )
    elif ci is None:
        entry["verdict"] = "insufficient_n"
    elif ci["half_width"] <= tolerance:
        entry["verdict"] = "ci_within_tolerance"
        entry["verdict_fa"] = (
            f"بازهٔ اطمینان ۹۵٪ (±{ci['half_width']}) از تلورانس {tolerance} کوچک‌تر است."
        )
    else:
        entry["verdict"] = "ci_exceeds_tolerance"
        entry["verdict_fa"] = (
            f"بازهٔ اطمینان ۹۵٪ (±{ci['half_width']}) از تلورانس {tolerance} بزرگ‌تر است؛ "
            f"حدود {required} جفت لازم است."
        )
    return entry


def failure_strata(reports: list[dict]) -> dict:
    considered = compared = blocked = mismatch = 0
    blocked_reasons: dict[str, int] = {}
    for report in reports:
        counts = report.get("counts", {})
        considered += int(counts.get("considered", 0) or 0)
        compared += int(counts.get("compared", 0) or 0)
        blocked += int(counts.get("extraction_blocked", 0) or 0)
        mismatch += int(counts.get("person_mismatch", 0) or 0)
        for reason, count in (report.get("blocked_reasons") or {}).items():
            blocked_reasons[reason] = blocked_reasons.get(reason, 0) + int(count)

    def rate(part: int) -> Optional[float]:
        return round(part / considered, 4) if considered else None

    return {
        "considered": considered,
        "compared": compared,
        "extraction_blocked": blocked,
        "person_mismatch": mismatch,
        "comparable_rate": rate(compared),
        "extraction_failure_rate": rate(blocked),
        "person_mismatch_rate": rate(mismatch),
        "blocked_reasons": dict(sorted(blocked_reasons.items(), key=lambda item: -item[1])),
        "note_fa": (
            "نرخ شکست استخراج بخشی از نتیجه است، نه نویز؛ اگر بالا باشد، نمونه‌های بیشتر "
            "ممکن است ترکیب نمونه را تغییر دهد."
        ),
    }


def analyse(
    reports: list[dict],
    *,
    tolerance_deg: float = DEFAULT_TOLERANCE_DEG,
    tolerance_ratio: float = DEFAULT_TOLERANCE_RATIO,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict:
    deltas = merge_deltas(reports)
    metrics = {
        metric: summarise_metric(
            metric,
            deltas[metric],
            tolerance=tolerance_for(metric, tolerance_deg, tolerance_ratio),
            resamples=resamples,
            seed=seed,
        )
        for metric in METRICS
    }
    total_pairs = max((entry["pairs"] for entry in metrics.values()), default=0)
    verdicts = {entry["verdict"] for entry in metrics.values()}
    if not total_pairs:
        overall = "no_data"
    elif "insufficient_n" in verdicts:
        overall = "insufficient_n"
    elif "ci_exceeds_tolerance" in verdicts:
        overall = "needs_more_pairs"
    else:
        overall = "estimable"
    return {
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "disclaimer_fa": DISCLAIMER_FA,
        "inputs": {
            "reports": len(reports),
            "targets_fa": {
                "min_pairs_for_estimate": MIN_PAIRS_FOR_ESTIMATE,
                "tolerance_deg": tolerance_deg,
                "tolerance_ratio": tolerance_ratio,
            },
            "bootstrap": {"resamples": resamples, "seed": seed, "level": 95.0},
            "missing_value_policy": "no value is imputed; a pair without a metric is skipped, never zero-filled",
        },
        "failure_strata": failure_strata(reports),
        "excluded_samples": {
            key: value for report in reports for key, value in excluded_samples(report).items()
        },
        "metrics": metrics,
        "overall_verdict": overall,
        "overall_verdict_fa": {
            "no_data": "هیچ داده‌ای برای تحلیل نیست.",
            "insufficient_n": f"تعداد جفت‌ها کمتر از {MIN_PAIRS_FOR_ESTIMATE} است؛ عددها فقط توصیفی‌اند.",
            "needs_more_pairs": "تعداد جفت‌ها کافی نیست تا بازهٔ اطمینان در تلورانس بیفتد.",
            "estimable": "برای همهٔ شاخص‌ها بازهٔ اطمینان در تلورانس انتخاب‌شده می‌گنجد.",
        }[overall],
    }


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def _fmt(value: Optional[float], digits: int = 2) -> str:
    return "—" if value is None else f"{value:.{digits}f}"


def render_markdown(result: dict) -> str:
    lines = [
        "# عدم‌قطعیت توافق هندسه",
        "",
        f"> {result['disclaimer_fa']}",
        "",
        "## کفایت داده",
        "",
        f"- گزارش‌های ورودی: {result['inputs']['reports']}",
        f"- حکم کلی: **{result['overall_verdict']}** — {result['overall_verdict_fa']}",
        "",
        "## نرخ شکست",
        "",
        "| سنجه | مقدار |",
        "|---|---|",
        f"| نمونه‌های بررسی‌شده | {result['failure_strata']['considered']} |",
        f"| جفت‌های قابل مقایسه | {result['failure_strata']['compared']} |",
        f"| نرخ قابل‌مقایسه | {_fmt(result['failure_strata']['comparable_rate'], 3)} |",
        f"| نرخ شکست استخراج | {_fmt(result['failure_strata']['extraction_failure_rate'], 3)} |",
        f"| نرخ ناسازگاری فرد | {_fmt(result['failure_strata']['person_mismatch_rate'], 3)} |",
        "",
        "## میانه و بازهٔ اطمینان",
        "",
        "| شاخص | جفت | میانه | بازهٔ ۹۵٪ | نیم‌پهنا | تلورانس | جفت لازم | حکم |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for metric in METRICS:
        entry = result["metrics"][metric]
        ci = entry["ci"] or {}
        lines.append(
            "| {metric} | {pairs} | {median} | [{low}, {high}] | {half} | {tol} | {req} | {verdict} |".format(
                metric=metric,
                pairs=entry["pairs"],
                median=_fmt(entry["median_abs_delta"], 3),
                low=_fmt(ci.get("low"), 3),
                high=_fmt(ci.get("high"), 3),
                half=_fmt(ci.get("half_width"), 3),
                tol=_fmt(entry["tolerance"], 3),
                req=entry["required_pairs_for_tolerance"] or "—",
                verdict=entry["verdict"],
            )
        )
    lines += ["", "## تفسیر", ""]
    for metric in METRICS:
        entry = result["metrics"][metric]
        lines.append(f"- **{metric}** — {entry['verdict_fa']}")
    lines += [
        "",
        "> «جفت لازم» از رابطهٔ تقریبی نیم‌پهنا ∝ ۱/√n برآورد شده؛ محاسبهٔ توان آماری نیست.",
        "",
    ]
    return "\n".join(lines)


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Uncertainty and sufficiency for geometry agreement")
    parser.add_argument("--input", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--markdown", type=Path, default=None)
    parser.add_argument("--tolerance-deg", type=float, default=DEFAULT_TOLERANCE_DEG)
    parser.add_argument("--tolerance-ratio", type=float, default=DEFAULT_TOLERANCE_RATIO)
    parser.add_argument("--resamples", type=int, default=BOOTSTRAP_RESAMPLES)
    parser.add_argument("--seed", type=int, default=BOOTSTRAP_SEED)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    for path in (args.out, args.markdown):
        if path is not None and _inside_repo(path):
            print("refused: keep evaluation artifacts outside the repository", file=sys.stderr)
            return 2
    if args.resamples < 100:
        print("--resamples must be at least 100", file=sys.stderr)
        return 2

    reports = []
    for path in args.input:
        if not path.is_file():
            print(f"input not found: {path}", file=sys.stderr)
            return 2
        try:
            reports.append(load_report(path))
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"unreadable input: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    result = analyse(
        reports,
        tolerance_deg=args.tolerance_deg,
        tolerance_ratio=args.tolerance_ratio,
        resamples=args.resamples,
        seed=args.seed,
    )

    if args.dry_run:
        print(f"dry run: overall {result['overall_verdict']}, nothing written")
        return 0

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")
    if args.markdown is not None:
        args.markdown.parent.mkdir(parents=True, exist_ok=True)
        args.markdown.write_text(render_markdown(result), encoding="utf-8")
        print(f"wrote {args.markdown}")
    print(f"overall: {result['overall_verdict']} — {result['overall_verdict_fa']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
