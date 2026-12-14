"""Per-view analysis: one image in, one honest ``ViewReport`` out.

Each of the three captures is processed independently. The order is the same as
the single-image lab, but the view decides which geometry is allowed:

1. decode (no metadata, nothing written to disk);
2. quality gate — a picture below ``q2`` is never sent to geometry;
3. pose extraction — no landmarks means no numbers;
4. framing check — feet, head and body size must be usable;
5. view check — a side picture in the front slot is refused, not silently used;
6. geometry for that view only (F/L, B, or S metrics).

A failed step ends the analysis for *this* view with a state, a Persian message
and blocked metrics — never a guessed number. Other views are unaffected.
"""
from __future__ import annotations

from typing import Callable, Optional

from posture_ai.lab.assessment_engine import occlusion_block
from posture_ai.lab.contracts import (
    OBSERVED_VISIBILITY_MIN,
    ImageQuality,
    QualityStatus,
    QUALITY_ORDER,
    StageQuality,
)
from posture_ai.lab.geometry_engine import (
    FRONT_VIEW_LANDMARKS,
    compute_backview_measurements,
    compute_measurements,
    compute_sideview_measurements,
    estimate_view,
    framing_reasons,
)
from posture_ai.lab.image_service import (
    ImageRejected,
    assess_quality,
    load_image,
    load_policy,
)
from posture_ai.lab.pose_engine import PoseBackend, create_pose_engine

from .messages import guess_note_fa, messages_for
from .views import CaptureState, MetricStatus, ViewName, ViewReport, metric_status_for

__all__ = ["analyze_view", "VIEW_CHECK_TOLERANCE"]

#: How a requested view relates to the heuristic estimate.
VIEW_CHECK_TOLERANCE = {
    ViewName.FRONT: {"front", "unknown"},
    ViewName.BACK: {"back", "unknown"},
    ViewName.SIDE: {"side", "unknown"},
}


def _settings(policy: Optional[dict]) -> dict:
    policy = policy or load_policy()
    framing = policy.get("pose_framing", {})
    return {
        "min_visibility": float(framing.get("landmark_visibility_min", 0.6)),
        "observed_min": float(framing.get("observed_visibility_min", OBSERVED_VISIBILITY_MIN)),
        "head_margin_min": float(framing.get("head_margin_min", 0.02)),
        "foot_margin_min": float(framing.get("foot_margin_min", 0.01)),
        "body_height_ratio_min": float(framing.get("body_height_ratio_min", 0.55)),
    }


def _quality_blocks_measurement(quality: ImageQuality) -> bool:
    return QUALITY_ORDER.index(quality.status) < QUALITY_ORDER.index(QualityStatus.Q2_ACCEPTABLE)


def _measurements_for(view: ViewName, landmarks, *, allowed: bool, reason: str, settings: dict):
    compute = {
        ViewName.FRONT: compute_measurements,
        ViewName.BACK: compute_backview_measurements,
        ViewName.SIDE: compute_sideview_measurements,
    }[view]
    return compute(
        landmarks,
        min_visibility=settings["min_visibility"],
        observed_min=settings["observed_min"],
        measurement_allowed=allowed,
        blocked_reason=reason,
    )


def _stage(name: str, status: str, reasons: tuple[str, ...] = ()) -> StageQuality:
    """One pipeline stage's outcome. ``status`` is ok/degraded/blocked/skipped."""
    return StageQuality(stage=name, status=status, reasons=tuple(reasons))


def _report(
    view: ViewName,
    state: CaptureState,
    *,
    quality: Optional[ImageQuality] = None,
    pose=None,
    measurements=(),
    occlusion: Optional[dict] = None,
    codes: tuple[str, ...] = (),
    limitations: tuple[str, ...] = (),
    framing: tuple[str, ...] = (),
    stages: tuple[StageQuality, ...] = (),
    warnings: tuple[str, ...] = (),
    view_guess: Optional[str] = None,
    failure: Optional[str] = None,
    vision=None,
) -> ViewReport:
    return ViewReport(
        view=view,
        state=state,
        quality=quality,
        pose=pose,
        measurements=tuple(measurements),
        occlusion=dict(occlusion or {}),
        messages_fa=messages_for(codes),
        limitations=limitations,
        framing=tuple(framing),
        stages=tuple(stages),
        warnings=tuple(warnings),
        view_guess=view_guess,
        failure=failure,
        vision=vision,
    )


_SKIPPED = (_stage("pose", "skipped"), _stage("geometry", "skipped"))


def analyze_view(
    image_bytes: bytes,
    view: ViewName,
    *,
    pose_backend: Optional[PoseBackend] = None,
    policy: Optional[dict] = None,
    vision: Optional[Callable[[bytes], object]] = None,
) -> ViewReport:
    """Analyse one capture for one view. Never raises for a bad photo.

    ``vision`` is an injected stage (see ``multiview.vision.vision_stage``). The
    engine never imports a model client and never creates one: with no stage, no
    vision is requested at all, which is the default path.
    """
    if not isinstance(view, ViewName):
        raise TypeError("view must be a ViewName")
    settings = _settings(policy)

    try:
        loaded = load_image(image_bytes)
    except ImageRejected:
        return _report(
            view,
            CaptureState.PROCESSING_FAILED,
            measurements=_measurements_for(
                view, None, allowed=False, reason="capture_quality_below_q2_measurement_blocked", settings=settings
            ),
            codes=("image_unreadable",),
            stages=(_stage("quality", "blocked", ("image_unreadable",)),) + _SKIPPED,
            failure="quality",
        )

    quality = assess_quality(loaded.image, policy)

    if _quality_blocks_measurement(quality):
        return _report(
            view,
            CaptureState.NEEDS_RETAKE,
            quality=quality,
            measurements=_measurements_for(
                view, None, allowed=False, reason="capture_quality_below_q2_measurement_blocked", settings=settings
            ),
            codes=tuple(quality.reasons) or ("capture_quality_below_q2_measurement_blocked",),
            stages=(
                _stage("quality", "blocked", tuple(quality.reasons) or ("capture_quality_below_q2_measurement_blocked",)),
            ) + _SKIPPED,
            failure="quality",
        )

    backend = pose_backend or create_pose_engine()
    pose_error: Optional[str] = None
    try:
        pose = backend.extract(image_bytes)
    except Exception as exc:  # a backend bug must not take the whole session down
        pose = None
        # Swallowing this silently would let the app say «پردازش ناموفق» and hide
        # a real defect; the stage record and the warning keep it visible.
        pose_error = f"pose_backend_error:{type(exc).__name__}"
    if pose is None:
        return _report(
            view,
            CaptureState.PROCESSING_FAILED,
            quality=quality,
            measurements=_measurements_for(
                view, None, allowed=False, reason="pose_landmarks_unavailable", settings=settings
            ),
            codes=("pose_landmarks_unavailable",),
            stages=(
                _stage("quality", "ok"),
                _stage("pose", "blocked", (pose_error or "pose_landmarks_unavailable",)),
                _stage("geometry", "skipped"),
            ),
            warnings=(
                ("خطای غیرمنتظره در موتور نقاط بدن رخ داد؛ این نما پردازش نشد و هیچ عددی برای آن ساخته نمی‌شود.",)
                if pose_error
                else ()
            ),
            failure="pose",
        )

    if not pose.available:
        return _report(
            view,
            CaptureState.PROCESSING_FAILED,
            quality=quality,
            pose=pose,
            measurements=_measurements_for(
                view, None, allowed=False, reason="pose_landmarks_unavailable", settings=settings
            ),
            codes=(pose.reason or "pose_landmarks_unavailable",),
            limitations=("بدون نقاط بدن هیچ شاخص هندسی محاسبه نمی‌شود.",),
            stages=(
                _stage("quality", "ok"),
                _stage("pose", "blocked", (pose.reason or "pose_landmarks_unavailable",)),
                _stage("geometry", "skipped"),
            ),
            failure="pose",
        )

    landmarks = pose.landmarks
    observed = sum(
        1
        for name in FRONT_VIEW_LANDMARKS
        if landmarks.get(name) is not None and landmarks.get(name).is_observed(settings["observed_min"])
    )
    if observed < len(FRONT_VIEW_LANDMARKS) // 2:
        return _report(
            view,
            CaptureState.PROCESSING_FAILED,
            quality=quality,
            pose=pose,
            measurements=_measurements_for(
                view, landmarks, allowed=False, reason="pose_landmarks_unavailable", settings=settings
            ),
            occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
            codes=("pose_landmarks_unavailable",),
            limitations=(
                f"تنها {observed} نقطه از ۱۱ نقطه با اطمینان دیده شد؛ محاسبهٔ هندسی انجام نشد.",
            ),
            stages=(
                _stage("quality", "ok"),
                _stage("pose", "degraded", ("pose_landmarks_unavailable",)),
                _stage("geometry", "skipped"),
            ),
            failure="pose",
        )
    framing = framing_reasons(
        landmarks,
        min_visibility=settings["min_visibility"],
        head_margin_min=settings["head_margin_min"],
        foot_margin_min=settings["foot_margin_min"],
        body_height_ratio_min=settings["body_height_ratio_min"],
    )
    if framing:
        return _report(
            view,
            CaptureState.NEEDS_RETAKE,
            quality=quality,
            pose=pose,
            measurements=_measurements_for(
                view, landmarks, allowed=False, reason="capture_framing_failed", settings=settings
            ),
            occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
            codes=framing,
            limitations=("کادر یا کامل‌بودن بدن اجازهٔ محاسبهٔ هندسی نداد.",),
            framing=framing,
            stages=(
                _stage("quality", "ok"),
                _stage("pose", "ok"),
                _stage("framing", "blocked", framing),
                _stage("geometry", "skipped"),
            ),
            failure="framing",
        )

    guess, evidence = estimate_view(landmarks, min_visibility=settings["min_visibility"])
    if guess not in VIEW_CHECK_TOLERANCE[view]:
        return _report(
            view,
            CaptureState.NEEDS_RETAKE,
            quality=quality,
            pose=pose,
            measurements=_measurements_for(
                view, landmarks, allowed=False, reason="view_mismatch", settings=settings
            ),
            occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
            codes=("view_mismatch",),
            limitations=(
                guess_note_fa(guess, evidence),
                "شاخص‌های هندسی‌ای که به این نما وابسته‌اند با نمای نادرست گزارش نمی‌شوند.",
            ),
            stages=(
                _stage("quality", "ok"),
                _stage("pose", "ok"),
                _stage("framing", "ok"),
                _stage("view", "blocked", ("view_mismatch",)),
                _stage("geometry", "skipped"),
            ),
            view_guess=guess,
            failure="view",
        )

    measurements = _measurements_for(
        view, landmarks, allowed=True, reason="capture_quality_below_q2_measurement_blocked", settings=settings
    )
    blocked_codes = tuple(
        item.reason for item in measurements if not item.is_valid and item.reason
    )
    # Vision runs last, only on a capture that passed every gate: a photograph the
    # pipeline rejected is not sent to a model to be described.
    vision_evidence = None
    warnings: tuple[str, ...] = ()
    if vision is not None:
        try:
            vision_evidence = vision(image_bytes)
        except Exception as exc:  # a broken stage must not lose the geometry
            warnings = (f"مرحلهٔ بینایی خطا داد ({type(exc).__name__}); تحلیل هندسی ادامه یافت.",)
            vision_evidence = None
    return _report(
        view,
        CaptureState.ACCEPTED,
        quality=quality,
        pose=pose,
        measurements=measurements,
        occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
        codes=blocked_codes,
        limitations=tuple(
            dict.fromkeys(
                [limitation for item in measurements for limitation in item.limitations]
                + ([guess_note_fa(guess, evidence)] if guess == "unknown" else [])
            )
        ),
        stages=(
            _stage("quality", "ok"),
            _stage("pose", "ok"),
            _stage("framing", "ok"),
            _stage("view", "ok"),
            _stage("geometry", "degraded" if blocked_codes else "ok", blocked_codes),
        ),
        view_guess=guess,
        warnings=warnings,
        vision=vision_evidence,
    )


def metric_status_map(report: ViewReport) -> dict[str, MetricStatus]:
    """Convenience wrapper used by the aggregator in the next phase."""
    return {item.measurement_id: metric_status_for(item) for item in report.measurements}
