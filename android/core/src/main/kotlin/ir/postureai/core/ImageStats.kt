/* Image statistics for the quality gate, ported from the Pillow pipeline in
 * `src/posture_ai/lab/image_service.py`.
 *
 * The Python stage computes three numbers from the pixels:
 *   brightness = mean of the grayscale channel,
 *   contrast   = population std-dev of the grayscale channel,
 *   sharpness  = std-dev of a 3x3 FIND_EDGES convolution on a 512px-wide copy.
 *
 * Reproduced here with the same luminance weights, the same edge kernel, the same
 * sample width and the same population std-dev. Small differences are possible
 * because Pillow's bilinear downscale uses a scaled support; the parity test
 * therefore allows a documented tolerance on the three numbers while the
 * resulting quality *classification* must match exactly.
 */
package ir.postureai.core

import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sqrt

data class GrayImage(val width: Int, val height: Int, val pixels: ByteArray) {
    val size: Int get() = width * height
}

object ImageStats {
    /** Pillow's `L24` conversion: ITU-R 601-2 done in fixed point like libImaging. */
    fun toGray(argb: IntArray, width: Int, height: Int): GrayImage {
        require(argb.size >= width * height) { "argb buffer is smaller than width*height" }
        val out = ByteArray(width * height)
        for (index in 0 until width * height) {
            val pixel = argb[index]
            val r = (pixel shr 16) and 0xFF
            val g = (pixel shr 8) and 0xFF
            val b = pixel and 0xFF
            out[index] = (((r * 19595 + g * 38470 + b * 7471 + 32768) shr 16) and 0xFF).toByte()
        }
        return GrayImage(width, height, out)
    }

    fun mean(gray: GrayImage): Double {
        if (gray.size == 0) return 0.0
        var sum = 0L
        for (value in gray.pixels) sum += (value.toInt() and 0xFF)
        return sum.toDouble() / gray.size
    }

    /** Population standard deviation, as `ImageStat.Stat.stddev` reports it. */
    fun stdDev(gray: GrayImage): Double {
        if (gray.size == 0) return 0.0
        val histogram = histogram(gray)
        val count = gray.size.toDouble()
        var total = 0.0
        for (index in 0..255) total += index * histogram[index]
        val mean = total / count
        var variance = 0.0
        for (index in 0..255) {
            val delta = index - mean
            variance += delta * delta * histogram[index]
        }
        return sqrt(variance / count)
    }

    private fun histogram(gray: GrayImage): DoubleArray {
        val histogram = DoubleArray(256)
        for (value in gray.pixels) histogram[value.toInt() and 0xFF] += 1.0
        return histogram
    }

    /** Bilinear resize to a target width, keeping the aspect ratio. */
    fun resizeToWidth(gray: GrayImage, targetWidth: Int): GrayImage {
        if (gray.width <= targetWidth) return gray
        val ratio = targetWidth.toDouble() / gray.width
        val targetHeight = max(1, (gray.height * ratio).roundToInt())
        val out = ByteArray(targetWidth * targetHeight)
        val scaleX = gray.width.toDouble() / targetWidth
        val scaleY = gray.height.toDouble() / targetHeight
        for (y in 0 until targetHeight) {
            val sourceY = (y + 0.5) * scaleY - 0.5
            val y0 = sourceY.toInt().coerceIn(0, gray.height - 1)
            val y1 = (y0 + 1).coerceAtMost(gray.height - 1)
            val fy = (sourceY - y0).coerceIn(0.0, 1.0)
            for (x in 0 until targetWidth) {
                val sourceX = (x + 0.5) * scaleX - 0.5
                val x0 = sourceX.toInt().coerceIn(0, gray.width - 1)
                val x1 = (x0 + 1).coerceAtMost(gray.width - 1)
                val fx = (sourceX - x0).coerceIn(0.0, 1.0)
                val p00 = gray.pixels[y0 * gray.width + x0].toInt() and 0xFF
                val p10 = gray.pixels[y0 * gray.width + x1].toInt() and 0xFF
                val p01 = gray.pixels[y1 * gray.width + x0].toInt() and 0xFF
                val p11 = gray.pixels[y1 * gray.width + x1].toInt() and 0xFF
                val top = p00 + (p10 - p00) * fx
                val bottom = p01 + (p11 - p01) * fx
                val value = top + (bottom - top) * fy
                out[y * targetWidth + x] = value.roundToInt().coerceIn(0, 255).toByte()
            }
        }
        return GrayImage(targetWidth, targetHeight, out)
    }

    /**
     * 3x3 FIND_EDGES convolution, replicating Pillow's kernel
     * (-1,-1,-1,-1,8,-1,-1,-1,-1) with scale 1 and offset 0, edge pixels
     * replicated at the border.
     */
    fun findEdges(gray: GrayImage): GrayImage {
        val width = gray.width
        val height = gray.height
        val out = ByteArray(width * height)
        val kernel = intArrayOf(-1, -1, -1, -1, 8, -1, -1, -1, -1)
        for (y in 0 until height) {
            for (x in 0 until width) {
                var total = 0
                var index = 0
                for (ky in -1..1) {
                    val sy = (y + ky).coerceIn(0, height - 1)
                    for (kx in -1..1) {
                        val sx = (x + kx).coerceIn(0, width - 1)
                        total += kernel[index] * (gray.pixels[sy * width + sx].toInt() and 0xFF)
                        index++
                    }
                }
                out[y * width + x] = total.coerceIn(0, 255).toByte()
            }
        }
        return GrayImage(width, height, out)
    }

    /** Sharpness proxy: std-dev of the edge image, `round(..., 2)` like Python. */
    fun sharpness(gray: GrayImage): Double {
        val sample = resizeToWidth(gray, QualityPolicy.SHARPNESS_SAMPLE_WIDTH)
        return roundHalfEven(stdDev(findEdges(sample)), 2)
    }

    /** Everything the policy needs, from one decoded frame. */
    fun assess(argb: IntArray, width: Int, height: Int): ImageQuality {
        val gray = toGray(argb, width, height)
        val brightness = roundHalfEven(mean(gray), 2)
        val contrast = roundHalfEven(stdDev(gray), 2)
        val sharpnessValue = sharpness(gray)
        return assessQuality(width, height, sharpnessValue, brightness, contrast)
    }
}

/** Tolerance used by the parity test between Pillow and this implementation. */
object ImageStatsTolerance {
    const val BRIGHTNESS = 0.05
    const val CONTRAST = 0.2
    const val SHARPNESS = 1.5
}

internal fun absoluteDifference(a: Double, b: Double): Double = abs(a - b)

internal fun clampByte(value: Int): Int = min(255, max(0, value))
