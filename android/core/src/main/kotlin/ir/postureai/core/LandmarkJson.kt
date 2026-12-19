/* Landmark interchange, byte-compatible with
 * `src/posture_ai/lab/pose_engine.py::export_landmarks`.
 *
 * The same document is written by the Python tools, by the Android app (for
 * reproducibility) and by the parity fixtures, so a stored analysis can be
 * re-rendered on either side without touching an image.
 */
package ir.postureai.core

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
data class LandmarkDto(
    val name: String,
    val x: Double,
    val y: Double,
    val z: Double = 0.0,
    val visibility: Double = 1.0,
    val presence: Double = 1.0,
)

@Serializable
data class LandmarkSetDto(
    val width: Int,
    val height: Int,
    val landmarks: List<LandmarkDto> = emptyList(),
)

/** BlazePose ordering, identical to `pose_engine.BLAZEPOSE_NAMES`. */
val BLAZEPOSE_NAMES: List<String> = listOf(
    "nose", "left_eye_inner", "left_eye", "left_eye_outer", "right_eye_inner",
    "right_eye", "right_eye_outer", "left_ear", "right_ear", "mouth_left",
    "mouth_right", "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_pinky", "right_pinky", "left_index",
    "right_index", "left_thumb", "right_thumb", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle", "left_heel",
    "right_heel", "left_foot_index", "right_foot_index",
)

/** Skeleton edges used by the overlay; identical to `pose_engine.SKELETON_CONNECTIONS`. */
val SKELETON_CONNECTIONS: List<Pair<String, String>> = listOf(
    "left_shoulder" to "right_shoulder",
    "left_shoulder" to "left_elbow",
    "left_elbow" to "left_wrist",
    "right_shoulder" to "right_elbow",
    "right_elbow" to "right_wrist",
    "left_shoulder" to "left_hip",
    "right_shoulder" to "right_hip",
    "left_hip" to "right_hip",
    "left_hip" to "left_knee",
    "left_knee" to "left_ankle",
    "right_hip" to "right_knee",
    "right_knee" to "right_ankle",
    "nose" to "left_ear",
    "nose" to "right_ear",
    "nose" to "left_shoulder",
    "nose" to "right_shoulder",
)

object LandmarkCodec {
    private val json = Json { ignoreUnknownKeys = true; prettyPrint = false }

    fun parse(text: String): LandmarkSet {
        val dto = json.decodeFromString(LandmarkSetDto.serializer(), text)
        return LandmarkSet(
            imageWidth = dto.width,
            imageHeight = dto.height,
            landmarks = dto.landmarks.map {
                Landmark(
                    name = it.name, x = it.x, y = it.y, z = it.z,
                    visibility = it.visibility, presence = it.presence,
                )
            },
        )
    }

    /** Serialize exactly like the Python `export_landmarks` (6 / 4 decimals). */
    fun export(landmarks: LandmarkSet): String {
        val dto = LandmarkSetDto(
            width = landmarks.imageWidth,
            height = landmarks.imageHeight,
            landmarks = landmarks.landmarks.map {
                LandmarkDto(
                    name = it.name,
                    x = roundTo(it.x, 6),
                    y = roundTo(it.y, 6),
                    z = roundTo(it.z, 6),
                    visibility = roundTo(it.visibility, 4),
                    presence = roundTo(it.presence, 4),
                )
            },
        )
        return json.encodeToString(LandmarkSetDto.serializer(), dto)
    }

    /** JSON map form used by the in-app exports (same shape as the Python dict). */
    fun exportMap(landmarks: LandmarkSet): Map<String, Any> = linkedMapOf(
        "width" to landmarks.imageWidth,
        "height" to landmarks.imageHeight,
        "landmarks" to landmarks.landmarks.map {
            linkedMapOf(
                "name" to it.name,
                "x" to roundTo(it.x, 6),
                "y" to roundTo(it.y, 6),
                "z" to roundTo(it.z, 6),
                "visibility" to roundTo(it.visibility, 4),
                "presence" to roundTo(it.presence, 4),
            )
        },
    )
}

/** In-memory pose backend contract (mirrors `pose_engine.PoseBackend`). */
interface PoseBackend {
    val name: String
    fun available(): Pair<Boolean, String?>
    fun extract(imageBytes: ByteArray): PoseEstimate
}

/** Explicit no-op backend so the rest of the pipeline stays testable. */
class UnavailableBackend(private val reasonCode: String) : PoseBackend {
    override val name: String = "unavailable"
    override fun available(): Pair<Boolean, String?> = false to reasonCode
    override fun extract(imageBytes: ByteArray): PoseEstimate =
        PoseEstimate(backend = name, status = "unavailable", reason = reasonCode)
}

/** Replays landmarks exported earlier. Used by tests and by re-rendering stored analyses. */
class JsonLandmarkBackend(private val document: String) : PoseBackend {
    override val name: String = "json_landmarks"

    override fun available(): Pair<Boolean, String?> =
        try {
            LandmarkCodec.parse(document); true to null
        } catch (error: Exception) {
            false to "landmark_document_invalid"
        }

    override fun extract(imageBytes: ByteArray): PoseEstimate {
        val (ok, reason) = available()
        if (!ok) return PoseEstimate(backend = name, status = "unavailable", reason = reason)
        return PoseEstimate(backend = name, landmarks = LandmarkCodec.parse(document))
    }
}
