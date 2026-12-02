#!/usr/bin/env python3
"""Compare geometry computed from dataset reference landmarks with the extracted ones.

Why this exists: the imported dataset gives *reference keypoints*, not postural
labels. So the honest question is not "is the posture right?" but "how far does the
geometry engine move when the landmarks come from MediaPipe instead of the
annotator?". That number is measurable, reproducible and free of clinical claims.

For every sample it reports:

* F01, F02, F03, L01, L02 from the reference landmarks and from the extraction;
* the signed and absolute difference per metric;
* per-landmark localisation error normalized by the image diagonal;
* how many pairs were actually available (a metric blocked on one side is not a zero).

Nothing is written inside the repository, no threshold is tuned, and no posture
validity is claimed.

    python tools/compare_landmark_geometry.py \\
        --dataset ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \\
        --images ~/posture-ai-datasets/selfmadehumanpose/images \\
        --out /tmp/geometry_agreement/geometry_agreement.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.contracts import Landmark, LandmarkSet  # noqa: E402
from posture_ai.lab.geometry_engine import compute_measurements  # noqa: E402

TOOL_VERSION = "geometry-agreement/1.0"
METRIC_IDS = ("F01", "F02", "F03", "L01", "L02")
GEOMETRY_LANDMARKS = (
    "nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)
# v=1 means "labelled but occluded": the annotator still placed the point, so the
# reference geometry may use it. Occlusion is reported separately, never silently.
REFERENCE_VISIBILITY = {"visible": 1.0, "occluded": 1.0}
EXTRACTED_MIN_VISIBILITY = 0.6
DISCLAIMER_FA = (
    "این اعداد توافق هندسهٔ محاسبه‌شده‌اند، نه اعتبار وضعیت بدن؛ پراکسی غیرتشخیصی و بدون ادعای بالینی."
)


# --------------------------------------------------------------------------- #
# Reference landmarks
# --------------------------------------------------------------------------- #
def bbox_from_landmarks(landmarks: LandmarkSet, *, min_visibility: float = 0.0) -> Optional[tuple[float, float, float, float]]:
    """Pixel bbox (x0, y0, x1, y1) around the visible landmarks."""
    points = [
        item for item in landmarks.landmarks if item.visibility >= min_visibility
    ]
    if not points:
        return None
    xs = [item.x * landmarks.image_width for item in points]
    ys = [item.y * landmarks.image_height for item in points]
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_iou(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> float:
    ix0, iy0 = max(a[0], b[0]), max(a[1], b[1])
    ix1, iy1 = min(a[2], b[2]), min(a[3], b[3])
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return round(inter / union, 4) if union else 0.0


def reference_bbox(sample: dict) -> Optional[tuple[float, float, float, float]]:
    """COCO bbox is [x, y, width, height]."""
    box = sample.get("bbox")
    if not box or len(box) != 4:
        return None
    x, y, width, height = (float(value) for value in box)
    return (x, y, x + width, y + height)


def reference_landmark_set(sample: dict) -> Optional[LandmarkSet]:
    """Build a LandmarkSet from one imported sample, or None if it is unusable."""
    image = sample.get("image") or {}
    width, height = image.get("width"), image.get("height")
    if not width or not height:
        return None
    landmarks = []
    for name, item in (sample.get("keypoints") or {}).items():
        if "x" not in item or "y" not in item:
            continue
        state = item.get("state")
        visibility = REFERENCE_VISIBILITY.get(state)
        if visibility is None:
            continue
        landmarks.append(
            Landmark(name=name, x=float(item["x"]), y=float(item["y"]), z=0.0, visibility=visibility, presence=1.0)
        )
    if not landmarks:
        return None
    return LandmarkSet(image_width=int(width), image_height=int(height), landmarks=tuple(landmarks))


# --------------------------------------------------------------------------- #
# Comparison helpers (pure, testable without MediaPipe)
# --------------------------------------------------------------------------- #
def measurement_map(landmarks: Optional[LandmarkSet], *, min_visibility: float) -> dict[str, dict]:
    result: dict[str, dict] = {}
    for item in compute_measurements(landmarks, min_visibility=min_visibility):
        result[item.measurement_id] = {
            "status": item.status,
            "value": item.value,
            "unit": item.unit,
            "reason": item.reason,
        }
    return result


def compare_measurements(reference: dict[str, dict], extracted: dict[str, dict]) -> dict[str, dict]:
    """Per metric: both values, signed/absolute delta, and explicit blocking reasons."""
    pairs: dict[str, dict] = {}
    for metric in METRIC_IDS:
        left = reference.get(metric, {})
        right = extracted.get(metric, {})
        ref_value = left.get("value")
        ext_value = right.get("value")
        entry = {
            "reference": ref_value,
            "extracted": ext_value,
            "reference_status": left.get("status"),
            "extracted_status": right.get("status"),
            "reference_reason": left.get("reason"),
            "extracted_reason": right.get("reason"),
            "unit": left.get("unit") or right.get("unit"),
            "delta": None,
            "abs_delta": None,
        }
        if ref_value is not None and ext_value is not None:
            delta = round(float(ext_value) - float(ref_value), 4)
            entry["delta"] = delta
            entry["abs_delta"] = round(abs(delta), 4)
        pairs[metric] = entry
    return pairs


def keypoint_errors(reference: LandmarkSet, extracted: LandmarkSet) -> dict[str, float]:
    """Per-landmark distance in diagonal-normalized units."""
    diagonal = math.hypot(reference.image_width, reference.image_height) or 1.0
    errors: dict[str, float] = {}
    for name in GEOMETRY_LANDMARKS:
        left = reference.get(name)
        right = extracted.get(name)
        if left is None or right is None:
            continue
        dx = (right.x - left.x) * reference.image_width
        dy = (right.y - left.y) * reference.image_height
        errors[name] = round(math.hypot(dx, dy) / diagonal, 5)
    return errors


def aggregate(pairs_by_sample: list[dict[str, dict]]) -> dict[str, dict]:
    """Mean/median/p90/max of absolute deltas, plus availability counts."""
    summary: dict[str, dict] = {}
    for metric in METRIC_IDS:
        values = [
            item[metric]["abs_delta"]
            for item in pairs_by_sample
            if item.get(metric, {}).get("abs_delta") is not None
        ]
        both = len(values)
        summary[metric] = {
            "pairs": both,
            "samples": len(pairs_by_sample),
            "mean_abs_delta": round(statistics.fmean(values), 4) if values else None,
            "median_abs_delta": round(statistics.median(values), 4) if values else None,
            "p90_abs_delta": round(_percentile(values, 90), 4) if values else None,
            "max_abs_delta": round(max(values), 4) if values else None,
            "reference_only": sum(
                1 for item in pairs_by_sample
                if item.get(metric, {}).get("reference") is not None
                and item.get(metric, {}).get("extracted") is None
            ),
            "extracted_only": sum(
                1 for item in pairs_by_sample
                if item.get(metric, {}).get("reference") is None
                and item.get(metric, {}).get("extracted") is not None
            ),
        }
    return summary


def _percentile(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    rank = (len(ordered) - 1) * (percent / 100.0)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return ordered[int(rank)]
    return ordered[low] + (ordered[high] - ordered[low]) * (rank - low)


def summarize_keypoint_errors(all_errors: list[dict[str, float]]) -> dict:
    values = [value for errors in all_errors for value in errors.values()]
    per_landmark: dict[str, dict] = {}
    for name in GEOMETRY_LANDMARKS:
        landmark_values = [errors[name] for errors in all_errors if name in errors]
        if landmark_values:
            per_landmark[name] = {
                "n": len(landmark_values),
                "mean": round(statistics.fmean(landmark_values), 5),
                "p90": round(_percentile(landmark_values, 90), 5),
            }
    return {
        "n": len(values),
        "mean": round(statistics.fmean(values), 5) if values else None,
        "median": round(statistics.median(values), 5) if values else None,
        "p90": round(_percentile(values, 90), 5) if values else None,
        "per_landmark": per_landmark,
    }


# --------------------------------------------------------------------------- #
# Extraction (the only part that needs MediaPipe)
# --------------------------------------------------------------------------- #
def extract_landmarks(image_path: Path):
    from posture_ai.lab.image_service import load_image, sanitize_image
    from posture_ai.lab.pose_engine import create_pose_engine

    raw = image_path.read_bytes()
    clean = sanitize_image(load_image(raw).image)
    return create_pose_engine().extract(clean)


# --------------------------------------------------------------------------- #
# Driver
# --------------------------------------------------------------------------- #
def run(
    dataset: dict,
    images_dir: Path,
    *,
    status: str,
    limit: Optional[int],
    min_bbox_iou: float = 0.3,
) -> dict:
    samples = [
        item for item in dataset.get("samples", [])
        if item.get("status") == status and item.get("image")
    ]
    if limit:
        samples = samples[:limit]

    per_sample: list[dict] = []
    pairs: list[dict[str, dict]] = []
    keypoint_results: list[dict[str, float]] = []
    blocked_reasons: dict[str, int] = {}
    mismatches = 0
    scale_outliers = 0
    blocked = 0

    for sample in samples:
        reference = reference_landmark_set(sample)
        image_path = images_dir / sample["image"]["file_name"]
        entry: dict = {
            "sample_id": sample["sample_id"],
            "image": sample["image"]["file_name"],
            "split": sample.get("split"),
            "reference_available": reference is not None,
            "image_available": image_path.is_file(),
            "extraction_status": None,
            "occluded_reference_points": sorted(
                name for name, item in (sample.get("keypoints") or {}).items() if item.get("state") == "occluded"
            ),
        }
        if reference is None or not image_path.is_file():
            entry["extraction_status"] = "skipped_missing_input"
            blocked += 1
            per_sample.append(entry)
            continue

        estimate = extract_landmarks(image_path)
        entry["extraction_status"] = estimate.status
        entry["extraction_backend"] = estimate.backend
        reference_metrics = measurement_map(reference, min_visibility=EXTRACTED_MIN_VISIBILITY)
        entry["reference_metrics"] = {k: v["value"] for k, v in reference_metrics.items()}
        if not estimate.available:
            entry["extracted_metrics"] = {}
            entry["metrics"] = {}
            reason = estimate.reason or estimate.status or "unknown"
            blocked_reasons[reason] = blocked_reasons.get(reason, 0) + 1
            blocked += 1
            per_sample.append(entry)
            continue

        extracted_metrics = measurement_map(estimate.landmarks, min_visibility=EXTRACTED_MIN_VISIBILITY)
        comparison = compare_measurements(reference_metrics, extracted_metrics)
        errors = keypoint_errors(reference, estimate.landmarks)

        # Multi-person frames exist (some images hold 2-4 annotations) and the pose
        # backend returns one person, so a low bbox overlap means we are comparing
        # two different people. Those samples are counted, never averaged in.
        ref_box = reference_bbox(sample)
        ext_box = bbox_from_landmarks(estimate.landmarks, min_visibility=EXTRACTED_MIN_VISIBILITY)
        overlap = bbox_iou(ref_box, ext_box) if ref_box and ext_box else None
        entry["bbox_iou"] = overlap
        if ref_box and ext_box:
            ref_area = max(0.0, ref_box[2] - ref_box[0]) * max(0.0, ref_box[3] - ref_box[1])
            ext_area = max(0.0, ext_box[2] - ext_box[0]) * max(0.0, ext_box[3] - ext_box[1])
            entry["scale_ratio"] = round(math.sqrt(ext_area / ref_area), 3) if ref_area > 0 else None
            entry["scale_flag"] = (
                "scale_outlier"
                if entry["scale_ratio"] is not None and not 0.6 <= entry["scale_ratio"] <= 1.6
                else "scale_ok"
            )
        else:
            entry["scale_ratio"] = None
            entry["scale_flag"] = "scale_unavailable"
        entry["person_match"] = (
            "matched"
            if overlap is not None and overlap >= min_bbox_iou
            else ("person_mismatch" if overlap is not None else "bbox_unavailable")
        )
        entry["extracted_metrics"] = {k: v["value"] for k, v in extracted_metrics.items()}
        entry["metrics"] = comparison
        entry["keypoint_errors"] = errors
        if entry["person_match"] == "matched":
            pairs.append(comparison)
            keypoint_results.append(errors)
        else:
            mismatches += 1
        if entry.get("scale_flag") == "scale_outlier":
            scale_outliers += 1
        per_sample.append(entry)

    return {
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "disclaimer_fa": DISCLAIMER_FA,
        "inputs": {
            "status_filter": status,
            "samples_considered": len(samples),
            "images_dir": str(images_dir),
            "reference_visibility_policy": REFERENCE_VISIBILITY,
            "extracted_min_visibility": EXTRACTED_MIN_VISIBILITY,
        },
        "counts": {
            "considered": len(samples),
            "compared": len(pairs),
            "extraction_blocked": blocked,
            "person_mismatch": mismatches,
            "scale_outliers_reported": scale_outliers,
        },
        "matching": {"min_bbox_iou": min_bbox_iou, "source": "reference COCO bbox vs extracted landmark bbox"},
        "summary": aggregate(pairs),
        "blocked_reasons": blocked_reasons,
        "keypoint_error": summarize_keypoint_errors(keypoint_results),
        "samples": per_sample,
    }


def to_markdown(result: dict) -> str:
    lines = [
        "| شاخص | جفت قابل مقایسه | میانهٔ اختلاف | میانگین | p90 | بیشینه |",
        "|---|---|---|---|---|---|",
    ]
    for metric, item in result["summary"].items():
        def fmt(key: str) -> str:
            value = item.get(key)
            return "—" if value is None else f"{value}"

        lines.append(
            f"| {metric} | {item['pairs']} | {fmt('median_abs_delta')} | {fmt('mean_abs_delta')} | "
            f"{fmt('p90_abs_delta')} | {fmt('max_abs_delta')} |"
        )
    errors = result["keypoint_error"]
    lines.append("")
    lines.append(
        f"خطای نقاط (نرمال به قطر تصویر): میانگین {errors['mean']} · میانه {errors['median']} · p90 {errors['p90']}"
    )
    lines.append("")
    lines.append(result["disclaimer_fa"])
    return "\n".join(lines)


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compare reference vs extracted landmark geometry")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--status", default="complete", choices=["complete", "partial", "rejected"])
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--min-bbox-iou", type=float, default=0.3, help="person matching heuristic, not a quality threshold")
    args = parser.parse_args(argv)

    if not args.dataset.is_file():
        print(f"dataset not found: {args.dataset}", file=sys.stderr)
        return 2
    if not args.images.is_dir():
        print(f"images folder not found: {args.images}", file=sys.stderr)
        return 2
    if args.out is not None and _inside_repo(args.out):
        print("refused: keep evaluation output outside the repository", file=sys.stderr)
        return 2

    dataset = json.loads(args.dataset.read_text(encoding="utf-8"))
    result = run(
        dataset, args.images, status=args.status, limit=args.limit, min_bbox_iou=args.min_bbox_iou
    )

    if args.dry_run:
        print(f"dry run: would compare {result['counts']['considered']} samples, nothing written")
        print(json.dumps(result["counts"], ensure_ascii=False))
        return 0

    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(result["counts"], ensure_ascii=False))
    print(to_markdown(result))
    if args.out is not None:
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
