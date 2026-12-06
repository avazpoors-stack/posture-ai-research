/* Per-view pipeline parity: quality gate → pose availability → observed count →
 * framing → view check → geometry, in the same order as the Python engine. */
package ir.postureai.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class EngineParityTest {
    @Test
    fun `every recorded capture produces the same state messages and measurements`() {
        val cases = Fixtures.cases("engine.json")
        assertTrue(cases.isNotEmpty())
        val states = HashSet<String>()
        for (case in cases) {
            val view = ViewName.fromWire(case.string("view"))!!
            val expected = case["expected"]!!.let { it as JsonObject }
            val quality = expected["quality"]?.let { it as JsonObject }?.let { qualityFrom(it) }
            val landmarks = if (case["landmarks"] == null ||
                case["landmarks"].toString() == "null"
            ) {
                null
            } else {
                case.landmarkSetFromArray(quality?.width ?: 800, quality?.height ?: 1200)
            }
            val report = analyzeView(
                view = view,
                quality = quality,
                landmarks = landmarks,
                poseUnavailableReason = case.stringOrNull("pose_reason"),
            )
            val label = case.string("name")
            assertEquals("$label state", expected.string("state"), report.state.wire)
            assertMeasurements(expected.array("measurements"), report.measurements, label)
            assertEquals("$label messages", expected.array("messages_fa").strings(), report.messagesFa)
            assertEquals("$label limitations", expected.array("limitations").strings(), report.limitations)
            val expectedOcclusion = expected["occlusion"]?.let { it as JsonObject }
            if (expectedOcclusion != null) {
                assertEquals(
                    "$label occlusion estimated",
                    expectedOcclusion.array("estimated").strings(),
                    (report.occlusion["estimated"] as List<*>).map { it.toString() },
                )
                assertEquals(
                    "$label occlusion suspected",
                    expectedOcclusion["clothing_occlusion_suspected"]?.toString()?.toBoolean(),
                    report.occlusion["clothing_occlusion_suspected"],
                )
            }
            states += report.state.wire
        }
        assertTrue(
            "fixture must cover accepted, retake and failed states: $states",
            states.containsAll(setOf("ACCEPTED", "NEEDS_RETAKE", "PROCESSING_FAILED")),
        )
    }
}
