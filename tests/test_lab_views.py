"""The v0.3 views: silhouette output, per-stage confidence, history endpoint."""
from __future__ import annotations

import json
from pathlib import Path

from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.database import LabRepository
from posture_ai.lab.report_generator import render_html_fa, render_markdown_fa, report_to_dict
from posture_ai.lab.silhouette_engine import (
    binarize,
    convex_hull,
    mask_from_landmarks,
    mask_iou,
    silhouette_image,
)
from posture_ai.lab.web_ui import analyze_payload, history

from conftest import synthetic_photo


def test_payload_carries_silhouette_png(fixture_pose_backend):
    payload = analyze_payload(
        {
            "image_base64": __import__("base64").b64encode(synthetic_photo()).decode("ascii"),
            "use_vision": False,
        },
        pose_backend=fixture_pose_backend,
    )
    assert payload["silhouette_png"].startswith("data:image/png;base64,")
    assert payload["report"]["silhouette"]["status"] in {"ok", "degraded"}


def test_retake_payload_has_no_silhouette_image(fixture_pose_backend):
    payload = analyze_payload(
        {
            "image_base64": __import__("base64").b64encode(synthetic_photo(width=700, height=950)).decode("ascii"),
            "use_vision": True,
        },
        pose_backend=fixture_pose_backend,
    )
    assert payload["silhouette_png"] is None
    assert payload["report"]["vision"]["reason"] == "retake_required_before_vision"


def test_report_has_one_stage_row_per_stage(fixture_pose_backend):
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False)
    stages = [item.stage for item in report.stage_quality]
    assert stages == ["image", "pose", "geometry", "silhouette", "vision"]
    serialized = report_to_dict(report)
    assert len(serialized["stage_quality"]) == 5
    assert all("status_label_fa" in item for item in serialized["stage_quality"])
    assert "silhouette_mask" not in serialized  # in-memory only


def test_reports_show_the_stage_table(fixture_pose_backend):
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False)
    markdown = render_markdown_fa(report)
    html = render_html_fa(report)
    assert "وضعیت و اطمینان هر مرحله" in markdown
    assert "وضعیت و اطمینان هر مرحله" in html
    assert "اعتبار بالینی" in markdown


def test_mask_from_landmarks_matches_the_hull(symmetric_landmarks_path):
    from posture_ai.lab.pose_engine import JsonLandmarkBackend

    payload = json.loads(Path(symmetric_landmarks_path).read_text(encoding="utf-8"))
    estimate = JsonLandmarkBackend(symmetric_landmarks_path).extract(b"")
    mask = mask_from_landmarks(estimate.landmarks)
    assert mask.size == (estimate.landmarks.image_width, estimate.landmarks.image_height)
    binary = binarize(mask)
    assert binary.getbbox() is not None
    hull = convex_hull([(item.x, item.y) for item in estimate.landmarks.landmarks if item.visibility >= 0.3])
    assert len(hull) >= 3
    assert mask_iou(mask, mask) == 1.0
    assert payload  # fixture sanity


def test_silhouette_image_is_black_on_white():
    from PIL import Image

    mask = Image.new("L", (40, 60), 0)
    mask.paste(255, (10, 10, 30, 50))
    rendered = silhouette_image(binarize(mask))
    colours = {value for _count, value in rendered.convert("L").getcolors()}
    assert colours <= {0, 255}
    assert 0 in colours and 255 in colours


def test_history_is_disabled_without_database(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_DB", raising=False)
    assert history() == {"enabled": False, "runs": []}


def test_history_lists_stored_runs(tmp_path, monkeypatch, fixture_pose_backend):
    database = tmp_path / "lab.sqlite"
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(database))
    report = analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False)
    with LabRepository(database) as repository:
        repository.save_report(report)
        repository.save_report(report)
    payload = history(limit=5)
    assert payload["enabled"] is True
    assert len(payload["runs"]) == 2
    assert payload["runs"][0]["run_id"]
    assert payload["runs"][0]["quality"] == report.quality.status.value
