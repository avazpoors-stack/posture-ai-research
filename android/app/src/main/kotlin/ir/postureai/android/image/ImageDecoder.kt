package ir.postureai.android.image

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Matrix
import androidx.exifinterface.media.ExifInterface
import java.io.ByteArrayInputStream

/**
 * Decode bytes into a normalized bitmap, mirroring `image_service.load_image`.
 *
 * What is preserved from the Python stage:
 *  - rotation is applied from EXIF and the metadata is then discarded (a new
 *    bitmap carries pixels only, so GPS/EXIF can never reach a report);
 *  - unsupported or corrupt input returns `null`, which the pipeline turns into
 *    an explicit `image_unreadable` failure — never a substitute image;
 *  - oversized captures are subsampled for memory, not cropped or stretched.
 *
 * Deviation (documented in ARCHITECTURE_FA.md): decoding is bounded to 2048 px on
 * the long edge, so a 4000 px capture is analysed at 2048 px. Both quality
 * resolution thresholds (720x960 and 1080x1440) are far below that bound.
 */
object ImageDecoder {
    const val MAX_ANALYSIS_DIMENSION = 2048
    const val POSE_DIMENSION = 1600
    const val THUMBNAIL_DIMENSION = 480

    data class Decoded(
        val bitmap: Bitmap,
        val exifOrientationApplied: Boolean,
        val sourceWidth: Int,
        val sourceHeight: Int,
    )

    fun decode(bytes: ByteArray): Decoded? {
        if (bytes.isEmpty()) return null
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        try {
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        } catch (error: Exception) {
            return null
        }
        if (bounds.outWidth <= 0 || bounds.outHeight <= 0) return null

        val options = BitmapFactory.Options().apply {
            inSampleSize = sampleSize(bounds.outWidth, bounds.outHeight, MAX_ANALYSIS_DIMENSION)
            inPreferredConfig = Bitmap.Config.ARGB_8888
        }
        val decoded = try {
            BitmapFactory.decodeByteArray(bytes, 0, bytes.size, options)
        } catch (error: OutOfMemoryError) {
            null
        } catch (error: Exception) {
            null
        } ?: return null

        val orientation = try {
            ExifInterface(ByteArrayInputStream(bytes))
                .getAttributeInt(ExifInterface.TAG_ORIENTATION, ExifInterface.ORIENTATION_NORMAL)
        } catch (error: Exception) {
            ExifInterface.ORIENTATION_NORMAL
        }
        val normalized = applyOrientation(decoded, orientation)
        return Decoded(
            bitmap = normalized,
            exifOrientationApplied = orientation != ExifInterface.ORIENTATION_NORMAL,
            sourceWidth = bounds.outWidth,
            sourceHeight = bounds.outHeight,
        )
    }

    private fun sampleSize(width: Int, height: Int, limit: Int): Int {
        var sample = 1
        var largest = maxOf(width, height)
        while (largest / 2 >= limit) {
            largest /= 2
            sample *= 2
        }
        return sample
    }

    private fun applyOrientation(bitmap: Bitmap, orientation: Int): Bitmap {
        val matrix = Matrix()
        when (orientation) {
            ExifInterface.ORIENTATION_ROTATE_90 -> matrix.postRotate(90f)
            ExifInterface.ORIENTATION_ROTATE_180 -> matrix.postRotate(180f)
            ExifInterface.ORIENTATION_ROTATE_270 -> matrix.postRotate(270f)
            ExifInterface.ORIENTATION_FLIP_HORIZONTAL -> matrix.postScale(-1f, 1f)
            ExifInterface.ORIENTATION_FLIP_VERTICAL -> matrix.postScale(1f, -1f)
            ExifInterface.ORIENTATION_TRANSPOSE -> {
                matrix.postRotate(90f); matrix.postScale(-1f, 1f)
            }
            ExifInterface.ORIENTATION_TRANSVERSE -> {
                matrix.postRotate(270f); matrix.postScale(-1f, 1f)
            }
            else -> return bitmap
        }
        val rotated = Bitmap.createBitmap(bitmap, 0, 0, bitmap.width, bitmap.height, matrix, true)
        if (rotated != bitmap) bitmap.recycle()
        return rotated
    }

    /** Downscale for pose extraction or preview; keeps the aspect ratio. */
    fun scaleDown(bitmap: Bitmap, limit: Int): Bitmap {
        val largest = maxOf(bitmap.width, bitmap.height)
        if (largest <= limit) return bitmap
        val ratio = limit.toDouble() / largest
        val width = (bitmap.width * ratio).toInt().coerceAtLeast(1)
        val height = (bitmap.height * ratio).toInt().coerceAtLeast(1)
        return Bitmap.createScaledBitmap(bitmap, width, height, true)
    }
}
