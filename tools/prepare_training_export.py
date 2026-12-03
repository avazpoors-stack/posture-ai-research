#!/usr/bin/env python3
"""Decide whether imported data may be used for training — and refuse when it may not.

The project has an explicit order: prove the measurement path first, then collect
our own expert data, and only then discuss training. This tool is the gate that
keeps that order honest instead of a promise in a document.

It does three things and **never trains anything**:

1. normalises imported samples (SelfMadeHumanPose JSON or COCO JSONL);
2. classifies every sample's licence for *training* use — which is stricter than
   the evaluation policy, because NonCommercial/NoDerivatives and research-only
   terms cannot be shipped in a model that others might reuse;
3. audits size, label coverage and split hygiene, then reports blockers.

An export is written only when every blocker is cleared **and** ``--allow-export``
is passed. By default the tool only reports.

    python tools/prepare_training_export.py \
        --input ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \
        --out ~/posture-ai-datasets/training/readiness.json

Exit codes: 0 report written, 2 bad input, 3 export refused, 4 export written.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.dataset_format import GEOMETRY_LANDMARKS  # noqa: E402

TOOL_VERSION = "training-readiness/1.0"
MIN_TRAIN_SAMPLES = 500
MIN_VALIDATION_SAMPLES = 100
MIN_TEST_SAMPLES = 100
SPLIT_NAMES = ("train", "validation", "test")
TRAIN_LICENCE_ALLOWED = ("attribution_only", "public_domain_like")
TRAIN_LICENCE_BLOCKED = (
    "noncommercial_excluded",
    "no_derivatives_excluded",
    "research_only_excluded",
    "unknown_licence_excluded",
)
DISCLAIMER_FA = (
    "این ابزار هیچ مدلی آموزش نمی‌دهد؛ فقط می‌گوید دادهٔ فعلی برای آموزش مجاز و کافی هست یا نه. "
    "عددهای آن گزارش پژوهشی‌اند، نه ادعای دقت."
)


# --------------------------------------------------------------------------- #
# Reading
# --------------------------------------------------------------------------- #
def load_samples(path: Path) -> list[dict]:
    """Read a ``.json`` evaluation dataset or a ``.jsonl`` COCO import."""
    text = path.read_text(encoding="utf-8")
    if path.suffix == ".jsonl":
        return [json.loads(line) for line in text.splitlines() if line.strip()]
    payload = json.loads(text)
    if isinstance(payload, dict) and "samples" in payload:
        return list(payload["samples"])
    if isinstance(payload, list):
        return payload
    raise ValueError(f"{path}: not an evaluation dataset or a sample list")


def licence_name(sample: dict) -> Optional[str]:
    licence = sample.get("license")
    if isinstance(licence, dict):
        return licence.get("name") or licence.get("spdx") or licence.get("decision")
    if isinstance(licence, str):
        return licence
    return None


def licence_decision_for_training(name: Optional[str]) -> tuple[bool, str]:
    """Stricter than evaluation: only licences that permit derived model use."""
    if not name:
        return False, "unknown_licence_excluded"
    lowered = name.lower()
    if "noncommercial" in lowered or "non-commercial" in lowered:
        return False, "noncommercial_excluded"
    if "noderivs" in lowered or "no deriv" in lowered:
        return False, "no_derivatives_excluded"
    if "research only" in lowered or "research-only" in lowered or "internal use" in lowered:
        return False, "research_only_excluded"
    if any(token in lowered for token in ("public domain", "no known copyright", "government work")):
        return True, "public_domain_like"
    if "attribution" in lowered or lowered in {"cc by 4.0", "cc-by-4.0", "cc by"}:
        return True, "attribution_only"
    return False, "unknown_licence_excluded"


# --------------------------------------------------------------------------- #
# Normalisation and checks
# --------------------------------------------------------------------------- #
def normalise(sample: dict) -> dict:
    reasons = sample.get("reasons") or sample.get("status_reasons") or []
    keypoints = sample.get("keypoints") or {}
    with_coords = {
        name: point
        for name, point in keypoints.items()
        if isinstance(point, dict) and "x" in point and "y" in point
    }
    zero_like = [
        name
        for name, point in with_coords.items()
        if float(point.get("x", 0)) == 0.0 and float(point.get("y", 0)) == 0.0
    ]
    allowed, decision = licence_decision_for_training(licence_name(sample))
    return {
        "sample_id": sample.get("sample_id"),
        "dataset_id": sample.get("dataset_id"),
        "split": sample.get("split"),
        "status": sample.get("status"),
        "reasons": list(reasons),
        "licence": licence_name(sample),
        "licence_decision": decision,
        "licence_allows_training": allowed,
        "geometry_landmarks": len([name for name in GEOMETRY_LANDMARKS if name in with_coords]),
        "landmarks_with_coords": len(with_coords),
        "zero_coordinate_points": zero_like,
        "has_image_sha256": bool((sample.get("image") or {}).get("sha256")
                                 or (sample.get("provenance") or {}).get("image_sha256")),
        "has_subject_id": bool(sample.get("subject_code") or sample.get("subject_id")),
    }


def usable_for_training(entry: dict) -> tuple[bool, str]:
    if entry["status"] != "complete":
        return False, "status_not_complete"
    if not entry["licence_allows_training"]:
        return False, entry["licence_decision"]
    if entry["geometry_landmarks"] < len(GEOMETRY_LANDMARKS):
        return False, "geometry_landmarks_incomplete"
    if len(entry["zero_coordinate_points"]) == entry["landmarks_with_coords"] > 0:
        return False, "all_coordinates_zero_suspected_fill"
    if entry["zero_coordinate_points"]:
        return False, "zero_coordinates_present"
    return True, "usable"


def analyse(
    samples: list[dict],
    *,
    min_train: int = MIN_TRAIN_SAMPLES,
    min_validation: int = MIN_VALIDATION_SAMPLES,
    min_test: int = MIN_TEST_SAMPLES,
    require_subject_split: bool = False,
) -> dict:
    entries = [normalise(sample) for sample in samples]
    per_split: dict[str, dict[str, int]] = {name: {"usable": 0, "considered": 0} for name in SPLIT_NAMES}
    rejection_reasons: dict[str, int] = {}
    licence_counts: dict[str, int] = {}

    for entry in entries:
        split = entry["split"] if entry["split"] in SPLIT_NAMES else "unassigned"
        per_split.setdefault(split, {"usable": 0, "considered": 0})
        per_split[split]["considered"] += 1
        licence_counts[entry["licence_decision"]] = licence_counts.get(entry["licence_decision"], 0) + 1
        ok, reason = usable_for_training(entry)
        if ok:
            per_split[split]["usable"] += 1
        else:
            rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1

    seen_ids: set[str] = set()
    duplicates = 0
    for entry in entries:
        sample_id = entry["sample_id"]
        if sample_id in seen_ids:
            duplicates += 1
        seen_ids.add(sample_id)

    subject_ids = {raw.get("subject_code") or raw.get("subject_id") for raw in samples}
    subject_ids.discard(None)
    image_split_overlap = _image_split_overlap(samples)

    blockers: list[str] = []
    warnings: list[str] = []

    if per_split.get("train", {}).get("usable", 0) < min_train:
        blockers.append(
            f"insufficient_train_samples:{per_split.get('train', {}).get('usable', 0)}<{min_train}"
        )
    if per_split.get("validation", {}).get("usable", 0) < min_validation:
        blockers.append(
            f"insufficient_validation_samples:{per_split.get('validation', {}).get('usable', 0)}<{min_validation}"
        )
    if per_split.get("test", {}).get("usable", 0) < min_test:
        blockers.append(f"insufficient_test_samples:{per_split.get('test', {}).get('usable', 0)}<{min_test}")
    if duplicates:
        blockers.append(f"duplicate_sample_ids:{duplicates}")
    if rejection_reasons.get("zero_coordinates_present") or rejection_reasons.get(
        "all_coordinates_zero_suspected_fill"
    ):
        blockers.append("zero_filled_coordinates_detected")
    if not subject_ids:
        warnings.append("no_subject_identifiers: splits are image level, so subject leakage cannot be ruled out")
        if require_subject_split:
            blockers.append("subject_split_required_but_no_subject_ids")
    if image_split_overlap:
        blockers.append(f"image_id_appears_in_multiple_splits:{image_split_overlap}")
    if licence_counts.get("noncommercial_excluded") or licence_counts.get("no_derivatives_excluded"):
        warnings.append("some_samples_excluded_for_training_by_licence")

    total_usable = sum(per_split.get(name, {}).get("usable", 0) for name in per_split)
    ready = not blockers

    return {
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "disclaimer_fa": DISCLAIMER_FA,
        "policy": {
            "training_licences_allowed": list(TRAIN_LICENCE_ALLOWED),
            "training_licences_blocked": list(TRAIN_LICENCE_BLOCKED),
            "min_train": min_train,
            "min_validation": min_validation,
            "min_test": min_test,
            "require_subject_split": require_subject_split,
            "rule_fa": "مجوز آموزش سخت‌گیرانه‌تر از مجوز ارزیابی است: NC/ND و research-only برای آموزش کنار گذاشته می‌شوند.",
        },
        "counts": {
            "samples": len(entries),
            "usable_total": total_usable,
            "datasets": sorted({entry["dataset_id"] for entry in entries if entry["dataset_id"]}),
            "per_split": per_split,
            "rejection_reasons": dict(sorted(rejection_reasons.items(), key=lambda item: -item[1])),
            "licence_decisions": dict(sorted(licence_counts.items(), key=lambda item: -item[1])),
            "duplicate_sample_ids": duplicates,
            "subjects": len(subject_ids),
            "with_image_sha256": sum(1 for entry in entries if entry["has_image_sha256"]),
            "geometry_complete": sum(
                1 for entry in entries if entry["geometry_landmarks"] == len(GEOMETRY_LANDMARKS)
            ),
        },
        "blockers": blockers,
        "warnings": warnings,
        "training_ready": ready,
        "verdict_fa": (
            "داده برای آموزش آماده است." if ready else "آموزش انجام نمی‌شود: شرط‌های زیر برآورده نشده‌اند."
        ),
    }


def _image_split_overlap(samples: Iterable[dict]) -> int:
    seen: dict[int, set[str]] = {}
    for raw in samples:
        image_id = raw.get("source_image_id")
        split = raw.get("split")
        if image_id is None or split not in SPLIT_NAMES:
            continue
        seen.setdefault(int(image_id), set()).add(split)
    return sum(1 for splits in seen.values() if len(splits) > 1)


# --------------------------------------------------------------------------- #
# Export
# --------------------------------------------------------------------------- #
def export(samples: list[dict], out_dir: Path) -> dict[str, int]:
    """Write usable samples per split. Callers must check ``training_ready`` first."""
    counts: dict[str, int] = {}
    out_dir.mkdir(parents=True, exist_ok=True)
    for split in SPLIT_NAMES:
        rows = []
        for raw in samples:
            entry = normalise(raw)
            if raw.get("split") != split:
                continue
            if usable_for_training(entry)[0]:
                rows.append({key: raw.get(key) for key in
                             ("sample_id", "dataset_id", "split", "keypoints", "image", "license")})
        path = out_dir / f"{split}.jsonl"
        with path.open("w", encoding="utf-8") as handle:
            for row in rows:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
        counts[split] = len(rows)
    return counts


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Training-readiness gate for imported datasets")
    parser.add_argument("--input", type=Path, nargs="+", required=True)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--export-dir", type=Path, default=None)
    parser.add_argument("--allow-export", action="store_true")
    parser.add_argument("--min-train", type=int, default=MIN_TRAIN_SAMPLES)
    parser.add_argument("--min-validation", type=int, default=MIN_VALIDATION_SAMPLES)
    parser.add_argument("--min-test", type=int, default=MIN_TEST_SAMPLES)
    parser.add_argument("--require-subject-split", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    for path in (args.out, args.export_dir):
        if path is not None and _inside_repo(path):
            print("refused: keep training artifacts outside the repository", file=sys.stderr)
            return 2

    samples: list[dict] = []
    for path in args.input:
        if not path.is_file():
            print(f"input not found: {path}", file=sys.stderr)
            return 2
        try:
            samples.extend(load_samples(path))
        except (json.JSONDecodeError, ValueError) as exc:
            print(f"unreadable input: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 2

    report = analyse(
        samples,
        min_train=args.min_train,
        min_validation=args.min_validation,
        min_test=args.min_test,
        require_subject_split=args.require_subject_split,
    )

    if args.dry_run:
        print(json.dumps({"training_ready": report["training_ready"], "blockers": report["blockers"]},
                         ensure_ascii=False, indent=2))
        print("dry run: nothing written")
        return 0

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {args.out}")

    print(json.dumps({"training_ready": report["training_ready"], "blockers": report["blockers"],
                      "usable": report["counts"]["usable_total"]}, ensure_ascii=False))

    if not report["training_ready"]:
        print("no export: blockers remain")
        return 3
    if not args.allow_export or args.export_dir is None:
        print("ready, but export needs --allow-export and --export-dir")
        return 0

    counts = export(samples, args.export_dir)
    print(json.dumps({"exported": counts}, ensure_ascii=False))
    return 4


if __name__ == "__main__":
    raise SystemExit(main())
