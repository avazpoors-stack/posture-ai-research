"""Deterministic 2D geometry from landmarks.

Every number in a lab report originates here. The engine is pure Python: no
model, no randomness and no image access, so each value can be re-computed from
an exported landmark file.

Measurement identities
----------------------
``F01``/``F02``/``F03`` reuse the formulas registered in
``configs/feature_registry.yaml``. The lab displays them as *candidate proxy
previews*; the registry entries stay ``enabled: false`` and this module never
writes to the registry.

``L01``/``L02`` are lab-only display metrics. They are not registered research
features, carry ``registry_status="not_registered_display_only"`` and must not
be used for any screening statement.
"""
from __future__ import annotations

from math import atan2, degrees, hypot
from typing import Optional

from posture_ai.lab.contracts import (
    OBSERVED_VISIBILITY_MIN,
    Landmark,
    LandmarkSet,
    Measurement,
    MeasurementStatus,
)

OUT_OF_FRAME_TOLERANCE = 0.02

FRONT_VIEW_LANDMARKS = (
    "nose",
    "left_ear",
    "right_ear",
    "left_shoulder",
    "right_shoulder",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
)

SIGN_LIMITATION = (
    "علامت زاویه به جهت دوربین و آینه‌بودن تصویر بستگی دارد؛ فقط قدر مطلق آن قابل تفسیر است.",
)
SHOULDER_LIMITATION = (
    "نقاط شانه در استخراج خودکار نقاط بدن، جایگزین نشانگر آناتومیک آکرومیون نیستند.",
    "مقدار این شاخص با چرخش تنه یا فاصلهٔ دوربین تغییر می‌کند.",
)
HIP_LIMITATION = (
    "نقاط لگن جایگزین نشانگر آناتومیک لگن نیستند.",
    "یک تصویر دوبعدی نمی‌تواند علت ساختاری عدم‌تقارن را مشخص کند.",
)

#: The back view mirrors left and right; a sign without this note misleads.
BACK_MIRROR_LIMITATION = (
    "در نمای پشت، چپ و راست بدن نسبت به نمای جلو قرینه می‌شود؛ علامت مقدار بدون این تبدیل گمراه‌کننده است.",
    "برچسب چپ/راست بک‌اند pose در نمای پشت همیشه قابل اعتماد نیست.",
)

#: Side-view numbers are image-plane ratios, never a spinal angle.
SIDE_PROXY_LIMITATION = (
    "این مقدار نسبت در صفحهٔ تصویر است، نه زاویهٔ واقعی ساژیتال.",
    "با ارتفاع دوربین، فاصلهٔ کانونی و چرخش جزئی بدن تغییر می‌کند.",
    "برای ادعای کیفوز/لوردوز یا انحنای ستون فقرات استفاده نمی‌شود.",
)

#: A side view that is almost a front view makes the ratio meaningless.
SIDE_MIN_TORSO_HEIGHT = 0.05


def fold_line_angle(angle_deg: float) -> float:
    """Fold a line angle into (-90, 90].

    A line has no direction: with a front-facing subject MediaPipe puts the
    subject's left shoulder on the right of the image, so ``atan2`` would report
    ~180° for a level shoulder line. Folding makes the value interpretable while
    keeping the registered formula intact.
    """
    folded = angle_deg
    while folded > 90.0:
        folded -= 180.0
    while folded <= -90.0:
        folded += 180.0
    return folded


def _midpoint(a: Landmark, b: Landmark) -> tuple[float, float]:
    return ((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)


def _not_assessable(
    measurement_id: str,
    name_fa: str,
    unit: str,
    reason: str,
    *,
    registry_id: Optional[str] = None,
    registry_status: str = "not_registered_display_only",
    formula: Optional[str] = None,
    limitations: tuple[str, ...] = (),
) -> Measurement:
    return Measurement(
        measurement_id=measurement_id,
        name_fa=name_fa,
        unit=unit,
        status=MeasurementStatus.NOT_ASSESSABLE,
        reason=reason,
        registry_id=registry_id,
        registry_status=registry_status,
        formula=formula,
        limitations=limitations,
    )


def _require(
    landmarks: LandmarkSet,
    names: tuple[str, ...],
    min_visibility: float,
    observed_min: float = OBSERVED_VISIBILITY_MIN,
) -> Optional[str]:
    """Return a reason when a landmark cannot honestly support a measurement.

    Three distinct failures are reported separately, because they mean different
    things to the reader:

    ``landmark_missing``
        No coordinate at all.
    ``landmark_visibility_below_threshold``
        The model itself is not confident enough to use the point.
    ``landmark_estimated_not_observed``
        A coordinate exists and passes the floor, but the point was not
        confidently seen — the usual signature of a limb hidden by loose
        clothing, a coat, a manteau or a headscarf. The geometry is *not*
        computed from this guess.
    """
    absent = [name for name in names if landmarks.get(name) is None]
    if absent:
        return "landmark_missing:" + ",".join(absent)
    missing = [name for name in names if landmarks.visible(name, min_visibility) is None]
    if missing:
        return "landmark_visibility_below_threshold:" + ",".join(missing)
    guessed = [
        name
        for name in names
        if landmarks.visible(name, min_visibility) is not None
        and not landmarks.get(name).is_observed(observed_min)
    ]
    if guessed:
        return "landmark_estimated_not_observed:" + ",".join(guessed)
    tolerance = OUT_OF_FRAME_TOLERANCE
    outside = [
        name
        for name in names
        if not (-tolerance <= landmarks.get(name).x <= 1 + tolerance
                and -tolerance <= landmarks.get(name).y <= 1 + tolerance)
    ]
    if outside:
        return "landmark_out_of_frame:" + ",".join(outside)
    return None


def shoulder_line_tilt_deg(landmarks: LandmarkSet) -> Optional[float]:
    left = landmarks.get("left_shoulder")
    right = landmarks.get("right_shoulder")
    if left is None or right is None:
        return None
    return fold_line_angle(degrees(atan2(right.y - left.y, right.x - left.x)))


def hip_line_tilt_deg(landmarks: LandmarkSet) -> Optional[float]:
    left = landmarks.get("left_hip")
    right = landmarks.get("right_hip")
    if left is None or right is None:
        return None
    return fold_line_angle(degrees(atan2(right.y - left.y, right.x - left.x)))


def midpoint_offset_ratio(landmarks: LandmarkSet) -> Optional[float]:
    left_shoulder = landmarks.get("left_shoulder")
    right_shoulder = landmarks.get("right_shoulder")
    left_hip = landmarks.get("left_hip")
    right_hip = landmarks.get("right_hip")
    if None in (left_shoulder, right_shoulder, left_hip, right_hip):
        return None
    shoulder_mid = _midpoint(left_shoulder, right_shoulder)
    hip_mid = _midpoint(left_hip, right_hip)
    shoulder_width = hypot(right_shoulder.x - left_shoulder.x, right_shoulder.y - left_shoulder.y)
    if shoulder_width <= 0:
        return None
    return (shoulder_mid[0] - hip_mid[0]) / shoulder_width


def head_lateral_offset_ratio(landmarks: LandmarkSet) -> Optional[float]:
    nose = landmarks.get("nose")
    left_shoulder = landmarks.get("left_shoulder")
    right_shoulder = landmarks.get("right_shoulder")
    if None in (nose, left_shoulder, right_shoulder):
        return None
    shoulder_mid = _midpoint(left_shoulder, right_shoulder)
    shoulder_width = hypot(right_shoulder.x - left_shoulder.x, right_shoulder.y - left_shoulder.y)
    if shoulder_width <= 0:
        return None
    return (nose.x - shoulder_mid[0]) / shoulder_width


def trunk_lateral_lean_deg(landmarks: LandmarkSet) -> Optional[float]:
    """Angle of the shoulder-midpoint to hip-midpoint line from vertical."""
    left_shoulder = landmarks.get("left_shoulder")
    right_shoulder = landmarks.get("right_shoulder")
    left_hip = landmarks.get("left_hip")
    right_hip = landmarks.get("right_hip")
    if None in (left_shoulder, right_shoulder, left_hip, right_hip):
        return None
    shoulder_mid = _midpoint(left_shoulder, right_shoulder)
    hip_mid = _midpoint(left_hip, right_hip)
    dx = shoulder_mid[0] - hip_mid[0]
    dy = shoulder_mid[1] - hip_mid[1]
    if dy == 0:
        return None
    return fold_line_angle(degrees(atan2(dx, -dy)))


def geometry_observation_states(
    landmarks: Optional[LandmarkSet],
    *,
    observed_min: float = OBSERVED_VISIBILITY_MIN,
) -> dict[str, str]:
    """Observed / estimated / missing state for every front-view landmark."""
    if landmarks is None:
        return {name: "missing" for name in FRONT_VIEW_LANDMARKS}
    return landmarks.observation_states(tuple(FRONT_VIEW_LANDMARKS), observed_min)


def compute_measurements(
    landmarks: Optional[LandmarkSet],
    *,
    min_visibility: float = 0.6,
    observed_min: float = OBSERVED_VISIBILITY_MIN,
    measurement_allowed: bool = True,
    blocked_reason: str = "capture_quality_below_q2_measurement_blocked",
) -> tuple[Measurement, ...]:
    """Compute all front-view measurements with explicit not_assessable outcomes."""
    definitions = (
        dict(
            measurement_id="F01",
            name_fa="شیب خط شانه",
            unit="degrees",
            registry_id="F01",
            registry_status="candidate_proxy_display_only",
            formula="atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x)",
            names=("left_shoulder", "right_shoulder"),
            compute=shoulder_line_tilt_deg,
            limitations=SHOULDER_LIMITATION + SIGN_LIMITATION,
        ),
        dict(
            measurement_id="F02",
            name_fa="شیب خط لگن",
            unit="degrees",
            registry_id="F02",
            registry_status="candidate_proxy_display_only",
            formula="atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x)",
            names=("left_hip", "right_hip"),
            compute=hip_line_tilt_deg,
            limitations=HIP_LIMITATION + SIGN_LIMITATION,
        ),
        dict(
            measurement_id="F03",
            name_fa="انحراف افقی مرکز شانه نسبت به مرکز لگن",
            unit="ratio",
            registry_id="F03",
            registry_status="candidate_proxy_display_only",
            formula="(midpoint(shoulders).x - midpoint(hips).x) / distance(left_shoulder, right_shoulder)",
            names=("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
            compute=midpoint_offset_ratio,
            limitations=SHOULDER_LIMITATION + HIP_LIMITATION + SIGN_LIMITATION,
        ),
        dict(
            measurement_id="L01",
            name_fa="انحراف جانبی سر نسبت به مرکز شانه",
            unit="ratio",
            formula="(nose.x - midpoint(shoulders).x) / distance(left_shoulder, right_shoulder)",
            names=("nose", "left_shoulder", "right_shoulder"),
            compute=head_lateral_offset_ratio,
            limitations=(
                "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
                "چرخش سر یا تنه می‌تواند این مقدار را بدون تغییر وضعیت واقعی جابه‌جا کند.",
            ),
        ),
        dict(
            measurement_id="L02",
            name_fa="شیب جانبی تنه (خط شانه به لگن)",
            unit="degrees",
            formula="atan2(midpoint(shoulders).x - midpoint(hips).x, midpoint(hips).y - midpoint(shoulders).y)",
            names=("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
            compute=trunk_lateral_lean_deg,
            limitations=(
                "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
                "زاویهٔ یک تصویر دوبعدی، انحنای ستون فقرات یا وضعیت سه‌بعدی را نشان نمی‌دهد.",
            ),
        ),
    )

    return _build_measurements(
        definitions,
        landmarks,
        min_visibility=min_visibility,
        observed_min=observed_min,
        measurement_allowed=measurement_allowed,
        blocked_reason=blocked_reason,
    )


def _side_ratio(landmarks: LandmarkSet, first: str, second: str) -> Optional[float]:
    """Horizontal offset between two points, scaled by torso height in the image.

    The denominator is the on-image distance from shoulder midpoint to hip
    midpoint, so the value is a ratio of the picture, not a posture angle.
    """
    a = landmarks.get(first)
    b = landmarks.get(second)
    left_shoulder = landmarks.get("left_shoulder")
    right_shoulder = landmarks.get("right_shoulder")
    left_hip = landmarks.get("left_hip")
    right_hip = landmarks.get("right_hip")
    if None in (a, b, left_shoulder, right_shoulder, left_hip, right_hip):
        return None
    shoulder_mid = _midpoint(left_shoulder, right_shoulder)
    hip_mid = _midpoint(left_hip, right_hip)
    torso = hip_mid[1] - shoulder_mid[1]
    if torso <= SIDE_MIN_TORSO_HEIGHT:
        return None
    return abs(a.x - b.x) / torso


def side_head_offset_ratio(landmarks: LandmarkSet) -> Optional[float]:
    """Head position in front of/behind the shoulders, as an image-plane ratio."""
    nose = landmarks.get("nose")
    if nose is None:
        return None
    left_shoulder = landmarks.get("left_shoulder")
    right_shoulder = landmarks.get("right_shoulder")
    left_hip = landmarks.get("left_hip")
    right_hip = landmarks.get("right_hip")
    if None in (left_shoulder, right_shoulder, left_hip, right_hip):
        return None
    shoulder_mid = _midpoint(left_shoulder, right_shoulder)
    hip_mid = _midpoint(left_hip, right_hip)
    torso = hip_mid[1] - shoulder_mid[1]
    if torso <= SIDE_MIN_TORSO_HEIGHT:
        return None
    return abs(nose.x - shoulder_mid[0]) / torso


def side_shoulder_hip_offset_ratio(landmarks: LandmarkSet) -> Optional[float]:
    """Shoulder midpoint in front of/behind the hip midpoint, image-plane ratio."""
    return _side_ratio(landmarks, "left_shoulder", "left_hip")


def back_shoulder_line_tilt_deg(landmarks: LandmarkSet) -> Optional[float]:
    """Shoulder tilt in a back view, with the left/right mirror undone.

    In a back view the subject's left appears on the right of the image, so the
    sign of the front-view formula would be inverted. Only the magnitude is
    interpretable; the note travels with the value.
    """
    value = shoulder_line_tilt_deg(landmarks)
    return None if value is None else fold_line_angle(-value)


def back_hip_line_tilt_deg(landmarks: LandmarkSet) -> Optional[float]:
    """Hip tilt in a back view, mirror undone (magnitude is what carries meaning)."""
    value = hip_line_tilt_deg(landmarks)
    return None if value is None else fold_line_angle(-value)


BACK_DEFINITIONS: tuple[dict, ...] = (
    dict(
        measurement_id="B01",
        name_fa="شیب خط شانه در نمای پشت",
        unit="degrees",
        formula="fold(-atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x))",
        names=("left_shoulder", "right_shoulder"),
        compute=back_shoulder_line_tilt_deg,
        limitations=SHOULDER_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
    ),
    dict(
        measurement_id="B02",
        name_fa="شیب خط لگن در نمای پشت",
        unit="degrees",
        formula="fold(-atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x))",
        names=("left_hip", "right_hip"),
        compute=back_hip_line_tilt_deg,
        limitations=HIP_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
    ),
)

SIDE_DEFINITIONS: tuple[dict, ...] = (
    dict(
        measurement_id="S01",
        name_fa="افست افقی سر نسبت به شانه (نمای جانبی)",
        unit="ratio",
        formula="abs(nose.x - midpoint(shoulders).x) / (midpoint(hips).y - midpoint(shoulders).y)",
        names=("nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        compute=side_head_offset_ratio,
        limitations=SIDE_PROXY_LIMITATION,
    ),
    dict(
        measurement_id="S02",
        name_fa="افست افقی شانه نسبت به لگن (نمای جانبی)",
        unit="ratio",
        formula="abs(left_shoulder.x - left_hip.x) / (midpoint(hips).y - midpoint(shoulders).y)",
        names=("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        compute=side_shoulder_hip_offset_ratio,
        limitations=SIDE_PROXY_LIMITATION,
    ),
)


def compute_backview_measurements(
    landmarks: Optional[LandmarkSet],
    *,
    min_visibility: float = 0.6,
    observed_min: float = OBSERVED_VISIBILITY_MIN,
    measurement_allowed: bool = True,
    blocked_reason: str = "capture_quality_below_q2_measurement_blocked",
) -> tuple[Measurement, ...]:
    """Back-view metrics, with the mirror explicitly undone."""
    return _build_measurements(
        BACK_DEFINITIONS,
        landmarks,
        min_visibility=min_visibility,
        observed_min=observed_min,
        measurement_allowed=measurement_allowed,
        blocked_reason=blocked_reason,
    )


def compute_sideview_measurements(
    landmarks: Optional[LandmarkSet],
    *,
    min_visibility: float = 0.6,
    observed_min: float = OBSERVED_VISIBILITY_MIN,
    measurement_allowed: bool = True,
    blocked_reason: str = "capture_quality_below_q2_measurement_blocked",
) -> tuple[Measurement, ...]:
    """Side-view image-plane ratios; never a spinal angle."""
    return _build_measurements(
        SIDE_DEFINITIONS,
        landmarks,
        min_visibility=min_visibility,
        observed_min=observed_min,
        measurement_allowed=measurement_allowed,
        blocked_reason=blocked_reason,
    )


#: A face this clear means the capture is seen from the front. A value between the
#: configured landmark floor and this line is treated as "not sure" and never
#: rejects a photo; it only adds a note to the report.
FRONT_FACE_VISIBILITY = 0.85


def estimate_view(
    landmarks: Optional[LandmarkSet], *, min_visibility: float = 0.6
) -> tuple[str, tuple[str, ...]]:
    """Heuristic guess of which capture this is. Not a measurement, not a gate.

    Returns ``(guess, evidence)`` where guess is ``front``/``side``/``back``/
    ``unknown``. The shoulder span relative to torso height separates a side
    view (foreshortened shoulders) from a frontal one; a missing nose with wide
    shoulders suggests a back view. Everything here is a heuristic and the
    evidence codes are reported so a reader can see why.
    """
    if landmarks is None:
        return "unknown", ("pose_landmarks_unavailable",)
    left_shoulder = landmarks.visible("left_shoulder", min_visibility)
    right_shoulder = landmarks.visible("right_shoulder", min_visibility)
    left_hip = landmarks.visible("left_hip", min_visibility)
    right_hip = landmarks.visible("right_hip", min_visibility)
    if None in (left_shoulder, right_shoulder, left_hip, right_hip):
        return "unknown", ("shoulders_or_hips_not_visible",)
    span = abs(left_shoulder.x - right_shoulder.x)
    torso = _midpoint(left_hip, right_hip)[1] - _midpoint(left_shoulder, right_shoulder)[1]
    if torso <= 0:
        return "unknown", ("degenerate_torso",)
    span_ratio = span / torso
    face_names = (
        "nose",
        "left_eye",
        "right_eye",
        "mouth_left",
        "mouth_right",
        "left_ear",
        "right_ear",
    )

    def _visibility(name: str) -> float:
        point = landmarks.get(name)
        return float(point.visibility) if point is not None else 0.0

    face_points = sum(1 for name in face_names if _visibility(name) >= min_visibility)
    # Ears are visible from behind as well, so only the front-facing points count.
    face_visibility = max(
        _visibility(name)
        for name in ("nose", "left_eye", "right_eye", "mouth_left", "mouth_right")
    )
    evidence = (
        f"shoulder_span_ratio:{span_ratio:.2f}",
        f"face_visibility:{face_visibility:.2f}",
        f"face_points_visible:{face_points}",
    )
    if span_ratio <= 0.35:
        return "side", evidence + ("shoulders_foreshortened",)

    # A low-confidence face point on the back of a head is a common mistake, so the
    # front guess needs a *clear* face. Anything in between is ``unknown``: it never
    # blocks a capture, because throwing away a good photo is worse than a warning.
    if face_visibility >= FRONT_FACE_VISIBILITY:
        return "front", evidence + ("face_landmarks_clear",)
    if face_visibility < min_visibility:
        return "back", evidence + ("face_landmarks_not_visible",)
    return "unknown", evidence + ("face_evidence_ambiguous",)


def _build_measurements(
    definitions: tuple[dict, ...],
    landmarks: Optional[LandmarkSet],
    *,
    min_visibility: float,
    observed_min: float,
    measurement_allowed: bool,
    blocked_reason: str,
) -> tuple[Measurement, ...]:
    """Turn metric definitions into measurements, without inventing values."""
    results: list[Measurement] = []
    for definition in definitions:
        base = dict(
            measurement_id=definition["measurement_id"],
            name_fa=definition["name_fa"],
            unit=definition["unit"],
            registry_id=definition.get("registry_id"),
            registry_status=definition.get("registry_status", "not_registered_display_only"),
            formula=definition.get("formula"),
            limitations=tuple(definition["limitations"]),
        )
        if not measurement_allowed:
            results.append(_not_assessable(reason=blocked_reason, **base))
            continue
        if landmarks is None:
            results.append(_not_assessable(reason="pose_landmarks_unavailable", **base))
            continue
        missing = _require(landmarks, tuple(definition["names"]), min_visibility, observed_min)
        if missing is not None:
            results.append(_not_assessable(reason=missing, **base))
            continue
        value = definition["compute"](landmarks)
        if value is None:
            results.append(_not_assessable(reason="degenerate_geometry", **base))
            continue
        if value == 0:
            value = 0.0  # never print "-0.0"
        results.append(
            Measurement(
                measurement_id=definition["measurement_id"],
                name_fa=definition["name_fa"],
                unit=definition["unit"],
                status=MeasurementStatus.VALID,
                value=round(float(value), 3),
                registry_id=definition.get("registry_id"),
                registry_status=definition.get("registry_status", "not_registered_display_only"),
                formula=definition.get("formula"),
                limitations=tuple(definition["limitations"]),
            )
        )
    return tuple(results)


def view_likelihood(landmarks: Optional[LandmarkSet], min_visibility: float = 0.6) -> str:
    """Heuristic used to flag a capture that is probably not a front view."""
    if landmarks is None:
        return "not_determinable"
    left_ear = landmarks.visible("left_ear", min_visibility)
    right_ear = landmarks.visible("right_ear", min_visibility)
    left_shoulder = landmarks.visible("left_shoulder", min_visibility)
    right_shoulder = landmarks.visible("right_shoulder", min_visibility)
    if None in (left_shoulder, right_shoulder):
        return "not_determinable"
    if left_ear is not None and right_ear is not None:
        return "front_like"
    if left_ear is None and right_ear is None:
        return "possibly_side_or_rotated"
    return "partially_rotated"


def framing_reasons(
    landmarks: Optional[LandmarkSet],
    *,
    min_visibility: float = 0.6,
    head_margin_min: float = 0.02,
    foot_margin_min: float = 0.01,
    body_height_ratio_min: float = 0.55,
) -> tuple[str, ...]:
    """Detect framing problems that must force a retake."""
    if landmarks is None:
        return ("pose_landmarks_unavailable",)
    reasons: list[str] = []
    # The nose is the best head marker, but a back view has no face points; the
    # ears still locate the head there. Using either keeps framing meaningful
    # without inventing a head position.
    heads = [
        point
        for point in (landmarks.visible(name, min_visibility) for name in ("nose", "left_ear", "right_ear"))
        if point is not None
    ]
    ankles = [landmarks.visible("left_ankle", min_visibility), landmarks.visible("right_ankle", min_visibility)]
    if not heads:
        reasons.append("head_not_visible")
    else:
        head_y = min(point.y for point in heads)
        if head_y < head_margin_min or head_y > 1.0 - head_margin_min:
            reasons.append("head_outside_frame")
    if all(ankle is None for ankle in ankles):
        reasons.append("feet_not_visible")
    elif any(ankle.y > 1.0 - foot_margin_min for ankle in ankles if ankle is not None):
        reasons.append("feet_touch_frame_edge")
    ys = [point.y for point in heads] + [ankle.y for ankle in ankles if ankle is not None]
    if ys and (max(ys) - min(ys)) < body_height_ratio_min:
        reasons.append("body_too_small_in_frame")
    return tuple(reasons)
