package ir.postureai.android.pose

import android.content.Context
import android.graphics.Bitmap
import com.google.mediapipe.framework.image.BitmapImageBuilder
import com.google.mediapipe.tasks.core.BaseOptions
import com.google.mediapipe.tasks.vision.core.RunningMode
import com.google.mediapipe.tasks.vision.poselandmarker.PoseLandmarker
import ir.postureai.core.BLAZEPOSE_NAMES
import ir.postureai.core.Landmark
import ir.postureai.core.LandmarkSet
import ir.postureai.core.PoseEstimate
import java.io.File
import java.nio.ByteBuffer

/**
 * MediaPipe Tasks Vision Pose Landmarker (BlazePose), the same family of
 * landmarks the Python engine consumes.
 *
 * Guarantees kept from the research engine:
 *  - visibility and presence are carried through untouched;
 *  - no landmark is substituted, interpolated or mirrored;
 *  - "no pose" and "model missing" are distinct, explicit outcomes;
 *  - the landmarker is created lazily and released explicitly, so only one model
 *    is ever resident (thermal and memory requirement).
 */
class MediaPipePoseExtractor(private val context: Context, private val store: PoseModelStore) {

    companion object {
        const val BACKEND = "mediapipe_tasks_android"
    }

    private var landmarker: PoseLandmarker? = null
    private var loadedKey: String? = null

    @Synchronized
    fun availability(): Pair<Boolean, String?> = when (store.source()) {
        is PoseModelSource.Missing -> false to "pose_model_file_missing"
        else -> true to null
    }

    @Synchronized
    fun extract(bitmap: Bitmap): PoseEstimate {
        val source = store.source()
        if (source is PoseModelSource.Missing) {
            return PoseEstimate(backend = BACKEND, status = "unavailable", reason = "pose_model_file_missing")
        }
        val key = when (source) {
            is PoseModelSource.Bundled -> "asset:" + source.assetPath
            is PoseModelSource.Installed -> "file:" + source.file.absolutePath + ":" + source.file.length()
            PoseModelSource.Missing -> "missing"
        }
        try {
            if (landmarker == null || loadedKey != key) {
                close()
                landmarker = create(source)
                loadedKey = key
            }
            val detector = landmarker ?: return PoseEstimate(
                backend = BACKEND, status = "backend_error", reason = "pose_backend_unavailable",
            )
            val image = BitmapImageBuilder(bitmap).build()
            val result = detector.detect(image)
            val poses = result.landmarks()
            if (poses.isEmpty()) {
                return PoseEstimate(backend = BACKEND, status = "no_pose_detected", reason = "no_pose_detected")
            }
            val landmarks = poses[0].mapIndexed { index, item ->
                Landmark(
                    name = BLAZEPOSE_NAMES.getOrElse(index) { "landmark_$index" },
                    x = item.x().toDouble(),
                    y = item.y().toDouble(),
                    z = item.z().toDouble(),
                    visibility = item.visibility().orElse(0.0f).toDouble(),
                    presence = item.presence().orElse(1.0f).toDouble(),
                )
            }
            return PoseEstimate(
                backend = BACKEND,
                landmarks = LandmarkSet(bitmap.width, bitmap.height, landmarks),
                status = "ok",
            )
        } catch (error: Exception) {
            close()
            return PoseEstimate(
                backend = BACKEND,
                status = "backend_error",
                reason = "pose_backend_error:" + error.javaClass.simpleName,
            )
        }
    }

    private fun create(source: PoseModelSource): PoseLandmarker {
        val base = when (source) {
            is PoseModelSource.Bundled -> BaseOptions.builder()
                .setModelAssetPath(source.assetPath)
                .build()

            is PoseModelSource.Installed -> {
                val bytes: ByteArray = source.file.readBytes()
                BaseOptions.builder()
                    .setModelAssetBuffer(ByteBuffer.wrap(bytes))
                    .build()
            }

            PoseModelSource.Missing -> error("no pose model")
        }
        val options = PoseLandmarker.PoseLandmarkerOptions.builder()
            .setBaseOptions(base)
            .setRunningMode(RunningMode.IMAGE)
            .setNumPoses(1)
            .setMinPoseDetectionConfidence(0.5f)
            .setMinPosePresenceConfidence(0.5f)
            .setMinTrackingConfidence(0.5f)
            .build()
        return PoseLandmarker.createFromOptions(context, options)
    }

    /** Release the native model. Called when the app leaves the capture flow. */
    @Synchronized
    fun close() {
        try {
            landmarker?.close()
        } catch (error: Exception) {
            // closing an already-closed native handle must not crash the app
        }
        landmarker = null
        loadedKey = null
    }

    fun describeSource(): String = when (val source = store.source()) {
        is PoseModelSource.Bundled -> "bundled:" + source.assetPath
        is PoseModelSource.Installed -> "installed:" + File(source.file.name).name
        PoseModelSource.Missing -> "missing"
    }
}
