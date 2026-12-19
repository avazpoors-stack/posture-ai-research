package ir.postureai.android.image

import android.graphics.Bitmap
import ir.postureai.core.ImageQuality
import ir.postureai.core.ImageStats

/**
 * Runs the *same* quality gate as the Python lab: three statistics from the
 * decoded pixels, classified by the shared policy.
 */
object QualityRunner {
    fun assess(bitmap: Bitmap): ImageQuality {
        val width = bitmap.width
        val height = bitmap.height
        val argb = IntArray(width * height)
        bitmap.getPixels(argb, 0, width, 0, 0, width, height)
        return ImageStats.assess(argb, width, height)
    }
}
