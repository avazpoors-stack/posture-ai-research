"""Local-only import service for P1 capture attempts.

It copies participant images and metadata to a user-home application folder, never
into the repository. It performs no pose estimation or clinical assessment.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image

from posture_ai.domain.capture_metadata import CaptureMetadata

APP_DATA_ROOT = Path.home() / ".posture_ai_research" / "pilot_workspace"
SUPPORTED_IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png"})


def sha256_sample_id(source: Path) -> str:
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    return f"sha256:{digest}"


def import_capture(source: Path, raw_metadata: dict[str, Any], root: Path = APP_DATA_ROOT) -> Path:
    """Copy one image and persist matching validated metadata in local app storage."""
    if source.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
        raise ValueError("unsupported_image_format")
    if not source.is_file():
        raise FileNotFoundError(source)

    metadata = dict(raw_metadata)
    with Image.open(source) as image:
        width, height = image.size
    metadata["image_width"] = width
    metadata["image_height"] = height
    metadata["sample_id"] = sha256_sample_id(source)
    metadata.setdefault("captured_at", datetime.now(timezone.utc).isoformat())
    capture = CaptureMetadata.from_dict(metadata)

    images_dir = root / "images" / capture.capture_session_id
    metadata_dir = root / "capture_metadata"
    images_dir.mkdir(parents=True, exist_ok=True)
    metadata_dir.mkdir(parents=True, exist_ok=True)

    destination = images_dir / f"{capture.sample_id.removeprefix('sha256:')}{source.suffix.lower()}"
    if not destination.exists():
        shutil.copy2(source, destination)

    metadata_path = metadata_dir / f"{capture.sample_id.removeprefix('sha256:')}.json"
    metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")
    return metadata_path
