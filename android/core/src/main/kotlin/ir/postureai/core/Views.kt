/* Ported from src/posture_ai/lab/multiview/views.py (contracts) and
 * src/posture_ai/lab/multiview/messages.py.
 *
 * The messages here are the only text a user reads. Internal reason codes
 * (`feet_not_visible`, `landmark_estimated_not_observed`, ...) never reach the
 * screen: they are mapped to one sentence saying what is wrong and what to do.
 */
package ir.postureai.core

/** The three standard captures. No other view is accepted. */
enum class ViewName(val wire: String) {
    FRONT("front"),
    SIDE("side"),
    BACK("back");

    val labelFa: String
        get() = when (this) {
            FRONT -> "نمای روبه‌رو"
            SIDE -> "نمای جانبی"
            BACK -> "نمای پشت"
        }

    val reportLabelFa: String
        get() = when (this) {
            FRONT -> "نمای جلو"
            SIDE -> "نمای جانبی"
            BACK -> "نمای پشت"
        }

    /** Order used in reports: front → side → back. */
    companion object {
        val reportOrder: List<ViewName> = listOf(FRONT, SIDE, BACK)

        fun fromWire(value: String): ViewName? = entries.firstOrNull { it.wire == value }
    }
}

/** State of one image, independent of the other two. */
enum class CaptureState(val wire: String) {
    NOT_UPLOADED("NOT_UPLOADED"),
    UPLOADED("UPLOADED"),
    QUALITY_CHECKING("QUALITY_CHECKING"),
    ACCEPTED("ACCEPTED"),
    NEEDS_RETAKE("NEEDS_RETAKE"),
    PROCESSING_FAILED("PROCESSING_FAILED");

    val labelFa: String
        get() = when (this) {
            NOT_UPLOADED -> "تصویری بارگذاری نشده"
            UPLOADED -> "بارگذاری شد"
            QUALITY_CHECKING -> "در حال بررسی کیفیت"
            ACCEPTED -> "مناسب"
            NEEDS_RETAKE -> "نیازمند اصلاح"
            PROCESSING_FAILED -> "پردازش ناموفق"
        }

    val isTerminal: Boolean get() = this in TERMINAL_CAPTURE_STATES

    companion object {
        fun fromWire(value: String): CaptureState = entries.first { it.wire == value }
    }
}

val TERMINAL_CAPTURE_STATES: List<CaptureState> = listOf(
    CaptureState.ACCEPTED,
    CaptureState.NEEDS_RETAKE,
    CaptureState.PROCESSING_FAILED,
)

/** Reportable outcome of one metric in a multi-view report. */
enum class MetricStatus(val wire: String) {
    EVALUATED("EVALUATED"),
    NOT_EVALUABLE("NOT_EVALUABLE"),
    LOW_CONFIDENCE("LOW_CONFIDENCE"),
    INSUFFICIENT_VISIBILITY("INSUFFICIENT_VISIBILITY"),
    UNSUPPORTED_VIEW("UNSUPPORTED_VIEW"),
    PROCESSING_FAILED("PROCESSING_FAILED");

    val labelFa: String
        get() = when (this) {
            EVALUATED -> "ارزیابی شد"
            NOT_EVALUABLE -> "قابل ارزیابی نیست"
            LOW_CONFIDENCE -> "اطمینان پایین"
            INSUFFICIENT_VISIBILITY -> "دیده‌شدن ناکافی نقاط"
            UNSUPPORTED_VIEW -> "نمای لازم موجود نیست"
            PROCESSING_FAILED -> "پردازش ناموفق"
        }

    /** Labels used by the printed report (mirrors report.py STATUS_LABEL_FA). */
    val reportLabelFa: String
        get() = when (this) {
            EVALUATED -> "ارزیابی شد"
            NOT_EVALUABLE -> "قابل ارزیابی نیست"
            LOW_CONFIDENCE -> "اطمینان پایین"
            INSUFFICIENT_VISIBILITY -> "نقاط کافی دیده نشد"
            UNSUPPORTED_VIEW -> "نمای لازم موجود نیست"
            PROCESSING_FAILED -> "پردازش ناموفق"
        }

    companion object {
        fun fromWire(value: String): MetricStatus = entries.first { it.wire == value }
    }
}

/**
 * Reason code (from `requireLandmarks` and the quality gate) -> metric status.
 * Codes carry a suffix (`landmark_missing:left_hip`), so matching is by prefix.
 */
private val REASON_STATUS: List<Pair<String, MetricStatus>> = listOf(
    "landmark_estimated_not_observed" to MetricStatus.INSUFFICIENT_VISIBILITY,
    "landmark_visibility_below_threshold" to MetricStatus.INSUFFICIENT_VISIBILITY,
    "landmark_missing" to MetricStatus.INSUFFICIENT_VISIBILITY,
    "landmark_out_of_frame" to MetricStatus.NOT_EVALUABLE,
    "pose_landmarks_unavailable" to MetricStatus.PROCESSING_FAILED,
    "degenerate_geometry" to MetricStatus.PROCESSING_FAILED,
    "capture_quality_below_q2_measurement_blocked" to MetricStatus.NOT_EVALUABLE,
    "capture_framing_failed" to MetricStatus.NOT_EVALUABLE,
    "view_mismatch" to MetricStatus.UNSUPPORTED_VIEW,
    "image_unreadable" to MetricStatus.PROCESSING_FAILED,
    "pose_model_file_missing" to MetricStatus.PROCESSING_FAILED,
)

/**
 * Classify one geometry-engine result without inventing anything. A valid
 * measurement is `EVALUATED`; a blocked one keeps its reason and is mapped by
 * prefix. An unknown reason is `NOT_EVALUABLE` — the conservative choice.
 */
fun metricStatusFor(measurement: Measurement): MetricStatus {
    if (measurement.isValid) return MetricStatus.EVALUATED
    val reason = measurement.reason ?: ""
    for ((prefix, status) in REASON_STATUS) {
        if (reason.startsWith(prefix)) return status
    }
    return MetricStatus.NOT_EVALUABLE
}

/** Everything one view produced, including what the user is told. */
data class ViewReport(
    val view: ViewName,
    val state: CaptureState,
    val quality: ImageQuality? = null,
    val pose: PoseEstimate? = null,
    val measurements: List<Measurement> = emptyList(),
    val occlusion: Map<String, Any?> = emptyMap(),
    val messagesFa: List<String> = emptyList(),
    val limitations: List<String> = emptyList(),
) {
    val accepted: Boolean get() = state == CaptureState.ACCEPTED

    val metricsById: Map<String, Measurement>
        get() = measurements.associateBy { it.measurementId }

    val evaluatedIds: List<String>
        get() = measurements.filter { it.isValid }.map { it.measurementId }

    val blockedIds: List<String>
        get() = measurements.filterNot { it.isValid }.map { it.measurementId }

    val statusById: Map<String, MetricStatus>
        get() = measurements.associate { it.measurementId to metricStatusFor(it) }
}

/** Persian messages for capture problems. */
object CaptureMessages {
    val MESSAGE_FA: Map<String, String> = linkedMapOf(
        // framing
        "feet_not_visible" to "پاها در تصویر کامل نیستند. لطفاً تصویر را طوری بگیرید که تمام بدن از سر تا پا در کادر باشد.",
        "feet_touch_frame_edge" to "پاها لبهٔ کادر را لمس می‌کنند. کمی عقب‌تر بروید تا فاصلهٔ کافی زیر پاها بماند.",
        "head_not_visible" to "سر در تصویر مشخص نیست. دوربین را کمی بالاتر بگیرید و دوباره عکس بگیرید.",
        "head_outside_frame" to "سر کامل در کادر نیست. ارتفاع دوربین را تنظیم کنید و دوباره عکس بگیرید.",
        "body_too_small_in_frame" to "بدن نسبت به کادر کوچک است. کمی به دوربین نزدیک‌تر شوید.",
        // pose
        "pose_landmarks_unavailable" to "نقاط کلیدی بدن با اطمینان کافی استخراج نشدند. لطفاً تصویر واضح‌تری تهیه کنید.",
        "pose_model_file_missing" to "موتور تشخیص نقاط بدن روی این سیستم آماده نیست؛ تحلیل هندسی انجام نمی‌شود.",
        "pose_backend_unavailable" to "موتور تشخیص نقاط بدن روی این سیستم آماده نیست؛ تحلیل هندسی انجام نمی‌شود.",
        // image quality
        "resolution_too_low" to "وضوح تصویر برای تحلیل کافی نیست. با دوربین اصلی و کیفیت بالاتر عکس بگیرید.",
        "resolution_below_q2_minimum" to "وضوح تصویر کمتر از حد لازم است. با دوربین اصلی و کیفیت بالاتر عکس بگیرید.",
        "severe_blur" to "تصویر به‌شدت تار است. دوربین را ثابت نگه دارید و دوباره عکس بگیرید.",
        "blur_retake_required" to "تصویر تار است. دوربین را ثابت نگه دارید و دوباره عکس بگیرید.",
        "underexposed" to "نور تصویر کم است. به سمت نور بایستید یا چراغ را روشن کنید.",
        "overexposed" to "تصویر بیش از حد روشن است. از نور مستقیم فاصله بگیرید.",
        "low_contrast" to "تضاد تصویر کم است؛ بدن و پس‌زمینه از هم جدا نیستند. پس‌زمینهٔ ساده‌تر انتخاب کنید.",
        // view
        "view_mismatch" to "این تصویر شبیه نمای خواسته‌شده نیست. برای هر مرحله تصویر همان نما را بفرستید.",
        // clothing / occlusion
        "landmark_estimated_not_observed" to "بخشی از نقاط بدن پوشیده شده است؛ شاخص‌های وابسته به آن ارزیابی نمی‌شوند.",
        "capture_framing_failed" to "کادر تصویر کامل نیست؛ برای محاسبهٔ هندسی باید کل بدن در کادر باشد.",
        "capture_quality_below_q2_measurement_blocked" to "کیفیت تصویر برای محاسبهٔ هندسی کافی نیست.",
        // image decoding
        "image_unreadable" to "فایل تصویر خوانده نشد. لطفاً عکس را دوباره و در قالب JPG یا PNG بارگذاری کنید.",
        // Android-specific (new reason codes; documented in ARCHITECTURE_FA.md)
        "camera_permission_denied" to "اجازهٔ دسترسی به دوربین داده نشده است. برای عکاسی، دسترسی دوربین را در تنظیمات برنامه فعال کنید.",
        "gallery_import_failed" to "خواندن تصویر از گالری ممکن نشد. تصویر دیگری انتخاب کنید.",
        "model_not_installed" to "مدل تشخیص نقاط بدن نصب نشده است. از بخش تنظیمات، فایل مدل را نصب کنید.",
    )

    /** Reason prefixes produced by `requireLandmarks` carry landmark names. */
    private val PREFIX_MESSAGES: List<Pair<String, String>> = listOf(
        "landmark_estimated_not_observed" to "landmark_estimated_not_observed",
        "landmark_missing" to "pose_landmarks_unavailable",
        "landmark_visibility_below_threshold" to "pose_landmarks_unavailable",
        "landmark_out_of_frame" to "capture_framing_failed",
    )

    private const val DEFAULT =
        "این تصویر برای تحلیل مناسب نیست. لطفاً شرایط عکس‌برداری را بررسی کنید و دوباره تلاش کنید."

    /** One Persian sentence for a reason code, including `code:suffix` forms. */
    fun messageFor(code: String): String {
        MESSAGE_FA[code]?.let { return it }
        for ((prefix, key) in PREFIX_MESSAGES) {
            if (code.startsWith(prefix)) return MESSAGE_FA.getValue(key)
        }
        return DEFAULT
    }

    /** Unique messages in the order the problems appeared. */
    fun messagesFor(codes: Iterable<String>): List<String> {
        val seen = ArrayList<String>()
        for (code in codes) {
            val text = messageFor(code)
            if (text !in seen) seen += text
        }
        return seen
    }
}
