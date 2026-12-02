"""Person segmentation and silhouette metrics (experimental, v0.2).

The silhouette is a *display-standardised* view of the body outline. It is not a
bone measurement and it never feeds the registry proxies F01–F03: those stay
based on MediaPipe landmarks. Silhouette metrics are reported separately, with
their own reliability gate.

If segmentation is unavailable or unreliable (mask empty, mask covering the
whole frame, body too small), the result is ``not_assessable`` — the pipeline
does not fall back to a colour threshold guess.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Callable, Optional

from PIL import Image

MASK_MIN_COVERAGE = 0.02
MASK_MAX_COVERAGE = 0.90
MASK_MIN_BBOX_HEIGHT = 0.30
MASK_MIN_FILL = 0.10
SHOULDER_BAND = (0.20, 0.30)
HIP_BAND = (0.48, 0.60)
DEFAULT_THRESHOLD = 128

REASON_FA = {
    "mask_unavailable": "ماسک بدن در دسترس نیست",
    "empty_mask": "هیچ ناحیه‌ای به‌عنوان بدن شناسایی نشد",
    "mask_covers_whole_frame": "ماسک تقریباً تمام کادر را پوشانده است",
    "body_too_small_in_mask": "بدن در ماسک بیش از حد کوچک است",
    "mask_too_sparse": "ماسک بدن پراکنده و ناپیوسته است",
    "silhouette_backend_unavailable": "موتور جداسازی بدن در دسترس نیست",
}


@dataclass(frozen=True)
class SilhouetteResult:
    status: str = "not_assessable"
    reason: Optional[str] = None
    coverage: Optional[float] = None
    bbox: Optional[tuple[int, int, int, int]] = None
    shoulder_width_ratio: Optional[float] = None
    hip_width_ratio: Optional[float] = None
    symmetry_score: Optional[float] = None
    centroid_offset_ratio: Optional[float] = None
    band_profile: tuple[float, ...] = ()
    backend: str = "unavailable"

    @property
    def available(self) -> bool:
        return self.status == "ok"


Segmenter = Callable[[bytes], tuple[Optional[Image.Image], str, Optional[str]]]


def _mask_from_mediapipe(image_bytes: bytes) -> tuple[Optional[Image.Image], str, Optional[str]]:
    try:
        import numpy as np
        from mediapipe.python.solutions import selfie_segmentation as mp_selfie
    except Exception:
        return None, "unavailable", "silhouette_backend_unavailable"

    from posture_ai.lab.image_service import load_image

    try:
        loaded = load_image(image_bytes)
    except Exception:
        return None, "unavailable", "mask_unavailable"

    array = np.asarray(loaded.image.convert("RGB"))
    try:
        with mp_selfie.SelfieSegmentation(model_selection=1) as segmenter:
            result = segmenter.process(array)
    except Exception:
        return None, "unavailable", "silhouette_backend_unavailable"
    if result.segmentation_mask is None:
        return None, "unavailable", "mask_unavailable"

    probabilities = (np.clip(result.segmentation_mask, 0.0, 1.0) * 255).astype("uint8")
    mask = Image.fromarray(probabilities, mode="L")
    return mask, "mediapipe_selfie_segmentation", None


def segment_person(image_bytes: bytes, segmenter: Optional[Segmenter] = None) -> tuple[Optional[Image.Image], str, Optional[str]]:
    """Return a probability mask (L mode, 0..255) for the person."""
    return (segmenter or _mask_from_mediapipe)(image_bytes)


def binarize(mask: Image.Image, threshold: int = DEFAULT_THRESHOLD) -> Image.Image:
    return mask.point(lambda value: 255 if value >= threshold else 0, mode="L")


def silhouette_image(binary_mask: Image.Image) -> Image.Image:
    """Black body on white background, geometry preserved."""
    canvas = Image.new("L", binary_mask.size, 255)
    inverted = binary_mask.point(lambda value: 255 - value)
    canvas.paste(inverted)
    return canvas.convert("RGB")


def _row_extents(binary: Image.Image, bbox, top_fraction: float, bottom_fraction: float) -> list[tuple[int, int, int]]:
    """(row, min_x, max_x) for rows inside a normalized band of the body bbox."""
    x0, y0, x1, y1 = bbox
    height = max(1, y1 - y0)
    start = y0 + int(height * top_fraction)
    end = max(start + 1, y0 + int(height * bottom_fraction))
    pixels = binary.load()
    rows: list[tuple[int, int, int]] = []
    for row in range(start, min(end, y1)):
        xs = [x for x in range(x0, x1) if pixels[x, row] > 0]
        if xs:
            rows.append((row, min(xs), max(xs)))
    return rows


def _body_axis_x(binary: Image.Image, bbox) -> float:
    """Robust vertical axis of the body: median of row centres over the torso.

    The axis belongs to the body, not to the frame, so a symmetric body standing
    off-centre still scores as symmetric while being flagged as off-centre.
    """
    rows = _row_extents(binary, bbox, 0.15, 0.90)
    if not rows:
        x0, _y0, x1, _y1 = bbox
        return (x0 + x1) / 2.0
    centres = sorted((min_x + max_x) / 2.0 for _row, min_x, max_x in rows)
    middle = len(centres) // 2
    return centres[middle] if len(centres) % 2 else (centres[middle - 1] + centres[middle]) / 2.0


def _band_metrics(binary: Image.Image, bbox, axis_x: float, top_fraction: float, bottom_fraction: float) -> tuple[float, float]:
    """Mean width and left/right symmetry of one horizontal band."""
    rows = _row_extents(binary, bbox, top_fraction, bottom_fraction)
    if not rows:
        return 0.0, 0.0
    widths = [float(max_x - min_x + 1) for _row, min_x, max_x in rows]
    symmetries = []
    for _row, min_x, max_x in rows:
        left_span = max(axis_x - min_x, 0.0)
        right_span = max(max_x - axis_x, 0.0)
        largest = max(left_span, right_span)
        symmetries.append(1.0 if largest <= 0 else min(left_span, right_span) / largest)
    return sum(widths) / len(widths), sum(symmetries) / len(symmetries)


def compute_metrics(
    mask: Image.Image,
    *,
    backend: str = "mask",
    min_coverage: float = MASK_MIN_COVERAGE,
    max_coverage: float = MASK_MAX_COVERAGE,
    min_bbox_height: float = MASK_MIN_BBOX_HEIGHT,
    min_fill: float = MASK_MIN_FILL,
) -> SilhouetteResult:
    """Compute silhouette proxies with an explicit reliability gate."""
    binary = binarize(mask)
    width, height = binary.size
    frame_area = float(width * height) or 1.0
    histogram = binary.histogram()
    body_pixels = float(histogram[255]) if len(histogram) > 255 else 0.0
    coverage = body_pixels / frame_area

    bbox = binary.getbbox()
    base = dict(backend=backend, coverage=round(coverage, 4))
    if bbox is None or body_pixels == 0:
        return SilhouetteResult(status="not_assessable", reason="empty_mask", **base)
    if coverage >= max_coverage:
        return SilhouetteResult(status="not_assessable", reason="mask_covers_whole_frame", bbox=bbox, **base)
    if coverage < min_coverage:
        return SilhouetteResult(status="not_assessable", reason="body_too_small_in_mask", bbox=bbox, **base)

    x0, y0, x1, y1 = bbox
    bbox_height = y1 - y0
    bbox_width = x1 - x0
    if bbox_height < min_bbox_height * height:
        return SilhouetteResult(status="not_assessable", reason="body_too_small_in_mask", bbox=bbox, **base)

    fill = body_pixels / float(max(1, bbox_width * bbox_height))
    if fill < min_fill:
        return SilhouetteResult(status="not_assessable", reason="mask_too_sparse", bbox=bbox, **base)

    axis_x = _body_axis_x(binary, bbox)
    shoulder_width, shoulder_symmetry = _band_metrics(binary, bbox, axis_x, *SHOULDER_BAND)
    hip_width, hip_symmetry = _band_metrics(binary, bbox, axis_x, *HIP_BAND)
    band_profile: list[float] = []
    for step in range(5):
        fraction = 0.15 + step * 0.15
        band_width, _symmetry = _band_metrics(binary, bbox, axis_x, fraction, fraction + 0.1)
        band_profile.append(round(band_width / bbox_height, 4) if bbox_height else 0.0)

    # Off-centre is measured against the frame, not against the body itself.
    centroid_offset = (axis_x - width / 2.0) / max(1, width)
    return SilhouetteResult(
        status="ok",
        coverage=round(coverage, 4),
        bbox=bbox,
        shoulder_width_ratio=round(shoulder_width / bbox_height, 4),
        hip_width_ratio=round(hip_width / bbox_height, 4),
        symmetry_score=round((shoulder_symmetry + hip_symmetry) / 2.0, 4),
        centroid_offset_ratio=round(centroid_offset, 4),
        band_profile=tuple(band_profile),
        backend=backend,
    )


def analyze_silhouette(image_bytes: bytes, segmenter: Optional[Segmenter] = None) -> tuple[SilhouetteResult, Optional[Image.Image]]:
    """Segment, evaluate reliability and return the probability mask (in memory)."""
    mask, backend, reason = segment_person(image_bytes, segmenter)
    if mask is None:
        return SilhouetteResult(status="not_assessable", reason=reason or "mask_unavailable"), None
    return compute_metrics(mask, backend=backend), mask


def save_artifacts(directory, *, original_clean: bytes, mask: Optional[Image.Image], landmarks_json: Optional[str]) -> list[str]:
    """Write the four research artefacts to an explicit, operator-chosen folder."""
    from pathlib import Path

    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    (folder / "original_clean.jpg").write_bytes(original_clean)
    written.append("original_clean.jpg")
    if mask is not None:
        mask.save(folder / "person_mask.png")
        silhouette_image(binarize(mask)).save(folder / "silhouette.png")
        written += ["person_mask.png", "silhouette.png"]
    if landmarks_json is not None:
        (folder / "pose_landmarks.json").write_text(landmarks_json, encoding="utf-8")
        written.append("pose_landmarks.json")
    return written
