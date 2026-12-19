/* Ported from src/posture_ai/lab/multiview/catalog.py.
 *
 * One table answers the central question: what can the system evaluate from
 * still images, what can it not, and why. Empirically the front/back/side rows
 * are validated against the geometry engine at class-load time, so the catalogue
 * cannot silently drift from the numbers the engine produces.
 *
 * Note the preserved rule: K01–K06 are `evaluable = false` regardless of how
 * many photographs are supplied. Three views do not upgrade a 2D still image.
 */
package ir.postureai.core

data class MetricSpec(
    val metricId: String,
    val nameFa: String,
    val unit: String,
    val view: ViewName?,
    val requiredLandmarks: List<String> = emptyList(),
    val formula: String? = null,
    val limitations: List<String> = emptyList(),
    val registryId: String? = null,
    val registryStatus: String = "not_registered_display_only",
    val implemented: Boolean = false,
    val evaluable: Boolean = true,
    val notEvaluableReason: String? = null,
) {
    /** A metric may only carry a number when it is evaluable and built. */
    val needsNumber: Boolean get() = evaluable && implemented
}

/** Fixed, user-facing reason for metrics no still image can measure. */
val NOT_EVALUABLE_REASONS_FA: Map<String, String> = mapOf(
    "K01" to "زاویهٔ کیفوز نیازمند نمای جانبی کالیبره یا معاینه است؛ یک عکس دوبعدی غیرکالیبره این زاویه را نمی‌دهد.",
    "K02" to "لوردوز همانند کیفوز نیازمند اندازه‌گیری کالیبره است و از عکس ایستاده استخراج نمی‌شود.",
    "K03" to "ارزیابی اسکولیوز نیازمند معاینه/تصویربرداری و اندازه‌گیری زاویهٔ کاب است؛ چرخش محوری تنه در عکس دوبعدی قابل تفکیک نیست.",
    "K04" to "چرخش لگن نیازمند نشانه‌های استخوانی یا تصویربرداری است و از نقاط سطحی پوستی از چرخش تنه جدا نمی‌شود.",
    "K05" to "اختلاف طول پا از عکس ایستاده بدون کنترل جابه‌جایی لگن و کف پا قابل اندازه‌گیری نیست؛ خطای اندازه‌گیری از خود اختلاف بزرگ‌تر است.",
    "K06" to "ستون فقرات در تصویر تمام‌بدن دیده نمی‌شود؛ نقاط موجود فقط سطح بدن‌اند و انحنای مهره‌ها را نشان نمی‌دهند.",
)

private fun notEvaluable(metricId: String, nameFa: String, unit: String): MetricSpec {
    val reason = NOT_EVALUABLE_REASONS_FA.getValue(metricId)
    return MetricSpec(
        metricId = metricId,
        nameFa = nameFa,
        unit = unit,
        view = null,
        evaluable = false,
        notEvaluableReason = reason,
        limitations = listOf(reason),
    )
}

val CATALOG: List<MetricSpec> = listOf(
    // ---- front view: already computed by the geometry engine -----------------
    MetricSpec(
        metricId = "F01", nameFa = "شیب خط شانه", unit = "degrees", view = ViewName.FRONT,
        requiredLandmarks = listOf("left_shoulder", "right_shoulder"),
        formula = "atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x)",
        limitations = SHOULDER_LIMITATION + SIGN_LIMITATION,
        registryId = "F01", registryStatus = "candidate_proxy_display_only", implemented = true,
    ),
    MetricSpec(
        metricId = "F02", nameFa = "شیب خط لگن", unit = "degrees", view = ViewName.FRONT,
        requiredLandmarks = listOf("left_hip", "right_hip"),
        formula = "atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x)",
        limitations = HIP_LIMITATION + SIGN_LIMITATION,
        registryId = "F02", registryStatus = "candidate_proxy_display_only", implemented = true,
    ),
    MetricSpec(
        metricId = "F03", nameFa = "انحراف افقی مرکز شانه نسبت به مرکز لگن", unit = "ratio", view = ViewName.FRONT,
        requiredLandmarks = listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula = "(midpoint(shoulders).x - midpoint(hips).x) / distance(left_shoulder, right_shoulder)",
        limitations = SHOULDER_LIMITATION + HIP_LIMITATION + SIGN_LIMITATION,
        registryId = "F03", registryStatus = "candidate_proxy_display_only", implemented = true,
    ),
    MetricSpec(
        metricId = "L01", nameFa = "انحراف جانبی سر نسبت به مرکز شانه", unit = "ratio", view = ViewName.FRONT,
        requiredLandmarks = listOf("nose", "left_shoulder", "right_shoulder"),
        formula = "(nose.x - midpoint(shoulders).x) / distance(left_shoulder, right_shoulder)",
        limitations = listOf(
            "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
            "چرخش سر یا تنه می‌تواند این مقدار را بدون تغییر وضعیت واقعی جابه‌جا کند.",
        ),
        implemented = true,
    ),
    MetricSpec(
        metricId = "L02", nameFa = "شیب جانبی تنه (خط شانه به لگن)", unit = "degrees", view = ViewName.FRONT,
        requiredLandmarks = listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula = "atan2(midpoint(shoulders).x - midpoint(hips).x, midpoint(hips).y - midpoint(shoulders).y)",
        limitations = listOf(
            "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
            "زاویهٔ یک تصویر دوبعدی، انحنای ستون فقرات یا وضعیت سه‌بعدی را نشان نمی‌دهد.",
        ),
        implemented = true,
    ),
    // ---- back view -----------------------------------------------------------
    MetricSpec(
        metricId = "B01", nameFa = "شیب خط شانه در نمای پشت", unit = "degrees", view = ViewName.BACK,
        requiredLandmarks = listOf("left_shoulder", "right_shoulder"),
        formula = "fold(-atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x))",
        limitations = SHOULDER_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
        registryStatus = "not_registered_display_only", implemented = true,
    ),
    MetricSpec(
        metricId = "B02", nameFa = "شیب خط لگن در نمای پشت", unit = "degrees", view = ViewName.BACK,
        requiredLandmarks = listOf("left_hip", "right_hip"),
        formula = "fold(-atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x))",
        limitations = HIP_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
        registryStatus = "not_registered_display_only", implemented = true,
    ),
    // ---- side view: image-plane proxies, not spinal angles -------------------
    MetricSpec(
        metricId = "S01", nameFa = "افست افقی سر نسبت به شانه (نمای جانبی)", unit = "ratio", view = ViewName.SIDE,
        requiredLandmarks = listOf("nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula = "abs(nose.x - midpoint(shoulders).x) / (midpoint(hips).y - midpoint(shoulders).y)",
        limitations = SIDE_PROXY_LIMITATION, implemented = true,
    ),
    MetricSpec(
        metricId = "S02", nameFa = "افست افقی شانه نسبت به لگن (نمای جانبی)", unit = "ratio", view = ViewName.SIDE,
        requiredLandmarks = listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula = "abs(left_shoulder.x - left_hip.x) / (midpoint(hips).y - midpoint(shoulders).y)",
        limitations = SIDE_PROXY_LIMITATION, implemented = true,
    ),
    // ---- permanently not evaluable from a still image ------------------------
    notEvaluable("K01", "کیفوز", "degrees"),
    notEvaluable("K02", "لوردوز", "degrees"),
    notEvaluable("K03", "اسکولیوز", "degrees"),
    notEvaluable("K04", "چرخش لگن", "degrees"),
    notEvaluable("K05", "اختلاف طول پا", "millimetres"),
    notEvaluable("K06", "انحنای ستون فقرات", "degrees"),
)

private val PREFIX_VIEW: Map<Char, ViewName> = mapOf(
    'F' to ViewName.FRONT,
    'B' to ViewName.BACK,
    'S' to ViewName.SIDE,
)

/** Landmarks the engine requires for `metricId` (single source of truth). */
fun itemLandmarks(metricId: String): List<String> = when (metricId) {
    "F01" -> listOf("left_shoulder", "right_shoulder")
    "F02" -> listOf("left_hip", "right_hip")
    "F03" -> listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip")
    "L01" -> listOf("nose", "left_shoulder", "right_shoulder")
    "L02" -> listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip")
    "B01" -> listOf("left_shoulder", "right_shoulder")
    "B02" -> listOf("left_hip", "right_hip")
    "S01" -> listOf("nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip")
    "S02" -> listOf("left_shoulder", "right_shoulder", "left_hip", "right_hip")
    else -> error("unknown metric: $metricId")
}

/** Fail loudly if the catalogue contradicts itself or the engine. */
fun validateCatalog(catalog: List<MetricSpec> = CATALOG) {
    val seen = HashSet<String>()
    for (spec in catalog) {
        require(seen.add(spec.metricId)) { "duplicate metric id: ${spec.metricId}" }
        require(spec.metricId.length == 3 && spec.metricId.drop(1).all { it.isDigit() }) {
            "malformed metric id: ${spec.metricId}"
        }
        val prefixView = PREFIX_VIEW[spec.metricId[0]]
        if (prefixView != null) {
            require(spec.view == prefixView) { "${spec.metricId} must be declared for ${prefixView.wire}" }
        }
        if (spec.evaluable) {
            require(spec.notEvaluableReason == null) { "${spec.metricId}: evaluable metrics carry no blocked reason" }
        } else {
            require(!spec.notEvaluableReason.isNullOrEmpty()) { "${spec.metricId}: a blocked metric must state why" }
        }
        for (name in spec.requiredLandmarks) {
            require(name in FRONT_VIEW_LANDMARKS) { "${spec.metricId}: unknown landmark $name" }
        }
        if (spec.needsNumber) {
            require(spec.requiredLandmarks.isNotEmpty()) { "${spec.metricId}: an implemented metric needs landmarks" }
        }
    }

    // Every view's rows must mirror what the engine actually returns.
    val engines = mapOf(
        ViewName.FRONT to computeMeasurements(null),
        ViewName.BACK to computeBackviewMeasurements(null),
        ViewName.SIDE to computeSideviewMeasurements(null),
    )
    for ((view, produced) in engines) {
        val engine = produced.associateBy { it.measurementId }
        val declared = catalog.filter { it.view == view }.associateBy { it.metricId }
        require(engine.keys == declared.keys) {
            "${view.wire} metrics drifted: engine=${engine.keys.sorted()} catalog=${declared.keys.sorted()}"
        }
        for ((metricId, item) in engine) {
            val spec = declared.getValue(metricId)
            require(spec.implemented) { "$metricId is computed by the engine but marked unimplemented" }
            require(spec.unit == item.unit && spec.nameFa == item.nameFa) { "$metricId metadata drifted from the engine" }
            require(spec.requiredLandmarks == itemLandmarks(metricId)) { "$metricId landmark set drifted from the engine" }
        }
    }
}

fun getMetric(metricId: String): MetricSpec =
    CATALOG.firstOrNull { it.metricId == metricId } ?: throw NoSuchElementException(metricId)

fun metricsForView(view: ViewName): List<MetricSpec> = CATALOG.filter { it.view == view }

fun metricIds(): List<String> = CATALOG.map { it.metricId }

/** Runs once when the object is first touched — the same guarantee as the Python import. */
private val catalogValidated: Unit = validateCatalog()
