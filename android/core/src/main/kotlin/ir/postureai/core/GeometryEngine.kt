/* Ported 1:1 from src/posture_ai/lab/geometry_engine.py.
 *
 * Deterministic 2D geometry from landmarks. No model, no randomness, no image
 * access: every number can be recomputed from an exported landmark file.
 *
 * `F01`/`F02`/`F03` reuse the formulas registered in
 * `configs/feature_registry.yaml`; they stay "candidate proxy previews" and this
 * module never writes to the registry. `L01`/`L02` are display-only metrics.
 *
 * Any failure to support a measurement returns an explicit
 * `NOT_ASSESSABLE` measurement with a reason code — never a guessed number.
 */
package ir.postureai.core

import java.math.BigDecimal
import java.math.RoundingMode
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.hypot
import kotlin.math.log10
import kotlin.math.pow

const val OUT_OF_FRAME_TOLERANCE: Double = 0.02

val FRONT_VIEW_LANDMARKS: List<String> = listOf(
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

val SIGN_LIMITATION: List<String> = listOf(
    "علامت زاویه به جهت دوربین و آینه‌بودن تصویر بستگی دارد؛ فقط قدر مطلق آن قابل تفسیر است.",
)

val SHOULDER_LIMITATION: List<String> = listOf(
    "نقاط شانه در MediaPipe جایگزین نشانگر آناتومیک آکرومیون نیستند.",
    "مقدار این شاخص با چرخش تنه یا فاصلهٔ دوربین تغییر می‌کند.",
)

val HIP_LIMITATION: List<String> = listOf(
    "نقاط لگن جایگزین نشانگر آناتومیک لگن نیستند.",
    "یک تصویر دوبعدی نمی‌تواند علت ساختاری عدم‌تقارن را مشخص کند.",
)

/** The back view mirrors left and right; a sign without this note misleads. */
val BACK_MIRROR_LIMITATION: List<String> = listOf(
    "در نمای پشت، چپ و راست بدن نسبت به نمای جلو قرینه می‌شود؛ علامت مقدار بدون این تبدیل گمراه‌کننده است.",
    "برچسب چپ/راست بک‌اند pose در نمای پشت همیشه قابل اعتماد نیست.",
)

/** Side-view numbers are image-plane ratios, never a spinal angle. */
val SIDE_PROXY_LIMITATION: List<String> = listOf(
    "این مقدار نسبت در صفحهٔ تصویر است، نه زاویهٔ واقعی ساژیتال.",
    "با ارتفاع دوربین، فاصلهٔ کانونی و چرخش جزئی بدن تغییر می‌کند.",
    "برای ادعای کیفوز/لوردوز یا انحنای ستون فقرات استفاده نمی‌شود.",
)

/** A side view that is almost a front view makes the ratio meaningless. */
const val SIDE_MIN_TORSO_HEIGHT: Double = 0.05

/**
 * Fold a line angle into (-90, 90].
 *
 * A line has no direction: with a front-facing subject MediaPipe puts the
 * subject's left shoulder on the right of the image, so `atan2` would report
 * ~180° for a level shoulder line. Folding keeps the registered formula intact
 * while making the value interpretable.
 */
fun foldLineAngle(angleDeg: Double): Double {
    var folded = angleDeg
    while (folded > 90.0) folded -= 180.0
    while (folded <= -90.0) folded += 180.0
    return folded
}

/** Python `round(value, 3)` semantics: round the exact binary value, ties to even. */
fun roundTo(value: Double, digits: Int): Double {
    if (value.isNaN() || value.isInfinite()) return value
    return BigDecimal(value).setScale(digits, RoundingMode.HALF_EVEN).toDouble()
}

private fun midpoint(a: Landmark, b: Landmark): Pair<Double, Double> =
    Pair((a.x + b.x) / 2.0, (a.y + b.y) / 2.0)

private fun notAssessable(
    measurementId: String,
    nameFa: String,
    unit: String,
    reason: String,
    registryId: String? = null,
    registryStatus: String = "not_registered_display_only",
    formula: String? = null,
    limitations: List<String> = emptyList(),
): Measurement = Measurement(
    measurementId = measurementId,
    nameFa = nameFa,
    unit = unit,
    status = MeasurementStatus.NOT_ASSESSABLE,
    reason = reason,
    registryId = registryId,
    registryStatus = registryStatus,
    formula = formula,
    limitations = limitations,
)

/**
 * Return a reason when a landmark cannot honestly support a measurement.
 *
 * Three distinct failures are reported separately, because they mean different
 * things to the reader:
 *  - `landmark_missing` — no coordinate at all;
 *  - `landmark_visibility_below_threshold` — the model is not confident;
 *  - `landmark_estimated_not_observed` — a coordinate exists and passes the
 *    floor, but the point was not confidently seen (loose clothing, coat,
 *    manteau, headscarf). The geometry is *not* computed from this guess.
 */
fun requireLandmarks(
    landmarks: LandmarkSet,
    names: List<String>,
    minVisibility: Double,
    observedMin: Double = OBSERVED_VISIBILITY_MIN,
): String? {
    val absent = names.filter { landmarks.get(it) == null }
    if (absent.isNotEmpty()) return "landmark_missing:" + absent.joinToString(",")

    val below = names.filter { landmarks.visible(it, minVisibility) == null }
    if (below.isNotEmpty()) return "landmark_visibility_below_threshold:" + below.joinToString(",")

    val guessed = names.filter { name ->
        landmarks.visible(name, minVisibility) != null &&
            landmarks.get(name)?.isObserved(observedMin) != true
    }
    if (guessed.isNotEmpty()) return "landmark_estimated_not_observed:" + guessed.joinToString(",")

    val outside = names.filter { name ->
        val point = landmarks.get(name)!!
        !(-OUT_OF_FRAME_TOLERANCE <= point.x && point.x <= 1 + OUT_OF_FRAME_TOLERANCE &&
            -OUT_OF_FRAME_TOLERANCE <= point.y && point.y <= 1 + OUT_OF_FRAME_TOLERANCE)
    }
    if (outside.isNotEmpty()) return "landmark_out_of_frame:" + outside.joinToString(",")
    return null
}

fun shoulderLineTiltDeg(landmarks: LandmarkSet): Double? {
    val left = landmarks.get("left_shoulder") ?: return null
    val right = landmarks.get("right_shoulder") ?: return null
    return foldLineAngle(Math.toDegrees(atan2(right.y - left.y, right.x - left.x)))
}

fun hipLineTiltDeg(landmarks: LandmarkSet): Double? {
    val left = landmarks.get("left_hip") ?: return null
    val right = landmarks.get("right_hip") ?: return null
    return foldLineAngle(Math.toDegrees(atan2(right.y - left.y, right.x - left.x)))
}

fun midpointOffsetRatio(landmarks: LandmarkSet): Double? {
    val leftShoulder = landmarks.get("left_shoulder") ?: return null
    val rightShoulder = landmarks.get("right_shoulder") ?: return null
    val leftHip = landmarks.get("left_hip") ?: return null
    val rightHip = landmarks.get("right_hip") ?: return null
    val shoulderMid = midpoint(leftShoulder, rightShoulder)
    val hipMid = midpoint(leftHip, rightHip)
    val shoulderWidth = hypot(rightShoulder.x - leftShoulder.x, rightShoulder.y - leftShoulder.y)
    if (shoulderWidth <= 0) return null
    return (shoulderMid.first - hipMid.first) / shoulderWidth
}

fun headLateralOffsetRatio(landmarks: LandmarkSet): Double? {
    val nose = landmarks.get("nose") ?: return null
    val leftShoulder = landmarks.get("left_shoulder") ?: return null
    val rightShoulder = landmarks.get("right_shoulder") ?: return null
    val shoulderMid = midpoint(leftShoulder, rightShoulder)
    val shoulderWidth = hypot(rightShoulder.x - leftShoulder.x, rightShoulder.y - leftShoulder.y)
    if (shoulderWidth <= 0) return null
    return (nose.x - shoulderMid.first) / shoulderWidth
}

/** Angle of the shoulder-midpoint to hip-midpoint line from vertical. */
fun trunkLateralLeanDeg(landmarks: LandmarkSet): Double? {
    val leftShoulder = landmarks.get("left_shoulder") ?: return null
    val rightShoulder = landmarks.get("right_shoulder") ?: return null
    val leftHip = landmarks.get("left_hip") ?: return null
    val rightHip = landmarks.get("right_hip") ?: return null
    val shoulderMid = midpoint(leftShoulder, rightShoulder)
    val hipMid = midpoint(leftHip, rightHip)
    val dx = shoulderMid.first - hipMid.first
    val dy = shoulderMid.second - hipMid.second
    if (dy == 0.0) return null
    return foldLineAngle(Math.toDegrees(atan2(dx, -dy)))
}

/** Observed / estimated / missing state for every front-view landmark. */
fun geometryObservationStates(
    landmarks: LandmarkSet?,
    observedMin: Double = OBSERVED_VISIBILITY_MIN,
): Map<String, String> {
    if (landmarks == null) return FRONT_VIEW_LANDMARKS.associateWith { "missing" }
    return landmarks.observationStates(FRONT_VIEW_LANDMARKS, observedMin)
}

/** One row of metric definitions; mirrors the Python dicts literally. */
internal class MetricDefinition(
    val measurementId: String,
    val nameFa: String,
    val unit: String,
    val names: List<String>,
    val compute: (LandmarkSet) -> Double?,
    val limitations: List<String>,
    val registryId: String? = null,
    val registryStatus: String = "not_registered_display_only",
    val formula: String? = null,
)

internal fun frontViewDefinitions(): List<MetricDefinition> = listOf(
    MetricDefinition(
        measurementId = "F01",
        nameFa = "شیب خط شانه",
        unit = "degrees",
        registryId = "F01",
        registryStatus = "candidate_proxy_display_only",
        formula = "atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x)",
        names = listOf("left_shoulder", "right_shoulder"),
        compute = ::shoulderLineTiltDeg,
        limitations = SHOULDER_LIMITATION + SIGN_LIMITATION,
    ),
    MetricDefinition(
        measurementId = "F02",
        nameFa = "شیب خط لگن",
        unit = "degrees",
        registryId = "F02",
        registryStatus = "candidate_proxy_display_only",
        formula = "atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x)",
        names = listOf("left_hip", "right_hip"),
        compute = ::hipLineTiltDeg,
        limitations = HIP_LIMITATION + SIGN_LIMITATION,
    ),
    MetricDefinition(
        measurementId = "F03",
        nameFa = "انحراف افقی مرکز شانه نسبت به مرکز لگن",
        unit = "ratio",
        registryId = "F03",
        registryStatus = "candidate_proxy_display_only",
        formula = "(midpoint(shoulders).x - midpoint(hips).x) / distance(left_shoulder, right_shoulder)",
        names = listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        compute = ::midpointOffsetRatio,
        limitations = SHOULDER_LIMITATION + HIP_LIMITATION + SIGN_LIMITATION,
    ),
    MetricDefinition(
        measurementId = "L01",
        nameFa = "انحراف جانبی سر نسبت به مرکز شانه",
        unit = "ratio",
        formula = "(nose.x - midpoint(shoulders).x) / distance(left_shoulder, right_shoulder)",
        names = listOf("nose", "left_shoulder", "right_shoulder"),
        compute = ::headLateralOffsetRatio,
        limitations = listOf(
            "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
            "چرخش سر یا تنه می‌تواند این مقدار را بدون تغییر وضعیت واقعی جابه‌جا کند.",
        ),
    ),
    MetricDefinition(
        measurementId = "L02",
        nameFa = "شیب جانبی تنه (خط شانه به لگن)",
        unit = "degrees",
        formula = "atan2(midpoint(shoulders).x - midpoint(hips).x, midpoint(hips).y - midpoint(shoulders).y)",
        names = listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        compute = ::trunkLateralLeanDeg,
        limitations = listOf(
            "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
            "زاویهٔ یک تصویر دوبعدی، انحنای ستون فقرات یا وضعیت سه‌بعدی را نشان نمی‌دهد.",
        ),
    ),
)

/**
 * Horizontal offset between two points, scaled by torso height in the image.
 * The denominator is the on-image distance from shoulder midpoint to hip
 * midpoint, so the value is a ratio of the picture, not a posture angle.
 */
private fun sideRatio(landmarks: LandmarkSet, first: String, second: String): Double? {
    val a = landmarks.get(first) ?: return null
    val b = landmarks.get(second) ?: return null
    val leftShoulder = landmarks.get("left_shoulder") ?: return null
    val rightShoulder = landmarks.get("right_shoulder") ?: return null
    val leftHip = landmarks.get("left_hip") ?: return null
    val rightHip = landmarks.get("right_hip") ?: return null
    val shoulderMid = midpoint(leftShoulder, rightShoulder)
    val hipMid = midpoint(leftHip, rightHip)
    val torso = hipMid.second - shoulderMid.second
    if (torso <= SIDE_MIN_TORSO_HEIGHT) return null
    return abs(a.x - b.x) / torso
}

/** Head position in front of/behind the shoulders, as an image-plane ratio. */
fun sideHeadOffsetRatio(landmarks: LandmarkSet): Double? {
    val nose = landmarks.get("nose") ?: return null
    val leftShoulder = landmarks.get("left_shoulder") ?: return null
    val rightShoulder = landmarks.get("right_shoulder") ?: return null
    val leftHip = landmarks.get("left_hip") ?: return null
    val rightHip = landmarks.get("right_hip") ?: return null
    val shoulderMid = midpoint(leftShoulder, rightShoulder)
    val hipMid = midpoint(leftHip, rightHip)
    val torso = hipMid.second - shoulderMid.second
    if (torso <= SIDE_MIN_TORSO_HEIGHT) return null
    return abs(nose.x - shoulderMid.first) / torso
}

/** Shoulder midpoint in front of/behind the hip midpoint, image-plane ratio. */
fun sideShoulderHipOffsetRatio(landmarks: LandmarkSet): Double? =
    sideRatio(landmarks, "left_shoulder", "left_hip")

/**
 * Shoulder tilt in a back view, with the left/right mirror undone. Only the
 * magnitude is interpretable; the note travels with the value.
 */
fun backShoulderLineTiltDeg(landmarks: LandmarkSet): Double? =
    shoulderLineTiltDeg(landmarks)?.let { foldLineAngle(-it) }

/** Hip tilt in a back view, mirror undone. */
fun backHipLineTiltDeg(landmarks: LandmarkSet): Double? =
    hipLineTiltDeg(landmarks)?.let { foldLineAngle(-it) }

internal fun backViewDefinitions(): List<MetricDefinition> = listOf(
    MetricDefinition(
        measurementId = "B01",
        nameFa = "شیب خط شانه در نمای پشت",
        unit = "degrees",
        formula = "fold(-atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x))",
        names = listOf("left_shoulder", "right_shoulder"),
        compute = ::backShoulderLineTiltDeg,
        limitations = SHOULDER_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
    ),
    MetricDefinition(
        measurementId = "B02",
        nameFa = "شیب خط لگن در نمای پشت",
        unit = "degrees",
        formula = "fold(-atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x))",
        names = listOf("left_hip", "right_hip"),
        compute = ::backHipLineTiltDeg,
        limitations = HIP_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
    ),
)

internal fun sideViewDefinitions(): List<MetricDefinition> = listOf(
    MetricDefinition(
        measurementId = "S01",
        nameFa = "افست افقی سر نسبت به شانه (نمای جانبی)",
        unit = "ratio",
        formula = "abs(nose.x - midpoint(shoulders).x) / (midpoint(hips).y - midpoint(shoulders).y)",
        names = listOf("nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        compute = ::sideHeadOffsetRatio,
        limitations = SIDE_PROXY_LIMITATION,
    ),
    MetricDefinition(
        measurementId = "S02",
        nameFa = "افست افقی شانه نسبت به لگن (نمای جانبی)",
        unit = "ratio",
        formula = "abs(left_shoulder.x - left_hip.x) / (midpoint(hips).y - midpoint(shoulders).y)",
        names = listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        compute = ::sideShoulderHipOffsetRatio,
        limitations = SIDE_PROXY_LIMITATION,
    ),
)

/** Compute all front-view measurements with explicit not_assessable outcomes. */
fun computeMeasurements(
    landmarks: LandmarkSet?,
    minVisibility: Double = 0.6,
    observedMin: Double = OBSERVED_VISIBILITY_MIN,
    measurementAllowed: Boolean = true,
    blockedReason: String = "capture_quality_below_q2_measurement_blocked",
): List<Measurement> = buildMeasurements(
    frontViewDefinitions(),
    landmarks,
    minVisibility = minVisibility,
    observedMin = observedMin,
    measurementAllowed = measurementAllowed,
    blockedReason = blockedReason,
)

/** Back-view metrics, with the mirror explicitly undone. */
fun computeBackviewMeasurements(
    landmarks: LandmarkSet?,
    minVisibility: Double = 0.6,
    observedMin: Double = OBSERVED_VISIBILITY_MIN,
    measurementAllowed: Boolean = true,
    blockedReason: String = "capture_quality_below_q2_measurement_blocked",
): List<Measurement> = buildMeasurements(
    backViewDefinitions(),
    landmarks,
    minVisibility = minVisibility,
    observedMin = observedMin,
    measurementAllowed = measurementAllowed,
    blockedReason = blockedReason,
)

/** Side-view image-plane ratios; never a spinal angle. */
fun computeSideviewMeasurements(
    landmarks: LandmarkSet?,
    minVisibility: Double = 0.6,
    observedMin: Double = OBSERVED_VISIBILITY_MIN,
    measurementAllowed: Boolean = true,
    blockedReason: String = "capture_quality_below_q2_measurement_blocked",
): List<Measurement> = buildMeasurements(
    sideViewDefinitions(),
    landmarks,
    minVisibility = minVisibility,
    observedMin = observedMin,
    measurementAllowed = measurementAllowed,
    blockedReason = blockedReason,
)

internal fun buildMeasurements(
    definitions: List<MetricDefinition>,
    landmarks: LandmarkSet?,
    minVisibility: Double,
    observedMin: Double,
    measurementAllowed: Boolean,
    blockedReason: String,
): List<Measurement> {
    val results = ArrayList<Measurement>(definitions.size)
    for (definition in definitions) {
        if (!measurementAllowed) {
            results += notAssessable(
                measurementId = definition.measurementId,
                nameFa = definition.nameFa,
                unit = definition.unit,
                reason = blockedReason,
                registryId = definition.registryId,
                registryStatus = definition.registryStatus,
                formula = definition.formula,
                limitations = definition.limitations,
            )
            continue
        }
        if (landmarks == null) {
            results += notAssessable(
                measurementId = definition.measurementId,
                nameFa = definition.nameFa,
                unit = definition.unit,
                reason = "pose_landmarks_unavailable",
                registryId = definition.registryId,
                registryStatus = definition.registryStatus,
                formula = definition.formula,
                limitations = definition.limitations,
            )
            continue
        }
        val missing = requireLandmarks(landmarks, definition.names, minVisibility, observedMin)
        if (missing != null) {
            results += notAssessable(
                measurementId = definition.measurementId,
                nameFa = definition.nameFa,
                unit = definition.unit,
                reason = missing,
                registryId = definition.registryId,
                registryStatus = definition.registryStatus,
                formula = definition.formula,
                limitations = definition.limitations,
            )
            continue
        }
        val value = definition.compute(landmarks)
        if (value == null) {
            results += notAssessable(
                measurementId = definition.measurementId,
                nameFa = definition.nameFa,
                unit = definition.unit,
                reason = "degenerate_geometry",
                registryId = definition.registryId,
                registryStatus = definition.registryStatus,
                formula = definition.formula,
                limitations = definition.limitations,
            )
            continue
        }
        val normalized = if (value == 0.0) 0.0 else value // never keep "-0.0"
        results += Measurement(
            measurementId = definition.measurementId,
            nameFa = definition.nameFa,
            unit = definition.unit,
            status = MeasurementStatus.VALID,
            value = roundTo(normalized, 3),
            registryId = definition.registryId,
            registryStatus = definition.registryStatus,
            formula = definition.formula,
            limitations = definition.limitations,
        )
    }
    return results
}

/** Heuristic guess of a capture's view, with the evidence that produced it. */
fun estimateView(
    landmarks: LandmarkSet?,
    minVisibility: Double = 0.6,
): Pair<String, List<String>> {
    if (landmarks == null) return Pair("unknown", listOf("pose_landmarks_unavailable"))
    val leftShoulder = landmarks.visible("left_shoulder", minVisibility)
    val rightShoulder = landmarks.visible("right_shoulder", minVisibility)
    val leftHip = landmarks.visible("left_hip", minVisibility)
    val rightHip = landmarks.visible("right_hip", minVisibility)
    if (leftShoulder == null || rightShoulder == null || leftHip == null || rightHip == null) {
        return Pair("unknown", listOf("shoulders_or_hips_not_visible"))
    }
    val span = abs(leftShoulder.x - rightShoulder.x)
    val torso = midpoint(leftHip, rightHip).second - midpoint(leftShoulder, rightShoulder).second
    if (torso <= 0) return Pair("unknown", listOf("degenerate_torso"))
    val spanRatio = span / torso
    val nose = landmarks.visible("nose", minVisibility)
    val evidence = listOf("shoulder_span_ratio:" + formatFixed(spanRatio, 2))
    if (spanRatio <= 0.35) return Pair("side", evidence + "shoulders_foreshortened")
    if (nose == null) return Pair("back", evidence + "face_landmarks_not_visible")
    return Pair("front", evidence + "face_landmarks_visible")
}

/** Detect framing problems that must force a retake. */
fun framingReasons(
    landmarks: LandmarkSet?,
    minVisibility: Double = 0.6,
    headMarginMin: Double = 0.02,
    footMarginMin: Double = 0.01,
    bodyHeightRatioMin: Double = 0.55,
): List<String> {
    if (landmarks == null) return listOf("pose_landmarks_unavailable")
    val reasons = ArrayList<String>()
    // The nose is the best head marker, but a back view has no face points; the
    // ears still locate the head there.
    val heads = listOf("nose", "left_ear", "right_ear")
        .mapNotNull { landmarks.visible(it, minVisibility) }
    val ankles = listOf(landmarks.visible("left_ankle", minVisibility), landmarks.visible("right_ankle", minVisibility))
    if (heads.isEmpty()) {
        reasons += "head_not_visible"
    } else {
        val headY = heads.minOf { it.y }
        if (headY < headMarginMin || headY > 1.0 - headMarginMin) reasons += "head_outside_frame"
    }
    if (ankles.all { it == null }) {
        reasons += "feet_not_visible"
    } else if (ankles.filterNotNull().any { it.y > 1.0 - footMarginMin }) {
        reasons += "feet_touch_frame_edge"
    }
    val ys = heads.map { it.y } + ankles.filterNotNull().map { it.y }
    if (ys.isNotEmpty() && (ys.max() - ys.min()) < bodyHeightRatioMin) {
        reasons += "body_too_small_in_frame"
    }
    return reasons
}

/** Heuristic used to flag a capture that is probably not a front view. */
fun viewLikelihood(landmarks: LandmarkSet?, minVisibility: Double = 0.6): String {
    if (landmarks == null) return "not_determinable"
    val leftEar = landmarks.visible("left_ear", minVisibility)
    val rightEar = landmarks.visible("right_ear", minVisibility)
    val leftShoulder = landmarks.visible("left_shoulder", minVisibility)
    val rightShoulder = landmarks.visible("right_shoulder", minVisibility)
    if (leftShoulder == null || rightShoulder == null) return "not_determinable"
    if (leftEar != null && rightEar != null) return "front_like"
    if (leftEar == null && rightEar == null) return "possibly_side_or_rotated"
    return "partially_rotated"
}

/** Python `f"{value:.{digits}f}"` — always the C locale, never a comma decimal separator. */
fun formatFixed(value: Double, digits: Int): String =
    String.format(java.util.Locale.US, "%.${digits}f", value)

/**
 * Python `f"{value:g}"` (6 significant digits, trailing zeros stripped).
 * Used by the report tables so a value reads exactly as in the Python report.
 */
fun formatG(value: Double, precision: Int = 6): String {
    if (value == 0.0) return "0"
    if (value.isNaN()) return "nan"
    if (value.isInfinite()) return if (value > 0) "inf" else "-inf"
    val magnitude = abs(value)
    val exponent = kotlin.math.floor(log10(magnitude)).toInt()
    if (exponent < -4 || exponent >= precision) {
        var mantissa = BigDecimal(value).round(java.math.MathContext(precision, RoundingMode.HALF_EVEN))
            .stripTrailingZeros().toPlainString()
        if (mantissa.contains('.')) mantissa = mantissa.trimEnd('0').trimEnd('.')
        val sign = if (exponent < 0) "-" else "+"
        val digits = abs(exponent).toString().padStart(2, '0')
        return "${mantissa}e$sign$digits"
    }
    val decimals = (precision - 1 - exponent).coerceAtLeast(0)
    var text = BigDecimal(value).setScale(decimals, RoundingMode.HALF_EVEN).toPlainString()
    if (text.contains('.')) text = text.trimEnd('0').trimEnd('.')
    return text
}

/** Small helper so callers can compute a power expression without importing kotlin.math. */
internal fun power(base: Double, exponent: Int): Double = base.pow(exponent)
