/* Ported from src/posture_ai/lab/contracts.py.
 *
 * Every value keeps its provenance. A number can only come from the geometry
 * engine; text can only come from a named source. Missing data becomes
 * `NOT_ASSESSABLE` with a machine-readable reason, never a zero.
 */
package ir.postureai.core

/** Flow state of one analysis. Mirrors `LabStatus`. */
enum class LabStatus(val wire: String) {
    COMPLETED_GEOMETRY_ONLY("completed_geometry_only"),
    COMPLETED_WITH_VISION("completed_with_vision"),
    RETAKE_REQUIRED("retake_required"),
    NOT_ASSESSABLE("not_assessable"),
}

enum class MeasurementStatus(val wire: String) { VALID("valid"), NOT_ASSESSABLE("not_assessable") }

enum class MeasurementProvenance(val wire: String) { GEOMETRY_ENGINE("geometry_engine") }

enum class ObservationSource(val wire: String) {
    VISION_MODEL("vision_model"),
    GEOMETRY_ENGINE("geometry_engine"),
    PROTOCOL("protocol"),
}

enum class QualityStatus(val wire: String) {
    Q0_UNUSABLE("q0_unusable"),
    Q1_RETAKE_REQUIRED("q1_retake_required"),
    Q2_ACCEPTABLE("q2_acceptable"),
    Q3_PROTOCOL_COMPLIANT("q3_protocol_compliant"),
}

val QUALITY_ORDER: List<QualityStatus> = listOf(
    QualityStatus.Q0_UNUSABLE,
    QualityStatus.Q1_RETAKE_REQUIRED,
    QualityStatus.Q2_ACCEPTABLE,
    QualityStatus.Q3_PROTOCOL_COMPLIANT,
)

/**
 * A landmark is treated as *observed* only above this visibility. Between the
 * measurement floor (0.6 in the quality policy) and this value the model is
 * guessing: the coordinate exists but nobody saw the point. Geometry must not
 * be computed from a guess.
 */
const val OBSERVED_VISIBILITY_MIN: Double = 0.70

/** One normalized BlazePose-style landmark (x, y in [0, 1]). */
data class Landmark(
    val name: String,
    val x: Double,
    val y: Double,
    val z: Double = 0.0,
    val visibility: Double = 0.0,
    val presence: Double = 0.0,
) {
    val usable: Boolean get() = visibility > 0.0 && presence >= 0.0

    fun isObserved(minimum: Double = OBSERVED_VISIBILITY_MIN): Boolean = visibility >= minimum

    val observationState: String get() = if (isObserved()) "observed" else "estimated"
}

/** Normalized landmarks plus the image size they were normalized against. */
class LandmarkSet(
    val imageWidth: Int,
    val imageHeight: Int,
    val landmarks: List<Landmark> = emptyList(),
) {
    private val byName: Map<String, Landmark> = buildMap {
        for (item in landmarks) putIfAbsent(item.name, item) // first match, like Python
    }

    fun get(name: String): Landmark? = byName[name]

    fun visible(name: String, minimum: Double): Landmark? =
        get(name)?.takeIf { it.visibility >= minimum }

    fun observed(name: String, minimum: Double = OBSERVED_VISIBILITY_MIN): Landmark? =
        get(name)?.takeIf { it.isObserved(minimum) }

    /**
     * Map each requested landmark to observed / estimated / missing.
     * `estimated` means the model returned a coordinate it is not confident it
     * saw — typically a limb hidden by loose clothing, a coat or a manteau.
     */
    fun observationStates(
        names: List<String>,
        minimum: Double = OBSERVED_VISIBILITY_MIN,
    ): Map<String, String> {
        val states = LinkedHashMap<String, String>()
        for (name in names) {
            val item = get(name)
            states[name] = when {
                item == null -> "missing"
                item.isObserved(minimum) -> "observed"
                else -> "estimated"
            }
        }
        return states
    }
}

/** Candidate image-quality assessment (heuristics, not validated thresholds). */
data class ImageQuality(
    val status: QualityStatus,
    val width: Int,
    val height: Int,
    val sharpness: Double,
    val brightness: Double,
    val contrast: Double,
    val reasons: List<String> = emptyList(),
    val details: Map<String, String> = emptyMap(),
)

/** Result of a pose backend, including the backend identity for provenance. */
data class PoseEstimate(
    val backend: String,
    val landmarks: LandmarkSet? = null,
    val status: String = "ok",
    val reason: String? = null,
) {
    val available: Boolean get() = landmarks != null && status == "ok"
}

/** One geometric value or an explicit not_assessable outcome. */
data class Measurement(
    val measurementId: String,
    val nameFa: String,
    val unit: String,
    val status: MeasurementStatus,
    val value: Double? = null,
    val reason: String? = null,
    val registryId: String? = null,
    val registryStatus: String = "not_registered_display_only",
    val formula: String? = null,
    val limitations: List<String> = emptyList(),
    val provenance: MeasurementProvenance = MeasurementProvenance.GEOMETRY_ENGINE,
) {
    val isValid: Boolean get() = status == MeasurementStatus.VALID && value != null
}

/** A qualitative statement that carries its source. */
data class Observation(
    val source: ObservationSource,
    val region: String,
    val text: String,
    val confidence: String? = null,
)

/** Strictly limited output accepted from the vision-language model. */
data class VisionOutput(
    val model: String,
    val imageDescription: String,
    val observations: List<Observation> = emptyList(),
    val notVisible: List<String> = emptyList(),
    val captureIssues: List<String> = emptyList(),
    val limits: List<String> = emptyList(),
    val rejectedClaims: List<String> = emptyList(),
    val status: String = "ok",
    val reason: String? = null,
)
