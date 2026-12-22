#!/usr/bin/env python3
"""Derive training labels for a converted dataset from the engine's own outputs.

The operator asked for training from the posture engine itself ("use it as the
skeleton, take its outputs"): labels therefore come from the engine's own tilt
measurements — F01 (shoulder-line tilt) and F02 (hip-line tilt) — with fixed,
documented thresholds. This is **self-distillation of the rule engine**: every
metric of a model trained on these labels measures *agreement with this rule
only*, not clinical validity and not human ground truth. Human labels, when
they arrive, are the real benchmark.

    python tools/pseudo_label.py --out DIR [--threshold 3.0] [--view-bound 15.0]

Reads ``DIR/samples.jsonl``, fills ``label`` in ``DIR/labels.csv`` and writes
``DIR/labels_provenance.json`` (rule, thresholds, counts) so the origin of
every label stays auditable.

Two guard rails, both view related:

* samples whose |F01| or |F02| reaches ``--view-bound`` are excluded: at that
  magnitude the front-view formula is reading a profile or twisted pose, not a
  standing posture. The bound is about formula validity, never about labels.
* labels and features use **absolute** tilt values (the class space has no
  left/right side, and the sign of a back view is mirrored by the camera), so
  front and back views stay comparable. Side views are excluded by the bound
  above because their F01/F02 are geometrically meaningless.

A previous silhouette-band rule (silhouette_rule_v1) was tried and REJECTED on
real data: the landmark-hull silhouette is symmetric by construction (hip-band
asymmetry is 0 for every sample) and raised-arm poses corrupt the shoulder
band. That finding is part of the audit trail.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

RULE_ID = "f01_f02_tilt_rule_v1"
EXCLUDED = "view_suspect_excluded"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, help="output dir of a finished convert run")
    parser.add_argument("--threshold", type=float, default=3.0, help="tilt in degrees that defines an offset class")
    parser.add_argument("--view-bound", type=float, default=15.0, help="|tilt| beyond this reads a non-standing view")
    args = parser.parse_args()

    out = Path(args.out).expanduser()
    samples_path = out / "samples.jsonl"
    if not samples_path.is_file():
        print("samples.jsonl نیست؛ اول convert را اجرا کن.", file=sys.stderr)
        return 2
    samples = [json.loads(line) for line in samples_path.read_text(encoding="utf-8").splitlines()]
    features = {s["sample_id"]: (s.get("features") or {}) for s in samples}

    labels_path = out / "labels.csv"
    rows: list[dict[str, str]] = []
    if labels_path.is_file():
        with labels_path.open(encoding="utf-8-sig", newline="") as handle:
            rows = list(csv.DictReader(handle))

    filled: Counter[str] = Counter()
    excluded = 0
    for row in rows:
        feats = features.get(row["sample_id"], {})
        if "F01" not in feats or "F02" not in feats:
            continue
        shoulder = abs(feats["F01"])
        hip = abs(feats["F02"])
        if shoulder >= args.view_bound or hip >= args.view_bound:
            row["label"] = ""
            row["silhouette"] = row.get("silhouette", "")
            excluded += 1
            continue
        if shoulder >= args.threshold and shoulder >= hip:
            row["label"] = "shoulder_offset"
        elif hip >= args.threshold:
            row["label"] = "hip_offset"
        else:
            row["label"] = "balanced"
        filled[row["label"]] += 1

    with labels_path.open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=["sample_id", "silhouette", "label"])
        writer.writeheader()
        writer.writerows(rows)

    # Sign-fold the stored features so front (mirrored) and back views feed the
    # same columns with the same meaning; the raw geometry stays in ``landmarks``.
    for sample in samples:
        feats = sample.get("features") or {}
        sample["features"] = {key: round(abs(float(value)), 4) for key, value in feats.items()}
    samples_path.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in samples), encoding="utf-8"
    )

    provenance = {
        "rule_id": RULE_ID,
        "threshold_deg": args.threshold,
        "view_bound_deg": args.view_bound,
        "teacher": "abs(F01) shoulder-line tilt / abs(F02) hip-line tilt of the engine's own geometry",
        "feature_note": "manifest features use absolute tilts (sign folded; label space has no left/right side)",
        "counts": dict(filled),
        "excluded_view_suspect": excluded,
        "rejected_rule": "silhouette_rule_v1 (hull bands symmetric by construction; arm poses corrupt shoulder band)",
        "honesty_note": (
            "برچسب‌ها خروجیِ قانونِ خودِ موتور (self-distillation) هستند، نه نظر انسانی. "
            "هر متریکی روی این برچسب‌ها فقط «مطابقت با قانون» را می‌سنجد؛ اعتبار بالینی نیست. "
            "معیار واقعی با برچسب‌های انسانی سنجیده می‌شود."
        ),
    }
    (out / "labels_provenance.json").write_text(json.dumps(provenance, ensure_ascii=False, indent=2), encoding="utf-8")

    print("برچسب‌ها از قانون F01/F02:", dict(filled))
    print("حذف‌شده (مشکوک به نمای بغل/پیچیده):", excluded)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
