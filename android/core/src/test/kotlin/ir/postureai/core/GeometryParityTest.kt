/* Geometry parity: the Kotlin engine must reproduce every number and every
 * blocked reason the Python geometry engine produced for the same landmarks. */
package ir.postureai.core

import org.junit.Assert.assertTrue
import org.junit.Test

class GeometryParityTest {
    @Test
    fun `front back and side measurements match the python engine`() {
        val cases = Fixtures.cases("measurements.json")
        assertTrue("fixture should contain cases", cases.isNotEmpty())
        for (case in cases) {
            val view = ViewName.fromWire(case.string("view"))!!
            val landmarks = case.landmarkSetFromArray(
                case.intOrNull("width") ?: 800,
                case.intOrNull("height") ?: 1200,
            )
            val measurements = when (view) {
                ViewName.FRONT -> computeMeasurements(landmarks)
                ViewName.BACK -> computeBackviewMeasurements(landmarks)
                ViewName.SIDE -> computeSideviewMeasurements(landmarks)
            }
            assertMeasurements(case.array("expected"), measurements, case.string("name"))
        }
    }

    @Test
    fun `catalog matches the python catalogue`() {
        val expected = Fixtures.load("catalog.json").objects("metrics")
        assertTrue("catalogue fixture should not be empty", expected.isNotEmpty())
        org.junit.Assert.assertEquals("catalogue size", expected.size, CATALOG.size)
        expected.forEachIndexed { index, want ->
            val got = CATALOG[index]
            val label = want.string("metric_id")
            org.junit.Assert.assertEquals("$label id", label, got.metricId)
            org.junit.Assert.assertEquals("$label name", want.string("name_fa"), got.nameFa)
            org.junit.Assert.assertEquals("$label unit", want.string("unit"), got.unit)
            org.junit.Assert.assertEquals("$label view", want.stringOrNull("view"), got.view?.wire)
            org.junit.Assert.assertEquals(
                "$label landmarks",
                want.array("required_landmarks").strings(),
                got.requiredLandmarks,
            )
            org.junit.Assert.assertEquals("$label implemented", want["implemented"]?.toString()?.toBoolean(), got.implemented)
            org.junit.Assert.assertEquals("$label evaluable", want["evaluable"]?.toString()?.toBoolean(), got.evaluable)
            org.junit.Assert.assertEquals("$label reason", want.stringOrNull("not_evaluable_reason"), got.notEvaluableReason)
            org.junit.Assert.assertEquals("$label limitations", want.array("limitations").strings(), got.limitations)
            org.junit.Assert.assertEquals("$label registry", want.string("registry_status"), got.registryStatus)
        }
    }
}
