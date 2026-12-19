/* Ported from src/posture_ai/lab/image_service.py (quality stage) and
 * configs/lab_quality_policy.json (thresholds). The policy is duplicated here so
 * the Android app stays offline; `android/tools/generate_parity_fixtures.py`
 * reads the JSON file and fails the parity test if the two drift apart.
 *
 * Thresholds are candidate engineering starting points — not validated limits.
 */
package ir.postureai.core

import java.util.Locale

object QualityPolicy {
    const val POLICY_VERSION = "lab-quality/0.1"
    const val POLICY_STATUS = "candidate_heuristics_not_validated"

    // resolution
    const val Q0_BELOW_WIDTH = 480
    const val Q0_BELOW_HEIGHT = 640
    const val Q2_MIN_WIDTH = 720
    const val Q2_MIN_HEIGHT = 960
    const val Q3_MIN_WIDTH = 1080
    const val Q3_MIN_HEIGHT = 1440

    // sharpness
    const val SHARPNESS_Q0_BELOW = 2.5
    const val SHARPNESS_Q1_BELOW = 5.5
    const val SHARPNESS_Q3_MIN = 9.0

    // brightness
    const val BRIGHTNESS_Q1_BELOW = 40.0
    const val BRIGHTNESS_Q1_ABOVE = 232.0
    const val BRIGHTNESS_Q3_MIN = 70.0
    const val BRIGHTNESS_Q3_MAX = 210.0

    // contrast
    const val CONTRAST_Q1_BELOW = 16.0
    const val CONTRAST_Q3_MIN = 28.0

    // pose framing
    const val LANDMARK_VISIBILITY_MIN = 0.6
    const val OBSERVED_VISIBILITY_MIN = 0.7
    const val HEAD_MARGIN_MIN = 0.02
    const val FOOT_MARGIN_MIN = 0.01
    const val BODY_HEIGHT_RATIO_MIN = 0.55

    const val SHARPNESS_SAMPLE_WIDTH = 512
}

/** Settings derived from the policy that the per-view engine reads. */
data class FramingSettings(
    val minVisibility: Double = QualityPolicy.LANDMARK_VISIBILITY_MIN,
    val observedMin: Double = QualityPolicy.OBSERVED_VISIBILITY_MIN,
    val headMarginMin: Double = QualityPolicy.HEAD_MARGIN_MIN,
    val footMarginMin: Double = QualityPolicy.FOOT_MARGIN_MIN,
    val bodyHeightRatioMin: Double = QualityPolicy.BODY_HEIGHT_RATIO_MIN,
)

/**
 * Assign a candidate quality level and every reason that lowered it.
 *
 * Input values are the three image statistics the policy uses, computed from the
 * decoded pixels (see `ImageStats`). Keeping the gate pure makes it exactly
 * testable against the Python implementation.
 */
fun assessQuality(
    width: Int,
    height: Int,
    sharpness: Double,
    brightness: Double,
    contrast: Double,
): ImageQuality {
    val reasons = ArrayList<String>()
    var status = QualityStatus.Q3_PROTOCOL_COMPLIANT

    fun downgrade(level: QualityStatus, reason: String) {
        reasons += reason
        if (QUALITY_ORDER.indexOf(level) < QUALITY_ORDER.indexOf(status)) status = level
    }

    if (width < QualityPolicy.Q0_BELOW_WIDTH || height < QualityPolicy.Q0_BELOW_HEIGHT) {
        downgrade(QualityStatus.Q0_UNUSABLE, "resolution_too_low")
    } else if (width < QualityPolicy.Q2_MIN_WIDTH || height < QualityPolicy.Q2_MIN_HEIGHT) {
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "resolution_below_q2_minimum")
    }

    if (sharpness < QualityPolicy.SHARPNESS_Q0_BELOW) {
        downgrade(QualityStatus.Q0_UNUSABLE, "severe_blur")
    } else if (sharpness < QualityPolicy.SHARPNESS_Q1_BELOW) {
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "blur_retake_required")
    }

    if (brightness < QualityPolicy.BRIGHTNESS_Q1_BELOW) {
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "underexposed")
    } else if (brightness > QualityPolicy.BRIGHTNESS_Q1_ABOVE) {
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "overexposed")
    }

    if (contrast < QualityPolicy.CONTRAST_Q1_BELOW) {
        downgrade(QualityStatus.Q1_RETAKE_REQUIRED, "low_contrast")
    }

    if (status == QualityStatus.Q3_PROTOCOL_COMPLIANT) {
        if (width < QualityPolicy.Q3_MIN_WIDTH || height < QualityPolicy.Q3_MIN_HEIGHT) {
            status = QualityStatus.Q2_ACCEPTABLE
            reasons += "resolution_below_protocol_target"
        } else if (sharpness < QualityPolicy.SHARPNESS_Q3_MIN) {
            status = QualityStatus.Q2_ACCEPTABLE
            reasons += "sharpness_below_protocol_target"
        } else if (contrast < QualityPolicy.CONTRAST_Q3_MIN) {
            status = QualityStatus.Q2_ACCEPTABLE
            reasons += "contrast_below_protocol_target"
        }
    }

    return ImageQuality(
        status = status,
        width = width,
        height = height,
        sharpness = roundHalfEven(sharpness, 2),
        brightness = roundHalfEven(brightness, 2),
        contrast = roundHalfEven(contrast, 2),
        reasons = reasons.distinct(),
        details = mapOf("policy_version" to QualityPolicy.POLICY_VERSION),
    )
}

/** True when the picture is below `q2` and must not reach geometry. */
fun qualityBlocksMeasurement(quality: ImageQuality): Boolean =
    QUALITY_ORDER.indexOf(quality.status) < QUALITY_ORDER.indexOf(QualityStatus.Q2_ACCEPTABLE)

internal fun roundHalfEven(value: Double, digits: Int): Double =
    if (value.isNaN() || value.isInfinite()) value
    else java.math.BigDecimal(value).setScale(digits, java.math.RoundingMode.HALF_EVEN).toDouble()

val QUALITY_LABEL_FA: Map<QualityStatus, String> = mapOf(
    QualityStatus.Q0_UNUSABLE to "غیرقابل استفاده",
    QualityStatus.Q1_RETAKE_REQUIRED to "نیازمند تکرار عکس",
    QualityStatus.Q2_ACCEPTABLE to "قابل ارزیابی",
    QualityStatus.Q3_PROTOCOL_COMPLIANT to "منطبق با پروتکل",
)

/** Units are always shown to a Persian reader in Persian. */
val UNIT_LABEL_FA: Map<String, String> = mapOf(
    "degrees" to "درجه",
    "ratio" to "نسبت",
    "millimetres" to "میلی‌متر",
    "millimeters" to "میلی‌متر",
)

val VIEW_LABEL_FA: Map<String, String> = mapOf(
    "front_like" to "شبیه نمای روبه‌رو",
    "possibly_side_or_rotated" to "احتمالاً جانبی یا چرخیده",
    "partially_rotated" to "تا حدی چرخیده",
    "not_determinable" to "قابل تعیین نیست",
)

/** Locale-independent formatting helper for the few places the app prints doubles. */
fun formatDouble(value: Double, decimals: Int = 2): String =
    String.format(Locale.US, "%.${decimals}f", value)
