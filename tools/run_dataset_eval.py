#!/usr/bin/env python3
"""Evaluate pose extraction on a public, licensed COCO-pose dataset.

What is measured (and what is not)
----------------------------------
- detection rate: how often MediaPipe finds a person at all;
- keypoint localisation error against the dataset's 17 COCO keypoints, in
  normalized image-diagonal units;
- how often the capture passes the lab quality gate.

This is a *software and extraction* evaluation. It says nothing about clinical
validity, and the dataset is not a postural reference standard.

No image is copied, modified or stored by this tool: only aggregate numbers and
per-image error statistics are written.

Example
-------
    python tools/run_dataset_eval.py --dataset ~/datasets/SelfMadeHumanPose \\
        --limit 40 --out /tmp/lab_eval
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.image_service import ImageRejected, assess_quality, load_image  # noqa: E402
from posture_ai.lab.pose_engine import PoseBackend, create_pose_engine  # noqa: E402

# COCO-17 name -> MediaPipe/BlazePose name used by the lab.
COCO_TO_BLAZEPOSE = {
    "nose": "nose",
    "left_eye": "left_eye",
    "right_eye": "right_eye",
    "left_ear": "left_ear",
    "right_ear": "right_ear",
    "left_shoulder": "left_shoulder",
    "right_shoulder": "right_shoulder",
    "left_elbow": "left_elbow",
    "right_elbow": "right_elbow",
    "left_wrist": "left_wrist",
    "right_wrist": "right_wrist",
    "left_hip": "left_hip",
    "right_hip": "right_hip",
    "left_knee": "left_knee",
    "right_knee": "right_knee",
    "left_ankle": "left_ankle",
    "right_ankle": "right_ankle",
}


def load_pose_annotations(annotation_path: Path) -> dict[int, dict]:
    payload = json.loads(annotation_path.read_text(encoding="utf-8"))
    keypoint_names: list[str] = []
    for category in payload.get("categories", []):
        if category.get("id") == 2:
            keypoint_names = category.get("keypoints", [])
    annotations: dict[int, dict] = {}
    for item in payload.get("annotations", []):
        if item.get("category_id") != 2:
            continue
        annotations[int(item["image_id"])] = {
            "keypoints": item.get("keypoints", []),
            "names": keypoint_names,
            "num_keypoints": item.get("num_keypoints", 0),
        }
    images = {int(item["id"]): item for item in payload.get("images", [])}
    return {"annotations": annotations, "images": images, "keypoint_names": keypoint_names}


def keypoint_errors(normalized_ref: dict[str, tuple[float, float]], estimate, image_width: int, image_height: int) -> dict[str, float]:
    if estimate.landmarks is None:
        return {}
    diagonal = (image_width ** 2 + image_height ** 2) ** 0.5
    errors: dict[str, float] = {}
    for name, (ref_x, ref_y) in normalized_ref.items():
        landmark = estimate.landmarks.get(COCO_TO_BLAZEPOSE.get(name, name))
        if landmark is None or landmark.visibility < 0.5:
            continue
        dx = (landmark.x - ref_x) * image_width
        dy = (landmark.y - ref_y) * image_height
        errors[name] = round((dx * dx + dy * dy) ** 0.5 / diagonal, 4)
    return errors


def evaluate(
    dataset: Path,
    limit: int | None,
    out_dir: Path,
    backend_name: str | None = None,
    pose_backend: PoseBackend | None = None,
) -> dict:
    annotation_path = dataset / "annotations" / "person_keypoints.json"
    if not annotation_path.is_file():
        raise SystemExit(f"annotations not found: {annotation_path}")
    data = load_pose_annotations(annotation_path)
    annotations, images = data["annotations"], data["images"]
    engine = pose_backend or create_pose_engine(backend_name)

    started = time.time()
    per_image: list[dict] = []
    all_errors: list[float] = []
    error_by_keypoint: dict[str, list[float]] = {}
    processed = detected = quality_q2 = 0

    for index, (image_id, annotation) in enumerate(sorted(annotations.items())):
        if limit is not None and index >= limit:
            break
        meta = images.get(image_id)
        if meta is None:
            continue
        image_path = dataset / "images" / meta["file_name"]
        if not image_path.is_file():
            continue
        raw = image_path.read_bytes()
        processed += 1
        try:
            loaded = load_image(raw)
            quality = assess_quality(loaded.image)
        except ImageRejected as exc:
            per_image.append({"image_id": image_id, "status": f"rejected:{exc}"})
            continue
        if quality.status.value in {"q2_acceptable", "q3_protocol_compliant"}:
            quality_q2 += 1

        estimate = engine.extract(raw)
        record = {
            "image_id": image_id,
            "image": meta["file_name"],
            "quality": quality.status.value,
            "pose_status": estimate.status,
            "reference_keypoints": annotation["num_keypoints"],
        }
        if estimate.available:
            detected += 1
            values = annotation["keypoints"]
            normalized_ref = {}
            for position, name in enumerate(annotation["names"]):
                if position * 3 + 2 >= len(values):
                    break
                x, y, visibility = values[position * 3: position * 3 + 3]
                if visibility <= 0:
                    continue
                normalized_ref[name] = (x / meta["width"], y / meta["height"])
            errors = keypoint_errors(normalized_ref, estimate, meta["width"], meta["height"])
            record["compared_keypoints"] = len(errors)
            if errors:
                record["mean_error"] = round(statistics.fmean(errors.values()), 4)
                all_errors.extend(errors.values())
                for name, value in errors.items():
                    error_by_keypoint.setdefault(name, []).append(value)
        per_image.append(record)

    duration = round(time.time() - started, 2)
    summary = {
        "evaluation": "pose_extraction_on_public_dataset",
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "dataset": str(dataset),
        "dataset_annotations": str(annotation_path),
        "pose_backend": engine.name,
        "images_processed": processed,
        "images_detected": detected,
        "detection_rate": round(detected / processed, 4) if processed else None,
        "images_quality_q2_or_better": quality_q2,
        "quality_pass_rate": round(quality_q2 / processed, 4) if processed else None,
        "keypoint_comparisons": len(all_errors),
        "keypoint_error_normalized_diag": {
            "mean": round(statistics.fmean(all_errors), 4) if all_errors else None,
            "median": round(statistics.median(all_errors), 4) if all_errors else None,
            "p90": round(sorted(all_errors)[int(len(all_errors) * 0.9)], 4) if all_errors else None,
        },
        "keypoint_error_by_name": {
            name: round(statistics.fmean(values), 4)
            for name, values in sorted(error_by_keypoint.items())
        },
        "duration_seconds": duration,
        "scope_note_fa": "این ارزیابی فقط پایداری نرم‌افزار و خطای موضع‌یابی نقاط را می‌سنجد؛ اعتبار بالینی را اثبات نمی‌کند.",
    }

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "dataset_eval_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "dataset_eval_per_image.json").write_text(
        json.dumps(per_image, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate pose extraction on a licensed COCO-pose dataset")
    parser.add_argument("--dataset", type=Path, required=True, help="dataset root (contains images/ and annotations/)")
    parser.add_argument("--out", type=Path, default=Path("/tmp/lab_eval"))
    parser.add_argument("--limit", type=int, default=None, help="process at most N annotated images")
    parser.add_argument("--backend", default=None, help="force a pose backend (mediapipe_solutions/mediapipe_tasks)")
    args = parser.parse_args(argv)

    summary = evaluate(args.dataset, args.limit, args.out, args.backend)
    print(json.dumps({key: summary[key] for key in (
        "pose_backend", "images_processed", "images_detected", "detection_rate",
        "quality_pass_rate", "keypoint_comparisons", "keypoint_error_normalized_diag", "duration_seconds",
    )}, ensure_ascii=False, indent=2))
    print(f"wrote {args.out / 'dataset_eval_summary.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
