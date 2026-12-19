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
    OBSERVED_VISIBILITY_MIN,
    QUALITY_ORDER,
    LabReport,
    LabStatus,
    Observation,
    ObservationSource,
    PoseEstimate,
    QualityStatus,
    StageQuality,
    VisionOutput,
)
from posture_ai.lab.geometry_engine import (
    compute_measurements,
    framing_reasons,
    geometry_observation_states,
    view_likelihood,
)
from posture_ai.lab.image_service import (
    ImageRejected,
    assess_quality,
    image_sha256,
    load_image,
    load_policy,
    sanitize_image,
)
from posture_ai.lab.pose_engine import PoseBackend, create_pose_engine
from posture_ai.lab.qwen_local import create_vision_client
from posture_ai.lab.qwen_service import PROMPT_VERSION
from posture_ai.lab.silhouette_engine import (
    SEGMENTATION_BACKENDS,
    SilhouetteResult,
    analyze_silhouette,
    select_segmenter,
)

QUALITY_LABEL_FA = {
    QualityStatus.Q0_UNUSABLE: "غیرقابل استفاده",
    QualityStatus.Q1_RETAKE_REQUIRED: "نیازمند تکرار عکس",
    QualityStatus.Q2_ACCEPTABLE: "قابل ارزیابی",
    QualityStatus.Q3_PROTOCOL_COMPLIANT: "منطبق با پروتکل",
}

#: Units are always shown to a Persian reader in Persian.
UNIT_LABEL_FA = {
    "degrees": "درجه",
    "ratio": "نسبت",
    "millimetres": "میلی‌متر",
    "millimeters": "میلی‌متر",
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
    "landmark_missing": "نقطهٔ موردنیاز در خروجی مدل وجود ندارد",
    "landmark_estimated_not_observed": (
        "نقطهٔ موردنیاز فقط تخمین مدل است، نه مشاهدهٔ مطمئن؛ احتمال پوشیدگی با لباس گشاد، مانتو یا پالتو"
    ),
    "invalid_body": "بدنهٔ درخواست معتبر نیست",
}

STATIC_NOT_ASSESSABLE_FA = (
    "انحنای ستون فقرات و وضعیت ساژیتال از یک عکس روبه‌رو قابل ارزیابی نیست.",
    "چرخش و عمق سه‌بعدی بدن از یک عکس دوبعدی قابل اندازه‌گیری نیست.",
    "اختلاف طول واقعی اندام تحتانی و کف پای صاف از این نما قابل تعیین نیست.",
    "هیچ تشخیص بیماری، زاویهٔ رادیولوژیک یا توصیهٔ درمانی در این خروجی وجود ندارد.",
)

STATIC_LIMITATIONS_FA = (
    "نقاط بدن به‌صورت خودکار از تصویر استخراج می‌شوند و نشانگر آناتومیک دستی‌گذاری‌شده نیستند.",
    "همهٔ مقادیر، پراکسی هندسی دوبعدی در مقیاس تصویر هستند و به واحد فیزیکی کالیبره نشده‌اند.",
    "این خروجی برای بازبینی پژوهشگر یا فیزیوتراپیست آماده شده و مبنای تصمیم درمانی نیست.",
)


OCCLUSION_NOTE_FA = (
    "لباس معمولی مشکلی برای تحلیل ایجاد نمی‌کند و لباس ورزشی یا چسبان اجباری نیست. "
    "اگر لباس گشاد، مانتو، پالتو یا پوشیدگی اندام باعث شود نقطه‌ای از بدن دیده نشود، "
    "همان نقطه «تخمینی» علامت می‌خورد و شاخص‌های وابسته به آن «ارزیابی نشد» اعلام می‌شوند؛ "
    "هیچ نقطه یا هندسه‌ای برای بهتر شدن نتیجه ساخته نمی‌شود."
)


def _occlusion_block(landmarks, *, observed_min: float = OBSERVED_VISIBILITY_MIN) -> dict:
    """Backwards-compatible private name."""
    return occlusion_block(landmarks, observed_min=observed_min)


def _reason_label(reason: Optional[str]) -> str:
    """Label a reason that may carry a ``:``-separated landmark list."""
    if not reason:
        return "نامشخص"
    code, _, detail = reason.partition(":")
    label = REASON_LABEL_FA.get(code, code)
    return f"{label} ({detail})" if detail else label


def occlusion_block(landmarks, *, observed_min: float = OBSERVED_VISIBILITY_MIN) -> dict:
    """Record which landmarks were observed, estimated or missing.

    ``estimated`` is the honest name for a coordinate the model produced without
    confidently seeing the point — the normal outcome of a loose garment, a coat,
    a manteau or a headscarf. It is reported, never repaired.
    """
    states = geometry_observation_states(landmarks, observed_min=observed_min)
    observed = [name for name, state in states.items() if state == "observed"]
    estimated = [name for name, state in states.items() if state == "estimated"]
    missing = [name for name, state in states.items() if state == "missing"]
    suspected = bool(estimated or missing)
    return {
        "policy": "measurements_require_observed_landmarks",
        "observed_visibility_min": observed_min,
        "observed": observed,
        "estimated": estimated,
        "missing": missing,
        "clothing_occlusion_suspected": suspected,
        "note_fa": OCCLUSION_NOTE_FA,
    }


def _merge_quality(status: QualityStatus, reasons: list[str], extra: tuple[str, ...]) -> tuple[QualityStatus, list[str]]:
    merged = list(reasons)
    for reason in extra:
        if reason not in merged:
            merged.append(reason)
    if extra and QUALITY_ORDER.index(status) > QUALITY_ORDER.index(QualityStatus.Q1_RETAKE_REQUIRED):
        status = QualityStatus.Q1_RETAKE_REQUIRED
    return status, merged


POSE_KEY_LANDMARKS = (
    "nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)


def _confidence_from_score(score: Optional[float]) -> Optional[str]:
    if score is None:
        return None
    if score >= 0.85:
        return "high"
    if score >= 0.6:
        return "medium"
    return "low"


def _pose_stage(pose: PoseEstimate) -> StageQuality:
    """Landmark coverage of the eleven landmarks the front-view metrics depend on."""
    if not pose.available:
        return StageQuality(
            stage="pose",
            status="blocked" if pose.status in {"unavailable", "no_pose_detected", "backend_error"} else "skipped",
            reasons=(pose.reason or pose.status,),
            details={"backend": pose.backend},
        )
    landmarks = pose.landmarks
    visibilities = [landmarks.get(name).visibility for name in POSE_KEY_LANDMARKS if landmarks.get(name) is not None]
    if not visibilities:
        return StageQuality(stage="pose", status="blocked", reasons=("no_key_landmarks",), details={"backend": pose.backend})
    coverage = sum(visibilities) / len(visibilities)
    minimum = min(visibilities)
    above_threshold = sum(1 for value in visibilities if value >= 0.6)
    reasons: list[str] = []
    status = "ok"
    if minimum < 0.6:
        status = "degraded"
        reasons.append("some_key_landmarks_below_visibility_threshold")
    return StageQuality(
        stage="pose",
        status=status,
        confidence=_confidence_from_score(coverage),
        score=round(coverage, 3),
        reasons=tuple(reasons),
        details={
            "backend": pose.backend,
            "mean_visibility": round(coverage, 3),
            "min_visibility": round(minimum, 3),
            "landmarks_above_0_6": f"{above_threshold}/{len(visibilities)}",
        },
    )


def _stage_quality(
    *,
    quality_status: QualityStatus,
    quality,
    pose: PoseEstimate,
    measurements,
    silhouette: Optional[SilhouetteResult],
    vision: Optional[VisionOutput],
    vision_gate: QualityStatus,
) -> tuple[StageQuality, ...]:
    """One honest confidence row per pipeline stage."""
    image_status = {
        QualityStatus.Q3_PROTOCOL_COMPLIANT: "ok",
        QualityStatus.Q2_ACCEPTABLE: "degraded",
        QualityStatus.Q1_RETAKE_REQUIRED: "blocked",
        QualityStatus.Q0_UNUSABLE: "blocked",
    }[quality_status]
    image_score = min(1.0, max(0.0, (quality.sharpness / 12.0 + quality.contrast / 45.0 + min(quality.brightness, 255 - quality.brightness) / 80.0) / 3.0))

    valid = sum(1 for item in measurements if item.is_valid)
    geometry_score = valid / len(measurements) if measurements else 0.0
    geometry = StageQuality(
        stage="geometry",
        status="ok" if valid == len(measurements) else ("blocked" if valid == 0 else "degraded"),
        confidence=_confidence_from_score(geometry_score),
        score=round(geometry_score, 3),
        reasons=tuple(item.reason or "" for item in measurements if not item.is_valid)[:4],
        details={"valid": valid, "total": len(measurements)},
    )

    if silhouette is None:
        silhouette_stage = StageQuality(stage="silhouette", status="skipped", reasons=("disabled",))
    elif silhouette.available:
        symmetry = silhouette.symmetry_score or 0.0
        silhouette_stage = StageQuality(
            stage="silhouette",
            status="ok" if symmetry >= 0.9 else "degraded",
            confidence=_confidence_from_score(symmetry),
            score=round(symmetry, 3),
            details={
                "backend": silhouette.backend,
                "coverage": silhouette.coverage,
                "bbox_fill": silhouette.fill_ratio,
            },
        )
    else:
        silhouette_stage = StageQuality(
            stage="silhouette",
            status="blocked",
            reasons=(silhouette.reason or "not_assessable",),
            details={"backend": silhouette.backend},
        )

    if vision is None:
        vision_stage = StageQuality(stage="vision", status="skipped", reasons=("not_requested",))
    elif vision.status == "ok":
        vision_stage = StageQuality(
            stage="vision",
            status="degraded" if vision.rejected_claims else "ok",
            confidence="medium" if vision.observations else "low",
            score=round(len(vision.observations) / 6.0, 3),
            reasons=vision.rejected_claims,
            details={
                "model": vision.model,
                "observations": len(vision.observations),
                "rejected_claims": len(vision.rejected_claims),
            },
        )
    else:
        # Vision never blocks the geometric pipeline, so it must never be reported
        # as "blocked" («متوقف شد»). A missing model is "skipped" (nothing ran); a
        # model that answered unusably is "degraded" (it ran, its text was refused).
        if vision.status in {"skipped", "unavailable", "not_requested"}:
            stage_status = "skipped"
        elif vision.status in {"invalid_response", "rejected"}:
            stage_status = "degraded"
        else:
            stage_status = "degraded"
        vision_stage = StageQuality(
            stage="vision",
            status=stage_status,
            reasons=(vision.reason or vision.status,),
            details={"model": vision.model, "gate": vision_gate.value, "vision_status": vision.status},
        )

    image = StageQuality(
        stage="image",
        status=image_status,
        confidence=_confidence_from_score(image_score),
        score=round(image_score, 3),
        reasons=quality.reasons,
        details={
            "quality": quality_status.value,
            "sharpness": quality.sharpness,
            "brightness": quality.brightness,
            "contrast": quality.contrast,
        },
    )
    return (image, _pose_stage(pose), geometry, silhouette_stage, vision_stage)


def analyze_image(
    image_bytes: bytes,
    *,
    pose_backend: Optional[PoseBackend] = None,
    vision_client: Optional[object] = None,
    use_vision: bool = True,
    use_silhouette: bool = True,
    segmentation_backend: Optional[str] = None,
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
    observed_min = float(framing_policy.get("observed_visibility_min", OBSERVED_VISIBILITY_MIN))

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
        observed_min=observed_min,
        measurement_allowed=measurement_allowed,
    )
    occlusion = _occlusion_block(pose.landmarks, observed_min=observed_min)

    # Silhouette is an independent, display-level view of the body outline. Its
    # numbers are reported separately and never replace landmark geometry.
    silhouette: Optional[SilhouetteResult] = None
    silhouette_mask = None
    if use_silhouette:
        if quality_status in {QualityStatus.Q2_ACCEPTABLE, QualityStatus.Q3_PROTOCOL_COMPLIANT} and clean_bytes:
            chosen_segmenter = segmenter
            segmentation_policy = policy.get("segmentation", {})
            backend_name = segmentation_backend or str(
                segmentation_policy.get("fallback_backend")
                or segmentation_policy.get("backend")
                or "mediapipe_selfie_segmentation"
            )
            if backend_name not in SEGMENTATION_BACKENDS:
                raise ValueError(f"unknown segmentation backend: {backend_name}")
            if chosen_segmenter is None:
                chosen_segmenter = select_segmenter(backend_name, pose.landmarks)
            try:
                silhouette, silhouette_mask = analyze_silhouette(clean_bytes, chosen_segmenter)
            except Exception as exc:  # segmentation must never break a report
                silhouette_mask = None
                silhouette = SilhouetteResult(
                    status="not_assessable", reason=f"silhouette_error:{type(exc).__name__}"
                )
        else:
            silhouette_mask = None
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
                    text=f"{measurement.name_fa}: " f"{measurement.value} {UNIT_LABEL_FA.get(measurement.unit, measurement.unit)}",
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

    vision_gate = str(policy.get("vision_gate", {}).get("min_quality", "q2_acceptable"))
    gate_level = QualityStatus(vision_gate) if vision_gate in {item.value for item in QualityStatus} else QualityStatus.Q2_ACCEPTABLE
    vision_allowed = QUALITY_ORDER.index(quality_status) >= QUALITY_ORDER.index(gate_level)

    vision: Optional[VisionOutput] = None
    if use_vision and quality_status is QualityStatus.Q0_UNUSABLE:
        client = vision_client or create_vision_client()
        # An unusable capture must not be sent to the vision model at all.
        vision = VisionOutput(model=client.model, image_description="", status="skipped", reason="capture_unusable")
    elif use_vision and not vision_allowed:
        client = vision_client or create_vision_client()
        # A retake-required capture is not interpreted either: fix the photo first.
        vision = VisionOutput(
            model=client.model, image_description="", status="skipped", reason="retake_required_before_vision"
        )
    elif use_vision:
        client = vision_client or create_vision_client()
        context_lines = [
            f"وضعیت کیفیت عکس: {quality_status.value}",
            f"تخمین نما: {likelihood}",
            "مقادیر هندسی جداگانه محاسبه شده‌اند و نباید در پاسخ تکرار شوند.",
        ]
        try:
            vision = client.analyze(clean_bytes, context_lines)
        except Exception as exc:  # a broken backend must not fail the whole capture
            vision = VisionOutput(
                model=getattr(client, "model", ""),
                image_description="",
                status="unavailable",
                reason=f"vision_call_failed:{type(exc).__name__}",
            )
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
            not_assessable.append(
                f"{measurement.name_fa}: ارزیابی نشد ({_reason_label(measurement.reason)})."
            )
    if occlusion["clothing_occlusion_suspected"]:
        parts = []
        if occlusion["estimated"]:
            parts.append("تخمینی: " + "، ".join(occlusion["estimated"]))
        if occlusion["missing"]:
            parts.append("موجود نیست: " + "، ".join(occlusion["missing"]))
        not_assessable.append(
            "پوشیدگی لباس یا اندام: " + "؛ ".join(parts) +
            ". شاخص‌های وابسته به این نقاط ارزیابی نشدند و نقطه‌ای جایگزین نشد."
        )
    if not pose.available:
        not_assessable.append(
            "اندازه‌گیری هندسی انجام نشد: " + REASON_LABEL_FA.get(pose.reason or "", pose.reason or "دلیل نامشخص") + "."
        )

    limitations = list(STATIC_LIMITATIONS_FA)
    limitations.append(OCCLUSION_NOTE_FA)
    if vision is not None and vision.limits:
        limitations.extend(vision.limits)
    if vision is not None and vision.status != "ok":
        code = str(vision.reason or "").split(":")[0]
        label_fa = {
            "ollama_unreachable": "سرویس مدل بینایی در دسترس نیست",
            "ollama_has_no_models": "مدل بینایی روی این سیستم نصب نشده است",
            "model_not_found": "مدل بینایی خواسته‌شده نصب نیست",
        }.get(code, "دلیل فنی ثبت شد")
        limitations.append(f"تحلیل مدل بینایی انجام نشد؛ {label_fa}.")

    stage_quality = _stage_quality(
        quality_status=quality_status,
        quality=quality,
        pose=pose,
        measurements=measurements,
        silhouette=silhouette,
        vision=vision,
        vision_gate=gate_level,
    )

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
        "vision_gate": gate_level.value,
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
        silhouette_mask=silhouette_mask,
        stage_quality=stage_quality,
        occlusion=occlusion,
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
