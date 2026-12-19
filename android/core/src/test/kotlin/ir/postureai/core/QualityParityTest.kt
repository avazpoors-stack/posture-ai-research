/* Quality-gate parity: the recorded statistics are classified exactly as the
 * Python `assess_quality` classified them (same level, same reasons, same order). */
package ir.postureai.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class QualityParityTest {
    @Test
    fun `gate reproduces the python level and reasons for every recorded statistic set`() {
        val cases = Fixtures.cases("quality.json")
        assertTrue(cases.isNotEmpty())
        val covered = HashSet<String>()
        for (case in cases) {
            val quality = assessQuality(
                width = case.intOrNull("width")!!,
                height = case.intOrNull("height")!!,
                sharpness = case.doubleOrNull("sharpness")!!,
                brightness = case.doubleOrNull("brightness")!!,
                contrast = case.doubleOrNull("contrast")!!,
            )
            val expected = case["expected"]!!.let { it as kotlinx.serialization.json.JsonObject }
            val label = case.string("name")
            assertEquals("$label status", expected.string("status"), quality.status.wire)
            assertEquals("$label reasons", expected.array("reasons").strings(), quality.reasons)
            covered += quality.status.wire
        }
        // The fixture must actually exercise all four levels, or parity is not proven.
        assertTrue("all quality levels covered: $covered", covered.size >= 4)
    }

    @Test
    fun `policy constants match the research policy file`() {
        // Values copied from configs/lab_quality_policy.json; the Python tool
        // `--check` fails if the JSON changes without this file changing too.
        assertEquals(480, QualityPolicy.Q0_BELOW_WIDTH)
        assertEquals(640, QualityPolicy.Q0_BELOW_HEIGHT)
        assertEquals(720, QualityPolicy.Q2_MIN_WIDTH)
        assertEquals(960, QualityPolicy.Q2_MIN_HEIGHT)
        assertEquals(1080, QualityPolicy.Q3_MIN_WIDTH)
        assertEquals(1440, QualityPolicy.Q3_MIN_HEIGHT)
        assertEquals(2.5, QualityPolicy.SHARPNESS_Q0_BELOW, 1e-9)
        assertEquals(5.5, QualityPolicy.SHARPNESS_Q1_BELOW, 1e-9)
        assertEquals(9.0, QualityPolicy.SHARPNESS_Q3_MIN, 1e-9)
        assertEquals(40.0, QualityPolicy.BRIGHTNESS_Q1_BELOW, 1e-9)
        assertEquals(232.0, QualityPolicy.BRIGHTNESS_Q1_ABOVE, 1e-9)
        assertEquals(16.0, QualityPolicy.CONTRAST_Q1_BELOW, 1e-9)
        assertEquals(0.6, QualityPolicy.LANDMARK_VISIBILITY_MIN, 1e-9)
        assertEquals(0.7, QualityPolicy.OBSERVED_VISIBILITY_MIN, 1e-9)
        assertEquals(0.55, QualityPolicy.BODY_HEIGHT_RATIO_MIN, 1e-9)
    }
}
