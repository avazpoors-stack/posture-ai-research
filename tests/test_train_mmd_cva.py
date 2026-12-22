"""Tests for the MMD-MSD marker-calibration training tool.

These exercise the pure geometry and matrix-building logic without MediaPipe, so
they run in any environment. The full cross-validation is covered by a tiny
synthetic dataset to keep the suite fast and deterministic.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from tools.train_mmd_cva import (
    _load_markers,
    _load_pose,
    _marker_frame,
    _pid,
    build_matrix,
    cross_validate,
    features_from_landmarks,
)


def _fake_pose() -> dict:
    """Two people, each with 14 joints on a plausible left profile."""
    base = {
        "nose": (1700, 600, 1.0),
        "left_eye": (1680, 620, 1.0),
        "left_ear": (1660, 640, 1.0),
        "right_ear": (1740, 640, 1.0),
        "mouth_left": (1700, 700, 1.0),
        "left_shoulder": (1720, 1000, 1.0),
        "right_shoulder": (1800, 1000, 1.0),
        "left_elbow": (1760, 1400, 1.0),
        "left_hip": (1740, 1800, 1.0),
        "right_hip": (1820, 1800, 1.0),
        "left_knee": (1760, 2400, 1.0),
        "left_ankle": (1780, 3000, 1.0),
        "left_heel": (1800, 3200, 1.0),
        "left_foot_index": (1820, 3300, 1.0),
    }
    return {"1.2": base, "2.2": {k: (v[0] + 40, v[1] - 30, 1.0) for k, v in base.items()}}


def _fake_markers() -> dict:
    return {
        1: np.array([[1660, 640], [1740, 1000], [1720, 1000], [1800, 1000],
                     [1760, 1400], [1740, 1800], [1820, 1800], [1760, 2400],
                     [1780, 3000], [1800, 3200]], dtype=float) * 2,
        2: np.array([[1700, 610], [1780, 970], [1760, 970], [1840, 970],
                     [1800, 1370], [1780, 1770], [1860, 1770], [1800, 2370],
                     [1820, 2970], [1840, 3170]], dtype=float) * 2,
    }


def test_features_from_landmarks_returns_vector():
    feats = features_from_landmarks(_fake_pose()["1.2"])
    assert feats is not None and feats.shape == (32,)
    assert np.all(np.isfinite(feats))


def test_features_none_when_joint_missing():
    lm = _fake_pose()["1.2"]
    del lm["nose"]
    assert features_from_landmarks(lm) is None


def test_marker_frame_is_centred_and_scaled():
    centred, shoulder, torso = _marker_frame(_fake_markers()[1])
    assert centred.shape == (10, 2)
    assert abs(torso) > 0
    # shoulder midpoint maps to the origin of the centred frame
    recon = centred[1] * torso + shoulder
    np.testing.assert_allclose(recon, (_fake_markers()[1] / 2.0)[1], atol=1e-6)


def test_pid_parsing():
    assert _pid("12.2") == 12
    # P1020412-1 -> the trailing "1" after the dash is also a digit
    assert _pid("P1020412-1") == 10204121
    assert _pid("3") == 3


def test_build_matrix_and_cv_runs(tmp_path: Path):
    pose_path = tmp_path / "pose.json"
    pose_path.write_text(__import__("json").dumps(_fake_pose()))
    markers_path = tmp_path / "markers.json"
    markers_path.write_text(__import__("json").dumps({
        "1.2": {"pts": _fake_markers()[1].tolist()},
        "2.2": {"pts": _fake_markers()[2].tolist()},
    }))
    pose = _load_pose(pose_path)
    markers = _load_markers(markers_path)
    X, Y, scales, pids = build_matrix(pose, markers)
    assert X.shape[0] == 2 and X.shape[1] == 32
    assert Y.shape == (2, 20)
    # With two subjects the CV still completes and returns the contract fields.
    result = cross_validate(X, Y, scales, pids, seed=0)
    assert result.n_subjects == 2
    assert len(result.per_point_px_median) == 10
    assert isinstance(result.verdict, str)
