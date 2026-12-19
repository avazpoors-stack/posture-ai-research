package ir.postureai.android.pose

import android.content.Context
import android.net.Uri
import java.io.File

/** Where a Pose Landmarker bundle comes from, decided at runtime and reported. */
sealed interface PoseModelSource {
    /** Shipped inside the APK by `:app:downloadPoseModel` during the build. */
    data class Bundled(val assetPath: String) : PoseModelSource

    /** Imported by the user from device storage (fully offline afterwards). */
    data class Installed(val file: File) : PoseModelSource

    /** Nothing available: the app says so and produces no geometry. */
    data object Missing : PoseModelSource
}

/**
 * Locates the MediaPipe Pose Landmarker bundle.
 *
 * Order: a user-installed file wins (so a researcher can swap models), then the
 * bundled asset. Nothing is downloaded at runtime: an APK built without the model
 * explains how to add it instead of pretending pose extraction works.
 */
class PoseModelStore(private val context: Context) {
    private val directory = File(context.filesDir, "models").apply { mkdirs() }

    companion object {
        const val ASSET_PATH = "models/pose_landmarker_full.task"
        const val FILE_NAME = "pose_landmarker.task"
        const val MIN_BYTES = 1_000_000L
    }

    fun installedFile(): File? =
        File(directory, FILE_NAME).takeIf { it.isFile && it.length() > MIN_BYTES }

    fun bundledAsset(): String? {
        val listed = try {
            context.assets.list("models")?.toList() ?: emptyList()
        } catch (error: Exception) {
            emptyList()
        }
        val name = ASSET_PATH.substringAfterLast('/')
        return ASSET_PATH.takeIf { listed.contains(name) }
    }

    fun source(): PoseModelSource = when {
        installedFile() != null -> PoseModelSource.Installed(installedFile()!!)
        bundledAsset() != null -> PoseModelSource.Bundled(bundledAsset()!!)
        else -> PoseModelSource.Missing
    }

    fun statusFa(): String = when (val current = source()) {
        is PoseModelSource.Bundled -> "مدل نقاط بدن همراه برنامه نصب شده است."
        is PoseModelSource.Installed -> "مدل نقاط بدن از فایل نصب‌شده استفاده می‌کند (${current.file.length() / 1024} کیلوبایت)."
        PoseModelSource.Missing -> "مدل نقاط بدن نصب نشده است؛ تحلیل هندسی انجام نمی‌شود."
    }

    /** Copy a picked `.task` file into app storage. Returns null on failure. */
    fun install(uri: Uri): Boolean {
        return try {
            val target = File(directory, FILE_NAME)
            context.contentResolver.openInputStream(uri)?.use { input ->
                target.outputStream().use { output -> input.copyTo(output) }
            } ?: return false
            if (target.length() <= MIN_BYTES) {
                target.delete()
                false
            } else {
                true
            }
        } catch (error: Exception) {
            false
        }
    }

    fun remove() {
        File(directory, FILE_NAME).delete()
    }
}
