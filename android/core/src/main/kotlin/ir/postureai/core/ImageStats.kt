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

    /**
     * Bilinear downscale to a target width, reproducing Pillow's resampler.
     *
     * `Image.resize(..., BILINEAR)` in Pillow is not a 2x2 interpolation: the
     * triangle filter is widened by the downscale factor (support 1.0 * scale),
     * every source pixel inside that support contributes, the weights are
     * normalised to 1, and the two passes run in 8-bit with `floor(v + 0.5)`.
     * Because the sharpness number is a standard deviation over the edge image,
     * a different resampler changes it by whole units — hence this exact port.
     */
    fun resizeToWidth(gray: GrayImage, targetWidth: Int): GrayImage {
        if (gray.width <= targetWidth) return gray
        val ratio = targetWidth.toDouble() / gray.width
        val targetHeight = max(1, (gray.height * ratio).toInt())
        val horizontal = coefficients(gray.width, targetWidth)
        val vertical = coefficients(gray.height, targetHeight)

        // Horizontal pass: 8-bit intermediate, exactly like Pillow's first pass.
        val intermediate = IntArray(gray.height * targetWidth)
        for (y in 0 until gray.height) {
            val rowOffset = y * gray.width
            for (x in 0 until targetWidth) {
                val weights = horizontal.weights[x]
                val start = horizontal.starts[x]
                var total = 0.0
                for (index in weights.indices) {
                    total += weights[index] * (gray.pixels[rowOffset + start + index].toInt() and 0xFF)
                }
                intermediate[y * targetWidth + x] = clipToByte(total)
            }
        }

        // Vertical pass.
        val out = ByteArray(targetWidth * targetHeight)
        for (y in 0 until targetHeight) {
            val weights = vertical.weights[y]
            val start = vertical.starts[y]
            for (x in 0 until targetWidth) {
                var total = 0.0
                for (index in weights.indices) {
                    total += weights[index] * intermediate[(start + index) * targetWidth + x]
                }
                out[y * targetWidth + x] = clipToByte(total).toByte()
            }
        }
        return GrayImage(targetWidth, targetHeight, out)
    }

    /** Pillow's `precompute_coeffs` for the triangle (bilinear) filter. */
    private class Coeffs(val starts: IntArray, val weights: Array<DoubleArray>)

    private fun coefficients(inSize: Int, outSize: Int): Coeffs {
        val scale = inSize.toDouble() / outSize
        val filterScale = max(1.0, scale)
        val support = filterScale // triangle support is 1.0
        val starts = IntArray(outSize)
        val weights = arrayOfNulls<DoubleArray>(outSize)
        for (outIndex in 0 until outSize) {
            val centre = (outIndex + 0.5) * scale
            var min = (centre - support + 0.5).toInt()
            if (min < 0) min = 0
            var max = (centre + support + 0.5).toInt()
            if (max > inSize) max = inSize
            if (max < min) max = min
            val count = max - min
            val raw = DoubleArray(count)
            var total = 0.0
            for (index in 0 until count) {
                val distance = (min + index - centre + 0.5) / filterScale
                val absolute = abs(distance)
                val value = if (absolute < 1.0) 1.0 - absolute else 0.0
                raw[index] = value
                total += value
            }
            if (total != 0.0) {
                for (index in raw.indices) raw[index] /= total
            }
            starts[outIndex] = min
            weights[outIndex] = raw
        }
        @Suppress("UNCHECKED_CAST")
        return Coeffs(starts, weights as Array<DoubleArray>)
    }

    /** `(int)(value + 0.5)` clipped to 0..255, as Pillow's 8-bit resample does. */
    private fun clipToByte(value: Double): Int = (value + 0.5).toInt().coerceIn(0, 255)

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
        // Pillow's 3x3 convolution leaves the border ring untouched: the edge
        // pixels come back as a copy of the source, not as a filtered value.
        gray.pixels.copyInto(out)
        for (y in 1 until height - 1) {
            for (x in 1 until width - 1) {
                var total = 0
                var index = 0
                for (ky in -1..1) {
                    for (kx in -1..1) {
                        total += kernel[index] * (gray.pixels[(y + ky) * width + (x + kx)].toInt() and 0xFF)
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
