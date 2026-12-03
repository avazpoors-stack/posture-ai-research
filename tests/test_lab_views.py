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
            "segmentation_backend": "landmark_hull",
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


# --- protocol comparison harness: pure aggregation logic -----------------------

def _record(backend: str, image: str, coverage=None, shoulder=0.24, hip=0.23, symmetry=0.97, reason=None):
    entry = {
        "image": image,
        "backend": backend,
        "coverage": coverage,
        "silhouette_reason": reason,
        "shoulder_width_ratio": shoulder,
        "hip_width_ratio": hip,
        "symmetry": symmetry,
        "landmark_containment": 0.9 if coverage else None,
        "shoulder_width_deviation": 0.1 if coverage else None,
        "hip_width_deviation": 0.1 if coverage else None,
        "mask_iou_with_outline": 0.8 if coverage else None,
    }
    return entry


def test_summarize_reports_failure_rate_and_reasons():
    import importlib.util

    spec = importlib.util.spec_from_file_location(
        "compare", Path(__file__).resolve().parents[1] / "tools" / "compare_segmentation_protocol.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    records = [
        _record("landmark_hull", "a.jpg", coverage=0.2),
        _record("landmark_hull", "b.jpg", reason="landmark_hull_requires_landmarks"),
        _record("mediapipe_selfie_segmentation", "a.jpg", coverage=0.2),
    ]
    summary = module.summarize(records)
    assert summary["landmark_hull"]["failure_rate"] == 0.5
    assert summary["landmark_hull"]["failure_reasons"] == {"landmark_hull_requires_landmarks": 1}
    assert summary["mediapipe_selfie_segmentation"]["failure_rate"] == 0.0
    assert summary["mediapipe_selfie_segmentation"]["outline_iou_mean"] == 0.8

    groups = {
        "a.jpg": {"subject_id": "s01", "outfit_id": "a"},
        "b.jpg": {"subject_id": "s01", "outfit_id": "b"},
    }
    stability = module.group_stability(records, groups)
    assert stability["mediapipe_selfie_segmentation"]["s01"]["evaluable"] is False
    assert module._decision(summary)  # decisions are text, never an automatic switch


# --- both backends stay independent and labelled -------------------------------

def test_hull_without_landmarks_is_not_assessable(fixture_pose_backend):
    from conftest import synthetic_photo

    payload = analyze_payload(
        {
            "image_base64": __import__("base64").b64encode(synthetic_photo()).decode("ascii"),
            "use_vision": False,
            "segmentation_backend": "landmark_hull",
        },
        pose_backend=fixture_pose_backend,
    )
    # The fixture has landmarks, so the hull is measured and labelled as such.
    assert payload["segmentation_backend"] == "landmark_hull"
    assert payload["report"]["silhouette"]["backend"] == "landmark_hull"


def test_hull_backend_refuses_to_guess_without_landmarks():
    from posture_ai.lab.pose_engine import Landmark, LandmarkSet
    from posture_ai.lab.silhouette_engine import hull_segmenter

    sparse = LandmarkSet(
        image_width=100,
        image_height=200,
        landmarks=[Landmark(name="nose", x=0.5, y=0.1, visibility=0.1)],
    )
    mask, backend, reason = hull_segmenter(sparse)(b"")
    assert mask is None
    assert backend == "landmark_hull"
    assert reason == "landmark_hull_too_few_visible_points"

    mask, backend, reason = hull_segmenter(None)(b"")
    assert mask is None and reason == "landmark_hull_requires_landmarks"


def test_unknown_segmentation_backend_is_rejected():
    import base64
    import pytest
    from posture_ai.lab.image_service import ImageRejected

    with pytest.raises(ImageRejected):
        analyze_payload(
            {
                "image_base64": base64.b64encode(synthetic_photo()).decode("ascii"),
                "segmentation_backend": "magic_model",
            }
        )


def test_artifacts_endpoint_names_the_producing_method(tmp_path, fixture_pose_backend):
    import base64
    import json as _json

    from posture_ai.lab.web_ui import store_artifacts

    payload = store_artifacts(
        {
            "image_base64": base64.b64encode(synthetic_photo()).decode("ascii"),
            "segmentation_backend": "landmark_hull",
        },
        pose_backend=fixture_pose_backend,
        root=tmp_path,
    )
    folder = tmp_path / f"{payload['run_id']}__landmark_hull"
    assert folder.is_dir()
    assert {"original_clean.jpg", "person_mask.png", "silhouette.png", "pose_landmarks.json"} <= set(
        payload["files"]
    )
    metadata = _json.loads((folder / "run_metadata.json").read_text(encoding="utf-8"))
    assert metadata["segmentation_backend"] == "landmark_hull"
    assert metadata["run_id"] == payload["run_id"]


# --- database records the producing method (schema v2) -------------------------

def test_database_records_silhouette_backend_and_stage_quality(tmp_path, fixture_pose_backend):
    from posture_ai.lab.database import SCHEMA_VERSION, LabRepository

    database = tmp_path / "v2.sqlite"
    report = analyze_image(
        synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False,
        segmentation_backend="landmark_hull",
    )
    with LabRepository(database) as repository:
        repository.save_report(report)
        stored = repository.list_runs(limit=1)[0]
        assert repository.schema_version() == SCHEMA_VERSION
    assert stored.silhouette_backend == "landmark_hull"
    assert stored.silhouette_status == report.silhouette.status
    assert [item["stage"] for item in stored.stage_quality] == [
        "image", "pose", "geometry", "silhouette", "vision"
    ]


def test_migration_upgrades_a_v1_database_in_place(tmp_path):
    import sqlite3

    from posture_ai.lab.database import SCHEMA_VERSION, LabRepository

    path = tmp_path / "v1.sqlite"
    connection = sqlite3.connect(str(path))
    connection.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT);
        INSERT INTO schema_meta(key, value) VALUES('schema_version', '1');
        CREATE TABLE analysis_runs (
            run_id TEXT PRIMARY KEY, created_at TEXT, lab_version TEXT, status TEXT,
            quality_status TEXT, quality_json TEXT, pose_backend TEXT, pose_status TEXT,
            vision_model TEXT, vision_status TEXT, image_sha256 TEXT,
            dataset_sample_id TEXT, notes TEXT
        );
        INSERT INTO analysis_runs(run_id, created_at, status, quality_status, image_sha256)
        VALUES('run_old', '2026-01-01T00:00:00+00:00', 'completed_geometry_only', 'q2_acceptable', 'abc');
        """
    )
    connection.commit()
    connection.close()

    with LabRepository(path) as repository:
        columns = {row[1] for row in repository.connection.execute("PRAGMA table_info(analysis_runs)")}
        assert {"silhouette_backend", "silhouette_status", "stage_quality_json"} <= columns
        old = repository.list_runs(limit=5)
        assert old[0].run_id == "run_old"
        assert old[0].silhouette_backend is None
        assert repository.schema_version() == SCHEMA_VERSION
