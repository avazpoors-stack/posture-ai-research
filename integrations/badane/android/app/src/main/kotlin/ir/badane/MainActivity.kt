package ir.badane

import android.app.Activity
import android.content.ClipData
import android.content.Intent
import android.net.Uri
import android.provider.OpenableColumns
import androidx.core.content.FileProvider
import java.io.ByteArrayOutputStream
import java.io.File
import io.flutter.embedding.android.FlutterActivity
import io.flutter.embedding.engine.FlutterEngine
import io.flutter.plugin.common.MethodChannel

class MainActivity : FlutterActivity() {
    private var pendingPick: MethodChannel.Result? = null
    private var pendingImagesOnly: Boolean = false
    private var llmBridge: LlmBridge? = null

    override fun configureFlutterEngine(flutterEngine: FlutterEngine) {
        super.configureFlutterEngine(flutterEngine)
        MethodChannel(flutterEngine.dartExecutor.binaryMessenger, "ir.badane/storage")
            .setMethodCallHandler { call, result ->
                when (call.method) {
                    "getFilesDir" -> result.success(filesDir.absolutePath)
                    "pickFile" -> pickFile(call.argument<Boolean>("imagesOnly") == true, result)
                    "dialPhone" -> {
                        val phone = call.argument<String>("phone").orEmpty()
                        if (phone.isBlank()) {
                            result.success(false)
                        } else {
                            try {
                                startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:${Uri.encode(phone, "+")}")))
                                result.success(true)
                            } catch (_: Exception) {
                                result.success(false)
                            }
                        }
                    }
                    "openFile" -> openFile(
                        call.argument<String>("path"),
                        call.argument<ByteArray>("bytes"),
                        call.argument<String>("mime")?.takeIf { it.isNotBlank() } ?: "application/pdf",
                        result
                    )
                    else -> result.notImplemented()
                }
            }
        llmBridge = LlmBridge(applicationContext, flutterEngine.dartExecutor.binaryMessenger)
    }

    override fun onDestroy() {
        llmBridge?.close()
        llmBridge = null
        super.onDestroy()
    }

    // انتخاب مدرک (PDF/عکس) یا تصویر مجموعه با انتخابگر خود سیستم — بدون پلاگین و بدون مجوز اضافه.
    private fun pickFile(imagesOnly: Boolean, result: MethodChannel.Result) {
        if (pendingPick != null) {
            result.error("busy", "انتخاب فایل در حال انجام است", null)
            return
        }
        pendingImagesOnly = imagesOnly
        pendingPick = result
        val imageTypes = arrayOf("image/jpeg", "image/png", "image/webp")
        val intent = Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
            addCategory(Intent.CATEGORY_OPENABLE)
            if (imagesOnly) {
                type = "image/*"
                putExtra(Intent.EXTRA_MIME_TYPES, imageTypes)
            } else {
                type = "*/*"
                putExtra(Intent.EXTRA_MIME_TYPES, imageTypes + "application/pdf")
            }
        }
        try {
            startActivityForResult(intent, PICK_REQUEST)
        } catch (e: Exception) {
            pendingPick = null
            pendingImagesOnly = false
            result.error("pick_failed", e.message, null)
        }
    }

    // نمایش مدرک (برای ادمین) با نمایشگر خود گوشی — فایل موقت در cache، بدون مجوز ذخیره‌سازی.
    private fun openFile(path: String?, bytes: ByteArray?, mime: String, result: MethodChannel.Result) {
        try {
            val dir = File(cacheDir, "shared").apply { mkdirs() }
            dir.listFiles()?.forEach { it.delete() }
            val ext = when (mime) {
                "application/pdf" -> "pdf"
                "image/png" -> "png"
                "image/webp" -> "webp"
                else -> "jpg"
            }
            val file = File(dir, "document.$ext")
            if (!path.isNullOrEmpty()) {
                val src = File(path)
                src.copyTo(file, overwrite = true)
                src.delete()
            } else if (bytes != null && bytes.isNotEmpty()) {
                file.writeBytes(bytes)
            } else {
                result.success(false)
                return
            }
            val uri = FileProvider.getUriForFile(this, "$packageName.files", file)
            val intent = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, mime)
                // انتقال مجوز خواندن URI حتی وقتی Intent از میان createChooser عبور می‌کند.
                clipData = ClipData.newRawUri("document", uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            startActivity(Intent.createChooser(intent, "نمایش مدرک"))
            result.success(true)
        } catch (e: Exception) {
            result.error("open_failed", e.message, null)
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode != PICK_REQUEST) return
        val result = pendingPick ?: return
        val imagesOnly = pendingImagesOnly
        pendingPick = null
        pendingImagesOnly = false
        val uri = data?.data
        if (resultCode != Activity.RESULT_OK || uri == null) {
            result.success(null) // انصراف
            return
        }
        try {
            // خواندن محدودشده به فایل موقت تا بایت‌های حجیم از MethodChannel عبور نکنند.
            val input = contentResolver.openInputStream(uri)
            if (input == null) {
                result.error("read_failed", "فایل قابل خواندن نیست", null)
                return
            }
            val dir = File(cacheDir, "picked").apply {
                mkdirs()
                listFiles()?.forEach { it.delete() }
            }
            val temp = File(dir, "doc_${System.currentTimeMillis()}")
            var total = 0
            val buffer = ByteArray(64 * 1024)
            input.use { stream ->
                temp.outputStream().use { out ->
                    while (true) {
                        val read = stream.read(buffer)
                        if (read <= 0) break
                        total += read
                        if (total > MAX_PICK_BYTES) {
                            temp.delete()
                            result.error("too_large", "حجم فایل بیشتر از ۱۲ مگابایت است؛ فایل سبک‌تری انتخاب کنید", null)
                            return
                        }
                        out.write(buffer, 0, read)
                    }
                }
            }
            var name = if (imagesOnly) "image.jpg" else "document"
            contentResolver.query(uri, null, null, null, null)?.use { c ->
                val i = c.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (c.moveToFirst() && i >= 0) {
                    name = c.getString(i)?.takeIf { it.isNotBlank() } ?: name
                }
            }
            result.success(mapOf("name" to name, "mime" to (contentResolver.getType(uri) ?: ""), "path" to temp.absolutePath))
        } catch (e: Exception) {
            result.error("read_failed", e.message, null)
        }
    }

    companion object {
        private const val PICK_REQUEST = 4711
        private const val MAX_PICK_BYTES = 12 * 1024 * 1024
    }
}
