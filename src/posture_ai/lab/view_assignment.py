"""Automatic view assignment for a capture, with a manual override on top.

A person who uploads ten photographs should not have to label each one. The lab
already has a conservative ``view_likelihood`` heuristic (ears + shoulders). This
module turns that likelihood into a view, adds the missing *back* rule, and keeps
a confidence so the UI can say «حدس» instead of pretending certainty.

Rules (plan §9.1):

===================================  =========================================
``front_like``                        front
``possibly_side_or_rotated``          back, if the back rule holds, else side
``partially_rotated``                 unknown (the person picks)
``not_determinable``                  unknown
===================================  =========================================

The back rule is deliberately strict: the *nose* must be invisible (in a back
view it never is), both ears must agree with each other (both seen or both
hidden — one visible ear means the person is rotated), both shoulders *and* both
hips visible, and the left/right parts separated, level and centred. A strict
rule errs on the side of «unknown», which the UI resolves with one click; a loose
rule would silently file a side photo as back and report metrics against the
wrong view.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from posture_ai.lab.contracts import LandmarkSet
from posture_ai.lab.geometry_engine import view_likelihood

__all__ = [
    "BACK_LIKE_MIN_VISIBILITY",
    "BACK_MIN_PAIR_SEPARATION",
    "BACK_SYMMETRY_TOLERANCE",
    "ViewAssignment",
    "assign_view",
    "is_back_like",
]

BACK_LIKE_MIN_VISIBILITY = 0.6
#: Left/right landmark pairs must agree this closely (fraction of body width).
BACK_SYMMETRY_TOLERANCE = 0.12
#: ...and must be this far apart horizontally. In a side view the two shoulders
#: overlap on the x axis; a back view shows them as two separate sides.
BACK_MIN_PAIR_SEPARATION = 0.12

#: In a back view the nose is never visible; the ears may be (seen from behind).
_BACK_HIDDEN_POINT = "nose"
_EAR_PAIR = ("left_ear", "right_ear")
_PAIRS = (("left_shoulder", "right_shoulder"), ("left_hip", "right_hip"))


@dataclass(frozen=True)
class ViewAssignment:
    """The guess plus how it was made; ``source`` is ``auto`` or ``manual``."""

    view: str
    confidence: Optional[float]
    likelihood: str
    source: str = "auto"
    reason_fa: str = ""

    @property
    def is_guess(self) -> bool:
        return self.source == "auto" and self.view != "unknown"

    def as_dict(self) -> dict:
        return {
            "view": self.view,
            "confidence": self.confidence,
            "likelihood": self.likelihood,
            "source": self.source,
            "reason_fa": self.reason_fa,
        }


def _pair(landmarks: LandmarkSet, left: str, right: str) -> Optional[tuple]:
    first = landmarks.visible(left, BACK_LIKE_MIN_VISIBILITY)
    second = landmarks.visible(right, BACK_LIKE_MIN_VISIBILITY)
    if first is None or second is None:
        return None
    return first, second


def is_back_like(landmarks: Optional[LandmarkSet], *, tolerance: float = BACK_SYMMETRY_TOLERANCE) -> bool:
    """Nose hidden, ears agreeing, both sides of shoulders and hips visible and even."""
    if landmarks is None:
        return False
    if landmarks.visible(_BACK_HIDDEN_POINT, BACK_LIKE_MIN_VISIBILITY) is not None:
        return False
    # One visible ear and one hidden ear is a rotation, not a back view.
    ears = [landmarks.visible(name, BACK_LIKE_MIN_VISIBILITY) is not None for name in _EAR_PAIR]
    if ears[0] != ears[1]:
        return False
    for left, right in _PAIRS:
        pair = _pair(landmarks, left, right)
        if pair is None:
            return False
        first, second = pair
        # Two visible sides, not one side seen twice: the points must be separated
        # horizontally, level with each other, and centred on the body midline.
        if abs(first.x - second.x) < BACK_MIN_PAIR_SEPARATION:
            return False
        if abs(first.y - second.y) > tolerance:
            return False
        if abs((first.x + second.x) / 2 - 0.5) > 0.25:
            return False
    return True


def assign_view(
    landmarks: Optional[LandmarkSet],
    *,
    manual: Optional[str] = None,
    likelihood: Optional[str] = None,
) -> ViewAssignment:
    """View for one capture; ``manual`` always wins and is recorded as such."""
    guess = likelihood or view_likelihood(landmarks)
    if manual:
        return ViewAssignment(
            view=str(manual),
            confidence=1.0,
            likelihood=guess,
            source="manual",
            reason_fa="نمای این عکس را خودت انتخاب کردی.",
        )
    if landmarks is None:
        return ViewAssignment(
            view="unknown",
            confidence=None,
            likelihood="not_determinable",
            reason_fa="نقاط بدن پیدا نشد؛ نما را خودت انتخاب کن.",
        )
    # The back rule is checked first: the lab's likelihood heuristic treats visible
    # ears as a *front* cue, and in a back view the ears often are visible while the
    # nose is not. A visible nose always wins, because ``is_back_like`` requires the
    # nose to be hidden.
    if guess in {"front_like", "possibly_side_or_rotated"} and is_back_like(landmarks):
        return ViewAssignment(
            view="back",
            confidence=0.7,
            likelihood=guess,
            reason_fa="چهره (بینی) دیده نمی‌شود ولی هر دو شانه و هر دو لگن متقارن‌اند (نمای پشت).",
        )
    if guess == "front_like":
        return ViewAssignment(
            view="front",
            confidence=0.85,
            likelihood=guess,
            reason_fa="سر و هر دو شانه روبه‌رو دیده می‌شوند.",
        )
    if guess == "possibly_side_or_rotated":
        return ViewAssignment(
            view="side",
            confidence=0.6,
            likelihood=guess,
            reason_fa="چهره کامل دیده نمی‌شود؛ نمای جانبی حدس زده شد.",
        )
    return ViewAssignment(
        view="unknown",
        confidence=None,
        likelihood=guess,
        reason_fa="نما قابل تشخیص خودکار نبود؛ با یک کلیک انتخابش کن.",
    )
