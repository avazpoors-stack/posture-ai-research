/* Ported from src/posture_ai/lab/multiview/aggregator.py.
 *
 * Multi-view aggregation: keep every honest result, average nothing.
 *
 * 1. a metric belongs to the view named in the catalogue; if that view is
 *    missing the metric is `UNSUPPORTED_VIEW` — never borrowed from another view;
 * 2. two views measuring the same construct are reported side by side; they are
 *    never averaged, and a disagreement beyond a stated threshold is a Conflict;
 * 3. a failed view blocks only its own metrics;
 * 4. valid results of the other views survive a failure;
 * 5. three pictures never upgrade a metric the camera cannot measure (K01–K06);
 * 6. every metric keeps its source views, reason and limitations.
 */
package ir.postureai.core

/** Same construct seen from two views. Magnitudes are compared, because the back view mirrors the sign by design. */
val CROSS_VIEW_PAIRS: List<Pair<String, String>> = listOf("F01" to "B01", "F02" to "B02")

/** Disagreement above this many degrees is reported, not averaged away. */
const val AGGREGATE_CONFLICT_THRESHOLD_DEG: Double = 5.0

/** Metrics that no still image can measure; three photos do not change that. */
val PERMANENTLY_NOT_EVALUABLE: List<String> = listOf("K01", "K02", "K03", "K04", "K05", "K06")

val STATE_LABEL_FA: Map<CaptureState, String> = mapOf(
    CaptureState.NOT_UPLOADED to "بارگذاری نشده",
    CaptureState.UPLOADED to "در انتظار بررسی",
    CaptureState.QUALITY_CHECKING to "در حال بررسی",
    CaptureState.ACCEPTED to "مناسب",
    CaptureState.NEEDS_RETAKE to "نیازمند اصلاح",
    CaptureState.PROCESSING_FAILED to "نامناسب",
)

/** One row of the final report, with its provenance intact. */
data class AggregatedMetric(
    val metricId: String,
    val nameFa: String,
    val unit: String,
    val status: MetricStatus,
    val value: Double? = null,
    val reason: String? = null,
    val sourceViews: List<ViewName> = emptyList(),
    val requiredView: ViewName? = null,
    val limitations: List<String> = emptyList(),
    val registryStatus: String = "not_registered_display_only",
) {
    val evaluated: Boolean get() = status == MetricStatus.EVALUATED && value != null

    fun asMap(): Map<String, Any?> = linkedMapOf(
        "metric_id" to metricId,
        "name_fa" to nameFa,
        "unit" to unit,
        "status" to status.wire,
        "value" to value,
        "reason" to reason,
        "source_views" to sourceViews.map { it.wire },
        "required_view" to requiredView?.wire,
        "limitations" to limitations,
        "registry_status" to registryStatus,
    )
}

/** Two views disagree about the same construct. Both values stay. */
data class Conflict(
    val metricA: String,
    val metricB: String,
    val valueA: Double,
    val valueB: Double,
    val delta: Double,
    val threshold: Double,
) {
    val noteFa: String
        get() = "$metricA و $metricB در دو نما با هم اختلاف دارند " +
            "(اختلاف ${formatFixed(kotlin.math.abs(delta), 2)} درجه، آستانه ${formatFixed(threshold, 1)}). " +
            "هیچ عددی میانگین گرفته نشد؛ هر دو مقدار جدا گزارش می‌شوند."

    fun asMap(): Map<String, Any?> = linkedMapOf(
        "metrics" to listOf(metricA, metricB),
        "values" to listOf(valueA, valueB),
        "delta" to roundTo(delta, 3),
        "threshold" to threshold,
        "note_fa" to noteFa,
    )
}

/** Everything the three captures produced, plus the summary card. */
data class MultiViewReport(
    val views: Map<ViewName, ViewReport>,
    val metrics: List<AggregatedMetric>,
    val conflicts: List<Conflict> = emptyList(),
    val summaryFa: String = "",
    val coverage: Map<String, Int> = emptyMap(),
    val limitations: List<String> = emptyList(),
) {
    val evaluatedMetrics: List<AggregatedMetric> get() = metrics.filter { it.evaluated }
    val blockedMetrics: List<AggregatedMetric> get() = metrics.filterNot { it.evaluated }

    fun metric(metricId: String): AggregatedMetric =
        metrics.firstOrNull { it.metricId == metricId } ?: throw NoSuchElementException(metricId)

    fun view(view: ViewName): ViewReport? = views[view]

    fun asMap(): Map<String, Any?> = linkedMapOf(
        "summary_fa" to summaryFa,
        "coverage" to coverage,
        "views" to views.mapValues { (_, report) ->
            linkedMapOf(
                "state" to report.state.wire,
                "state_label_fa" to report.state.labelFa,
                "messages_fa" to report.messagesFa,
                "evaluated" to report.evaluatedIds,
            )
        },
        "metrics" to metrics.map { it.asMap() },
        "conflicts" to conflicts.map { it.asMap() },
        "limitations" to limitations,
    )
}

private fun metricFromView(spec: MetricSpec, report: ViewReport): Triple<Measurement?, MetricStatus, String?> {
    val measurement = report.metricsById[spec.metricId]
        ?: return Triple(null, MetricStatus.PROCESSING_FAILED, "metric_missing_from_view")
    if (report.state in setOf(
            CaptureState.NOT_UPLOADED,
            CaptureState.UPLOADED,
            CaptureState.QUALITY_CHECKING,
        )
    ) {
        return Triple(null, MetricStatus.NOT_EVALUABLE, "view_state_" + report.state.wire.lowercase())
    }
    return Triple(measurement, metricStatusFor(measurement), measurement.reason)
}

/** Combine independent view reports without inventing or averaging values. */
fun aggregate(
    views: Map<ViewName, ViewReport>,
    conflictThreshold: Double = AGGREGATE_CONFLICT_THRESHOLD_DEG,
): MultiViewReport {
    val metrics = ArrayList<AggregatedMetric>(CATALOG.size)

    for (spec in CATALOG) {
        if (!spec.evaluable) {
            metrics += AggregatedMetric(
                metricId = spec.metricId,
                nameFa = spec.nameFa,
                unit = spec.unit,
                status = MetricStatus.NOT_EVALUABLE,
                reason = spec.notEvaluableReason,
                limitations = spec.limitations,
                registryStatus = spec.registryStatus,
            )
            continue
        }
        val report = spec.view?.let { views[it] }
        if (report == null) {
            metrics += AggregatedMetric(
                metricId = spec.metricId,
                nameFa = spec.nameFa,
                unit = spec.unit,
                status = MetricStatus.UNSUPPORTED_VIEW,
                reason = "view_not_provided",
                requiredView = spec.view,
                limitations = spec.limitations,
                registryStatus = spec.registryStatus,
            )
            continue
        }
        val (measurement, status, reason) = metricFromView(spec, report)
        metrics += AggregatedMetric(
            metricId = spec.metricId,
            nameFa = spec.nameFa,
            unit = spec.unit,
            status = status,
            value = if (status == MetricStatus.EVALUATED && measurement != null) measurement.value else null,
            reason = reason,
            sourceViews = listOf(spec.view),
            requiredView = spec.view,
            limitations = spec.limitations,
            registryStatus = spec.registryStatus,
        )
    }

    val byId = metrics.associateBy { it.metricId }
    val conflicts = ArrayList<Conflict>()
    for ((metricA, metricB) in CROSS_VIEW_PAIRS) {
        val first = byId.getValue(metricA)
        val second = byId.getValue(metricB)
        if (!(first.evaluated && second.evaluated)) continue
        val delta = kotlin.math.abs(first.value!!) - kotlin.math.abs(second.value!!)
        if (kotlin.math.abs(delta) > conflictThreshold) {
            conflicts += Conflict(
                metricA = metricA,
                metricB = metricB,
                valueA = first.value!!,
                valueB = second.value!!,
                delta = delta,
                threshold = conflictThreshold,
            )
        }
    }

    val coverage = LinkedHashMap<String, Int>()
    coverage["evaluated"] = metrics.count { it.evaluated }
    coverage["not_evaluated"] = metrics.count { !it.evaluated }
    coverage["total"] = metrics.size
    for (status in MetricStatus.entries) {
        if (status == MetricStatus.EVALUATED) continue
        coverage[status.wire.lowercase()] = metrics.count { it.status == status }
    }

    val limitations = collectLimitations(views, metrics)
    val summary = buildSummaryFa(views, metrics, conflicts, coverage)
    return MultiViewReport(
        views = LinkedHashMap(views),
        metrics = metrics,
        conflicts = conflicts,
        summaryFa = summary,
        coverage = coverage,
        limitations = limitations,
    )
}

private fun collectLimitations(
    views: Map<ViewName, ViewReport>,
    metrics: List<AggregatedMetric>,
): List<String> {
    val texts = ArrayList<String>()
    for (report in views.values) {
        for (message in report.messagesFa) {
            if (message !in texts) texts += message
        }
    }
    texts += "شاخص‌های کیفوز، لوردوز، اسکولیوز، چرخش لگن، اختلاف طول پا و انحنای ستون فقرات " +
        "از تصویر دوبعدی ارزیابی نمی‌شوند؛ وجود سه تصویر این محدودیت را برطرف نمی‌کند."
    return texts
}

/**
 * A short Persian paragraph built only from what actually happened.
 *
 * `views` iteration order is the order the caller supplied the captures in; the
 * fixture suite pins it so the text matches the Python implementation exactly.
 */
fun buildSummaryFa(
    views: Map<ViewName, ViewReport>,
    metrics: List<AggregatedMetric>,
    conflicts: List<Conflict>,
    coverage: Map<String, Int>,
): String {
    if (views.isEmpty()) {
        return "هیچ تصویری برای ارزیابی دریافت نشد؛ گزارشی از وضعیت بدن تولید نشد."
    }

    val accepted = views.filterValues { it.state == CaptureState.ACCEPTED }.keys.toList()
    val failed = views.filterValues {
        it.state == CaptureState.NEEDS_RETAKE || it.state == CaptureState.PROCESSING_FAILED
    }.keys.toList()
    val missing = ViewName.entries.filter { it !in views.keys }

    val parts = ArrayList<String>()
    if (accepted.isNotEmpty()) {
        parts += "تصاویر " + joinFa(accepted.map { it.reportLabelFa }) + " از نظر فنی قابل پردازش بودند."
    }
    if (failed.isNotEmpty()) {
        val details = failed.joinToString("؛ ") { "${it.reportLabelFa}: ${STATE_LABEL_FA.getValue(views.getValue(it).state)}" }
        parts += "برای این نماها ارزیابی انجام نشد ($details)."
    }
    if (missing.isNotEmpty()) {
        parts += "تصویری برای " + joinFa(missing.map { it.reportLabelFa }) + " دریافت نشد."
    }
    if (accepted.isEmpty()) {
        parts += "هیچ شاخصی ارزیابی نشد و هیچ عددی تولید نشد."
    }
    parts += "${toPersianDigits(coverage["evaluated"] ?: 0)} شاخص ارزیابی شد و " +
        "${toPersianDigits(coverage["not_evaluated"] ?: 0)} شاخص ارزیابی نشد."
    if (conflicts.isNotEmpty()) {
        parts += "${toPersianDigits(conflicts.size)} تعارض بین دو نما ثبت شد؛ هیچ مقداری میانگین گرفته نشد."
    }
    parts += "این گزارش توصیفی-هندسی است و ابزار تشخیص پزشکی نیست."
    return parts.joinToString(" ")
}
