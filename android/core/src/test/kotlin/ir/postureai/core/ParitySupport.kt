/* Shared helpers for the parity tests.
 *
 * Every fixture under `src/test/resources/parity/` is produced by
 * `android/tools/generate_parity_fixtures.py`, which runs the real Python
 * engine. These helpers turn a fixture into the Kotlin inputs and compare the
 * Kotlin output with the recorded Python output.
 */
package ir.postureai.core

import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.double
import kotlinx.serialization.json.int
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue

internal object Fixtures {
    private val json = Json { ignoreUnknownKeys = true }

    fun load(name: String): JsonObject {
        val stream = Fixtures::class.java.getResourceAsStream("/parity/$name")
            ?: error("missing parity fixture: $name")
        return json.parseToJsonElement(stream.bufferedReader().readText()).jsonObject
    }

    fun cases(name: String): List<JsonObject> = load(name).getValue("cases").jsonArray.map { it.jsonObject }
}

internal fun JsonObject.string(key: String): String = stringOrNull(key) ?: error("missing key: $key")
internal fun JsonObject.stringOrNull(key: String): String? {
    val element = this[key] ?: return null
    if (element is JsonNull) return null
    return element.jsonPrimitive.content
}

internal fun JsonObject.doubleOrNull(key: String): Double? {
    val element = this[key] ?: return null
    if (element is JsonNull) return null
    return element.jsonPrimitive.double
}

internal fun JsonObject.intOrNull(key: String): Int? {
    val element = this[key] ?: return null
    if (element is JsonNull) return null
    return element.jsonPrimitive.int
}

internal fun JsonObject.array(key: String): JsonArray = this[key]!!.jsonArray
internal fun JsonObject.objects(key: String): List<JsonObject> = array(key).map { it.jsonObject }
internal fun JsonArray.strings(): List<String> = map { it.jsonPrimitive.content }
internal fun JsonArray.objects(): List<JsonObject> = map { it.jsonObject }

internal fun JsonObject.landmarkSet(width: Int, height: Int): LandmarkSet =
    LandmarkSet(
        imageWidth = width,
        imageHeight = height,
        landmarks = objects("landmarks").map {
            Landmark(
                name = it.string("name"),
                x = it.doubleOrNull("x")!!,
                y = it.doubleOrNull("y")!!,
                z = it.doubleOrNull("z") ?: 0.0,
                visibility = it.doubleOrNull("visibility") ?: 0.0,
                presence = it.doubleOrNull("presence") ?: 1.0,
            )
        },
    )

internal fun JsonObject.landmarkSetFromArray(width: Int, height: Int): LandmarkSet {
    val array = array("landmarks")
    return LandmarkSet(
        imageWidth = width,
        imageHeight = height,
        landmarks = array.objects().map {
            Landmark(
                name = it.string("name"),
                x = it.doubleOrNull("x")!!,
                y = it.doubleOrNull("y")!!,
                z = it.doubleOrNull("z") ?: 0.0,
                visibility = it.doubleOrNull("visibility") ?: 0.0,
                presence = it.doubleOrNull("presence") ?: 1.0,
            )
        },
    )
}

internal fun qualityFrom(json: JsonObject?): ImageQuality? {
    if (json == null) return null
    val status = QualityStatus.entries.first { it.wire == json.string("status") }
    return ImageQuality(
        status = status,
        width = json.intOrNull("width")!!,
        height = json.intOrNull("height")!!,
        sharpness = json.doubleOrNull("sharpness")!!,
        brightness = json.doubleOrNull("brightness")!!,
        contrast = json.doubleOrNull("contrast")!!,
        reasons = json.array("reasons").strings(),
        details = json["details"]?.jsonObject?.entries?.associate { it.key to it.value.jsonPrimitive.content } ?: emptyMap(),
    )
}

/**
 * The occlusion block is all-or-nothing in the Python engine: a capture that
 * never reached the landmark stage carries `{}`, while every later stage carries
 * the full observed / estimated / missing record. Compare exactly that, so a
 * silently dropped block fails the test instead of being skipped.
 */
internal fun assertOcclusion(expected: JsonObject?, actual: Map<String, Any?>, context: String) {
    val policy = expected?.stringOrNull("policy")
    if (policy == null) {
        assertTrue("$context: occlusion must stay empty when the landmark stage never ran", actual.isEmpty())
        return
    }
    assertEquals("$context: occlusion policy", policy, actual["policy"])
    assertEquals("$context: observed threshold", expected.doubleOrNull("observed_visibility_min"), actual["observed_visibility_min"])
    assertEquals("$context: observed", expected.array("observed").strings(), actual.stringList("observed"))
    assertEquals("$context: estimated", expected.array("estimated").strings(), actual.stringList("estimated"))
    assertEquals("$context: missing", expected.array("missing").strings(), actual.stringList("missing"))
    assertEquals(
        "$context: occlusion suspected",
        expected["clothing_occlusion_suspected"]?.takeIf { it !is JsonNull }?.jsonPrimitive?.content?.toBoolean(),
        actual["clothing_occlusion_suspected"],
    )
    assertEquals("$context: occlusion note", expected.stringOrNull("note_fa"), actual["note_fa"])
}

internal fun Map<String, Any?>.stringList(key: String): List<String> =
    (this[key] as? List<*>)?.map { it.toString() } ?: emptyList()

internal fun assertMeasurements(expected: JsonArray, actual: List<Measurement>, context: String) {
    assertEquals("$context: measurement count", expected.size, actual.size)
    expected.forEachIndexed { index, element ->
        val want = element.jsonObject
        val got = actual[index]
        val label = "$context/${want.string("measurement_id")}"
        assertEquals("$label id", want.string("measurement_id"), got.measurementId)
        assertEquals("$label name", want.string("name_fa"), got.nameFa)
        assertEquals("$label unit", want.string("unit"), got.unit)
        assertEquals("$label status", want.string("status"), got.status.wire)
        assertEquals("$label value", want.doubleOrNull("value"), got.value)
        assertEquals("$label reason", want.stringOrNull("reason"), got.reason)
        assertEquals("$label registry_status", want.string("registry_status"), got.registryStatus)
        assertEquals("$label registry_id", want.stringOrNull("registry_id"), got.registryId)
        assertEquals("$label limitations", want.array("limitations").strings(), got.limitations)
    }
}

internal fun assertClose(expected: Double, actual: Double, tolerance: Double, label: String) {
    assertTrue(
        "$label: expected $expected, got $actual (tolerance $tolerance)",
        kotlin.math.abs(expected - actual) <= tolerance,
    )
}
