#!/usr/bin/env python3
"""Import the public SelfMadeHumanPose annotations into the lab's evaluation format.

This is an **evaluation** importer, not a training pipeline:

* it reads the COCO-format keypoint annotations and converts them to the internal
  landmark names, keeping missing/occluded/invalid points explicit instead of
  filling them with zeros;
* it writes one portable JSON file **outside** the repository plus optional rows
  in the local SQLite database;
* it never copies an image, never imports the vision model, and never touches the
  feature registry;
* re-running it is idempotent: sample ids come from the annotation ids, and the
  database upserts on the primary key.

Usage::

    python tools/import_dataset.py --dataset-root ~/posture-ai-datasets/selfmadehumanpose \\
        --out ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \\
        --db data/lab/posture_lab.sqlite --report /tmp/import_report.json
    python tools/import_dataset.py --dataset-root ... --dry-run     # nothing is written

Exit codes: 0 ok, 2 bad input/arguments, 3 licence not verifiable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

IMPORTER_VERSION = "selfmadehumanpose-import/1.0"
DATASET_ID = "selfmadehumanpose"
DATASET_TITLE = "SelfMadeHumanPose Dataset"
DATASET_URL = "https://github.com/Super-Zuo-Tian/SelfMadeHumanPose-Dataset"
DECLARED_LICENCE = "CC BY 4.0"
LICENCE_REQUIRED_PHRASES = ("creative commons attribution 4.0", "cc by 4.0")
ANNOTATION_FILE = "annotations/person_keypoints.json"
LICENCE_FILE = "LICENSE"

# COCO-17 order, as the dataset's own category definition lists it. The importer
# checks this against the file instead of trusting the constant.
COCO_KEYPOINT_NAMES = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
)

# Internal names come from src/posture_ai/lab/pose_engine.py (BlazePose naming).
INTERNAL_ONLY_LANDMARKS = (
    "left_eye_inner", "left_eye_outer", "right_eye_inner", "right_eye_outer",
    "mouth_left", "mouth_right", "left_pinky", "right_pinky", "left_index",
    "right_index", "left_thumb", "right_thumb", "left_heel", "right_heel",
    "left_foot_index", "right_foot_index",
)

GEOMETRY_LANDMARKS = (
    "nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)

MIN_VALID_KEYPOINTS = 8
COORD_TOLERANCE = 0.5  # pixels of slack for rounding in the source file
VISIBILITY_STATES = {0: "missing", 1: "occluded", 2: "visible"}


# --------------------------------------------------------------------------- #
# Hashing helpers
# --------------------------------------------------------------------------- #
def sha256_file(path: Path, *, chunk: int = 1 << 20) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- #
# Splits by image id (no subject ids exist in this dataset — see docs)
# --------------------------------------------------------------------------- #
def split_for_image(image_id: int, *, seed: int = 20261201, train: int = 70, val: int = 15) -> str:
    """Deterministic image-level split in percent, stable across machines."""
    bucket = int(hashlib.sha256(f"{seed}:{image_id}".encode("utf-8")).hexdigest()[:8], 16) % 100
    if bucket < train:
        return "train"
    if bucket < train + val:
        return "validation"
    return "test"


# --------------------------------------------------------------------------- #
# Keypoint conversion
# --------------------------------------------------------------------------- #
def convert_keypoints(
    keypoints: Iterable[float],
    *,
    width: int,
    height: int,
) -> tuple[dict[str, dict], list[str], list[str], list[str]]:
    """Convert COCO triplets to internal landmarks.

    Returns ``(landmarks, missing, invalid, reasons)``. A point labelled ``v=0`` is
    **missing**: its coordinates are placeholders and must not become (0, 0).
    """
    values = list(keypoints)
    landmarks: dict[str, dict] = {}
    missing: list[str] = []
    invalid: list[str] = []
    reasons: list[str] = []

    if len(values) != len(COCO_KEYPOINT_NAMES) * 3:
        return {}, [], [], [f"keypoint_length:{len(values)}"]

    for index, name in enumerate(COCO_KEYPOINT_NAMES):
        x, y, vis = values[index * 3 : index * 3 + 3]
        state = VISIBILITY_STATES.get(int(vis)) if isinstance(vis, (int, float)) else None
        entry: dict = {"index": index, "state": state or "invalid"}

        if state is None:
            invalid.append(name)
            reasons.append(f"visibility_invalid:{name}")
            landmarks[name] = entry
            continue

        if state == "missing":
            # Deliberately no x/y: zeros in COCO mean "not labelled", not a location.
            entry["raw"] = [x, y, vis]
            missing.append(name)
            landmarks[name] = entry
            continue

        if not all(isinstance(value, (int, float)) for value in (x, y)) or not (
            math.isfinite(x) and math.isfinite(y)
        ):
            invalid.append(name)
            reasons.append(f"coordinate_not_finite:{name}")
            landmarks[name] = entry
            continue

        if not (-COORD_TOLERANCE <= x <= width + COORD_TOLERANCE and -COORD_TOLERANCE <= y <= height + COORD_TOLERANCE):
            invalid.append(name)
            reasons.append(f"coordinate_out_of_frame:{name}")
            entry.update({"raw": [x, y, vis], "frame": [width, height]})
            landmarks[name] = entry
            continue

        if x == 0 and y == 0:
            # v>0 with placeholder coordinates is a labelling contradiction.
            invalid.append(name)
            reasons.append(f"placeholder_with_visibility:{name}")
            entry["raw"] = [x, y, vis]
            landmarks[name] = entry
            continue

        entry.update(
            {
                "x": round(x / width, 6),
                "y": round(y / height, 6),
                "raw": [x, y, vis],
                "visibility": vis,
            }
        )
        landmarks[name] = entry

    return landmarks, missing, invalid, reasons


def sample_status(
    landmarks: dict[str, dict],
    missing: list[str],
    invalid: list[str],
    *,
    reasons: list[str],
) -> tuple[str, list[str]]:
    """Decide ``complete`` / ``partial`` / ``rejected`` for one annotation."""
    usable = [name for name, item in landmarks.items() if "x" in item]
    geometry_usable = [name for name in GEOMETRY_LANDMARKS if "x" in landmarks.get(name, {})]
    status_reasons = list(reasons)

    if len(usable) < MIN_VALID_KEYPOINTS:
        status_reasons.append(f"too_few_usable_keypoints:{len(usable)}")
        return "rejected", status_reasons
    if len(geometry_usable) < len(GEOMETRY_LANDMARKS):
        lowered = sorted(set(GEOMETRY_LANDMARKS) - set(geometry_usable))
        status_reasons.append("geometry_landmarks_incomplete:" + ",".join(lowered))
        return "partial", status_reasons
    if missing or invalid:
        status_reasons.append("keypoints_missing_or_invalid")
        return "partial", status_reasons
    return "complete", status_reasons


# --------------------------------------------------------------------------- #
# Dataset level
# --------------------------------------------------------------------------- #
@dataclass
class ImportContext:
    root: Path
    annotation_path: Path
    licence_path: Path
    annotation_sha256: str
    licence_sha256: str
    licence_text: str
    images: dict[int, dict]
    annotations: list[dict]
    generated_at: str
    split_seed: int = 20261201
    image_hash_cache: dict[str, str] = field(default_factory=dict)

    def image_sha(self, file_name: str) -> Optional[str]:
        if file_name in self.image_hash_cache:
            return self.image_hash_cache[file_name]
        path = self.root / "images" / file_name
        if not path.is_file():
            return None
        digest = sha256_file(path)
        self.image_hash_cache[file_name] = digest
        return digest


class ImportFailure(Exception):
    """Raised when the dataset cannot be imported at all."""

    def __init__(self, code: str, message_fa: str) -> None:
        super().__init__(code)
        self.code = code
        self.message_fa = message_fa


def verify_licence(root: Path) -> tuple[Path, str, str]:
    path = root / LICENCE_FILE
    if not path.is_file():
        raise ImportFailure("licence_file_missing", "فایل مجوز پیدا نشد؛ بدون مجوز، import انجام نمی‌شود.")
    text = path.read_text(encoding="utf-8", errors="replace")
    lowered = " ".join(text.lower().split())
    if not any(phrase in lowered for phrase in LICENCE_REQUIRED_PHRASES):
        raise ImportFailure("licence_not_cc_by", "متن مجوز، CC BY 4.0 را تصریح نمی‌کند؛ import متوقف شد.")
    return path, text, sha256_text(text)


def load_context(root: Path, *, split_seed: int = 20261201) -> ImportContext:
    annotation_path = root / ANNOTATION_FILE
    if not annotation_path.is_file():
        raise ImportFailure("annotation_missing", f"فایل {ANNOTATION_FILE} پیدا نشد.")
    payload = json.loads(annotation_path.read_text(encoding="utf-8"))

    categories = {item.get("name"): item for item in payload.get("categories", [])}
    pose_category = categories.get("person_pose")
    if pose_category is None:
        raise ImportFailure("pose_category_missing", "دستهٔ person_pose در فایل annotation نیست.")
    declared_names = tuple(pose_category.get("keypoints") or ())
    if declared_names != COCO_KEYPOINT_NAMES:
        raise ImportFailure(
            "keypoint_order_mismatch",
            f"ترتیب keypointها با انتظار COCO-17 یکی نیست: {declared_names}",
        )

    images = {int(item["id"]): item for item in payload.get("images", [])}
    annotations = [
        item for item in payload.get("annotations", []) if int(item.get("category_id", -1)) == int(pose_category["id"])
    ]
    if not annotations:
        raise ImportFailure("no_pose_annotations", "هیچ annotation از نوع pose پیدا نشد.")

    licence_path, licence_text, licence_sha = verify_licence(root)
    return ImportContext(
        root=root,
        annotation_path=annotation_path,
        licence_path=licence_path,
        annotation_sha256=sha256_file(annotation_path),
        licence_sha256=licence_sha,
        licence_text=licence_text,
        images=images,
        annotations=sorted(annotations, key=lambda item: int(item["id"])),
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        split_seed=split_seed,
    )


def build_sample(annotation: dict, context: ImportContext) -> dict:
    annotation_id = int(annotation["id"])
    image_id = int(annotation["image_id"])
    image = context.images.get(image_id)
    base = {
        "sample_id": f"{DATASET_ID}:{annotation_id}",
        "dataset_id": DATASET_ID,
        "source_annotation_id": annotation_id,
        "source_image_id": image_id,
        "license": DECLARED_LICENCE,
        "provenance": {
            "importer_version": IMPORTER_VERSION,
            "annotation_file": ANNOTATION_FILE,
            "annotation_sha256": context.annotation_sha256,
            "licence_file": LICENCE_FILE,
            "licence_sha256": context.licence_sha256,
            "imported_at": context.generated_at,
        },
    }

    if image is None:
        return {
            **base,
            "status": "rejected",
            "reasons": ["image_record_missing"],
            "keypoints": {},
            "missing_keypoints": [],
            "invalid_keypoints": [],
        }

    width, height = int(image["width"]), int(image["height"])
    base["image"] = {
        "file_name": image["file_name"],
        "width": width,
        "height": height,
    }
    base["split"] = split_for_image(image_id, seed=context.split_seed)
    base["provenance"].update({"image_file": image["file_name"], "image_sha256": context.image_sha(image["file_name"])})

    keypoints = annotation.get("keypoints") or []
    landmarks, missing, invalid, reasons = convert_keypoints(keypoints, width=width, height=height)
    base["keypoints"] = landmarks
    base["missing_keypoints"] = missing
    base["invalid_keypoints"] = invalid
    base["bbox"] = annotation.get("bbox")
    base["area"] = annotation.get("area")
    base["iscrowd"] = annotation.get("iscrowd")
    base["declared_num_keypoints"] = annotation.get("num_keypoints")

    if annotation.get("iscrowd"):
        base["status"] = "rejected"
        base["reasons"] = reasons + ["crowd_annotation"]
        return base

    if base["provenance"].get("image_sha256") is None:
        base["status"] = "rejected"
        base["reasons"] = reasons + ["image_file_missing"]
        return base

    declared = annotation.get("num_keypoints")
    computed = sum(1 for item in landmarks.values() if "x" in item)
    if isinstance(declared, int) and declared != computed:
        reasons = reasons + [f"num_keypoints_mismatch:{declared}!={computed}"]

    status, status_reasons = sample_status(landmarks, missing, invalid, reasons=reasons)
    base["status"] = status
    base["reasons"] = status_reasons
    return base


def mapping_document() -> dict:
    return {
        "source_format": "COCO person_keypoints (17 keypoints, triplets x, y, visibility)",
        "target_format": "posture_ai lab landmark names (see src/posture_ai/lab/pose_engine.py)",
        "coordinate_system": "normalized to image width/height, origin top-left",
        "pairs": [{"source_index": i, "source_name": name, "target_name": name} for i, name in enumerate(COCO_KEYPOINT_NAMES)],
        "unmapped_target_landmarks": list(INTERNAL_ONLY_LANDMARKS),
        "unmapped_source_keypoints": [],
        "visibility_states": {"0": "missing", "1": "occluded", "2": "visible"},
        "missing_point_policy": "no x/y is emitted for v=0; the raw triplet is kept for audit",
        "geometry_landmarks": list(GEOMETRY_LANDMARKS),
        "notes_fa": (
            "COCO فقط ۱۷ نقطه دارد؛ ۱۶ نقطهٔ دیگر BlazePose (صورت، دست، پا) در این دیتاست وجود ندارد "
            "و هیچ‌گاه با صفر پر نمی‌شود."
        ),
    }


def build_dataset(context: ImportContext, *, limit: Optional[int] = None) -> dict:
    annotations = context.annotations[:limit] if limit else context.annotations
    samples = [build_sample(item, context) for item in annotations]
    counts = {"complete": 0, "partial": 0, "rejected": 0}
    reason_histogram: dict[str, int] = {}
    for sample in samples:
        counts[sample["status"]] = counts.get(sample["status"], 0) + 1
        for reason in sample.get("reasons", []):
            code = reason.split(":")[0]
            reason_histogram[code] = reason_histogram.get(code, 0) + 1

    keypoint_coverage = {
        name: sum(1 for sample in samples if "x" in sample["keypoints"].get(name, {}))
        for name in COCO_KEYPOINT_NAMES
    }
    splits = {"train": 0, "validation": 0, "test": 0, "unassigned": 0}
    for sample in samples:
        splits[sample.get("split", "unassigned")] = splits.get(sample.get("split", "unassigned"), 0) + 1

    images_used = sorted({sample["source_image_id"] for sample in samples})
    return {
        "schema_version": "1",
        "purpose": "evaluation_only",
        "generated_at": context.generated_at,
        "importer": {"version": IMPORTER_VERSION, "tool": "tools/import_dataset.py"},
        "dataset": {
            "id": DATASET_ID,
            "title": DATASET_TITLE,
            "url": DATASET_URL,
            "licence": DECLARED_LICENCE,
            "licence_sha256": context.licence_sha256,
            "annotation_file": ANNOTATION_FILE,
            "annotation_sha256": context.annotation_sha256,
            "images_in_source": len(context.images),
            "pose_annotations_in_source": len(context.annotations),
            "images_referenced_here": len(images_used),
        },
        "mapping": mapping_document(),
        "split_policy": {
            "method": "deterministic hash of image_id",
            "seed": context.split_seed,
            "ratios_percent": {"train": 70, "validation": 15, "test": 15},
            "unit": "image",
            "limitation_fa": "این دیتاست شناسهٔ شخص ندارد؛ پس تقسیم در سطح تصویر است و نشتِ آزمودنی قابل رد نیست.",
        },
        "samples": samples,
        "summary": {
            "counts": counts,
            "reason_histogram": reason_histogram,
            "splits": splits,
            "keypoint_coverage": keypoint_coverage,
            "images_referenced": len(images_used),
            "notes_fa": (
                "همهٔ نمونه‌ها از annotation عمومی ساخته شده‌اند؛ تصویری کپی یا در Git ذخیره نشده است."
            ),
        },
    }


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #
def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def record_in_database(database: Path, dataset: dict) -> int:
    from posture_ai.lab.database import LabRepository

    written = 0
    with LabRepository(database) as repository:
        for sample in dataset["samples"]:
            provenance = json.dumps(
                {
                    "provenance": sample.get("provenance", {}),
                    "reasons": sample.get("reasons", []),
                    "missing_keypoints": sample.get("missing_keypoints", []),
                    "invalid_keypoints": sample.get("invalid_keypoints", []),
                    "image": sample.get("image"),
                    "bbox": sample.get("bbox"),
                },
                ensure_ascii=False,
            )
            repository.record_dataset_sample(
                sample["sample_id"],
                DATASET_ID,
                source_url=DATASET_URL,
                license=DECLARED_LICENCE,
                image_sha256=(sample.get("provenance") or {}).get("image_sha256"),
                split=sample.get("split"),
                notes=(
                    f"status={sample['status']}; reasons={','.join(sample.get('reasons', [])) or 'none'}; "
                    f"image={sample.get('image', {}).get('file_name')}; split={sample.get('split')}"
                ),
                annotation_sha256=(sample.get("provenance") or {}).get("annotation_sha256"),
                status=sample["status"],
                provenance=provenance,
            )
            written += 1
    return written


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Import SelfMadeHumanPose annotations for evaluation")
    parser.add_argument("--dataset-root", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=None, help="evaluation_dataset.json (outside the repository)")
    parser.add_argument("--db", type=Path, default=None, help="optional SQLite database for provenance rows")
    parser.add_argument("--report", type=Path, default=None, help="optional JSON import report")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--split-seed", type=int, default=20261201)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--purpose", default="evaluation_only", choices=["evaluation_only"])
    args = parser.parse_args(argv)

    try:
        context = load_context(args.dataset_root, split_seed=args.split_seed)
    except ImportFailure as exc:
        print(f"import aborted: {exc.code} — {exc.message_fa}", file=sys.stderr)
        return 3
    except (json.JSONDecodeError, KeyError, TypeError, ValueError) as exc:
        print(f"import aborted: unreadable annotation file ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 2

    dataset = build_dataset(context, limit=args.limit)
    summary = dataset["summary"]
    report = {
        "generated_at": dataset["generated_at"],
        "importer_version": IMPORTER_VERSION,
        "dataset_root": str(args.dataset_root),
        "dry_run": bool(args.dry_run),
        "counts": summary["counts"],
        "reason_histogram": summary["reason_histogram"],
        "splits": summary["splits"],
        "images_referenced": summary["images_referenced"],
        "annotation_sha256": context.annotation_sha256,
        "licence": DECLARED_LICENCE,
        "outputs": {"dataset": str(args.out) if args.out else None, "db": str(args.db) if args.db else None},
    }

    if args.out is not None and _inside_repo(args.out):
        print("refused: output path is inside the repository; keep evaluation data outside Git", file=sys.stderr)
        return 2

    if args.dry_run:
        report["written"] = {"dataset": False, "db_rows": 0}
        _emit(report, args, dataset)
        print("dry run: nothing was written", file=sys.stderr)
        return 0

    written = {"dataset": False, "db_rows": 0}
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(dataset, ensure_ascii=False, indent=2), encoding="utf-8")
        written["dataset"] = True
    if args.db is not None:
        written["db_rows"] = record_in_database(args.db, dataset)
    report["written"] = written

    _emit(report, args, dataset)
    return 0


def _emit(report: dict, args, dataset: dict) -> None:  # noqa: ANN001 - argparse namespace
    if args.report is not None:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report["counts"], ensure_ascii=False))
    print(f"samples: {len(dataset['samples'])} · splits: {report['splits']}")


if __name__ == "__main__":
    raise SystemExit(main())
