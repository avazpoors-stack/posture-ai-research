"""The side-view ear-to-shoulder angle, stated as the proxy it is.

The registry calls this feature ``F04`` (``ipsilateral_ear_to_shoulder_sagittal_
angle_proxy_deg``, ``enabled: false``). The catalogue names metrics by the view
they belong to, so the same feature appears there as ``S03`` — the side-view row.
One function serves both, so the formula in the registry, the formula in the
catalogue and the formula in the code cannot drift apart.

What the number means: the angle, in degrees, of the line from the visible
shoulder to the visible ear, measured from the image's horizontal axis. It is a
*proxy on the image plane*. The shoulder landmark is not the C7 vertebra, the ear
landmark is not a placed marker, and the phone's height changes the value. A
person leaning back with a tilted phone can produce the same number as a person
leaning forward.

That is why the metric:

- needs an explicit visible side (chosen from visibility, never assumed);
- is only produced when the capture reached ``q2`` or better;
- carries its limitations in every serialized form;
- is registered with ``enabled: false`` and is never merged into the fused set.
"""
from __future__ import annotations

import math
from typing import Optional

from posture_ai.lab.contracts import (
    LandmarkSet,
    Measurement,
    MeasurementProvenance,
    MeasurementStatus,
)

#: Catalogue id: the third side-view row.
MEASUREMENT_ID = "S03"
#: Registry id: the design of record for this feature.
REGISTRY_ID = "F04"
NAME_FA = "پراکسی زاویهٔ سر–شانه (نمای جانبی، دوبعدی)"
UNIT = "degrees"
FORMULA = "atan2(abs(ear.y - shoulder.y), abs(ear.x - shoulder.x))"
REGISTRY_STATUS = "candidate_proxy_display_only"
LIMITATIONS = (
    "پراکسی دوبعدی روی صفحهٔ تصویر؛ زاویهٔ ستون فقرات یا کیفوز نیست.",
    "نقطهٔ شانه، مهرهٔ C7 نیست و نقطهٔ گوش، نشانگر چسبانده‌شده نیست.",
    "ارتفاع و کجی دوربین، و اینکه کدام سمت به دوربین نزدیک‌تر است، همین عدد را جابه‌جا می‌کند.",
    "برای مقایسهٔ دو عکس فقط با پروتکل یکسان (فاصله، ارتفاع، نمای بدن) معنا دارد.",
)
BLOCKED_REASON = "capture_quality_below_q2_measurement_blocked"


def _measurement(
    *, status: MeasurementStatus, value: Optional[float] = None, reason: Optional[str] = None
) -> Measurement:
    return Measurement(
        measurement_id=MEASUREMENT_ID,
        name_fa=NAME_FA,
        unit=UNIT,
        status=status,
        value=value,
        reason=reason,
        registry_id=REGISTRY_ID,
        registry_status=REGISTRY_STATUS,
        formula=FORMULA,
        limitations=LIMITATIONS,
        provenance=MeasurementProvenance.GEOMETRY_ENGINE,
    )


def ear_to_shoulder_angle(
    landmarks: Optional[LandmarkSet],
    *,
    side: Optional[str] = None,
    min_visibility: float = 0.6,
    measurement_allowed: bool = True,
) -> Measurement:
    """Compute F04/S03 for one side, or say precisely why it is not assessable."""
    if not measurement_allowed:
        return _measurement(status=MeasurementStatus.NOT_ASSESSABLE, reason=BLOCKED_REASON)
    if landmarks is None:
        return _measurement(status=MeasurementStatus.NOT_ASSESSABLE, reason="pose_landmarks_unavailable")
    if side not in {"left", "right"}:
        # No side means the two sides were too close in visibility to choose. That is
        # an answer, not a reason to pick one and look confident.
        return _measurement(
            status=MeasurementStatus.NOT_ASSESSABLE, reason="visible_side_not_determined"
        )
    ear = landmarks.visible(f"{side}_ear", min_visibility)
    shoulder = landmarks.visible(f"{side}_shoulder", min_visibility)
    if ear is None or shoulder is None:
        return _measurement(
            status=MeasurementStatus.NOT_ASSESSABLE, reason="landmarks_below_visibility_floor"
        )
    dy = abs(ear.y - shoulder.y)
    dx = abs(ear.x - shoulder.x)
    if dy == 0 and dx == 0:
        return _measurement(
            status=MeasurementStatus.NOT_ASSESSABLE, reason="ear_and_shoulder_coincide"
        )
    return _measurement(status=MeasurementStatus.VALID, value=math.degrees(math.atan2(dy, dx)))


__all__ = [
    "BLOCKED_REASON",
    "FORMULA",
    "LIMITATIONS",
    "MEASUREMENT_ID",
    "NAME_FA",
    "REGISTRY_ID",
    "REGISTRY_STATUS",
    "UNIT",
    "ear_to_shoulder_angle",
]
