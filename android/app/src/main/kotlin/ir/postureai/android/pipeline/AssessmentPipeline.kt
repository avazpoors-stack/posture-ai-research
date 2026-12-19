package ir.postureai.android.pipeline

import android.graphics.Bitmap
import android.os.SystemClock
import ir.postureai.android.image.ImageDecoder
import ir.postureai.android.image.QualityRunner
import ir.postureai.android.pose.MediaPipePoseExtractor
import ir.postureai.core.FramingSettings
import ir.postureai.core.ImageQuality
import ir.postureai.core.LandmarkSet
import ir.postureai.core.ViewName
import ir.postureai.core.ViewReport
import ir.postureai.core.analyzeView
import ir.postureai.core.qualityBlocksMeasurement
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/**
 * One capture in, one honest per-view result out.
 *
 * The order is the research order (see `:core` `analyzeView`): decode →
 * quality gate → pose → framing → view check → geometry. Nothing that could
 * produce a number happens if an earlier stage says no.
 */
class AssessmentPipeline(
    private val poseExtractor: MediaPipePoseExtractor,
    private val settings: FramingSettings = FramingSettings(),
) {
    data class Outcome(
        val report: ViewReport,
        val landmarks: LandmarkSet?,
        val quality: ImageQuality?,
        val thumbnail: Bitmap?,
        val poseBackend: String,
        val poseReason: String?,
        val elapsedMs: Long,
    )

    suspend fun analyze(view: ViewName, bytes: ByteArray): Outcome = withContext(Dispatchers.Default) {
        val started = SystemClock.elapsedRealtime()
        val decoded = ImageDecoder.decode(bytes)
            ?: return@withContext Outcome(
                report = analyzeView(
                    view = view,
                    quality = null,
                    landmarks = null,
                    decodeFailed = true,
                    settings = settings,
                ),
                landmarks = null,
                quality = null,
                thumbnail = null,
                poseBackend = "none",
                poseReason = "image_unreadable",
                elapsedMs = SystemClock.elapsedRealtime() - started,
            )

        val bitmap = decoded.bitmap
        var working: Bitmap? = null
        try {
            val quality = QualityRunner.assess(bitmap)
            val thumbnail = ImageDecoder.scaleDown(bitmap, ImageDecoder.THUMBNAIL_DIMENSION)
            if (qualityBlocksMeasurement(quality)) {
                // A picture below q2 never reaches pose extraction or geometry.
                val report = analyzeView(
                    view = view,
                    quality = quality,
                    landmarks = null,
                    poseUnavailableReason = "capture_quality_below_q2_measurement_blocked",
                    settings = settings,
                )
                return@withContext Outcome(
                    report = report,
                    landmarks = null,
                    quality = quality,
                    thumbnail = thumbnail,
                    poseBackend = "skipped",
                    poseReason = "capture_quality_below_q2_measurement_blocked",
                    elapsedMs = SystemClock.elapsedRealtime() - started,
                )
            }
            working = ImageDecoder.scaleDown(bitmap, ImageDecoder.POSE_DIMENSION)
            val pose = poseExtractor.extract(working)
            val report = analyzeView(
                view = view,
                quality = quality,
                landmarks = pose.landmarks,
                pose = pose,
                poseUnavailableReason = pose.reason,
                settings = settings,
            )
            Outcome(
                report = report,
                landmarks = pose.landmarks,
                quality = quality,
                thumbnail = thumbnail,
                poseBackend = pose.backend,
                poseReason = pose.reason,
                elapsedMs = SystemClock.elapsedRealtime() - started,
            )
        } finally {
            // Buffers are released immediately; only the small thumbnail survives.
            if (working != null && working != bitmap) working.recycle()
            bitmap.recycle()
        }
    }
}
