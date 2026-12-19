"""Automatic view assignment: the mapping, the back rule, and the manual override."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from posture_ai.lab.contracts import Landmark, LandmarkSet
from posture_ai.lab.view_assignment import assign_view, is_back_like

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "lab"


def _set(rows: dict[str, tuple[float, float, float]]) -> LandmarkSet:
    return LandmarkSet(
        image_width=1000,
        image_height=1500,
        landmarks=tuple(
            Landmark(name=name, x=x, y=y, visibility=visibility, presence=1.0)
            for name, (x, y, visibility) in rows.items()
        ),
    )


def _front() -> LandmarkSet:
    payload = json.loads((FIXTURES / "landmarks_front_symmetric.json").read_text(encoding="utf-8"))
    return LandmarkSet(
        image_width=payload["width"],
        image_height=payload["height"],
        landmarks=tuple(
            Landmark(
                name=item["name"],
                x=item["x"],
                y=item["y"],
                visibility=item.get("visibility", 1.0),
                presence=item.get("presence", 1.0),
            )
            for item in payload["landmarks"]
        ),
    )


def _back(*, ears_visible: bool = False) -> LandmarkSet:
    """Nose hidden, both shoulders and both hips visible and symmetric.

    ``ears_visible`` is the realistic case: from behind, the ears are still seen,
    so the rule must not depend on the whole face disappearing.
    """
    ear_visibility = 0.85 if ears_visible else 0.0
    return _set(
        {
            "nose": (0.5, 0.16, 0.0),
            "left_ear": (0.465, 0.15, ear_visibility),
            "right_ear": (0.535, 0.15, ear_visibility),
            "left_shoulder": (0.4, 0.30, 0.97),
            "right_shoulder": (0.6, 0.30, 0.97),
            "left_hip": (0.43, 0.55, 0.95),
            "right_hip": (0.57, 0.55, 0.95),
        }
    )


def _side() -> LandmarkSet:
    """Face hidden and one shoulder clearly nearer: not symmetric enough for back."""
    return _set(
        {
            "left_shoulder": (0.44, 0.30, 0.97),
            "right_shoulder": (0.52, 0.34, 0.97),
            "left_hip": (0.47, 0.55, 0.95),
            "right_hip": (0.51, 0.61, 0.95),
        }
    )


def test_front_like_is_assigned_to_front():
    assignment = assign_view(_front())
    assert assignment.view == "front"
    assert assignment.source == "auto"
    assert assignment.confidence and assignment.confidence > 0.5


def test_hidden_face_with_symmetric_body_is_back():
    landmarks = _back()
    assert is_back_like(landmarks) is True
    assignment = assign_view(landmarks)
    assert assignment.view == "back"


def test_a_back_photo_where_the_ears_are_still_seen_is_still_back():
    """The realistic case: nose hidden, ears visible and equal on both sides."""
    landmarks = _back(ears_visible=True)
    assert is_back_like(landmarks) is True
    assert assign_view(landmarks).view == "back"


def test_one_visible_ear_means_rotation_not_back():
    landmarks = _set(
        {
            "nose": (0.5, 0.16, 0.0),
            "left_ear": (0.465, 0.15, 0.0),
            "right_ear": (0.535, 0.15, 0.9),
            "left_shoulder": (0.4, 0.30, 0.97),
            "right_shoulder": (0.6, 0.30, 0.97),
            "left_hip": (0.43, 0.55, 0.95),
            "right_hip": (0.57, 0.55, 0.95),
        }
    )
    assert is_back_like(landmarks) is False


def test_a_frontal_photo_is_never_called_back_just_because_the_body_is_even():
    assignment = assign_view(_front())
    assert is_back_like(_front()) is False
    assert assignment.view == "front"


def test_hidden_face_without_symmetry_is_side():
    landmarks = _side()
    assert is_back_like(landmarks) is False
    assert assign_view(landmarks).view == "side"


def test_no_landmarks_is_unknown_not_a_guess():
    assignment = assign_view(None)
    assert assignment.view == "unknown"
    assert assignment.confidence is None
    assert assignment.reason_fa


def test_manual_choice_always_wins():
    auto = assign_view(_front())
    assert auto.view == "front"
    manual = assign_view(_front(), manual="back")
    assert manual.view == "back"
    assert manual.source == "manual"
    assert manual.confidence == 1.0


def test_partially_rotated_stays_unknown():
    landmarks = _set(
        {
            "nose": (0.5, 0.16, 0.99),
            "left_ear": (0.465, 0.15, 0.9),
            "right_ear": (0.535, 0.15, 0.0),
            "left_shoulder": (0.4, 0.30, 0.97),
            "right_shoulder": (0.6, 0.30, 0.97),
            "left_hip": (0.43, 0.55, 0.95),
            "right_hip": (0.57, 0.55, 0.95),
        }
    )
    assert assign_view(landmarks).view == "unknown"


@pytest.mark.parametrize("view", ["front", "side", "back"])
def test_manual_accepts_every_standard_view(view):
    assert assign_view(None, manual=view).view == view
