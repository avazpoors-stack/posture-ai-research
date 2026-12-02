"""Silhouette segmentation gate and metrics (segmenter injected: no model needed)."""
import io
import json

import pytest
from PIL import Image, ImageDraw

from conftest import FixturePoseBackend, synthetic_photo
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.contracts import MeasurementStatus
from posture_ai.lab.silhouette_engine import (
    SilhouetteResult,
    analyze_silhouette,
    binarize,
    compute_metrics,
    save_artifacts,
    silhouette_image,
)

WIDTH, HEIGHT = 600, 900


def _mask(painter) -> Image.Image:
    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    draw = ImageDraw.Draw(mask)
    painter(draw)
    return mask


def _symmetric_person(draw: ImageDraw.ImageDraw, shift: int = 0) -> None:
    centre = WIDTH // 2 + shift
    draw.ellipse([centre - 45, 60, centre + 45, 150], fill=255)              # head
    draw.polygon([(centre - 120, 165), (centre + 120, 165), (centre + 95, 480), (centre - 95, 480)], fill=255)
    draw.rectangle([centre - 85, 480, centre - 15, 860], fill=255)            # left leg
    draw.rectangle([centre + 15, 480, centre + 85, 860], fill=255)            # right leg


def test_symmetric_mask_yields_stable_metrics():
    result = compute_metrics(_mask(_symmetric_person))
    assert result.status == "ok"
    assert result.coverage == pytest.approx(0.24, abs=0.05)
    assert result.symmetry_score == pytest.approx(1.0, abs=0.02)
    assert abs(result.centroid_offset_ratio) < 0.02
    assert result.shoulder_width_ratio > result.hip_width_ratio
    assert len(result.band_profile) == 5
    assert result.bbox is not None


def test_shifted_mask_is_detected_as_off_centre():
    result = compute_metrics(_mask(lambda draw: _symmetric_person(draw, shift=90)))
    assert result.status == "ok"
    assert abs(result.centroid_offset_ratio) > 0.1


def test_one_sided_mask_reduces_symmetry():
    def one_arm(draw: ImageDraw.ImageDraw) -> None:
        _symmetric_person(draw)
        draw.rectangle([WIDTH // 2 - 230, 200, WIDTH // 2 - 120, 260], fill=255)

    result = compute_metrics(_mask(one_arm))
    assert result.status == "ok"
    assert result.symmetry_score is not None and result.symmetry_score < 0.95


def test_empty_mask_is_not_assessable():
    result = compute_metrics(Image.new("L", (WIDTH, HEIGHT), 0))
    assert result.status == "not_assessable"
    assert result.reason == "empty_mask"
    assert result.shoulder_width_ratio is None


def test_full_frame_mask_is_not_assessable():
    result = compute_metrics(Image.new("L", (WIDTH, HEIGHT), 255))
    assert result.status == "not_assessable"
    assert result.reason == "mask_covers_whole_frame"


def test_tiny_mask_is_not_assessable():
    mask = Image.new("L", (WIDTH, HEIGHT), 0)
    ImageDraw.Draw(mask).ellipse([10, 10, 30, 30], fill=255)
    result = compute_metrics(mask)
    assert result.status == "not_assessable"
    assert result.reason in {"body_too_small_in_mask", "mask_too_sparse"}


def test_missing_segmenter_is_reported_not_faked(monkeypatch):
    import posture_ai.lab.silhouette_engine as engine

    monkeypatch.setattr(engine, "_mask_from_mediapipe", lambda data: (None, "unavailable", "silhouette_backend_unavailable"))
    result, mask = analyze_silhouette(b"any")
    assert result.status == "not_assessable"
    assert result.reason == "silhouette_backend_unavailable"
    assert mask is None


def test_silhouette_never_replaces_landmark_geometry(fixture_pose_backend):
    def segmenter(_data: bytes):
        return _mask(_symmetric_person), "test_segmenter", None

    report = analyze_image(
        synthetic_photo(),
        pose_backend=fixture_pose_backend,
        use_vision=False,
        segmenter=segmenter,
    )
    baseline = analyze_image(
        synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False, use_silhouette=False
    )
    assert report.silhouette is not None and report.silhouette.available
    assert report.silhouette.backend == "test_segmenter"
    assert report.provenance["silhouette_status"] == "ok"
    # Landmark measurements are byte-identical with and without the silhouette path.
    for item in report.measurements:
        reference = next(entry for entry in baseline.measurements if entry.measurement_id == item.measurement_id)
        assert item.value == reference.value
        assert item.provenance is MeasurementStatus and False or item.provenance.value == "geometry_engine"


def test_silhouette_skipped_for_low_quality(fixture_pose_backend):
    report = analyze_image(
        synthetic_photo(width=320, height=420), pose_backend=fixture_pose_backend, use_vision=False
    )
    assert report.silhouette is not None
    assert report.silhouette.status == "not_assessable"
    assert report.silhouette.reason == "capture_quality_below_q2"


def test_silhouette_appears_in_reports(fixture_pose_backend):
    from posture_ai.lab.report_generator import render_html_fa, render_markdown_fa, report_to_dict

    def segmenter(_data: bytes):
        return _mask(_symmetric_person), "test_segmenter", None

    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False, segmenter=segmenter)
    payload = report_to_dict(report)
    assert payload["silhouette"]["status"] == "ok"
    assert payload["silhouette"]["shoulder_width_ratio"] is not None
    # Silhouette metrics must not appear as measurements.
    assert all(item["id"] in {"F01", "F02", "F03", "L01", "L02"} for item in payload["measurements"])
    assert "سیلوئت بدن" in render_markdown_fa(report)
    assert "سیلوئت بدن" in render_html_fa(report)


def test_artifacts_are_written_only_on_request(tmp_path):
    mask = _mask(_symmetric_person)
    written = save_artifacts(
        tmp_path / "artifacts",
        original_clean=b"\xff\xd8clean",
        mask=mask,
        landmarks_json=json.dumps({"landmarks": []}),
    )
    assert set(written) == {
        "run_metadata.json",
        "original_clean.jpg",
        "person_mask.png",
        "silhouette.png",
        "pose_landmarks.json",
    }
    silhouette = Image.open(tmp_path / "artifacts" / "silhouette.png").convert("L")
    # Body is black, background white, and geometry is preserved.
    assert silhouette.getpixel((WIDTH // 2, HEIGHT // 2)) < 20
    assert silhouette.getpixel((5, 5)) > 235
    assert silhouette.size == mask.size


def test_binarize_and_render_are_lossless_in_geometry():
    mask = _mask(_symmetric_person)
    binary = binarize(mask)
    assert binary.getbbox() == mask.getbbox()
    rendered = silhouette_image(binary)
    assert rendered.size == mask.size
    buffer = io.BytesIO()
    rendered.save(buffer, format="PNG")
    assert buffer.getvalue()[:4] == b"\x89PNG"
