/* Image-statistics parity.
 *
 * Luminance must match Pillow byte for byte (Pillow's fixed-point BT.601).
 * Brightness/contrast are computed from the same grayscale bytes and must match
 * to two decimals; sharpness may differ slightly because Pillow's bilinear
 * downscale uses a scaled support. The documented tolerances live in
 * `ImageStatsTolerance`.
 */
package ir.postureai.core

import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

class ImageStatsParityTest {
    @Test
    fun `luminance conversion matches pillow exactly`() {
        val luminance = Fixtures.load("image_stats.json")["luminance"] as JsonObject
        val width = luminance["width"]!!.jsonPrimitive.content.toInt()
        val height = luminance["height"]!!.jsonPrimitive.content.toInt()
        val rgb = luminance["rgb"] as JsonArray
        val argb = IntArray(rgb.size)
        rgb.forEachIndexed { index, element ->
            val triple = element as JsonArray
            val r = triple[0].jsonPrimitive.content.toInt()
            val g = triple[1].jsonPrimitive.content.toInt()
            val b = triple[2].jsonPrimitive.content.toInt()
            argb[index] = (0xFF shl 24) or (r shl 16) or (g shl 8) or b
        }
        val gray = ImageStats.toGray(argb, width, height)
        val expected = Base64.getDecoder().decode(luminance["expected_gray_base64"]!!.jsonPrimitive.content)
        assertEquals("gray buffer size", expected.size, gray.pixels.size)
        var mismatches = 0
        var firstIndex = -1
        for (index in expected.indices) {
            if (expected[index] != gray.pixels[index]) {
                mismatches++
                if (firstIndex < 0) firstIndex = index
            }
        }
        assertEquals("luminance mismatches (first at $firstIndex)", 0, mismatches)
    }

    @Test
    fun `photo statistics stay inside the documented tolerance`() {
        val photos = Fixtures.load("image_stats.json")["photos"] as JsonArray
        assertTrue(photos.asList().isNotEmpty())
        for (element in photos) {
            val photo = element.jsonObject
            val width = photo["width"]!!.jsonPrimitive.content.toInt()
            val height = photo["height"]!!.jsonPrimitive.content.toInt()
            val bytes = Base64.getDecoder().decode(photo["gray_base64"]!!.jsonPrimitive.content)
            assertEquals(width * height, bytes.size)
            val gray = GrayImage(width, height, bytes)
            val expected = photo["expected"] as JsonObject
            val wantBrightness = expected["brightness"]!!.jsonPrimitive.content.toDouble()
            val wantContrast = expected["contrast"]!!.jsonPrimitive.content.toDouble()
            val wantSharpness = expected["sharpness"]!!.jsonPrimitive.content.toDouble()

            assertClose(wantBrightness, ImageStats.mean(gray), ImageStatsTolerance.BRIGHTNESS, "brightness")
            assertClose(wantContrast, ImageStats.stdDev(gray), ImageStatsTolerance.CONTRAST, "contrast")
            assertClose(wantSharpness, ImageStats.sharpness(gray), ImageStatsTolerance.SHARPNESS, "sharpness")

            // The classification that reaches the user must be identical.
            val quality = assessQuality(width, height, ImageStats.sharpness(gray),
                ImageStats.mean(gray), ImageStats.stdDev(gray))
            val policyQuality = assessQuality(width, height, wantSharpness, wantBrightness, wantContrast)
            assertEquals("quality level", policyQuality.status, quality.status)
        }
    }
}
