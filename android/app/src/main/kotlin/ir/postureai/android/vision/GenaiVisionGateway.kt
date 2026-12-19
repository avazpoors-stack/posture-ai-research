package ir.postureai.android.vision

import android.content.Context
import android.graphics.BitmapFactory
import ir.postureai.core.VisionAvailability
import ir.postureai.core.VisionModelDescriptor
import ir.postureai.core.VisionModelGateway
import ir.postureai.core.VisionPrompt
import java.io.File

/**
 * MediaPipe LLM Inference (`com.google.mediapipe:tasks-genai`) adapter for a
 * Gemma 3n bundle, reached through a thin reflective bridge.
 *
 * Why reflection: the published Java API for multimodal sessions is still moving
 * (`LlmInferenceSession` / `LlmInferenceSessionOptions` / `GraphOptions` gained
 * `setEnableVisionModality` and `addImage` at different times across 0.10.x).
 * Binding the app to one exact signature would break the build — and therefore
 * the whole app — whenever that API moves. The bridge probes what the installed
 * runtime actually offers, uses it when it is there, and returns a precise
 * reason when it is not. The geometric engine never depends on any of this.
 *
 * Verified status: see MODEL_INTEGRATION_FA.md. Nothing here is claimed to run
 * on a physical device, because no device was available to test it.
 */
class GenaiVisionGateway(
    private val context: Context,
    private val store: VisionModelStore,
) : VisionModelGateway {

    override val descriptor: VisionModelDescriptor?
        get() = store.descriptor()

    private var engine: Any? = null
    private var enginePath: String? = null

    override fun availability(): Pair<VisionAvailability, String> {
        val file = store.installedFile()
            ?: return VisionAvailability.MODEL_MISSING to
                "مدل تصویری نصب نشده است؛ گزارش فقط بر پایهٔ هندسه ساخته می‌شود."
        if (Reflect.load("LLM_INFERENCE") == null) {
            return VisionAvailability.RUNTIME_MISSING to
                "کتابخانهٔ اجرای مدل (tasks-genai) در این بیلد موجود نیست؛ مدل نصب‌شده بارگذاری نمی‌شود."
        }
        if (!file.canRead()) {
            return VisionAvailability.FAILED to "فایل مدل خوانده نشد."
        }
        return VisionAvailability.READY to "مدل آمادهٔ اجراست."
    }

    override fun describe(viewLabelFa: String, imagePath: String): String {
        val file = store.installedFile() ?: error("model_missing")
        val inference = engineFor(file)
        val prompt = VisionPrompt.SYSTEM_FA + "\n\n" + VisionPrompt.userPrompt(viewLabelFa)

        // Session first: it carries the multi-turn and vision options.
        val session = try {
            val sessionOptionsClass = Reflect.load("SESSION_OPTIONS")
            val builder = sessionOptionsClass?.getMethod("builder")?.invoke(null)
            if (builder != null) {
                // Vision modality is opt-in in the published API.
                tryInvoke(builder, "setEnableVisionModality", true)
                tryInvoke(builder, "setTemperature", 0.2f)
                tryInvoke(builder, "setTopK", 20)
                val options = builder.javaClass.getMethod("build").invoke(builder)
                inference.javaClass.getMethod("createSession", sessionOptionsClass).invoke(inference, options)
            } else {
                inference.javaClass.getMethod("createSession").invoke(inference)
            }
        } catch (error: Exception) {
            throw VisionRuntimeException("vision_session_creation_failed:" + error.javaClass.simpleName)
        }

        try {
            attachImage(session, imagePath)
            session.javaClass.getMethod("addQueryChunk", String::class.java).invoke(session, prompt)
            val method = session.javaClass.methods.firstOrNull {
                it.name == "generateResponse" && it.parameterCount == 0
            } ?: throw VisionRuntimeException("vision_generate_missing")
            val result = method.invoke(session)
            return result as? String ?: throw VisionRuntimeException("vision_generate_returned_nothing")
        } finally {
            try {
                session.javaClass.getMethod("close").invoke(session)
            } catch (error: Exception) {
                // closing a session twice must not fail the report
            }
        }
    }

    /** Pass the picture to the session if the runtime exposes an image channel. */
    private fun attachImage(session: Any, imagePath: String) {
        val bitmap = BitmapFactory.decodeFile(imagePath)
            ?: throw VisionRuntimeException("vision_image_unreadable")
        val mpImage = try {
            val builderClass = Class.forName("com.google.mediapipe.framework.image.BitmapImageBuilder")
            val builder = builderClass.getConstructor(android.graphics.Bitmap::class.java).newInstance(bitmap)
            builderClass.getMethod("build").invoke(builder)
        } catch (error: Exception) {
            throw VisionRuntimeException("vision_image_channel_unavailable")
        }
        val addImage = session.javaClass.methods.firstOrNull {
            it.name.equals("addImage", ignoreCase = true) && it.parameterCount == 1
        } ?: throw VisionRuntimeException("vision_image_channel_unavailable")
        addImage.invoke(session, mpImage)
    }

    private fun engineFor(file: File): Any {
        val current = engine
        if (current != null && enginePath == file.absolutePath) return current
        closeEngine()
        val inferenceClass = Reflect.load("LLM_INFERENCE")
            ?: throw VisionRuntimeException("vision_runtime_missing")
        val optionsClass = Reflect.load("LLM_OPTIONS")
            ?: throw VisionRuntimeException("vision_options_missing")
        try {
            val builder = optionsClass.getMethod("builder").invoke(null)
            tryInvoke(builder, "setModelPath", file.absolutePath)
            tryInvoke(builder, "setMaxTokens", 768)
            tryInvoke(builder, "setMaxNumImages", 1)
            tryInvokeEnum(builder, "setPreferredBackend", "GPU")
            val options = builder.javaClass.getMethod("build").invoke(builder)
            val created = inferenceClass
                .getMethod("createFromOptions", Context::class.java, optionsClass)
                .invoke(null, context, options)
            engine = created
            enginePath = file.absolutePath
            return created
        } catch (error: Exception) {
            throw VisionRuntimeException("vision_model_load_failed:" + error.javaClass.simpleName)
        }
    }

    private fun closeEngine() {
        try {
            engine?.javaClass?.getMethod("close")?.invoke(engine)
        } catch (error: Exception) {
            // ignore
        }
        engine = null
        enginePath = null
    }

    private fun tryInvoke(target: Any, name: String, argument: Any) {
        val method = target.javaClass.methods.firstOrNull {
            it.name == name && it.parameterCount == 1 &&
                (it.parameterTypes[0].isAssignableFrom(argument.javaClass) ||
                    it.parameterTypes[0] == java.lang.Integer.TYPE && argument is Int ||
                    it.parameterTypes[0] == java.lang.Float.TYPE && argument is Float ||
                    it.parameterTypes[0] == java.lang.Boolean.TYPE && argument is Boolean)
        } ?: return
        try {
            method.invoke(target, argument)
        } catch (error: Exception) {
            // an unsupported option must not stop the call
        }
    }

    private fun tryInvokeEnum(target: Any, name: String, constantName: String) {
        val method = target.javaClass.methods.firstOrNull {
            it.name == name && it.parameterCount == 1 && it.parameterTypes[0].isEnum
        } ?: return
        val constant = method.parameterTypes[0].enumConstants?.firstOrNull {
            (it as Enum<*>).name == constantName
        } ?: return
        try {
            method.invoke(target, constant)
        } catch (error: Exception) {
            // GPU not available: the runtime falls back to CPU by itself
        }
    }

    class VisionRuntimeException(message: String) : IllegalStateException(message)
}

/** Name-based lookup of the MediaPipe GenAI classes, so a missing library is data, not a crash. */
internal object Reflect {
    private const val PACKAGE = "com.google.mediapipe.tasks.genai.llminference"

    private val names = mapOf(
        "LLM_INFERENCE" to "$PACKAGE.LlmInference",
        "LLM_OPTIONS" to "$PACKAGE.LlmInference\$LlmInferenceOptions",
        "SESSION" to "$PACKAGE.LlmInferenceSession",
        "SESSION_OPTIONS" to "$PACKAGE.LlmInferenceSession\$LlmInferenceSessionOptions",
        "GRAPH_OPTIONS" to "$PACKAGE.GraphOptions",
    )

    fun load(key: String): Class<*>? = try {
        names[key]?.let { Class.forName(it) }
    } catch (error: Throwable) {
        null
    }

    fun runtimeVersion(): String? = try {
        Class.forName("$PACKAGE.LlmInference")?.`package`?.implementationVersion
    } catch (error: Throwable) {
        null
    }
}
