/* On-device vision-language model: contract, model registry, prompt and output
 * validation.
 *
 * The model is allowed to describe what is visible, flag capture problems and
 * name occluded regions. It is NOT allowed to invent angles, replace MediaPipe
 * landmarks, replace geometry, diagnose, prescribe or fabricate confidence.
 * Everything it returns is parsed into a strict structure and validated; text
 * carrying a number or a diagnosis is rejected and recorded, never shown as a
 * measurement. If the model fails the geometric engine still works.
 */
package ir.postureai.core

import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json

@Serializable
data class VisionObservationDto(
    val region: String = "",
    val text: String = "",
    val confidence: String? = null,
)

@Serializable
data class VisionPayloadDto(
    val image_description: String = "",
    val observations: List<VisionObservationDto> = emptyList(),
    val not_visible: List<String> = emptyList(),
    val capture_issues: List<String> = emptyList(),
    val limits: List<String> = emptyList(),
)

/** Where a model stands on this device. Never guessed, always measured. */
enum class VisionAvailability(val wire: String) {
    READY("ready"),
    MODEL_MISSING("model_missing"),
    RUNTIME_MISSING("runtime_missing"),
    UNSUPPORTED_DEVICE("unsupported_device"),
    FAILED("failed"),
}

/** One candidate model, with the facts needed to decide whether it can run. */
data class VisionModelDescriptor(
    val id: String,
    val displayNameFa: String,
    val fileName: String,
    val approxSizeBytes: Long,
    val quantization: String,
    val minRamGb: Double,
    val licenseNote: String,
    val downloadNoteFa: String,
    val officialRuntime: String,
)

object VisionModels {
    /**
     * Gemma 3n E2B (instruction-tuned, int4) — the recommended candidate for this
     * class of device. MediaPipe-compatible bundles of Gemma 3n accept image input
     * through the same runtime as E4B, at roughly half the memory.
     */
    val GEMMA_3N_E2B = VisionModelDescriptor(
        id = "gemma-3n-e2b-it-int4",
        displayNameFa = "Gemma 3n E2B (int4)",
        fileName = "gemma3n-e2b-it-int4.task",
        approxSizeBytes = 2_900_000_000L,
        quantization = "int4",
        minRamGb = 8.0,
        licenseNote = "Gemma Terms of Use — لاگ redistribution بدون پذیرش مجوز مجاز نیست؛ در APK قرار نمی‌گیرد.",
        downloadNoteFa = "این مدل در APK نیست؛ یک‌بار روی دستگاه نصب یا دانلود می‌شود.",
        officialRuntime = "MediaPipe LLM Inference (tasks-genai) / LiteRT-LM",
    )

    /**
     * Gemma 3n E4B (instruction-tuned, int4): "effective 4B parameters", roughly
     * 3.5–4 GB on disk. The measured RAM headroom of a 12 GB phone is not the
     * nominal 12 GB, so E4B is the *second* candidate, not the default.
     */
    val GEMMA_3N_E4B = VisionModelDescriptor(
        id = "gemma-3n-e4b-it-int4",
        displayNameFa = "Gemma 3n E4B (int4)",
        fileName = "gemma3n-e4b-it-int4.task",
        approxSizeBytes = 4_000_000_000L,
        quantization = "int4",
        minRamGb = 12.0,
        licenseNote = "Gemma Terms of Use — redistribution requires accepting the licence; keep it out of the APK.",
        downloadNoteFa = "این مدل در APK قرار ندارد؛ باید یک‌بار روی دستگاه دانلود یا از فایل نصب شود.",
        officialRuntime = "MediaPipe LLM Inference (tasks-genai) / LiteRT-LM",
    )

    /**
     * Text-only fallback. It never produces a visual description, so the app
     * reports `vision_modality_unavailable` instead of pretending otherwise.
     */
    val GEMMA_3_1B = VisionModelDescriptor(
        id = "gemma-3-1b-it-int4",
        displayNameFa = "Gemma 3 1B (int4) — فقط متن",
        fileName = "gemma3-1b-it-int4.task",
        approxSizeBytes = 700_000_000L,
        quantization = "int4",
        minRamGb = 4.0,
        licenseNote = "Gemma Terms of Use — same conditions as the larger bundles.",
        downloadNoteFa = "مدل کوچک‌تر و بدون قابلیت تصویر؛ فقط برای آزمایش.",
        officialRuntime = "MediaPipe LLM Inference (tasks-genai) / LiteRT-LM",
    )

    /** Order matters: the smallest model that can still see the image comes first. */
    val candidates: List<VisionModelDescriptor> = listOf(GEMMA_3N_E2B, GEMMA_3N_E4B, GEMMA_3_1B)

    /** Models that genuinely accept an image, as far as this project verified. */
    val visionCapable: List<VisionModelDescriptor> = listOf(GEMMA_3N_E2B, GEMMA_3N_E4B)
}

/**
 * Prompt that constrains the model to structured, non-clinical observations.
 * The same text is used on device so the contract can be tested without a model.
 */
object VisionPrompt {
    const val SYSTEM_FA: String =
        "تو فقط یک توصیف‌گر تصویر هستی. فقط چیزهایی را می‌نویسی که در تصویر دیده می‌شود. " +
            "عدد، زاویه، درصد، تشخیص پزشکی، نام بیماری و توصیهٔ درمانی تولید نمی‌کنی. " +
            "اگر بخشی از بدن دیده نمی‌شود، همان را صریح می‌نویسی."

    fun userPrompt(viewLabelFa: String): String = """
        تصویر «$viewLabelFa» یک عکس تمام‌بدن برای ارزیابی وضعیت ایستاده است.
        فقط JSON با این ساختار برگردان و هیچ متن دیگری ننویس:
        {
          "image_description": "یک جملهٔ کوتاه دربارهٔ آنچه دیده می‌شود",
          "observations": [{"region": "شانه|لگن|سر|تنه|پا|پوشش", "text": "توصیف کیفی", "confidence": "low|medium|high"}],
          "not_visible": ["نام بخشی از بدن که دیده نمی‌شود"],
          "capture_issues": ["مشکل عکس: نور، تاری، کادر، فاصله"],
          "limits": ["محدودیت این توصیف"]
        }
        قواعد سخت:
        - هیچ عدد، زاویه یا درصدی ننویس.
        - تشخیص پزشکی، نام بیماری (کیفوز، لوردوز، اسکولیوز) یا برنامهٔ درمان ننویس.
        - دربارهٔ علتِ ظاهری حدس نزن؛ فقط توصیف کن.
        - اگر لباس بخشی از بدن را پوشانده است، در not_visible بنویس.
    """.trimIndent()

    /** Prompt used when the runtime only supports text (no image channel). */
    fun textOnlyNotice(): String =
        "این نسخهٔ مدل ورودی تصویر ندارد؛ توصیف تصویری تولید نمی‌شود."
}

/** Claims the model is never allowed to make. */
object VisionClaimRules {
    /** Persian/ASCII degree or percentage notation: a number the model cannot own. */
    private val NUMBER_WITH_UNIT = Regex(
        "(\\d|[۰-۹])\\s*(°|درجه|درصد|%|سانتی|میلی‌متر|mm|cm)",
    )
    private val NUMBER_WORD = Regex("\\b(angle|degree|degrees|percent)\\b", RegexOption.IGNORE_CASE)

    /** Diagnosis / prescription vocabulary. Presence rejects the whole text. */
    private val DIAGNOSIS = listOf(
        "کیفوز", "لوردوز", "اسکولیوز", "کایفوتیک", "اسکولیوتیک",
        "تشخیص", "بیماری", "درمان", "تجویز", "پیش‌آگهی", "نقص عضو",
        "کج‌شدگی ستون فقرات", "افتادگی شانه", "اختلاف طول پا",
        "اسکولیوزیس", "گودی کمر", "قوز پشت", "سیاتیک", "دیسک",
    )

    fun rejectionReason(text: String): String? {
        if (NUMBER_WITH_UNIT.containsMatchIn(text) || NUMBER_WORD.containsMatchIn(text)) {
            return "numeric_claim_rejected"
        }
        for (word in DIAGNOSIS) {
            if (text.contains(word)) return "diagnosis_claim_rejected:$word"
        }
        return null
    }
}

/** Parsed, validated, sanitised vision output. */
data class VisionAssessment(
    val model: String,
    val availability: VisionAvailability,
    val output: VisionOutput,
    val availabilityNoteFa: String = "",
)

object VisionOutputValidator {
    private val json = Json { ignoreUnknownKeys = true; isLenient = true }

    /**
     * Turn raw model text into a validated `VisionOutput`.
     *
     * Never trusts the model: the JSON must parse, every observation is checked
     * against the claim rules, and rejected text is recorded in
     * `rejectedClaims` instead of being presented as a finding.
     */
    fun validate(model: String, rawText: String): VisionOutput {
        val payload = try {
            json.decodeFromString(VisionPayloadDto.serializer(), extractJsonObject(rawText))
        } catch (error: Exception) {
            return VisionOutput(
                model = model,
                imageDescription = "",
                status = "invalid",
                reason = "vision_output_not_valid_json",
            )
        }

        val rejected = ArrayList<String>()
        val accepted = ArrayList<Observation>()

        fun acceptText(region: String, text: String, confidence: String?) {
            val trimmed = text.trim()
            if (trimmed.isEmpty()) return
            val rejection = VisionClaimRules.rejectionReason(trimmed)
            if (rejection != null) {
                rejected += "$rejection :: $trimmed"
            } else {
                accepted += Observation(ObservationSource.VISION_MODEL, region, trimmed, confidence)
            }
        }

        acceptText("کل تصویر", payload.image_description, null)
        for (item in payload.observations) acceptText(item.region.ifBlank { "نامشخص" }, item.text, item.confidence)

        val status = when {
            payload.image_description.isBlank() && accepted.isEmpty() -> "empty"
            rejected.isNotEmpty() -> "partial_rejected"
            else -> "ok"
        }

        return VisionOutput(
            model = model,
            imageDescription = accepted.firstOrNull()?.text ?: "",
            observations = accepted,
            notVisible = payload.not_visible.map { it.trim() }.filter { it.isNotEmpty() },
            captureIssues = payload.capture_issues.map { it.trim() }.filter { it.isNotEmpty() },
            limits = payload.limits.map { it.trim() }.filter { it.isNotEmpty() },
            rejectedClaims = rejected,
            status = status,
            reason = if (status == "empty") "vision_output_empty" else null,
        )
    }

    /** Models sometimes wrap JSON in prose or a code fence; take the first object. */
    internal fun extractJsonObject(raw: String): String {
        val start = raw.indexOf('{')
        val end = raw.lastIndexOf('}')
        require(start >= 0 && end > start) { "no json object in model output" }
        return raw.substring(start, end + 1)
    }
}

/**
 * The single seam the app talks to. Implementations are replaceable: a
 * MediaPipe/LiteRT adapter on device, a null adapter when no model is installed.
 */
interface VisionModelGateway {
    val descriptor: VisionModelDescriptor?

    fun availability(): Pair<VisionAvailability, String>

    /** Describe one already-sanitised image. Returns raw model text. */
    fun describe(viewLabelFa: String, imagePath: String): String

    /**
     * Full path: run the model (if available) and validate its output.
     * A missing/failed model yields `VisionAvailability.*` plus an empty output;
     * the geometric result is unaffected.
     */
    fun assess(viewLabelFa: String, imagePath: String): VisionAssessment {
        val (state, note) = availability()
        if (state != VisionAvailability.READY) {
            return VisionAssessment(
                model = descriptor?.id ?: "none",
                availability = state,
                output = VisionOutput(model = descriptor?.id ?: "none", imageDescription = "",
                    status = "unavailable", reason = state.wire),
                availabilityNoteFa = note,
            )
        }
        return try {
            val raw = describe(viewLabelFa, imagePath)
            VisionAssessment(
                model = descriptor?.id ?: "unknown",
                availability = VisionAvailability.READY,
                output = VisionOutputValidator.validate(descriptor?.id ?: "unknown", raw),
            )
        } catch (error: Exception) {
            VisionAssessment(
                model = descriptor?.id ?: "unknown",
                availability = VisionAvailability.FAILED,
                output = VisionOutput(
                    model = descriptor?.id ?: "unknown",
                    imageDescription = "",
                    status = "failed",
                    reason = "vision_inference_failed:" + error.javaClass.simpleName,
                ),
                availabilityNoteFa = "اجرای مدل تصویری ناموفق بود؛ تحلیل هندسی مستقل از آن ادامه می‌یابد.",
            )
        }
    }
}

/** Used when no model is installed: everything stays explicit and offline. */
class NullVisionModelGateway(
    override val descriptor: VisionModelDescriptor? = null,
    private val reason: VisionAvailability = VisionAvailability.MODEL_MISSING,
) : VisionModelGateway {
    override fun availability(): Pair<VisionAvailability, String> =
        reason to "مدل تصویری نصب نشده است؛ گزارش فقط بر پایهٔ هندسه ساخته می‌شود."

    override fun describe(viewLabelFa: String, imagePath: String): String =
        throw IllegalStateException("no vision model installed")
}
