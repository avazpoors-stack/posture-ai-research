#!/usr/bin/env python3
"""Compare segmentation backends honestly.

Two independent measurements:

**Synthetic (pixel ground truth).** Schematic figures are rendered together with
a pixel-exact body mask, so IoU can be computed without any human data. The
figures are deliberately crude: a low IoU here proves the segmenter does not work
on drawings, not that it fails on photos.

**Public dataset (bbox ground truth).** ``SelfMadeHumanPose`` annotates a person
bounding box per image. IoU between the predicted mask bbox and the annotated
bbox, plus the fraction of the mask that falls outside that box, is measured for
real photographs. Bbox agreement is weaker evidence than a pixel mask, and the
report says so.

    python tools/benchmark_segmentation.py --out /tmp/seg_bench
    python tools/benchmark_segmentation.py --dataset ~/posture-ai-datasets/selfmadehumanpose --limit 40
"""
from __future__ import annotations

import argparse
import io
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402

from posture_ai.lab.image_service import assess_quality, load_image, sanitize_image  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend, create_pose_engine  # noqa: E402
from posture_ai.lab.silhouette_engine import (  # noqa: E402
    binarize,
    compute_metrics,
    hull_segmenter,
    mask_iou,
    _mask_from_mediapipe,
)
from posture_ai.lab.synthetic import SCENARIOS, PersonParams, render_figure_mask, render_schematic  # noqa: E402

SYNTHETIC_CASES = (
    "symmetric_baseline",
    "shoulder_tilt_positive",
    "hip_tilt_negative",
    "head_offset",
    "combined_asymmetry",
)


def _candidate_segmenters(landmarks=None) -> dict[str, object]:
    candidates: dict[str, object] = {"mediapipe_selfie_segmentation": _mask_from_mediapipe}
    if landmarks is not None:
        candidates["landmark_hull"] = hull_segmenter(landmarks)
    return candidates


def benchmark_synthetic() -> dict:
    sc, by_name = SCENARIOS, {item.name: item for item in SCENARIOS}
    cases = [by_name[name] for name in SYNTHETIC_CASES if name in by_name] or list(sc[:3])
    results: dict[str, dict] = {}
    engine = create_pose_engine()

    for name, segmenter in _candidate_segmenters().items():
        ious: list[float] = []
        unavailable = 0
        for scenario in cases:
            image_bytes = render_schematic(scenario.params)
            ground_truth = render_figure_mask(scenario.params)
            mask, backend, reason = segmenter(image_bytes)  # type: ignore[operator]
            if mask is None:
                unavailable += 1
                continue
            ious.append(mask_iou(mask, ground_truth))
        results[name] = {
            "cases": len(cases),
            "unavailable": unavailable,
            "iou_mean": round(statistics.fmean(ious), 4) if ious else None,
            "iou_median": round(statistics.median(ious), 4) if ious else None,
            "iou_min": round(min(ious), 4) if ious else None,
            "iou_max": round(max(ious), 4) if ious else None,
        }

    # Hull needs landmarks, which schematic drawings usually do not produce.
    hull_ious: list[float] = []
    hull_unavailable = 0
    for scenario in cases:
        image_bytes = render_schematic(scenario.params)
        ground_truth = render_figure_mask(scenario.params)
        estimate = engine.extract(image_bytes)
        if not estimate.available:
            hull_unavailable += 1
            continue
        mask = hull_segmenter(estimate.landmarks)(image_bytes)[0]
        if mask is None:
            hull_unavailable += 1
            continue
        hull_ious.append(mask_iou(mask, ground_truth))
    results["landmark_hull"] = {
        "cases": len(cases),
        "unavailable": hull_unavailable,
        "iou_mean": round(statistics.fmean(hull_ious), 4) if hull_ious else None,
        "iou_median": round(statistics.median(hull_ious), 4) if hull_ious else None,
        "iou_min": round(min(hull_ious), 4) if hull_ious else None,
        "iou_max": round(max(hull_ious), 4) if hull_ious else None,
    }
    return {"cases": [item.name for item in cases], "backends": results}


def _bbox_iou(a: tuple[int, int, int, int], b: tuple[float, float, float, float]) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b[0], b[1], b[0] + b[2], b[1] + b[3]
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(0, ax1 - ax0) * max(0, ay1 - ay0)
    area_b = max(0, bx1 - bx0) * max(0, by1 - by0)
    union = area_a + area_b - inter
    return round(inter / union, 4) if union else 0.0


def _outside_fraction(mask: Image.Image, bbox: tuple[float, float, float, float]) -> float:
    binary = binarize(mask)
    x0, y0 = int(bbox[0]), int(bbox[1])
    x1, y1 = int(bbox[0] + bbox[2]), int(bbox[1] + bbox[3])
    total = outside = 0
    data = binary.load()
    width, height = binary.size
    for y in range(0, height, 4):
        for x in range(0, width, 4):
            if data[x, y] > 0:
                total += 1
                if not (x0 <= x <= x1 and y0 <= y <= y1):
                    outside += 1
    return round(outside / total, 4) if total else 0.0


def benchmark_dataset(dataset: Path, limit: int | None) -> dict:
    import json as _json

    annotation_path = dataset / "annotations" / "instances_bbox.json"
    if not annotation_path.is_file():
        return {"status": "skipped", "reason": "bbox_annotations_missing"}
    payload = _json.loads(annotation_path.read_text(encoding="utf-8"))
    images = {int(item["id"]): item for item in payload.get("images", [])}
    boxes = [item for item in payload.get("annotations", []) if item.get("bbox")]
    per_backend: dict[str, dict] = {}
    engine = create_pose_engine()

    for name in ("mediapipe_selfie_segmentation", "landmark_hull"):
        bbox_ious: list[float] = []
        outside_fractions: list[float] = []
        processed = unavailable = 0
        for index, annotation in enumerate(boxes):
            if limit is not None and index >= limit:
                break
            meta = images.get(int(annotation["image_id"]))
            if meta is None:
                continue
            image_path = dataset / "images" / meta["file_name"]
            if not image_path.is_file():
                continue
            processed += 1
            raw = image_path.read_bytes()
            try:
                clean = sanitize_image(load_image(raw).image)
            except Exception:
                unavailable += 1
                continue
            if name == "landmark_hull":
                estimate = engine.extract(clean)
                if not estimate.available:
                    unavailable += 1
                    continue
                segmenter = hull_segmenter(estimate.landmarks)
            else:
                segmenter = _mask_from_mediapipe
            mask, _backend, _reason = segmenter(clean)
            if mask is None:
                unavailable += 1
                continue
            metrics = compute_metrics(mask)
            if not metrics.available or metrics.bbox is None:
                unavailable += 1
                continue
            bbox_ious.append(_bbox_iou(metrics.bbox, tuple(annotation["bbox"])))
            outside_fractions.append(_outside_fraction(mask, tuple(annotation["bbox"])))
        per_backend[name] = {
            "images": processed,
            "unavailable": unavailable,
            "bbox_iou_mean": round(statistics.fmean(bbox_ious), 4) if bbox_ious else None,
            "bbox_iou_median": round(statistics.median(bbox_ious), 4) if bbox_ious else None,
            "mask_outside_bbox_mean": round(statistics.fmean(outside_fractions), 4) if outside_fractions else None,
        }
    return {"status": "ok", "dataset": str(dataset), "annotation": str(annotation_path), "backends": per_backend}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark segmentation backends")
    parser.add_argument("--out", type=Path, default=Path("/tmp/seg_bench"))
    parser.add_argument("--dataset", type=Path, default=None)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--photo", type=Path, default=None, help="optional real photo for qualitative metrics")
    args = parser.parse_args(argv)

    summary: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "synthetic": benchmark_synthetic(),
    }
    if args.dataset is not None:
        summary["dataset"] = benchmark_dataset(args.dataset, args.limit)
    if args.photo is not None and args.photo.is_file():
        clean = sanitize_image(load_image(args.photo.read_bytes()).image)
        engine = create_pose_engine()
        estimate = engine.extract(clean)
        photo_metrics: dict[str, object] = {}
        for name, segmenter in _candidate_segmenters(estimate.landmarks if estimate.available else None).items():
            mask, _backend, reason = segmenter(clean)  # type: ignore[operator]
            if mask is None:
                photo_metrics[name] = {"status": "unavailable", "reason": reason}
                continue
            metrics = compute_metrics(mask)
            photo_metrics[name] = {
                "status": metrics.status,
                "coverage": metrics.coverage,
                "shoulder_width_ratio": metrics.shoulder_width_ratio,
                "hip_width_ratio": metrics.hip_width_ratio,
                "symmetry": metrics.symmetry_score,
                "fill": metrics.fill_ratio,
            }
        summary["photo"] = {"path": str(args.photo), "backends": photo_metrics}
        summary["photo_quality"] = assess_quality(load_image(args.photo.read_bytes()).image).status.value

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "segmentation_benchmark.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(summary.get("synthetic", {}), ensure_ascii=False, indent=2))
    if "dataset" in summary:
        print(json.dumps(summary["dataset"], ensure_ascii=False, indent=2))
    if "photo" in summary:
        print(json.dumps(summary["photo"], ensure_ascii=False, indent=2))
    print(f"\nwrote {args.out / 'segmentation_benchmark.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
