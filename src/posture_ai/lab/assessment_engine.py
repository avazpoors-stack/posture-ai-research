"""Orchestration of one single-image lab analysis.

Order is fixed and quality-gated:

1. decode and normalise the image (metadata is discarded);
2. assess candidate image quality;
3. extract landmarks (skipped entirely when the image is unusable);
4. check framing from landmarks and downgrade to retake when needed;
5. compute geometry only when quality allows it;
6. optionally ask the vision-language model for a description;
7. merge with provenance and explicit not_assessable statements.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.contracts import (
    QUALITY_ORDER,
    LabReport,
    LabStatus,
    Observation,
    ObservationSource,
    PoseEstimate,
    QualityStatus,
    VisionOutput,
)
from posture_ai.lab.geometry_engine import compute_measurements, framing_reasons, view_likelihood
from posture_ai.lab.image_service import (
    ImageRejected,
    assess_quality,
    image_sha256,
    load_image,
    load_policy,
    sanitize_image,
)
from posture_ai.lab.pose_engine import PoseBackend, create_pose_engine
from posture_ai.lab.qwen_service import PROMPT_VERSION, QwenVisionClient
from posture_ai.lab.silhouette_engine import SilhouetteResult, analyze_silhouette

QUALITY_LABEL_FA = {
    QualityStatus.Q0_UNUSABLE: "غیرقابل استفاده",
    QualityStatus.Q1_RETAKE_REQUIRED: "نیازمند تکرار عکس",
    QualityStatus.Q2_ACCEPTABLE: "قابل ارزیابی",
    QualityStatus.Q3_PROTOCOL_COMPLIANT: "منطبق با پروتکل",
}

VIEW_LABEL_FA = {
    "front_like": "شبیه نمای روبه‌رو",
    "partially_rotated": "چرخش نسبی بدن",
    "possibly_side_or_rotated": "احتمال نمای جانبی یا چرخش",
    "not_determinable": "قابل تعیین نیست",
}

REASON_LABEL_FA = {
    "resolution_too_low": "وضوح تصویر خیلی پایین است",
    "resolution_below_q2_minimum": "وضوح تصویر کمتر از حد قابل ارزیابی است",
    "resolution_below_protocol_target": "وضوح تصویر کمتر از هدف پروتکل است",
    "severe_blur": "تصویر به‌شدت تار است",
    "blur_retake_required": "تاری تصویر نیازمند عکس مجدد است",
    "underexposed": "نور تصویر کم است",
    "overexposed": "تصویر بیش از حد روشن است",
    "low_contrast": "تضاد تصویر کم است",
    "sharpness_below_protocol_target": "وضوح لبه‌ها کمتر از هدف پروتکل است",
    "contrast_below_protocol_target": "تضاد تصویر کمتر از هدف پروتکل است",
    "head_not_visible": "سر در تصویر مشخص نیست",
    "head_outside_frame": "سر در لبهٔ کادر است",
    "feet_not_visible": "پاها در تصویر دیده نمی‌شوند (عکس تمام‌قد نیست)",
    "feet_touch_frame_edge": "پاها کادر را لمس می‌کنند",
    "body_too_small_in_frame": "بدن در کادر کوچک است",
    "pose_landmarks_unavailable": "نقاط بدن استخراج نشد",
    "pose_backend_unavailable": "موتور استخراج نقاط بدن در دسترس نیست",
    "no_pose_detected": "در تصویر انسانی با نقاط قابل شناسایی پیدا نشد",
    "capture_quality_below_q2_measurement_blocked": "کیفیت عکس اجازهٔ اندازه‌گیری نمی‌دهد",
    "capture_unusable": "کیفیت عکس اجازهٔ تحلیل نمی‌دهد",
    "pose_model_path_not_configured": "مسیر مدل نقاط بدن تنظیم نشده است",
    "pose_model_file_missing": "فایل مدل نقاط بدن روی این سیستم موجود نیست",
    "mediapipe_not_installed": "کتابخانهٔ MediaPipe نصب نیست",
    "mediapipe_solutions_not_available": "پشتیبانی MediaPipe در این نسخه در دسترس نیست",
    "no_pose_backend_available": "هیچ موتور نقاط بدنی در دسترس نیست",
    "landmark_file_missing": "فایل نقاط بدن پیدا نشد",
    "degenerate_geometry": "هندسهٔ نقاط برای محاسبه کافی نیست",
    "invalid_body": "بدنهٔ درخواست معتبر نیست",
}

STATIC_NOT_ASSESSABLE_FA = (
    "انحنای ستون فقرات و وضعیت ساژیتال از یک عکس روبه‌رو قابل ارزیابی نیست.",
    "چرخش و عمق سه‌بعدی بدن از یک عکس دوبعدی قابل اندازه‌گیری نیست.",
    "اختلاف طول واقعی اندام تحتانی و کف پای صاف از این نما قابل تعیین نیست.",
    "هیچ تشخیص بیماری، زاویهٔ رادیولوژیک یا توصیهٔ درمانی در این خروجی وجود ندارد.",
)

STATIC_LIMITATIONS_FA = (
    "نقاط بدن با MediaPipe استخراج می‌شوند و نشانگر آناتومیک دستی‌گذاری‌شده نیستند.",
    "همهٔ مقادیر، پراکسی هندسی دوبعدی در مقیاس تصویر هستند و به واحد فیزیکی کالیبره نشده‌اند.",
    "این خروجی برای بازبینی پژوهشگر یا فیزیوتراپیست آماده شده و مبنای تصمیم درمانی نیست.",
)


def _merge_quality(status: QualityStatus, reasons: list[str], extra: tuple[str, ...]) -> tuple[QualityStatus, list[str]]:
    merged = list(reasons)
    for reason in extra:
        if reason not in merged:
            merged.append(reason)
    if extra and QUALITY_ORDER.index(status) > QUALITY_ORDER.index(QualityStatus.Q1_RETAKE_REQUIRED):
        status = QualityStatus.Q1_RETAKE_REQUIRED
    return status, merged


def analyze_image(
    image_bytes: bytes,
    *,
    pose_backend: Optional[PoseBackend] = None,
    vision_client: Optional[QwenVisionClient] = None,
    use_vision: bool = True,
    use_silhouette: bool = True,
    segmenter=None,
    policy: Optional[dict] = None,
) -> LabReport:
    """Run one complete analysis and always return an explicit report."""
    loaded = load_image(image_bytes)
    sample_sha256 = image_sha256(image_bytes)
    policy = policy or load_policy()
    quality = assess_quality(loaded.image, policy)
    reasons = list(quality.reasons)

    pose_engine = pose_backend or create_pose_engine()
    framing_policy = policy["pose_framing"]
    min_visibility = float(framing_policy["landmark_visibility_min"])

    # One sanitized copy is the only image that reaches pose extraction or the
    # vision model; original bytes (with any EXIF block) never leave this scope.
    clean_bytes = sanitize_image(loaded.image) if quality.status is not QualityStatus.Q0_UNUSABLE else b""

    if quality.status is QualityStatus.Q0_UNUSABLE:
        pose = PoseEstimate(backend=pose_engine.name, status="skipped", reason="capture_unusable")
    else:
        try:
            pose = pose_engine.extract(clean_bytes)
        except Exception as exc:  # a failing backend must never abort the report
            pose = PoseEstimate(
                backend=pose_engine.name,
                status="backend_error",
                reason=f"pose_backend_error:{type(exc).__name__}",
            )

    framing: tuple[str, ...] = ()
    if pose.available:
        framing = framing_reasons(
            pose.landmarks,
            min_visibility=min_visibility,
            head_margin_min=float(framing_policy["head_margin_min"]),
            foot_margin_min=float(framing_policy["foot_margin_min"]),
            body_height_ratio_min=float(framing_policy["body_height_ratio_min"]),
        )
        if framing:
            quality_status, reasons = _merge_quality(quality.status, reasons, framing)
        else:
            quality_status = quality.status
    elif quality.status is not QualityStatus.Q0_UNUSABLE:
        quality_status, reasons = _merge_quality(
            quality.status, reasons, ("pose_backend_unavailable",)
        )
    else:
        quality_status = quality.status

    measurement_allowed = QUALITY_ORDER.index(quality_status) >= QUALITY_ORDER.index(QualityStatus.Q2_ACCEPTABLE)
    measurements = compute_measurements(
        pose.landmarks,
        min_visibility=min_visibility,
        measurement_allowed=measurement_allowed,
    )

    # Silhouette is an independent, display-level view of the body outline. Its
    # numbers are reported separately and never replace landmark geometry.
    silhouette: Optional[SilhouetteResult] = None
    if use_silhouette:
        if quality_status in {QualityStatus.Q2_ACCEPTABLE, QualityStatus.Q3_PROTOCOL_COMPLIANT} and clean_bytes:
            try:
                silhouette, _mask = analyze_silhouette(clean_bytes, segmenter)
            except Exception as exc:  # segmentation must never break a report
                silhouette = SilhouetteResult(
                    status="not_assessable", reason=f"silhouette_error:{type(exc).__name__}"
                )
        else:
            silhouette = SilhouetteResult(status="not_assessable", reason="capture_quality_below_q2")

    observations: list[Observation] = []
    likelihood = view_likelihood(pose.landmarks, min_visibility)
    observations.append(
        Observation(
            source=ObservationSource.GEOMETRY_ENGINE,
            region="general",
            text=f"تخمین نما بر اساس نقاط بدن: {VIEW_LABEL_FA.get(likelihood, likelihood)}",
            confidence="low",
        )
    )
    for measurement in measurements:
        if measurement.is_valid:
            observations.append(
                Observation(
                    source=ObservationSource.GEOMETRY_ENGINE,
                    region="trunk",
                    text=f"{measurement.name_fa}: {measurement.value} {measurement.unit}",
                    confidence="low",
                )
            )
    observations.append(
        Observation(
            source=ObservationSource.PROTOCOL,
            region="general",
            text="پروتکل: تحلیل بر پایهٔ یک عکس تمام‌قد نمای روبه‌رو انجام شده است.",
            confidence=None,
        )
    )
    if reasons:
        observations.append(
            Observation(
                source=ObservationSource.PROTOCOL,
                region="general",
                text="دلایل کیفیت: " + "، ".join(REASON_LABEL_FA.get(reason, reason) for reason in dict.fromkeys(reasons)),
            )
        )

    vision: Optional[VisionOutput] = None
    if use_vision and quality_status is QualityStatus.Q0_UNUSABLE:
        client = vision_client or QwenVisionClient()
        # An unusable capture must not be sent to the vision model at all.
        vision = VisionOutput(model=client.model, image_description="", status="skipped", reason="capture_unusable")
    elif use_vision:
        client = vision_client or QwenVisionClient()
        context_lines = [
            f"وضعیت کیفیت عکس: {quality_status.value}",
            f"تخمین نما: {likelihood}",
            "مقادیر هندسی جداگانه محاسبه شده‌اند و نباید در پاسخ تکرار شوند.",
        ]
        vision = client.analyze(clean_bytes, context_lines)
        observations.extend(vision.observations)

    if quality_status is QualityStatus.Q0_UNUSABLE:
        status = LabStatus.NOT_ASSESSABLE
    elif quality_status is QualityStatus.Q1_RETAKE_REQUIRED:
        status = LabStatus.RETAKE_REQUIRED
    elif vision is not None and vision.status == "ok":
        status = LabStatus.COMPLETED_WITH_VISION
    else:
        status = LabStatus.COMPLETED_GEOMETRY_ONLY

    not_assessable = list(STATIC_NOT_ASSESSABLE_FA)
    for measurement in measurements:
        if not measurement.is_valid:
            label = REASON_LABEL_FA.get(measurement.reason or "", measurement.reason or "نامشخص")
            not_assessable.append(f"{measurement.name_fa}: ارزیابی نشد ({label}).")
    if not pose.available:
        not_assessable.append(
            "اندازه‌گیری هندسی انجام نشد: " + REASON_LABEL_FA.get(pose.reason or "", pose.reason or "دلیل نامشخص") + "."
        )

    limitations = list(STATIC_LIMITATIONS_FA)
    if vision is not None and vision.limits:
        limitations.extend(vision.limits)
    if vision is not None and vision.status != "ok":
        limitations.append(f"تحلیل مدل بینایی انجام نشد ({vision.reason}).")

    provenance = {
        "lab_version": LAB_VERSION,
        "quality_policy_version": str(quality.details.get("policy_version", "unknown")),
        "pose_backend": pose.backend,
        "pose_status": pose.status,
        "vision_model": vision.model if vision else "not_requested",
        "vision_status": vision.status if vision else "not_requested",
        "vision_prompt_version": PROMPT_VERSION,
        "measurement_source": "geometry_engine_only",
        "image_sha256": sample_sha256,
        "image_transmitted_to_model": "sanitized_jpeg" if (use_vision and clean_bytes) else "none",
        "silhouette_backend": silhouette.backend if silhouette else "disabled",
        "silhouette_status": silhouette.status if silhouette else "disabled",
    }

    return LabReport(
        status=status,
        quality=type(quality)(
            status=quality_status,
            width=quality.width,
            height=quality.height,
            sharpness=quality.sharpness,
            brightness=quality.brightness,
            contrast=quality.contrast,
            reasons=tuple(dict.fromkeys(reasons)),
            details=dict(quality.details, view_likelihood=likelihood),
        ),
        measurements=measurements,
        observations=tuple(observations),
        not_assessable=tuple(not_assessable),
        limitations=tuple(dict.fromkeys(limitations)),
        provenance=provenance,
        vision=vision,
        pose=pose,
        silhouette=silhouette,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        version=LAB_VERSION,
        image_meta={
            "width": loaded.width,
            "height": loaded.height,
            "format": loaded.image_format.lower(),
            "exif_orientation_applied": loaded.exif_orientation_applied,
            "sha256": sample_sha256,
            "stored": False,
        },
    )


__all__ = ["analyze_image", "ImageRejected", "QUALITY_LABEL_FA", "REASON_LABEL_FA", "VIEW_LABEL_FA", "LAB_NOTICE_FA"]
