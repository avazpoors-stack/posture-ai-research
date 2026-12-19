package ir.postureai.android.vision

import android.content.Context
import android.net.Uri
import ir.postureai.android.data.AppSettings
import ir.postureai.core.VisionModelDescriptor
import ir.postureai.core.VisionModels
import java.io.File

/**
 * Vision-language model files.
 *
 * The model is *never* inside the APK: an int4 Gemma bundle is gigabytes, its
 * licence is not redistributable without accepting the Gemma terms, and bundling
 * it would make the download useless for users who do not want it. The app
 * therefore accepts a model file the user installs, remembers the choice, and
 * reports the exact path it loaded.
 */
class VisionModelStore(
    private val context: Context,
    private val settings: AppSettings,
) {
    constructor(context: Context) : this(context, AppSettings(context))

    private val directory = File(context.filesDir, "vision").apply { mkdirs() }

    fun installedFile(): File? {
        val name = settings.visionModelFile ?: return null
        val file = File(directory, name)
        return file.takeIf { it.isFile && it.length() > MIN_BYTES }
    }

    fun descriptor(): VisionModelDescriptor? {
        val file = installedFile() ?: return null
        return VisionModels.candidates.firstOrNull { it.fileName == file.name }
    }

    fun statusFa(): String {
        val file = installedFile() ?: return "مدل تصویری نصب نشده است."
        val megabytes = file.length() / (1024 * 1024)
        return "مدل نصب‌شده: ${file.name} ($megabytes مگابایت)"
    }

    /** Import a `.task` / `.litertlm` file the user picked. */
    fun install(uri: Uri): String? {
        return try {
            val displayName = queryName(uri) ?: "vision_model.task"
            val safeName = displayName.replace(Regex("[^A-Za-z0-9._-]"), "_")
            val target = File(directory, safeName)
            context.contentResolver.openInputStream(uri)?.use { input ->
                target.outputStream().use { output -> input.copyTo(output) }
            } ?: return null
            if (target.length() <= MIN_BYTES) {
                target.delete()
                null
            } else {
                settings.visionModelFile = target.name
                target.name
            }
        } catch (error: Exception) {
            null
        }
    }

    fun remove() {
        installedFile()?.delete()
        settings.visionModelFile = null
    }

    private fun queryName(uri: Uri): String? = try {
        context.contentResolver.query(uri, null, null, null, null)?.use { cursor ->
            val index = cursor.getColumnIndex(android.provider.OpenableColumns.DISPLAY_NAME)
            if (index >= 0 && cursor.moveToFirst()) cursor.getString(index) else null
        }
    } catch (error: Exception) {
        null
    }

    private companion object {
        const val MIN_BYTES = 50L * 1024 * 1024 // a real quantised model is far larger
    }
}
