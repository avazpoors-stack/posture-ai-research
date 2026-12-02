#!/usr/bin/env python3
"""Import COCO Keypoints for evaluation, with licence and view filtering.

COCO is the only public source in the plan that covers all five front-view
indicators, but two filters are mandatory before any sample can be used:

1. **Image licence** — every image points to one of the licences listed in the
   annotation file. NonCommercial and NoDerivatives variants are excluded; only
   attribution-style and public-domain-like licences pass. The decision is made
   per image, not per dataset, and every exclusion is counted.
2. **View / framing heuristic** — COCO has no view label. A sample is labelled
   ``front_like`` only when the eleven geometry landmarks are visible, the
   shoulders and hips are close to horizontal, and the box looks like a full body.
   That is a heuristic, and the output says so.

Nothing is copied into the repository, no model is trained, and re-running is
idempotent because sample ids derive from the COCO annotation ids.

    python tools/import_coco.py --root ~/posture-ai-datasets/coco \\
        --splits val2017 --view front_like --out /tmp/coco_eval/samples.jsonl \\
        --manifest /tmp/coco_eval/manifest.json
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.contracts import Landmark, LandmarkSet  # noqa: E402
from posture_ai.lab.dataset_format import (  # noqa: E402
    GEOMETRY_LANDMARKS,
    convert_keypoints,
    mapping_document,
    sample_status,
    sha256_file,
)
from posture_ai.lab.geometry_engine import hip_line_tilt_deg, shoulder_line_tilt_deg  # noqa: E402

TOOL_VERSION = "coco-import/1.0"
DATASET_ID = "coco"
DATASET_URL = "https://cocodataset.org/#keypoints-2017"
SPLIT_FILES = {
    "train2017": "annotations/person_keypoints_train2017.json",
    "val2017": "annotations/person_keypoints_val2017.json",
}
SPLIT_NAMES = {"train2017": "train", "val2017": "validation"}
VIEW_LABELS = ("front_like", "side_or_other", "unknown")
SHOULDER_TILT_LIMIT_DEG = 15.0
HIP_TILT_LIMIT_DEG = 15.0
MIN_BODY_ASPECT = 1.4
MIN_SHOULDER_WIDTH_RATIO = 0.10


# --------------------------------------------------------------------------- #
# Licence policy
# --------------------------------------------------------------------------- #
def licence_policy(licenses: list[dict]) -> dict[int, dict]:
    """Classify each licence id declared by the annotation file."""
    policy: dict[int, dict] = {}
    for item in licenses:
        licence_id = int(item.get("id", -1))
        name = str(item.get("name") or "")
        lowered = name.lower()
        if "noncommercial" in lowered:
            allowed, reason = False, "noncommercial_excluded"
        elif "noderivs" in lowered or "no deriv" in lowered:
            allowed, reason = False, "no_derivatives_excluded"
        elif any(key in lowered for key in ("public domain", "no known copyright restrictions", "government work")):
            allowed, reason = True, "public_domain_like"
        elif "attribution" in lowered:
            allowed, reason = True, "attribution_only"
        else:
            allowed, reason = False, "unknown_licence_excluded"
        policy[licence_id] = {
            "id": licence_id,
            "name": name,
            "allowed": allowed,
            "reason": reason,
            "share_alike": "sharealike" in lowered or "share-alike" in lowered,
        }
    return policy


def licence_decision(policy: dict[int, dict], licence_id: Optional[int]) -> dict:
    if licence_id is None or int(licence_id) not in policy:
        return {"allowed": False, "reason": "licence_id_unknown", "name": None}
    return policy[int(licence_id)]


# --------------------------------------------------------------------------- #
# View / framing heuristic
# --------------------------------------------------------------------------- #
def reference_landmarks(landmarks: dict[str, dict], width: int, height: int) -> LandmarkSet:
    items = [
        Landmark(name=name, x=float(item["x"]), y=float(item["y"]), visibility=1.0, presence=1.0)
        for name, item in landmarks.items()
        if "x" in item and "y" in item
    ]
    return LandmarkSet(image_width=width, image_height=height, landmarks=tuple(items))


def view_heuristic(landmarks: dict[str, dict], width: int, height: int, bbox: Optional[list]) -> dict:
    """Label the view from geometry only; never presented as ground truth."""
    visible = [name for name in GEOMETRY_LANDMARKS if "x" in landmarks.get(name, {})]
    if len(visible) < len(GEOMETRY_LANDMARKS):
        return {"label": "unknown", "reasons": ["geometry_landmarks_incomplete"]}

    reference = reference_landmarks(landmarks, width, height)
    shoulder_tilt = shoulder_line_tilt_deg(reference)
    hip_tilt = hip_line_tilt_deg(reference)
    left_shoulder = reference.get("left_shoulder")
    right_shoulder = reference.get("right_shoulder")
    shoulder_width = abs(right_shoulder.x - left_shoulder.x) if left_shoulder and right_shoulder else 0.0
    aspect = None
    if bbox and len(bbox) == 4 and bbox[2]:
        aspect = round(float(bbox[3]) / float(bbox[2]), 3)

    reasons: list[str] = []
    if shoulder_tilt is None or abs(shoulder_tilt) > SHOULDER_TILT_LIMIT_DEG:
        reasons.append(f"shoulder_tilt_out_of_range:{shoulder_tilt}")
    if hip_tilt is None or abs(hip_tilt) > HIP_TILT_LIMIT_DEG:
        reasons.append(f"hip_tilt_out_of_range:{hip_tilt}")
    if shoulder_width < MIN_SHOULDER_WIDTH_RATIO:
        reasons.append(f"shoulders_collapsed:{round(shoulder_width, 4)}")
    if aspect is None or aspect < MIN_BODY_ASPECT:
        reasons.append(f"body_not_full_length:{aspect}")

    if reasons:
        label = "side_or_other" if any("collapsed" in reason for reason in reasons) else "unknown"
        return {"label": label, "reasons": reasons, "shoulder_tilt": shoulder_tilt, "hip_tilt": hip_tilt}

    return {
        "label": "front_like",
        "reasons": [],
        "shoulder_tilt": shoulder_tilt,
        "hip_tilt": hip_tilt,
        "shoulder_width_ratio": round(shoulder_width, 4),
        "body_aspect": aspect,
    }


# --------------------------------------------------------------------------- #
# Import
# --------------------------------------------------------------------------- #
def build_sample(
    annotation: dict,
    image: dict,
    *,
    split_name: str,
    person_count: int,
    licence: dict,
    image_sha256: Optional[str],
) -> dict:
    width, height = int(image["width"]), int(image["height"])
    landmarks, missing, invalid, reasons = convert_keypoints(
        annotation.get("keypoints") or [], width=width, height=height
    )
    status, status_reasons = sample_status(landmarks, missing, invalid, reasons=reasons)
    view = view_heuristic(landmarks, width, height, annotation.get("bbox"))
    return {
        "sample_id": f"{DATASET_ID}:{split_name}:{int(annotation['id'])}",
        "dataset_id": DATASET_ID,
        "status": status,
        "status_reasons": status_reasons,
        "split": split_name,
        "source_annotation_id": int(annotation["id"]),
        "source_image_id": int(image["id"]),
        "image": {
            "file_name": image["file_name"],
            "width": width,
            "height": height,
            "sha256": image_sha256,
        },
        "keypoints": landmarks,
        "missing_keypoints": missing,
        "invalid_keypoints": invalid,
        "bbox": annotation.get("bbox"),
        "iscrowd": annotation.get("iscrowd"),
        "person_count_in_image": person_count,
        "view": view,
        "license": {
            "id": licence.get("id"),
            "name": licence.get("name"),
            "decision": licence.get("reason"),
            "share_alike": licence.get("share_alike"),
        },
        "provenance": {
            "importer_version": TOOL_VERSION,
            "annotation_file": None,  # filled by the caller per split
            "annotation_sha256": None,
            "source_url": DATASET_URL,
            "imported_at": None,
        },
    }


def load_split(root: Path, split: str) -> tuple[dict, Path, str]:
    relative = SPLIT_FILES[split]
    path = root / relative
    if not path.is_file():
        raise FileNotFoundError(str(path))
    payload = json.loads(path.read_text(encoding="utf-8"))
    return payload, path, sha256_file(path)


def run(
    root: Path,
    *,
    splits: list[str],
    view_filter: Optional[str],
    status_filter: str = "not_rejected",
    max_persons: Optional[int] = None,
    limit: Optional[int] = None,
    images_root: Optional[Path] = None,
    hash_images: bool = False,
) -> tuple[list[dict], dict]:
    samples: list[dict] = []
    report: dict = {
        "tool_version": TOOL_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "splits": {},
        "licence_excluded": {},
        "view_counts": {label: 0 for label in VIEW_LABELS},
        "status_counts": {"complete": 0, "partial": 0, "rejected": 0},
        "filters": {
            "view": view_filter,
            "status": status_filter,
            "max_persons": max_persons,
            "hash_images": hash_images,
        },
    }

    for split in splits:
        payload, path, annotation_sha = load_split(root, split)
        policy = licence_policy(payload.get("licenses", []))
        images = {int(item["id"]): item for item in payload.get("images", [])}
        persons_per_image: dict[int, int] = {}
        for annotation in payload.get("annotations", []):
            persons_per_image[int(annotation["image_id"])] = persons_per_image.get(
                int(annotation["image_id"]), 0
            ) + 1

        split_counts = {"candidates": 0, "imported": 0, "excluded_licence": 0,
                        "excluded_view": 0, "excluded_status": 0, "excluded_multi_person": 0}
        for annotation in payload.get("annotations", []):
            if limit is not None and len(samples) >= limit:
                break
            image = images.get(int(annotation["image_id"]))
            if image is None or not annotation.get("keypoints"):
                continue
            split_counts["candidates"] += 1

            licence = licence_decision(policy, image.get("license"))
            if not licence.get("allowed"):
                split_counts["excluded_licence"] += 1
                key = licence.get("reason") or "unknown"
                report["licence_excluded"][key] = report["licence_excluded"].get(key, 0) + 1
                continue

            person_count = persons_per_image[int(annotation["image_id"])]
            if max_persons is not None and person_count > max_persons:
                split_counts["excluded_multi_person"] += 1
                continue

            image_sha = None
            if hash_images and images_root is not None:
                candidate = images_root / split / image["file_name"]
                image_sha = sha256_file(candidate) if candidate.is_file() else None

            sample = build_sample(
                annotation, image, split_name=SPLIT_NAMES[split], person_count=person_count,
                licence=licence, image_sha256=image_sha,
            )
            sample["provenance"].update(
                {"annotation_file": str(path.relative_to(root)), "annotation_sha256": annotation_sha,
                 "imported_at": report["generated_at"]}
            )

            report["view_counts"][sample["view"]["label"]] += 1
            report["status_counts"][sample["status"]] += 1

            if status_filter == "not_rejected" and sample["status"] == "rejected":
                split_counts["excluded_status"] += 1
                continue
            if status_filter in {"complete", "partial"} and sample["status"] != status_filter:
                split_counts["excluded_status"] += 1
                continue
            if view_filter and sample["view"]["label"] != view_filter:
                split_counts["excluded_view"] += 1
                continue

            samples.append(sample)
            split_counts["imported"] += 1

        report["splits"][split] = {**split_counts, "annotation_sha256": annotation_sha}

    samples.sort(key=lambda item: item["sample_id"])
    report["counts"] = {
        "imported": len(samples),
        "splits": report["splits"],
    }
    report["mapping"] = mapping_document()
    report["notes_fa"] = (
        "مجوز هر تصویر جداگانه بررسی شد؛ نسخه‌های NonCommercial و NoDerivatives کنار گذاشته شدند. "
        "برچسب نما heuristic است و مرجع متخصص نیست."
    )
    return samples, report


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def write_outputs(samples: list[dict], report: dict, out: Path, manifest: Optional[Path]) -> None:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for sample in samples:
            handle.write(json.dumps(sample, ensure_ascii=False) + "\n")
    if manifest is not None:
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Import COCO keypoints for evaluation")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--splits", nargs="+", default=["val2017"], choices=sorted(SPLIT_FILES))
    parser.add_argument("--view", default="front_like", choices=[None, *VIEW_LABELS])
    parser.add_argument("--status", default="not_rejected", choices=["not_rejected", "complete", "partial", "rejected"])
    parser.add_argument("--max-persons", type=int, default=1)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--hash-images", action="store_true")
    parser.add_argument("--out", type=Path, default=None)
    parser.add_argument("--manifest", type=Path, default=None)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    for path in (args.out, args.manifest):
        if path is not None and _inside_repo(path):
            print("refused: keep evaluation data outside the repository", file=sys.stderr)
            return 2

    try:
        samples, report = run(
            args.root,
            splits=args.splits,
            view_filter=args.view,
            status_filter=args.status,
            max_persons=args.max_persons,
            limit=args.limit,
            images_root=args.root / "images" if (args.root / "images").is_dir() else args.root,
            hash_images=args.hash_images,
        )
    except FileNotFoundError as exc:
        print(f"annotation file not found: {exc}", file=sys.stderr)
        return 2
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        print(f"unreadable annotation file: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2

    if args.dry_run:
        print(json.dumps(report["splits"], ensure_ascii=False, indent=2))
        print(f"dry run: {len(samples)} samples would be written, nothing was written")
        return 0

    if args.out is not None:
        write_outputs(samples, report, args.out, args.manifest)
    print(json.dumps(report["splits"], ensure_ascii=False))
    print(f"imported: {len(samples)} · view filter: {args.view} · max persons: {args.max_persons}")
    if args.out is not None:
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
