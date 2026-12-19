/* The vision-language model may describe, never measure, diagnose or prescribe.
 * These tests pin that boundary on the validation layer, which is the only path
 * from model text into the report. */
package ir.postureai.core

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class VisionRulesTest {
    @Test
    fun `a clean structured answer is accepted`() {
        val raw = """
            {"image_description":"فرد در حال ایستادن روبه‌رو با پوشش معمولی دیده می‌شود.",
             "observations":[{"region":"شانه","text":"خط شانه در تصویر تقریباً هم‌سطح است.","confidence":"medium"}],
             "not_visible":["مچ پای چپ"],
             "capture_issues":["نور از سمت چپ"],
             "limits":["توصیف کیفی، بدون اندازه‌گیری"]}
        """.trimIndent()
        val output = VisionOutputValidator.validate("gemma-3n-e4b-it-int4", raw)
        assertEquals("ok", output.status)
        assertTrue(output.rejectedClaims.isEmpty())
        assertEquals(2, output.observations.size)
        assertEquals(listOf("مچ پای چپ"), output.notVisible)
        assertTrue(output.observations.all { it.source == ObservationSource.VISION_MODEL })
    }

    @Test
    fun `a numeric angle claim is rejected`() {
        val raw = """{"image_description":"زاویهٔ شانه ۷ درجه است.","observations":[]}"""
        val output = VisionOutputValidator.validate("m", raw)
        assertEquals("partial_rejected", output.status)
        assertEquals(1, output.rejectedClaims.size)
        assertTrue(output.rejectedClaims.first().startsWith("numeric_claim_rejected"))
        assertTrue(output.observations.isEmpty())
    }

    @Test
    fun `a diagnosis is rejected`() {
        val raw = """{"image_description":"به نظر می‌رسد کیفوز دارد.","observations":[]}"""
        val output = VisionOutputValidator.validate("m", raw)
        assertTrue(output.rejectedClaims.first().contains("diagnosis_claim_rejected"))
        assertTrue(output.observations.none { it.text.contains("کیفوز") })
    }

    @Test
    fun `an ascii degree value is rejected too`() {
        val raw = """{"image_description":"shoulder angle 12 degrees","observations":[]}"""
        val output = VisionOutputValidator.validate("m", raw)
        assertEquals(1, output.rejectedClaims.size)
    }

    @Test
    fun `prose wrapped json is still parsed`() {
        val raw = "قطعاً، این خروجی:\n```json\n{\"image_description\":\"ایستادن روبه‌رو\",\"observations\":[]}\n```"
        val output = VisionOutputValidator.validate("m", raw)
        assertEquals("ok", output.status)
        assertEquals("ایستادن روبه‌رو", output.imageDescription)
    }

    @Test
    fun `broken json becomes an explicit invalid output`() {
        val output = VisionOutputValidator.validate("m", "not json at all")
        assertEquals("invalid", output.status)
        assertEquals("vision_output_not_valid_json", output.reason)
        assertTrue(output.observations.isEmpty())
    }

    @Test
    fun `a missing model keeps the geometry usable`() {
        val gateway = NullVisionModelGateway(VisionModels.GEMMA_3N_E4B)
        val assessment = gateway.assess("نمای روبه‌رو", "/tmp/does-not-exist.jpg")
        assertEquals(VisionAvailability.MODEL_MISSING, assessment.availability)
        assertEquals("unavailable", assessment.output.status)
        assertTrue(assessment.availabilityNoteFa.isNotEmpty())
        // The geometric engine does not consult the gateway at all.
        val report = aggregate(emptyMap())
        assertNotNull(report.summaryFa)
    }

    @Test
    fun `claim rules stay narrow enough for normal description`() {
        assertNull(VisionClaimRules.rejectionReason("دست‌ها کنار بدن قرار دارند."))
        assertNull(VisionClaimRules.rejectionReason("پوشش معمولی است و بخشی از پا دیده نمی‌شود."))
        assertNotNull(VisionClaimRules.rejectionReason("زاویه ۴۵ درجه"))
        assertNotNull(VisionClaimRules.rejectionReason("درمان اصلاحی پیشنهاد می‌شود"))
    }
}
