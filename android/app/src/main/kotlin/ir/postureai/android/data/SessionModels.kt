package ir.postureai.android.data

import kotlinx.serialization.Serializable

/**
 * A stored assessment session.
 *
 * Only derived results are stored: metric values produced by the geometry
 * engine, the states and reasons, and the rendered report. Landmarks are stored
 * so a result can be reproduced, and photographs are only referenced when the
 * user explicitly asked to keep them.
 */
@Serializable
data class SessionRecord(
    val id: String,
    val createdAt: String,
    val labVersion: String,
    val summaryFa: String,
    val coverage: Map<String, Int>,
    val metrics: List<MetricRecord>,
    val conflicts: List<ConflictRecord>,
    val limitations: List<String>,
    val views: List<ViewRecord>,
    val hindSights: List<String> = emptyList(),
    val html: String,
)

@Serializable
data class MetricRecord(
    val metricId: String,
    val nameFa: String,
    val unit: String,
    val unitFa: String,
    val status: String,
    val statusFa: String,
    val value: Double? = null,
    val valueText: String? = null,
    val reason: String? = null,
    val sourceViewsFa: String = "—",
    val limitations: List<String> = emptyList(),
)

@Serializable
data class ConflictRecord(val noteFa: String)

@Serializable
data class ViewRecord(
    val view: String,
    val labelFa: String,
    val state: String,
    val stateLabelFa: String,
    val qualityStatus: String? = null,
    val qualityLabelFa: String? = null,
    val width: Int = 0,
    val height: Int = 0,
    val sharpness: Double? = null,
    val brightness: Double? = null,
    val contrast: Double? = null,
    val messagesFa: List<String> = emptyList(),
    val evaluated: List<String> = emptyList(),
    val blocked: List<String> = emptyList(),
    val landmarksJson: String? = null,
    val occlusionEstimated: List<String> = emptyList(),
)

/** Row shown on the "previous reports" screen; cheap to load. */
data class SessionSummary(
    val id: String,
    val createdAtFa: String,
    val evaluated: Int,
    val total: Int,
    val acceptedViews: Int,
)
