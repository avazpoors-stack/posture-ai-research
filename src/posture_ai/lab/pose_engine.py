"""Pose landmark extraction with pluggable backends.

MediaPipe is an optional dependency. When no backend can run, the engine
returns an explicit ``unavailable`` estimate; it never invents landmarks and
never falls back to a synthetic skeleton.

Backends
--------
``mediapipe_tasks``
    MediaPipe Tasks ``PoseLandmarker``; requires a ``.task`` bundle path in
    ``POSTURE_AI_POSE_MODEL``.
``mediapipe_solutions``
    Legacy ``mediapipe.solutions.pose``; available when the installed wheel
    bundles the pose models (0.10.x). This is what makes a fully offline demo
    possible without a separate model download.
``json_landmarks``
    Replays exported landmarks. Used by tests and by researchers who want to
    re-render a stored analysis; it is not offered for new image uploads.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional, Protocol

from posture_ai.lab.contracts import Landmark, LandmarkSet, PoseEstimate

# BlazePose ordering; only the landmarks used by front-view geometry and the
# overlay are named explicitly.
BLAZEPOSE_NAMES = (
    "nose", "left_eye_inner", "left_eye", "left_eye_outer", "right_eye_inner",
    "right_eye", "right_eye_outer", "left_ear", "right_ear", "mouth_left",
    "mouth_right", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_pinky", "right_pinky", "left_index",
    "right_index", "left_thumb", "right_thumb", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle", "left_heel",
    "right_heel", "left_foot_index", "right_foot_index",
)

SKELETON_CONNECTIONS = (
    ("left_shoulder", "right_shoulder"),
    ("left_shoulder", "left_elbow"),
    ("left_elbow", "left_wrist"),
    ("right_shoulder", "right_elbow"),
    ("right_elbow", "right_wrist"),
    ("left_shoulder", "left_hip"),
    ("right_shoulder", "right_hip"),
    ("left_hip", "right_hip"),
    ("left_hip", "left_knee"),
    ("left_knee", "left_ankle"),
    ("right_hip", "right_knee"),
    ("right_knee", "right_ankle"),
    ("nose", "left_ear"),
    ("nose", "right_ear"),
    ("nose", "left_shoulder"),
    ("nose", "right_shoulder"),
)


class PoseBackend(Protocol):
    name: str

    def available(self) -> tuple[bool, Optional[str]]: ...

    def extract(self, image_bytes: bytes) -> PoseEstimate: ...


def _landmarks_from_rows(rows: list[tuple[str, float, float, float, float, float]], width: int, height: int) -> LandmarkSet:
    landmarks = tuple(
        Landmark(name=name, x=x, y=y, z=z, visibility=visibility, presence=presence)
        for name, x, y, z, visibility, presence in rows
    )
    return LandmarkSet(image_width=width, image_height=height, landmarks=landmarks)


def _default_model_path() -> str:
    """The repo-root ``models/`` folder the launchers download the bundle into.

    Lets the AI start with zero configuration: drop
    ``models/pose_landmarker_full.task`` next to the repo and the engine finds
    it from any working directory. ``POSTURE_AI_POSE_MODEL`` still wins.
    """
    candidate = Path(__file__).resolve().parents[3] / "models" / "pose_landmarker_full.task"
    return str(candidate) if candidate.is_file() else ""


class MediaPipeTasksBackend:
    """MediaPipe Tasks PoseLandmarker backend (requires a .task model bundle)."""

    name = "mediapipe_tasks"

    def __init__(self, model_path: Optional[str] = None) -> None:
        self.model_path = (
            model_path or os.environ.get("POSTURE_AI_POSE_MODEL", "") or _default_model_path()
        )

    def available(self) -> tuple[bool, Optional[str]]:
        if not self.model_path:
            return False, "pose_model_path_not_configured"
        if not Path(self.model_path).is_file():
            return False, "pose_model_file_missing"
        try:
            from mediapipe.tasks.python import vision  # noqa: F401
        except ImportError:
            return False, "mediapipe_not_installed"
        except Exception as exc:  # e.g. OSError when a GL library is missing at import
            return False, f"pose_backend_error:{type(exc).__name__}"
        return True, None

    def extract(self, image_bytes: bytes) -> PoseEstimate:
        ok, reason = self.available()
        if not ok:
            return PoseEstimate(backend=self.name, status="unavailable", reason=reason)
        import numpy as np
        import mediapipe as mp
        from mediapipe.tasks.python import BaseOptions
        from mediapipe.tasks.python import vision

        from posture_ai.lab.image_service import load_image

        loaded = load_image(image_bytes)
        rgb = np.asarray(loaded.image.convert("RGB"))
        options = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=self.model_path),
            running_mode=vision.RunningMode.IMAGE,
            num_poses=1,
            min_pose_detection_confidence=0.5,
            min_pose_presence_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        try:
            with vision.PoseLandmarker.create_from_options(options) as landmarker:
                result = landmarker.detect(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb))
        except Exception as exc:
            return PoseEstimate(
                backend=self.name,
                status="backend_error",
                reason=f"pose_backend_error:{type(exc).__name__}",
            )
        if not result.pose_landmarks:
            return PoseEstimate(backend=self.name, status="no_pose_detected", reason="no_pose_detected")
        rows = [
            (BLAZEPOSE_NAMES[index], float(item.x), float(item.y), float(item.z),
             float(getattr(item, "visibility", 0.0)), float(getattr(item, "presence", 1.0)))
            for index, item in enumerate(result.pose_landmarks[0])
        ]
        return PoseEstimate(
            backend=self.name,
            landmarks=_landmarks_from_rows(rows, loaded.width, loaded.height),
        )


class MediaPipeSolutionsBackend:
    """Legacy ``mediapipe.solutions.pose`` backend (bundled models in 0.10.x)."""

    name = "mediapipe_solutions"

    def available(self) -> tuple[bool, Optional[str]]:
        try:
            from mediapipe.python.solutions import pose as _pose  # noqa: F401
        except Exception:
            return False, "mediapipe_solutions_not_available"
        return True, None

    def extract(self, image_bytes: bytes) -> PoseEstimate:
        ok, reason = self.available()
        if not ok:
            return PoseEstimate(backend=self.name, status="unavailable", reason=reason)
        import numpy as np

        from posture_ai.lab.image_service import load_image

        loaded = load_image(image_bytes)
        rgb = np.asarray(loaded.image.convert("RGB"))
        from mediapipe.python.solutions import pose as mp_pose

        # model_complexity=1 (full) is the model bundled in the 0.10.x wheel;
        # complexity 2 would try to download a heavy model at runtime.
        try:
            with mp_pose.Pose(static_image_mode=True, model_complexity=1, min_detection_confidence=0.5) as estimator:
                result = estimator.process(rgb)
        except Exception as exc:  # model download, native runtime failure, ...
            return PoseEstimate(
                backend=self.name,
                status="backend_error",
                reason=f"pose_backend_error:{type(exc).__name__}",
            )
        if result.pose_landmarks is None:
            return PoseEstimate(backend=self.name, status="no_pose_detected", reason="no_pose_detected")
        rows = []
        for index, item in enumerate(result.pose_landmarks.landmark):
            if index >= len(BLAZEPOSE_NAMES):
                break
            rows.append(
                (BLAZEPOSE_NAMES[index], float(item.x), float(item.y), float(item.z),
                 float(item.visibility), 1.0)
            )
        return PoseEstimate(
            backend=self.name,
            landmarks=_landmarks_from_rows(rows, loaded.width, loaded.height),
        )


class JsonLandmarkBackend:
    """Replay landmarks previously exported by the lab (tests and re-render)."""

    name = "json_landmarks"

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def available(self) -> tuple[bool, Optional[str]]:
        if not self.path.is_file():
            return False, "landmark_file_missing"
        return True, None

    def extract(self, image_bytes: bytes) -> PoseEstimate:  # noqa: ARG002 - protocol
        ok, reason = self.available()
        if not ok:
            return PoseEstimate(backend=self.name, status="unavailable", reason=reason)
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        rows = [
            (item["name"], float(item["x"]), float(item["y"]), float(item.get("z", 0.0)),
             float(item.get("visibility", 1.0)), float(item.get("presence", 1.0)))
            for item in payload["landmarks"]
        ]
        return PoseEstimate(
            backend=self.name,
            landmarks=_landmarks_from_rows(rows, int(payload["width"]), int(payload["height"])),
        )


class UnavailableBackend:
    """Explicit no-op backend, so the rest of the pipeline stays testable."""

    name = "unavailable"

    def __init__(self, reason: str, detail: str = "") -> None:
        self.reason = reason
        # ``detail`` keeps every backend's own reason joined; ``reason`` stays a
        # single vocabulary token so the Persian message tables keep matching.
        self.detail = detail or reason

    def available(self) -> tuple[bool, Optional[str]]:
        return False, self.reason

    def extract(self, image_bytes: bytes) -> PoseEstimate:  # noqa: ARG002 - protocol
        return PoseEstimate(backend=self.name, status="unavailable", reason=self.reason)


def create_pose_engine(preferred: Optional[str] = None) -> PoseBackend:
    """Pick the best available backend without importing mediapipe at module load."""
    candidates: list[PoseBackend] = []
    tasks = MediaPipeTasksBackend()
    solutions = MediaPipeSolutionsBackend()
    if preferred == "mediapipe_tasks":
        candidates = [tasks, solutions]
    elif preferred == "mediapipe_solutions":
        candidates = [solutions, tasks]
    else:
        candidates = [tasks, solutions]
    # Every failed backend keeps its own reason: hiding the first failure behind
    # the last one cost a full debugging round once (GL import error invisible).
    reasons: list[str] = []
    first_reason = "no_pose_backend_available"
    for backend in candidates:
        ok, reason = backend.available()
        if ok:
            return backend
        if reason:
            if first_reason == "no_pose_backend_available":
                first_reason = reason
            reasons.append(f"{backend.name}: {reason}")
    return UnavailableBackend(first_reason, detail="; ".join(reasons) or first_reason)


def export_landmarks(landmarks: LandmarkSet) -> dict:
    """Serialize landmarks for reproducibility and offline re-render."""
    return {
        "width": landmarks.image_width,
        "height": landmarks.image_height,
        "landmarks": [
            {
                "name": item.name,
                "x": round(item.x, 6),
                "y": round(item.y, 6),
                "z": round(item.z, 6),
                "visibility": round(item.visibility, 4),
                "presence": round(item.presence, 4),
            }
            for item in landmarks.landmarks
        ],
    }
