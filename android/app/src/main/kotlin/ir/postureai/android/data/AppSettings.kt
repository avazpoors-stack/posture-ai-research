package ir.postureai.android.data

import android.content.Context

/**
 * User-visible preferences only. There is deliberately no setting that changes a
 * scientific threshold: the quality gate, visibility floor and view rules come
 * from the research policy and are not user-tunable.
 */
class AppSettings(context: Context) {
    private val prefs = context.getSharedPreferences("posture_ai_settings", Context.MODE_PRIVATE)

    /** Off by default: photographs are dropped as soon as the analysis finishes. */
    var keepImages: Boolean
        get() = prefs.getBoolean(KEY_KEEP_IMAGES, false)
        set(value) = prefs.edit().putBoolean(KEY_KEEP_IMAGES, value).apply()

    var visionModelFile: String?
        get() = prefs.getString(KEY_VISION_MODEL, null)
        set(value) = prefs.edit().putString(KEY_VISION_MODEL, value).apply()

    var lastSessionId: String?
        get() = prefs.getString(KEY_LAST_SESSION, null)
        set(value) = prefs.edit().putString(KEY_LAST_SESSION, value).apply()

    private companion object {
        const val KEY_KEEP_IMAGES = "keep_images"
        const val KEY_VISION_MODEL = "vision_model_file"
        const val KEY_LAST_SESSION = "last_session"
    }
}
