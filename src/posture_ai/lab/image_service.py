"""Image intake and candidate image-quality assessment.

The quality stage is the only stage that runs before pose extraction. It uses
Pillow only, so it works without any pose model or network access.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PIL import Image, ImageFilter, ImageOps, ImageStat

from posture_ai.lab.contracts import ImageQuality, QualityStatus

# HEIC/HEIF is what many phones (Samsung, iPhone) write by default. Pillow cannot
# read it on its own, so the plugin is registered once, at import time. When the
# plugin is missing the rejection message says exactly what to install instead of
# pretending the photo is broken.
try:  # pragma: no cover - exercised by the availability flag, not by a branch
    from pillow_heif import register_heif_opener as _register_heif_opener

    _register_heif_opener()
    HEIF_SUPPORTED = True
except Exception:  # noqa: BLE001 - a missing optional plugin must not break import
    HEIF_SUPPORTED = False

#: Container formats the intake accepts. ``MPO`` is a JPEG with extra frames and
#: is what several Android cameras actually write; ``HEIF``/``HEIC`` cover the
#: default phone format; ``AVIF``, ``TIFF``, ``BMP`` and ``GIF`` show up in
#: screenshots, scanners and downloads.
ALLOWED_FORMATS = frozenset(
    {
        "JPEG",
        "MPO",
        "PNG",
        "WEBP",
        "GIF",
        "TIFF",
        "BMP",
        "HEIF",
        "HEIC",
        "AVIF",
        "JPEG2000",
    }
)

#: Short reader-facing list for the UI and for error messages.
SUPPORTED_FORMATS_FA = "JPEG، PNG، WEBP، HEIC/HEIF، AVIF، TIFF، BMP، GIF"

#: 32 MB covers a 108 MP Samsung JPEG and an iPhone HEIC with room to spare.
DEFAULT_MAX_IMAGE_BYTES = int(
    os.environ.get("POSTURE_AI_LAB_MAX_IMAGE_BYTES", str(32 * 1024 * 1024))
)

#: A decompression guard, not a quality rule: 80 MP is above any phone camera.
DEFAULT_MAX_PIXELS = int(os.environ.get("POSTURE_AI_LAB_MAX_PIXELS", str(80_000_000)))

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


def _to_rgb(image: Image.Image) -> Image.Image:
    """Convert any Pillow mode to a plain RGB image, without inventing pixels.

    Palette, CMYK, 16-bit and alpha images are common from scanners, screenshots
    and phone exports; the analysis stages require RGB or L, so the conversion is
    explicit and alpha is composited on white rather than silently dropped.
    """
    if image.mode in {"RGB", "L"}:
        return image
    if image.mode in {"RGBA", "LA", "PA"} or (image.mode == "P" and "transparency" in image.info):
        rgba = image.convert("RGBA")
        canvas = Image.new("RGB", rgba.size, (255, 255, 255))
        canvas.paste(rgba, mask=rgba.split()[-1])
        return canvas
    if image.mode == "P":
        return image.convert("RGB")
    if image.mode.startswith("I;16") or image.mode == "I":
        # 16-bit greyscale (scanners, some DNG exports): scale to 8-bit properly.
        return image.convert("I").point(lambda value: value * (1 / 256)).convert("L")
    return image.convert("RGB")


def load_image(
    data: bytes,
    *,
    max_bytes: Optional[int] = None,
    max_pixels: Optional[int] = None,
) -> LoadedImage:
    """Decode bytes, normalize orientation and orientation metadata.

    EXIF/GPS metadata is dropped: only pixels and the normalized orientation
    survive, so nothing location-bearing can be written to a report later.

    The intake is deliberately generous about containers (phone HEIC, Android
    MPO, screenshots, scans) and strict about two things: the byte budget and the
    pixel budget. Both limits are keyword-overridable and readable from the
    environment, so an operator with 100 MP photos can raise them without a code
    change.
    """
    if not data:
        raise ImageRejected("empty_file")
    byte_limit = DEFAULT_MAX_IMAGE_BYTES if max_bytes is None else int(max_bytes)
    if byte_limit > 0 and len(data) > byte_limit:
        raise ImageRejected("image_too_large")
    try:
        image = Image.open(io.BytesIO(data))
        image_format = (image.format or "").upper()
        # Multi-frame containers (GIF, MPO, multi-page TIFF) use the first frame;
        # a still analysis has no meaning for the others.
        try:
            image.seek(0)
        except (EOFError, AttributeError, ValueError):
            pass
        image.load()
    except ImageRejected:
        raise
    except Exception as exc:  # Pillow raises several unrelated types here
        # An ISO-BMFF header with a HEIF/AVIF brand means the container is known
        # but no plugin can decode it; say so instead of "not an image".
        header = data[:32]
        is_heif_container = b"ftyp" in header[4:12] and any(
            brand in header for brand in (b"heic", b"heix", b"hevc", b"mif1", b"msf1")
        )
        if is_heif_container:
            raise ImageRejected("heic_plugin_missing" if not HEIF_SUPPORTED else "unreadable_image") from exc
        raise ImageRejected("unreadable_image") from exc

    if image_format not in ALLOWED_FORMATS:
        raise ImageRejected(f"unsupported_format:{image_format.lower() or 'unknown'}")
    if image_format in {"HEIF", "HEIC"} and not HEIF_SUPPORTED:
        raise ImageRejected("heic_plugin_missing")

    pixel_limit = DEFAULT_MAX_PIXELS if max_pixels is None else int(max_pixels)
    if pixel_limit > 0 and image.width * image.height > pixel_limit:
        raise ImageRejected("image_too_many_pixels")

    orientation = image.getexif().get(274, 1)
    transposed = ImageOps.exif_transpose(image) or image
    transposed = _to_rgb(transposed)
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
