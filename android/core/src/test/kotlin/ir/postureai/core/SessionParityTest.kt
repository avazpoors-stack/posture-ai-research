/* End-to-end parity: the whole chain (per-view analysis → aggregation → printed
 * report) must equal what the Python research code produced for the same input.
 * The last assertion compares the generated HTML byte for byte. */
package ir.postureai.core

import kotlinx.serialization.json.JsonObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class SessionParityTest {
    private fun buildReport(case: JsonObject): MultiViewReport {
        val views = LinkedHashMap<ViewName, ViewReport>()
        for (input in case.objects("inputs")) {
            val view = ViewName.fromWire(input.string("view"))!!
            val quality = qualityFrom(input["quality"] as JsonObject)
            val landmarks = input.landmarkSetFromArray(
                input.intOrNull("width") ?: 1200,
                input.intOrNull("height") ?: 1600,
            )
            views[view] = analyzeView(view = view, quality = quality, landmarks = landmarks)
        }
        return aggregate(views)
    }

    @Test
    fun `aggregation reproduces python statuses coverage conflicts and summary`() {
        for (case in Fixtures.cases("sessions.json")) {
            val expected = case["expected"] as JsonObject
            val report = buildReport(case)
            val label = case.string("name")

            val expectedCoverage = expected["coverage"]!!.let { it as JsonObject }
                .entries.associate { it.key to it.value.toString().toInt() }
            assertEquals("$label coverage", expectedCoverage, report.coverage)

            val expectedMetrics = expected.objects("metrics")
            assertEquals("$label metric count", expectedMetrics.size, report.metrics.size)
            expectedMetrics.forEachIndexed { index, want ->
                val got = report.metrics[index]
                val id = want.string("metric_id")
                assertEquals("$label/$id status", want.string("status"), got.status.wire)
                assertEquals("$label/$id value", want.doubleOrNull("value"), got.value)
                assertEquals("$label/$id reason", want.stringOrNull("reason"), got.reason)
                assertEquals(
                    "$label/$id source views",
                    want.array("source_views").strings(),
                    got.sourceViews.map { it.wire },
                )
                assertEquals("$label/$id required view", want.stringOrNull("required_view"), got.requiredView?.wire)
                assertEquals("$label/$id name", want.string("name_fa"), got.nameFa)
                assertEquals("$label/$id unit", want.string("unit"), got.unit)
            }

            val expectedConflicts = expected.objects("conflicts")
            assertEquals("$label conflict count", expectedConflicts.size, report.conflicts.size)
            expectedConflicts.forEachIndexed { index, want ->
                assertEquals("$label conflict metrics", want.array("metrics").strings(), listOf(
                    report.conflicts[index].metricA, report.conflicts[index].metricB,
                ))
                assertEquals("$label conflict note", want.string("note_fa"), report.conflicts[index].noteFa)
            }

            assertEquals("$label summary", expected.string("summary_fa"), report.summaryFa)
            assertEquals("$label limitations", expected.array("limitations").strings(), report.limitations)

            // The five permanently blocked metrics survive every session unchanged.
            for (id in listOf("K01", "K02", "K03", "K04", "K05", "K06")) {
                val metric = report.metric(id)
                assertEquals("$label/$id must stay not evaluable", MetricStatus.NOT_EVALUABLE, metric.status)
                assertEquals("$label/$id must carry no number", null, metric.value)
            }
        }
    }

    @Test
    fun `printed report html is byte identical to the python renderer`() {
        for (case in Fixtures.cases("sessions.json")) {
            val expected = case["expected"] as JsonObject
            val report = buildReport(case)
            val html = renderMultiviewHtmlFa(
                report,
                generatedAt = case.string("generated_at"),
                version = case.string("version"),
            )
            val want = expected.string("html")
            if (html != want) {
                // Show the first divergence instead of two multi-kilobyte strings.
                val index = html.zip(want).indexOfFirst { (a, b) -> a != b }
                val from = if (index < 0) minOf(html.length, want.length) - 80 else (index - 80).coerceAtLeast(0)
                throw AssertionError(
                    "HTML differs for '${case.string("name")}' at char " +
                        (if (index < 0) "length" else index.toString()) +
                        "\n--- python ---\n" + want.substring(from, minOf(want.length, from + 200)) +
                        "\n--- kotlin ---\n" + html.substring(from, minOf(html.length, from + 200)),
                )
            }
            assertTrue("report must mention the research-only notice", html.contains(LAB_NOTICE_FA))
        }
    }
}
