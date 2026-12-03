"""Canonical COCO-keypoint → lab-landmark conversion shared by the data importers.

Everything here is pure: no I/O beyond hashing, no MediaPipe, no model, no registry.
Keeping one implementation means the SelfMadeHumanPose importer and the COCO
importer can never disagree about what "missing" or "partial" means.
"""
from __future__ import annotations

import hashlib
import math
from pathlib import Path
from typing import Iterable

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
# Mapping document
# --------------------------------------------------------------------------- #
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
