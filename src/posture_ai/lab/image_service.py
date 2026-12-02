"""Image intake and candidate image-quality assessment.

The quality stage is the only stage that runs before pose extraction. It uses
Pillow only, so it works without any pose model or network access.
"""
from __future__ import annotations

import hashlib
import io
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image, ImageFilter, ImageOps, ImageStat

from posture_ai.lab.contracts import ImageQuality, QualityStatus

ALLOWED_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})
POLICY_PATH = Path(__file__).resolve().parents[3] / "configs" / "lab_quality_policy.json"


class ImageRejected(ValueError):
    """Raised when bytes cannot be treated as an approved still image."""


@dataclass(frozen=True)
class LoadedImage:
    image: Image.Image
    width: int
    height: int
    image_format: str
    exif_orientation_applied: bool


def load_policy(path: Optional[Path] = None) -> dict:
    return json.loads((path or POLICY_PATH).read_text(encoding="utf-8"))


def load_image(data: bytes) -> LoadedImage:
    """Decode bytes, normalize orientation and orientation metadata.

    EXIF/GPS metadata is dropped: only pixels and the normalized orientation
    survive, so nothing location-bearing can be written to a report later.
    """
    if not data:
        raise ImageRejected("empty_file")
    try:
        image = Image.open(io.BytesIO(data))
        image_format = (image.format or "").upper()
        image.load()
    except Exception as exc:  # Pillow raises several unrelated types here
        raise ImageRejected("unreadable_image") from exc
    if image_format not in ALLOWED_FORMATS:
        raise ImageRejected(f"unsupported_format:{image_format.lower() or 'unknown'}")

    orientation = image.getexif().get(274, 1)
    transposed = ImageOps.exif_transpose(image)
    if transposed.mode not in {"RGB", "L"}:
        transposed = transposed.convert("RGB")
    # Pixel-only copy: EXIF/GPS/ICC blocks are not carried into the lab pipeline.
    normalized = Image.new(transposed.mode, transposed.size)
    normalized.paste(transposed)
    return LoadedImage(
        image=normalized,
        width=normalized.width,
        height=normalized.height,
        image_format=image_format,
        exif_orientation_applied=orientation not in (1, None),
    )


def _sharpness(gray: Image.Image) -> float:
    """Edge-energy proxy: standard deviation of a FIND_EDGES pass.

    Higher is sharper. This is a heuristic that correlates with focus, not a
    validated blur metric.
    """
    sample = gray.copy()
    if sample.width > 512:
        ratio = 512 / sample.width
        sample = sample.resize((512, max(1, int(sample.height * ratio))), Image.Resampling.BILINEAR)
    edges = sample.filter(ImageFilter.FIND_EDGES)
    return round(float(ImageStat.Stat(edges).stddev[0]), 2)


def assess_quality(image: Image.Image, policy: Optional[dict] = None) -> ImageQuality:
    """Assign a candidate quality level and every reason that lowered it."""
    policy = policy or load_policy()
    gray = image.convert("L")
    stat = ImageStat.Stat(gray)
    sharpness = _sharpness(gray)
    brightness = round(float(stat.mean[0]), 2)
    contrast = round(float(stat.stddev[0]), 2)

    resolution = policy["resolution"]
    sharp_policy = policy["sharpness"]
    brightness_policy = policy["brightness"]
    contrast_policy = policy["contrast"]

    reasons: list[str] = []
    status = QualityStatus.Q3_PROTOCOL_COMPLIANT

    def downgrade(level: QualityStatus, reason: str) -> None:
        nonlocal status
        reasons.append(reason)
        order = list(QualityStatus)
        if order.index(level) < order.index(status):
            status = level

    width, height = image.width, image.height
    if width < resolution["q0_below_width"] or height < resolution["q0_below_height"]:
        downgrade(QualityStatus.Q0_UNUSABLE, "resolution_too_low")
    elif width < resolution["q2_min_width"] or height < resolution["q2_min_height"]:
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "resolution_below_q2_minimum")

    if sharpness < sharp_policy["q0_below"]:
        downgrade(QualityStatus.Q0_UNUSABLE, "severe_blur")
    elif sharpness < sharp_policy["q1_below"]:
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "blur_retake_required")

    if brightness < brightness_policy["q1_below"]:
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "underexposed")
    elif brightness > brightness_policy["q1_above"]:
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "overexposed")

    if contrast < contrast_policy["q1_below"]:
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "low_contrast")

    if status is QualityStatus.Q3_PROTOCOL_COMPLIANT:
        if width < resolution["q3_min_width"] or height < resolution["q3_min_height"]:
            status = QualityStatus.Q2_ACCEPTABLE
            reasons.append("resolution_below_protocol_target")
        elif sharpness < sharp_policy["q3_min"]:
            status = QualityStatus.Q2_ACCEPTABLE
            reasons.append("sharpness_below_protocol_target")
        elif contrast < contrast_policy["q3_min"]:
            status = QualityStatus.Q2_ACCEPTABLE
            reasons.append("contrast_below_protocol_target")

    return ImageQuality(
        status=status,
        width=width,
        height=height,
        sharpness=sharpness,
        brightness=brightness,
        contrast=contrast,
        reasons=tuple(dict.fromkeys(reasons)),
        details={"policy_version": policy.get("policy_version", "unknown")},
    )


def describe_format(loaded: LoadedImage) -> str:
    return f"{loaded.image_format.lower()}_{loaded.width}x{loaded.height}"


def image_sha256(data: bytes) -> str:
    """Stable sample identity without keeping the image."""
    return hashlib.sha256(data).hexdigest()


def sanitize_image(image: Image.Image, max_dim: int = 1600, quality: int = 92) -> bytes:
    """Return a metadata-free JPEG copy for pose extraction and the vision model.

    Only pixels are carried over: EXIF, GPS, ICC profiles and comments are gone,
    and oversized images are downscaled so nothing unexpected is transmitted.
    """
    working = image
    if max(working.size) > max_dim:
        ratio = max_dim / max(working.size)
        working = working.resize(
            (max(1, int(working.width * ratio)), max(1, int(working.height * ratio))),
            Image.Resampling.LANCZOS,
        )
    clean = Image.new("RGB", working.size)
    clean.paste(working.convert("RGB"))
    buffer = io.BytesIO()
    clean.save(buffer, format="JPEG", quality=quality, optimize=True)
    return buffer.getvalue()
