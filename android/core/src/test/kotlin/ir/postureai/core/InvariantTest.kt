/* Invariants that must hold no matter what the fixtures say.
 *
 * These tests encode the scientific promises of the project, so a future
 * "small refactor" cannot quietly turn them into if/else defaults:
 *   - a guessed landmark blocks its metrics instead of producing a number;
 *   - a metric is never borrowed from another view;
 *   - conflicting views are reported, never averaged;
 *   - K01–K06 stay not evaluable even with three pictures;
 *   - an unavailable measurement never becomes a normal result.
 */
package ir.postureai.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

class InvariantTest {
    private fun body(
        rightHipVisibility: Double = 0.92,
        leftShoulderY: Double = 0.245,
    ): LandmarkSet = LandmarkSet(
        imageWidth = 1200,
        imageHeight = 1600,
        landmarks = listOf(
            Landmark("nose", 0.50, 0.12, visibility = 0.95),
            Landmark("left_ear", 0.462, 0.118, visibility = 0.88),
            Landmark("right_ear", 0.538, 0.118, visibility = 0.88),
            Landmark("left_shoulder", 0.40, leftShoulderY, visibility = 0.94),
            Landmark("right_shoulder", 0.60, 0.248, visibility = 0.93),
            Landmark("left_hip", 0.43, 0.52, visibility = 0.92),
            Landmark("right_hip", 0.57, 0.523, visibility = rightHipVisibility),
            Landmark("left_knee", 0.432, 0.72, visibility = 0.90),
            Landmark("right_knee", 0.568, 0.722, visibility = 0.90),
            Landmark("left_ankle", 0.434, 0.93, visibility = 0.88),
            Landmark("right_ankle", 0.566, 0.932, visibility = 0.88),
        ),
    )

    @Test
    fun `a landmark between the floor and the observed threshold blocks its metrics`() {
        // 0.66 passes the 0.6 measurement floor but is not `observed` (>= 0.70).
        val measurements = computeMeasurements(body(rightHipVisibility = 0.66))
        val byId = measurements.associateBy { it.measurementId }
        assertEquals(MeasurementStatus.VALID, byId.getValue("F01").status)
        assertTrue(byId.getValue("F01").isValid)
        // F02 uses both hips, F03/L02 need the hip midpoint: all must be blocked.
        for (id in listOf("F02", "F03", "L02")) {
            val metric = byId.getValue(id)
            assertEquals("$id must not produce a number", MeasurementStatus.NOT_ASSESSABLE, metric.status)
            assertNull("$id must carry no value", metric.value)
            assertTrue(
                "$id reason should name the estimated landmark, got ${metric.reason}",
                metric.reason!!.startsWith("landmark_estimated_not_observed"),
            )
            assertEquals(MetricStatus.INSUFFICIENT_VISIBILITY, metricStatusFor(metric))
        }
    }

    @Test
    fun `a hidden landmark is reported and never repaired`() {
        val withoutShoulder = LandmarkSet(
            imageWidth = 1200,
            imageHeight = 1600,
            landmarks = body().landmarks.filterNot { it.name == "right_shoulder" },
        )
        val measurements = computeMeasurements(withoutShoulder)
        val f01 = measurements.first { it.measurementId == "F01" }
        assertEquals(MeasurementStatus.NOT_ASSESSABLE, f01.status)
        assertTrue(f01.reason!!.startsWith("landmark_missing"))
        // L01 needs the nose and both shoulders only.
        assertEquals(MeasurementStatus.NOT_ASSESSABLE, measurements.first { it.measurementId == "L01" }.status)
    }

    @Test
    fun `K01 to K06 are never evaluable and never carry a number`() {
        val specs = CATALOG.filter { it.metricId.startsWith("K") }
        assertEquals(6, specs.size)
        for (spec in specs) {
            assertTrue("${spec.metricId} must not be evaluable", !spec.evaluable)
            assertNotNull("${spec.metricId} must state why", spec.notEvaluableReason)
            assertTrue("${spec.metricId} must not be implemented", !spec.implemented)
        }
        val report = aggregate(mapOf(ViewName.FRONT to viewReport(body())))
        for (spec in specs) {
            val metric = report.metric(spec.metricId)
            assertEquals(MetricStatus.NOT_EVALUABLE, metric.status)
            assertNull(metric.value)
        }
    }

    @Test
    fun `a side metric is never borrowed from the front view`() {
        val report = aggregate(mapOf(ViewName.FRONT to viewReport(body())))
        assertEquals(MetricStatus.UNSUPPORTED_VIEW, report.metric("S01").status)
        assertEquals(MetricStatus.UNSUPPORTED_VIEW, report.metric("S02").status)
        assertEquals("view_not_provided", report.metric("S01").reason)
        assertNull(report.metric("S01").value)
        // ... while the front metrics of that view stay valid.
        assertEquals(MetricStatus.EVALUATED, report.metric("F01").status)
    }

    @Test
    fun `conflicting views are both reported and never averaged`() {
        // Front: ~12° of shoulder tilt. Back: a level shoulder line. The two views
        // disagree by more than the 5° threshold.
        val front = viewReport(body(leftShoulderY = 0.205), ViewName.FRONT)
        val levelShoulders = LandmarkSet(
            imageWidth = 1200,
            imageHeight = 1600,
            landmarks = body()
                .landmarks
                .filterNot { it.name == "nose" } // no face point in a back view
                .map {
                    when (it.name) {
                        "left_shoulder", "right_shoulder" -> it.copy(y = 0.245)
                        else -> it
                    }
                },
        )
        val back = viewReport(levelShoulders, ViewName.BACK)
        val report = aggregate(mapOf(ViewName.FRONT to front, ViewName.BACK to back))
        val f01 = report.metric("F01")
        val b01 = report.metric("B01")
        assertTrue("both values must exist", f01.evaluated && b01.evaluated)
        assertEquals(1, report.conflicts.size)
        val conflict = report.conflicts.single()
        assertEquals(f01.value!!, conflict.valueA, 1e-9)
        assertEquals(b01.value!!, conflict.valueB, 1e-9)
        assertTrue("the conflict note must say nothing was averaged", conflict.noteFa.contains("میانگین"))
        // No metric row was created by combining the two.
        assertEquals(1, report.metrics.count { it.metricId == "F01" && it.value != null })
    }

    @Test
    fun `three pictures do not upgrade a blocked metric`() {
        val onlyFront = aggregate(mapOf(ViewName.FRONT to viewReport(body())))
        val allThree = aggregate(
            mapOf(
                ViewName.FRONT to viewReport(body()),
                ViewName.SIDE to viewReport(body(), ViewName.SIDE),
                ViewName.BACK to viewReport(body(), ViewName.BACK),
            ),
        )
        for (id in PERMANENTLY_NOT_EVALUABLE) {
            assertEquals(MetricStatus.NOT_EVALUABLE, onlyFront.metric(id).status)
            assertEquals(MetricStatus.NOT_EVALUABLE, allThree.metric(id).status)
        }
    }

    @Test
    fun `a failed view blocks only its own metrics`() {
        val failedBack = analyzeView(
            view = ViewName.BACK,
            quality = assessQuality(1200, 1600, 12.0, 128.0, 44.0),
            landmarks = null,
            poseUnavailableReason = "pose_landmarks_unavailable",
        )
        val report = aggregate(mapOf(ViewName.FRONT to viewReport(body()), ViewName.BACK to failedBack))
        assertEquals(MetricStatus.EVALUATED, report.metric("F01").status)
        assertEquals(MetricStatus.PROCESSING_FAILED, report.metric("B01").status)
        assertEquals(MetricStatus.EVALUATED, report.metric("L01").status)
    }

    @Test
    fun `occlusion is recorded with the clothing note`() {
        val report = analyzeView(
            view = ViewName.FRONT,
            quality = assessQuality(1200, 1600, 12.0, 128.0, 44.0),
            landmarks = body(rightHipVisibility = 0.63),
        )
        assertEquals(true, report.occlusion["clothing_occlusion_suspected"])
        assertEquals(listOf("right_hip"), (report.occlusion["estimated"] as List<*>).map { it.toString() })
        val note = report.occlusion["note_fa"] as String
        assertTrue("the note must say ordinary clothing is fine", note.contains("لباس معمولی"))
        assertTrue("the note must say nothing is repaired", note.contains("ساخته نمی‌شود"))
    }

    @Test
    fun `persian dates and digits follow the research report`() {
        assertEquals(Triple(1403, 3, 1), gregorianToJalali(2024, 5, 21))
        assertEquals(Triple(1404, 10, 11), gregorianToJalali(2026, 1, 1))
        assertEquals(
            "۱۴۰۳/۰۳/۰۱ · ۰۹:۳۰",
            formatDateTimeFa("2024-05-21T09:30:00+00:00", ZoneId.of("UTC")),
        )
        assertEquals("۱۲۳", toPersianDigits(123))
        assertEquals("0.859", formatG(0.859))
        assertEquals("6.56", formatG(6.56))
        assertEquals("0.6", formatG(0.6))
    }

    @Test
    fun `landmark export and re-import are lossless`() {
        val original = body()
        val document = LandmarkCodec.export(original)
        val restored = LandmarkCodec.parse(document)
        assertEquals(original.landmarks.size, restored.landmarks.size)
        for (index in original.landmarks.indices) {
            assertEquals(original.landmarks[index].name, restored.landmarks[index].name)
            assertEquals(original.landmarks[index].x, restored.landmarks[index].x, 1e-6)
            assertEquals(original.landmarks[index].visibility, restored.landmarks[index].visibility, 1e-4)
        }
        // And the geometry is reproducible from the exported file alone.
        assertEquals(
            computeMeasurements(original).map { it.value },
            computeMeasurements(restored).map { it.value },
        )
    }

    private fun viewReport(landmarks: LandmarkSet, view: ViewName = ViewName.FRONT): ViewReport =
        analyzeView(
            view = view,
            quality = assessQuality(1200, 1600, 12.0, 128.0, 44.0),
            landmarks = landmarks,
        )

    @Test
    fun `summary text is built from what actually happened`() {
        val empty = aggregate(emptyMap())
        assertEquals("هیچ تصویری برای ارزیابی دریافت نشد؛ گزارشی از وضعیت بدن تولید نشد.", empty.summaryFa)

        val frontOnly = aggregate(mapOf(ViewName.FRONT to viewReport(body())))
        assertTrue(frontOnly.summaryFa.contains("نمای جانبی"))
        assertTrue(frontOnly.summaryFa.contains("دریافت نشد"))
        assertTrue(frontOnly.summaryFa.contains("ابزار تشخیص پزشکی نیست"))
    }
}
