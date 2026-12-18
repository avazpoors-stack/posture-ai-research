"""Normal clothing is fine; hidden body parts must become not_assessable.

These tests are deliberately independent of the pipeline fixtures: they build
landmark sets by hand so that a failure points at the rule itself, not at a
fixture that happens to be convenient.

The rule under test:

1. an *observed* point (visibility >= observed threshold) may produce geometry;
2. an *estimated* point (coordinate exists, model is guessing — loose garment,
   coat, manteau, headscarf) must NOT produce geometry; the metric becomes
   ``not_assessable`` with a reason that names the landmark;
3. a *missing* point must NOT be replaced, interpolated or zero-filled;
4. the report records the occupancy state per landmark so a reader can see why
   a metric is absent;
5. normal clothing is never a reason to reject the photo, and the UI never asks
   for sportswear.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.contracts import (  # noqa: E402
    OBSERVED_VISIBILITY_MIN,
    Landmark,
    LandmarkSet,
)
from posture_ai.lab.geometry_engine import (  # noqa: E402
    compute_measurements,
    geometry_observation_states,
)
from posture_ai.lab.overlay import render_overlay_svg  # noqa: E402

FRONT = (
    "nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)
COORDS = {
    "nose": (0.50, 0.16),
    "left_ear": (0.465, 0.15),
    "right_ear": (0.535, 0.15),
    "left_shoulder": (0.40, 0.30),
    "right_shoulder": (0.60, 0.30),
    "left_hip": (0.43, 0.55),
    "right_hip": (0.57, 0.55),
    "left_knee": (0.43, 0.75),
    "right_knee": (0.57, 0.75),
    "left_ankle": (0.42, 0.95),
    "right_ankle": (0.58, 0.95),
}


def figure(visibility: dict[str, float] | None = None) -> LandmarkSet:
    """All eleven front-view points visible unless a name says otherwise."""
    visibility = visibility or {}
    landmarks = []
    for name in FRONT:
        x, y = COORDS[name]
        landmarks.append(
            Landmark(name=name, x=x, y=y, visibility=visibility.get(name, 0.95), presence=1.0)
        )
    return LandmarkSet(image_width=1000, image_height=1500, landmarks=tuple(landmarks))


def by_id(measurements) -> dict:
    return {item.measurement_id: item for item in measurements}


def _module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


# --------------------------------------------------------------------------- #
# Observation states
# --------------------------------------------------------------------------- #
def test_threshold_is_explicit_and_above_the_measurement_floor():
    assert OBSERVED_VISIBILITY_MIN == pytest.approx(0.70)
    policy = json.loads((ROOT / "configs" / "lab_quality_policy.json").read_text(encoding="utf-8"))
    framing = policy["pose_framing"]
    assert framing["landmark_visibility_min"] == pytest.approx(0.6)
    assert framing["observed_visibility_min"] == pytest.approx(OBSERVED_VISIBILITY_MIN)


def test_all_points_visible_means_all_metrics_valid():
    measurements = by_id(compute_measurements(figure()))
    assert {item.status.value for item in measurements.values()} == {"valid"}


def test_estimated_state_is_reported_per_point():
    states = geometry_observation_states(figure({"left_hip": 0.64, "right_knee": 0.2}))
    assert states["left_hip"] == "estimated"
    assert states["right_knee"] == "estimated"
    assert states["left_shoulder"] == "observed"
    assert set(states) == set(FRONT)


def test_missing_point_is_reported_as_missing():
    landmarks = tuple(item for item in figure().landmarks if item.name != "right_ankle")
    states = geometry_observation_states(LandmarkSet(1000, 1500, landmarks))
    assert states["right_ankle"] == "missing"


# --------------------------------------------------------------------------- #
# Loose garment blocks the dependent metrics, not the whole report
# --------------------------------------------------------------------------- #
def test_loose_trousers_hide_hips_and_block_only_hip_metrics():
    measurements = by_id(compute_measurements(figure({"left_hip": 0.62, "right_hip": 0.63})))
    for metric in ("F02", "F03", "L02"):
        assert measurements[metric].status.value == "not_assessable"
        assert measurements[metric].value is None
        assert measurements[metric].reason.startswith("landmark_estimated_not_observed:")
        assert "left_hip" in measurements[metric].reason
    # shoulder geometry is untouched by the garment
    assert measurements["F01"].status.value == "valid"
    assert measurements["F01"].value is not None
    # head metric needs the nose, not the hips
    assert measurements["L01"].status.value == "valid"


def test_a_coat_covering_knees_is_irrelevant_to_the_five_front_metrics():
    """The five metrics do not use knees, so a long coat must not block them."""
    measurements = by_id(compute_measurements(figure({"left_knee": 0.4, "right_knee": 0.45})))
    assert all(item.status.value == "valid" for item in measurements.values())


def test_below_the_floor_is_reported_as_visibility_not_estimation():
    measurements = by_id(compute_measurements(figure({"right_shoulder": 0.2})))
    assert measurements["F01"].reason.startswith("landmark_visibility_below_threshold:")
    assert measurements["F01"].value is None


def test_headscarf_over_the_ear_blocks_only_the_ear_dependent_path():
    """No front metric uses ears; view likelihood would flag rotation instead."""
    measurements = by_id(compute_measurements(figure({"left_ear": 0.3, "right_ear": 0.35})))
    assert all(item.status.value == "valid" for item in measurements.values())


def test_missing_landmark_is_not_invented_for_the_metric():
    landmarks = tuple(item for item in figure().landmarks if item.name != "nose")
    measurements = by_id(compute_measurements(LandmarkSet(1000, 1500, landmarks)))
    assert measurements["L01"].status.value == "not_assessable"
    assert measurements["L01"].reason.startswith("landmark_missing:")
    assert measurements["F01"].status.value == "valid"


# --------------------------------------------------------------------------- #
# No fabrication: geometry is never derived from a guessed point
# --------------------------------------------------------------------------- #
def test_no_value_is_produced_from_estimated_landmarks():
    """Every not_assessable metric must carry no value at all — not 0, not a guess."""
    for visibility in (
        {"left_hip": 0.61, "right_hip": 0.69},
        {"left_shoulder": 0.65},
        {"nose": 0.5},
        {"left_ankle": 0.0},
    ):
        for item in compute_measurements(figure(visibility)):
            if item.status.value == "not_assessable":
                assert item.value is None


def test_geometry_module_contains_no_interpolation_or_fill_logic():
    source = (ROOT / "src" / "posture_ai" / "lab" / "geometry_engine.py").read_text(encoding="utf-8")
    for forbidden in ("interpolat", "impute", "fill_missing", "extrapolat", "copy.deepcopy"):
        assert forbidden not in source
    # no default coordinate substitution anywhere in the engine
    assert "or 0.0" not in source


def test_input_landmarks_are_never_mutated():
    landmarks = figure({"left_hip": 0.62})
    before = [(item.name, item.x, item.y, item.visibility) for item in landmarks.landmarks]
    compute_measurements(landmarks)
    after = [(item.name, item.x, item.y, item.visibility) for item in landmarks.landmarks]
    assert before == after


def test_landmark_set_does_not_gain_points():
    landmarks = figure({"left_hip": 0.62})
    names_before = [item.name for item in landmarks.landmarks]
    compute_measurements(landmarks)
    geometry_observation_states(landmarks)
    assert [item.name for item in landmarks.landmarks] == names_before


def test_estimated_point_is_flagged_but_still_located():
    """It is shown as estimated, not deleted: hiding it would hide the limitation."""
    landmarks = figure({"left_hip": 0.62})
    states = geometry_observation_states(landmarks)
    assert states["left_hip"] == "estimated"
    assert landmarks.get("left_hip") is not None
    assert landmarks.get("left_hip").x == pytest.approx(0.43)


# --------------------------------------------------------------------------- #
# Overlay draws only what was seen
# --------------------------------------------------------------------------- #
def test_overlay_never_draws_an_estimated_point():
    svg = render_overlay_svg(figure({"left_hip": 0.62, "right_hip": 0.62}))
    assert "#22c55e" in svg  # observed: solid green
    assert "#fbbf24" not in svg  # no amber marker exists any more
    # the two estimated hips are absent from the drawing, not merely recoloured:
    # one green marker per observed point (plus the legend dot), each with its
    # dark underlay, and nothing at all where the estimated hips would be.
    assert svg.count('fill="#22c55e"') == 9 + 1
    assert "تخمینی" in svg  # the legend says they are not drawn


def test_overlay_of_fully_observed_figure_draws_every_point():
    svg = render_overlay_svg(figure())
    assert svg.count('fill="#22c55e"') == 11 + 1
    assert "نقاط تخمینی رسم نمی‌شوند" in svg


def test_overlay_of_a_figure_with_no_observed_point_draws_no_skeleton():
    occluded = {name: 0.0 for name in FRONT}
    svg = render_overlay_svg(figure(occluded))
    assert "#22c55e" in svg  # only the legend dot
    assert svg.count('fill="#22c55e"') == 1
    assert "<line" not in svg
    assert "هیچ نقطهٔ مشاهده‌شده‌ای برای رسم وجود ندارد" in svg


# --------------------------------------------------------------------------- #
# Report and exhibition surface
# --------------------------------------------------------------------------- #
from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from posture_ai.lab.report_generator import (  # noqa: E402
    render_html_fa,
    render_markdown_fa,
    report_to_dict,
)


def _report_with_occluded_hips(tmp_path, conftest_module):
    fixture = json.loads((ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json").read_text(encoding="utf-8"))
    for item in fixture["landmarks"]:
        if item["name"] in {"left_hip", "right_hip"}:
            item["visibility"] = 0.62
    path = tmp_path / "occluded_hips.json"
    path.write_text(json.dumps(fixture), encoding="utf-8")
    backend = conftest_module.FixturePoseBackend(path)
    return analyze_image(
        conftest_module.synthetic_photo(), pose_backend=backend, use_vision=False, use_silhouette=False
    )


def test_report_records_occlusion_and_blocks_the_metrics(tmp_path):
    conftest_module = _module("conftest_support", ROOT / "tests" / "conftest.py")
    report = _report_with_occluded_hips(tmp_path, conftest_module)

    occlusion = report.occlusion
    assert occlusion["policy"] == "measurements_require_observed_landmarks"
    assert set(occlusion["estimated"]) == {"left_hip", "right_hip"}
    assert occlusion["clothing_occlusion_suspected"] is True
    assert "لباس" in occlusion["note_fa"]

    statuses = {item.measurement_id: item.status.value for item in report.measurements}
    assert statuses["F02"] == "not_assessable"
    assert statuses["F03"] == "not_assessable"
    assert statuses["L02"] == "not_assessable"
    assert statuses["F01"] == "valid"

    joined = " ".join(report.not_assessable)
    assert "پوشیدگی" in joined
    assert any("تخمینی" in item for item in report.not_assessable)
    # a blocked metric carries no value at all (0.0 would be a fabricated number);
    # a valid metric may legitimately be 0.0 for a perfectly level shoulder line
    for item in report.measurements:
        if item.status.value == "not_assessable":
            assert item.value is None


def test_report_payload_carries_the_occlusion_block(tmp_path):
    conftest_module = _module("conftest_support", ROOT / "tests" / "conftest.py")
    report = _report_with_occluded_hips(tmp_path, conftest_module)
    payload = report_to_dict(report)
    assert payload["occlusion"]["estimated"] == ["left_hip", "right_hip"]
    assert payload["occlusion"]["clothing_occlusion_suspected"] is True
    assert "occlusion" in payload


def test_markdown_and_html_reports_state_the_occlusion(tmp_path):
    conftest_module = _module("conftest_support", ROOT / "tests" / "conftest.py")
    report = _report_with_occluded_hips(tmp_path, conftest_module)
    markdown = render_markdown_fa(report)
    html = render_html_fa(report)
    assert "پوشیدگی لباس" in markdown and "تخمینی" in markdown
    assert "پوشیدگی لباس" in html


def test_fully_observed_report_has_no_occlusion_warning(tmp_path):
    conftest_module = _module("conftest_support", ROOT / "tests" / "conftest.py")
    backend = conftest_module.FixturePoseBackend(ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json")
    report = analyze_image(
        conftest_module.synthetic_photo(), pose_backend=backend, use_vision=False, use_silhouette=False
    )
    assert report.occlusion["clothing_occlusion_suspected"] is False
    assert report.occlusion["estimated"] == []


# --------------------------------------------------------------------------- #
# Normal clothing stays allowed in the exhibition demo
# --------------------------------------------------------------------------- #
def test_exhibition_ui_never_requires_sportswear():
    template = (ROOT / "src" / "posture_ai" / "lab" / "web_ui.py").read_text(encoding="utf-8")
    assert "لباس معمولی" in template
    assert "اجباری نیست" in template
    for forbidden in ("لباس ورزشی اجباری", "باید لباس چسبان", "لباس تنگ الزامی"):
        assert forbidden not in template


def test_exhibition_guide_explains_normal_clothing_and_occlusion():
    guide = (ROOT / "docs" / "EXHIBITION_FA.md").read_text(encoding="utf-8")
    assert "لباس معمولی" in guide
    assert "not_assessable" in guide or "ارزیابی نشد" in guide
    assert "تخمینی" in guide
    for forbidden in ("لباس ورزشی اجباری", "پوشیدن لباس چسبان الزامی"):
        assert forbidden not in guide


# --------------------------------------------------------------------------- #
# Persistence: the limitation survives in SQLite (schema v4)
# --------------------------------------------------------------------------- #
def test_database_stores_the_occlusion_record(tmp_path):
    import sqlite3

    from posture_ai.lab.database import SCHEMA_VERSION, LabRepository

    conftest_module = _module("conftest_support", ROOT / "tests" / "conftest.py")
    report = _report_with_occluded_hips(tmp_path, conftest_module)

    repository = LabRepository(tmp_path / "lab.sqlite")
    try:
        run_id = repository.save_report(report)
        # v6 (fused storage) is additive: the occlusion record from v4 keeps working.
        assert repository.schema_version() == SCHEMA_VERSION == "6"
        row = repository.connection.execute(
            "SELECT occlusion_json FROM analysis_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        stored = json.loads(row["occlusion_json"])
        assert set(stored["estimated"]) == {"left_hip", "right_hip"}
        assert stored["clothing_occlusion_suspected"] is True
    finally:
        repository.close()


def test_v3_database_migrates_and_keeps_old_rows(tmp_path):
    import sqlite3

    from posture_ai.lab.database import SCHEMA_VERSION
    from posture_ai.lab.database.migrations import migrate

    path = tmp_path / "old.sqlite"
    legacy = sqlite3.connect(path)
    legacy.executescript(
        """
        CREATE TABLE schema_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE analysis_runs (
            run_id TEXT PRIMARY KEY, created_at TEXT NOT NULL, lab_version TEXT NOT NULL,
            status TEXT NOT NULL, quality_status TEXT NOT NULL, quality_json TEXT NOT NULL,
            pose_backend TEXT, pose_status TEXT, vision_model TEXT, vision_status TEXT,
            image_sha256 TEXT NOT NULL, dataset_sample_id TEXT, notes TEXT
        );
        INSERT INTO analysis_runs(run_id, created_at, lab_version, status, quality_status,
            quality_json, pose_backend, pose_status, vision_model, vision_status,
            image_sha256, dataset_sample_id, notes)
        VALUES ('run_old', '2026-12-01T00:00:00+00:00', 'lab-mvp/0.4', 'completed_geometry_only',
           'q2_acceptable', '{}', 'fixture_replay', 'ok', NULL, NULL, 'abc', NULL, 'old row');
        """
    )
    legacy.execute("INSERT INTO schema_meta(key, value) VALUES('schema_version', '3')")
    legacy.commit()
    migrate(legacy)
    assert legacy.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0] == SCHEMA_VERSION
    row = legacy.execute("SELECT notes, occlusion_json FROM analysis_runs WHERE run_id='run_old'").fetchone()
    assert row[0] == "old row"   # existing data untouched
    assert row[1] is None        # new column starts empty, not invented
    legacy.close()


def test_occluded_run_never_stores_a_value_for_a_blocked_metric(tmp_path):
    from posture_ai.lab.database import LabRepository

    conftest_module = _module("conftest_support", ROOT / "tests" / "conftest.py")
    report = _report_with_occluded_hips(tmp_path, conftest_module)
    repository = LabRepository(tmp_path / "lab.sqlite")
    try:
        run_id = repository.save_report(report)
        stored = repository.get_run(run_id)
        blocked = [item for item in stored.measurements if item.status == "not_assessable"]
        assert blocked, "expected blocked measurements in this fixture"
        assert all(item.value is None for item in blocked)
    finally:
        repository.close()
