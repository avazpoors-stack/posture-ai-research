package ir.badane

import android.app.ActivityManager
import android.content.Context
import android.os.Handler
import android.os.Looper
import com.google.mediapipe.tasks.genai.llminference.LlmInference
import com.google.mediapipe.tasks.genai.llminference.LlmInferenceSession
import io.flutter.plugin.common.BinaryMessenger
import io.flutter.plugin.common.MethodCall
import io.flutter.plugin.common.MethodChannel
import java.io.File
import java.util.concurrent.Executors
import java.util.concurrent.atomic.AtomicBoolean

/**
 * پل مدل زبانی روی خود دستگاه (MediaPipe LLM Inference).
 *
 * - بارگذاری مدل .task از حافظهٔ خصوصی اپ
 * - تولید متن همگام روی یک ترد جدا (UI قفل نمی‌شود)
 * - فقط یک عملیات در هر لحظه؛ درخواست هم‌زمان با خطای busy رد می‌شود
 * - هيچ متنی اینجا فیلتر نمی‌شود؛ گاردریل در Dart است تا قابل تست باشد
 */
class LlmBridge(
    private val context: Context,
    messenger: BinaryMessenger,
) {
    private val channel = MethodChannel(messenger, "ir.badane/llm")
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private val busy = AtomicBoolean(false)

    @Volatile private var engine: LlmInference? = null
    @Volatile private var loadedPath: String? = null

    init {
        channel.setMethodCallHandler { call, result -> handle(call, result) }
    }

    companion object {
        /** طول کش: ورودی + خروجی. برای دو جمله فارسی کافی و حافظه را کوچک نگه می‌دارد. */
        private const val MAX_TOKENS = 1024

        /** باید ≤ سقف موتور بماند (پیش‌فرض ۴۰). */
        private const val TOP_K = 40
        private const val TOP_P = 0.9f

        /** خروجی کم‌نوسان؛ با seed ثابت تا حد امکان بازتولیدپذیر. */
        private const val TEMPERATURE = 0.4f
        private const val RANDOM_SEED = 101
    }

    private fun handle(call: MethodCall, result: MethodChannel.Result) {
        when (call.method) {
            "status" -> result.success(status())
            "load" -> load(call.argument<String>("path"), result)
            "generate" -> generate(call.argument<String>("prompt"), result)
            "unload" -> unload(result)
            else -> result.notImplemented()
        }
    }

    private fun status(): Map<String, Any?> {
        val manager = context.getSystemService(Context.ACTIVITY_SERVICE) as ActivityManager
        val memory = ActivityManager.MemoryInfo().also { manager.getMemoryInfo(it) }
        val path = loadedPath
        return mapOf(
            "loaded" to (engine != null),
            "path" to path,
            "fileExists" to (path != null && File(path).isFile),
            "totalRamMb" to (memory.totalMem / (1024L * 1024L)).toInt(),
            "sdkInt" to android.os.Build.VERSION.SDK_INT,
        )
    }

    private fun load(path: String?, result: MethodChannel.Result) {
        if (path.isNullOrBlank()) {
            result.error("bad_path", "مسیر مدل خالی است", null)
            return
        }
        if (engine != null && loadedPath == path) {
            result.success(true)
            return
        }
        if (!busy.compareAndSet(false, true)) {
            result.error("busy", "یک عملیات مدل در حال اجراست", null)
            return
        }
        worker.execute {
            var created: LlmInference? = null
            try {
                val file = File(path)
                if (!file.isFile || file.length() < 1024) {
                    throw IllegalStateException("model_missing")
                }
                closeEngine()
                // سطح موتور: فقط مسیر مدل، طول کش و سقف top-K.
                // دما/top-K/seed روی «نشست» تنظیم می‌شوند، نه اینجا — این سه
                // متد روی LlmInferenceOptions وجود ندارند و بیلد را می‌شکنند.
                val options = LlmInference.LlmInferenceOptions.builder()
                    .setModelPath(path)
                    .setMaxTokens(MAX_TOKENS)
                    .setMaxTopK(TOP_K)
                    .build()
                created = LlmInference.createFromOptions(context, options)
                engine = created
                loadedPath = path
                main.post { result.success(true) }
            } catch (problem: Throwable) {
                try {
                    created?.close()
                } catch (_: Throwable) {
                    // closing a half-built engine must not mask the real error
                }
                closeEngine()
                val message = problem.message ?: problem.javaClass.simpleName
                main.post { result.error("load_failed", message, null) }
            } finally {
                busy.set(false)
            }
        }
    }

    private fun generate(prompt: String?, result: MethodChannel.Result) {
        val current = engine
        if (current == null) {
            result.error("not_loaded", "مدل روی دستگاه بارگذاری نشده است", null)
            return
        }
        if (prompt.isNullOrBlank()) {
            result.error("empty_prompt", "متن ورودی خالی است", null)
            return
        }
        if (!busy.compareAndSet(false, true)) {
            result.error("busy", "یک عملیات مدل در حال اجراست", null)
            return
        }
        worker.execute {
            var session: LlmInferenceSession? = null
            try {
                // یک نشست تازه برای هر درخواست: زمینه بین درخواست‌ها منتقل نمی‌شود
                // و دما/seed ثابت، خروجی را تا حد امکان بازتولیدپذیر می‌کند.
                session = LlmInferenceSession.createFromOptions(
                    current,
                    LlmInferenceSession.LlmInferenceSessionOptions.builder()
                        .setTopK(TOP_K)
                        .setTopP(TOP_P)
                        .setTemperature(TEMPERATURE)
                        .setRandomSeed(RANDOM_SEED)
                        .build()
                )
                session.addQueryChunk(prompt)
                val text = session.generateResponse()
                main.post { result.success(text) }
            } catch (problem: Throwable) {
                val message = problem.message ?: problem.javaClass.simpleName
                main.post { result.error("generate_failed", message, null) }
            } finally {
                try {
                    session?.close()
                } catch (_: Throwable) {
                    // close() تنها وقتی خطا می‌دهد که نسل قبلی هنوز قفل باشد
                }
                busy.set(false)
            }
        }
    }

    private fun unload(result: MethodChannel.Result) {
        worker.execute {
            closeEngine()
            main.post { result.success(true) }
        }
    }

    private fun closeEngine() {
        try {
            engine?.close()
        } catch (_: Throwable) {
            // ignore native close failures
        }
        engine = null
        loadedPath = null
    }

    fun close() {
        closeEngine()
        worker.shutdownNow()
    }
}
