/* Ported from src/posture_ai/lab/multiview/engine.py and the relevant parts of
 * src/posture_ai/lab/assessment_engine.py.
 *
 * Per-view analysis: one image's *already decoded* result in, one honest
 * `ViewReport` out. The Android app performs the decoding and pose extraction;
 * this function is the deterministic stage that decides whether a number is
 * allowed to exist, in exactly the Python order:
 *
 *   1. quality gate — below `q2` nothing reaches geometry;
 *   2. pose — no landmarks means no numbers;
 *   3. observed-landmark count — too few observed points is a processing failure;
 *   4. framing — feet, head and body size must be usable;
 *   5. view check — a side picture in the front slot is refused, not silently used;
 *   6. geometry for that view only (F/L, B, or S metrics).
 */
package ir.postureai.core

/** The note shown wherever a garment may hide a landmark. */
const val OCCLUSION_NOTE_FA: String =
    "لباس معمولی مشکلی برای تحلیل ایجاد نمی‌کند و لباس ورزشی یا چسبان اجباری نیست. " +
        "اگر لباس گشاد، مانتو، پالتو یا پوشیدگی اندام باعث شود نقطه‌ای از بدن دیده نشود، " +
        "همان نقطه «تخمینی» علامت می‌خورد و شاخص‌های وابسته به آن «ارزیابی نشد» اعلام می‌شوند؛ " +
        "هیچ نقطه یا هندسه‌ای برای بهتر شدن نتیجه ساخته نمی‌شود."

/** How a requested view relates to the heuristic estimate. */
val VIEW_CHECK_TOLERANCE: Map<ViewName, Set<String>> = mapOf(
    ViewName.FRONT to setOf("front", "unknown"),
    ViewName.BACK to setOf("back", "unknown"),
    ViewName.SIDE to setOf("side", "unknown"),
)

/**
 * Record which landmarks were observed, estimated or missing.
 *
 * `estimated` is the honest name for a coordinate the model produced without
 * confidently seeing the point — the normal outcome of a loose garment, a coat,
 * a manteau or a headscarf. It is reported, never repaired.
 */
fun occlusionBlock(
    landmarks: LandmarkSet?,
    observedMin: Double = OBSERVED_VISIBILITY_MIN,
): Map<String, Any?> {
    val states = geometryObservationStates(landmarks, observedMin)
    val observed = states.filterValues { it == "observed" }.keys.toList()
    val estimated = states.filterValues { it == "estimated" }.keys.toList()
    val missing = states.filterValues { it == "missing" }.keys.toList()
    return linkedMapOf(
        "policy" to "measurements_require_observed_landmarks",
        "observed_visibility_min" to observedMin,
        "observed" to observed,
        "estimated" to estimated,
        "missing" to missing,
        "clothing_occlusion_suspected" to (estimated.isNotEmpty() || missing.isNotEmpty()),
        "note_fa" to OCCLUSION_NOTE_FA,
    )
}

private fun measurementsFor(
    view: ViewName,
    landmarks: LandmarkSet?,
    allowed: Boolean,
    reason: String,
    settings: FramingSettings,
): List<Measurement> {
    val compute: (LandmarkSet?, Double, Double, Boolean, String) -> List<Measurement> = when (view) {
        ViewName.FRONT -> { l, mv, om, ok, br -> computeMeasurements(l, mv, om, ok, br) }
        ViewName.BACK -> { l, mv, om, ok, br -> computeBackviewMeasurements(l, mv, om, ok, br) }
        ViewName.SIDE -> { l, mv, om, ok, br -> computeSideviewMeasurements(l, mv, om, ok, br) }
    }
    return compute(
        landmarks,
        settings.minVisibility,
        settings.observedMin,
        allowed,
        reason,
    )
}

private fun report(
    view: ViewName,
    state: CaptureState,
    quality: ImageQuality? = null,
    pose: PoseEstimate? = null,
    measurements: List<Measurement> = emptyList(),
    occlusion: Map<String, Any?>? = null,
    codes: List<String> = emptyList(),
    limitations: List<String> = emptyList(),
): ViewReport = ViewReport(
    view = view,
    state = state,
    quality = quality,
    pose = pose,
    measurements = measurements,
    occlusion = occlusion ?: emptyMap(),
    messagesFa = CaptureMessages.messagesFor(codes),
    limitations = limitations,
)

/**
 * Analyse one decoded capture for one view. Never throws for a bad photo: every
 * failure becomes a state, a Persian message and blocked metrics.
 *
 * `quality` is computed by the caller from the decoded pixels (the same three
 * statistics the Python quality stage uses), so this function stays pure and
 * exactly comparable with `analyze_view` in Python.
 */
fun analyzeView(
    view: ViewName,
    quality: ImageQuality?,
    landmarks: LandmarkSet?,
    pose: PoseEstimate? = null,
    poseUnavailableReason: String? = null,
    settings: FramingSettings = FramingSettings(),
    decodeFailed: Boolean = false,
): ViewReport {
    if (decodeFailed) {
        return report(
            view, CaptureState.PROCESSING_FAILED,
            measurements = measurementsFor(
                view, null, false, "capture_quality_below_q2_measurement_blocked", settings,
            ),
            codes = listOf("image_unreadable"),
        )
    }

    val effectiveQuality = quality
        ?: return report(
            view, CaptureState.PROCESSING_FAILED,
            measurements = measurementsFor(
                view, null, false, "capture_quality_below_q2_measurement_blocked", settings,
            ),
            codes = listOf("image_unreadable"),
        )

    if (qualityBlocksMeasurement(effectiveQuality)) {
        return report(
            view, CaptureState.NEEDS_RETAKE,
            quality = effectiveQuality,
            measurements = measurementsFor(
                view, null, false, "capture_quality_below_q2_measurement_blocked", settings,
            ),
            codes = effectiveQuality.reasons.ifEmpty { listOf("capture_quality_below_q2_measurement_blocked") },
        )
    }

    if (landmarks == null) {
        // Mirrors Python: whatever the backend reported travels into the report.
        val effectiveReason = poseUnavailableReason ?: "pose_landmarks_unavailable"
        return report(
            view, CaptureState.PROCESSING_FAILED,
            quality = effectiveQuality,
            pose = pose,
            measurements = measurementsFor(view, null, false, "pose_landmarks_unavailable", settings),
            codes = listOf(effectiveReason),
            limitations = listOf("بدون نقاط بدن هیچ شاخص هندسی محاسبه نمی‌شود."),
        )
    }

    val observed = FRONT_VIEW_LANDMARKS.count { name ->
        landmarks.get(name)?.isObserved(settings.observedMin) == true
    }
    if (observed < FRONT_VIEW_LANDMARKS.size / 2) {
        return report(
            view, CaptureState.PROCESSING_FAILED,
            quality = effectiveQuality,
            pose = pose,
            measurements = measurementsFor(view, landmarks, false, "pose_landmarks_unavailable", settings),
            occlusion = occlusionBlock(landmarks, settings.observedMin),
            codes = listOf("pose_landmarks_unavailable"),
            limitations = listOf(
                "تنها $observed نقطه از ۱۱ نقطه با اطمینان دیده شد؛ محاسبهٔ هندسی انجام نشد.",
            ),
        )
    }

    val framing = framingReasons(
        landmarks,
        minVisibility = settings.minVisibility,
        headMarginMin = settings.headMarginMin,
        footMarginMin = settings.footMarginMin,
        bodyHeightRatioMin = settings.bodyHeightRatioMin,
    )
    if (framing.isNotEmpty()) {
        return report(
            view, CaptureState.NEEDS_RETAKE,
            quality = effectiveQuality,
            pose = pose,
            measurements = measurementsFor(view, landmarks, false, "capture_framing_failed", settings),
            occlusion = occlusionBlock(landmarks, settings.observedMin),
            codes = framing,
            limitations = listOf("کادر یا کامل‌بودن بدن اجازهٔ محاسبهٔ هندسی نداد."),
        )
    }

    val (guess, evidence) = estimateView(landmarks, settings.minVisibility)
    if (guess !in VIEW_CHECK_TOLERANCE.getValue(view)) {
        return report(
            view, CaptureState.NEEDS_RETAKE,
            quality = effectiveQuality,
            pose = pose,
            measurements = measurementsFor(view, landmarks, false, "view_mismatch", settings),
            occlusion = occlusionBlock(landmarks, settings.observedMin),
            codes = listOf("view_mismatch"),
            limitations = listOf(
                "تشخیص نما تقریبی است؛ شاهدها: ${evidence.joinToString(", ")}.",
                "شاخص‌های هندسی با نمای نادرست گزارش نمی‌شوند.",
            ),
        )
    }

    val measurements = measurementsFor(
        view, landmarks, true, "capture_quality_below_q2_measurement_blocked", settings,
    )
    val blockedCodes = measurements.filter { !it.isValid }.mapNotNull { it.reason }
    return report(
        view, CaptureState.ACCEPTED,
        quality = effectiveQuality,
        pose = pose,
        measurements = measurements,
        occlusion = occlusionBlock(landmarks, settings.observedMin),
        codes = blockedCodes,
        limitations = measurements.flatMap { it.limitations }.distinct(),
    )
}
