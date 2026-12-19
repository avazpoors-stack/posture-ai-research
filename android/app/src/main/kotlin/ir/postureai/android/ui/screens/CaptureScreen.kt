package ir.postureai.android.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.ImageCapture
import androidx.camera.core.ImageCaptureException
import androidx.camera.core.ImageProxy
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Tab
import androidx.compose.material3.TabRow
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalLifecycleOwner
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import ir.postureai.android.ui.AssessmentUiState
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.android.ui.SlotState
import ir.postureai.android.ui.StateChip
import ir.postureai.core.ViewName
import ir.postureai.core.toPersianDigits

@Composable
fun CaptureScreen(
    state: AssessmentUiState,
    selectedView: ViewName,
    onSelectView: (ViewName) -> Unit,
    onImage: (ViewName, ByteArray) -> Unit,
    onRetake: (ViewName) -> Unit,
    onBuildReport: () -> Unit,
) {
    val slot = state.slots.getValue(selectedView)
    ScreenScaffold(title = "عکس‌برداری — ${selectedView.labelFa}") { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            TabRow(selectedTabIndex = ViewName.entries.indexOf(selectedView)) {
                ViewName.entries.forEach { view ->
                    val viewSlot = state.slots.getValue(view)
                    Tab(
                        selected = view == selectedView,
                        onClick = { onSelectView(view) },
                        text = {
                            Column(horizontalAlignment = Alignment.CenterHorizontally) {
                                Text(view.labelFa, style = MaterialTheme.typography.labelLarge)
                                Text(
                                    when {
                                        viewSlot.busy -> "در حال بررسی"
                                        viewSlot.captured -> viewSlot.stateLabel ?: "ثبت شد"
                                        else -> "ثبت نشده"
                                    },
                                    style = MaterialTheme.typography.labelSmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                        },
                    )
                }
            }

            if (slot.captured && slot.thumbnail != null) {
                SectionCard(title = "تصویر این نما") {
                    androidx.compose.foundation.Image(
                        bitmap = slot.thumbnail.asImageBitmapCompat(),
                        contentDescription = "پیش‌نمایش ${selectedView.labelFa}",
                        modifier = Modifier
                            .fillMaxWidth()
                            .height(240.dp)
                            .clip(RoundedCornerShape(12.dp)),
                        contentScale = ContentScale.Fit,
                    )
                    Spacer(Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        StateChip(
                            text = slot.stateLabel ?: "—",
                            positive = slot.stateLabel == "مناسب",
                        )
                        slot.qualityLabel?.let { StateChip(text = "کیفیت: $it", positive = null) }
                    }
                    Spacer(Modifier.height(8.dp))
                    FeedbackLines(slot)
                    Spacer(Modifier.height(8.dp))
                    OutlinedButton(onClick = { onRetake(selectedView) }, modifier = Modifier.fillMaxWidth()) {
                        Text("گرفتن عکس دوباره برای همین نما")
                    }
                }
            } else {
                CameraPanel(
                    view = selectedView,
                    busy = slot.busy,
                    onImageCaptured = { bytes -> onImage(selectedView, bytes) },
                )
            }

            if (slot.busy) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(modifier = Modifier.size(18.dp), strokeWidth = 2.dp)
                    Spacer(Modifier.width(10.dp))
                    Text("در حال بررسی کیفیت تصویر و استخراج نقاط بدن…", style = MaterialTheme.typography.bodySmall)
                }
            }

            if (!slot.captured && !slot.busy && slot.message != null) {
                SectionCard(accent = MaterialTheme.colorScheme.error) {
                    Text(slot.message, style = MaterialTheme.typography.bodyMedium)
                    Spacer(Modifier.height(6.dp))
                    Text(
                        "این پیام فقط برای همین نما است؛ دو نمای دیگر دست‌نخورده می‌مانند.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }

            Button(
                onClick = onBuildReport,
                modifier = Modifier.fillMaxWidth(),
                enabled = state.capturedCount > 0 && !state.working,
            ) {
                Text(if (state.capturedCount == 3) "ساخت گزارش سه‌نما" else "ساخت گزارش با ${toPersianDigits(state.capturedCount)} نما")
            }
            Text(
                "می‌توانید با کمتر از سه نما هم گزارش بگیرید؛ شاخص‌های نمای غایب «نمای لازم موجود نیست» گزارش می‌شوند.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
            Spacer(Modifier.height(8.dp))
        }
    }
}

@Composable
private fun FeedbackLines(slot: SlotState) {
    if (slot.evaluated.isNotEmpty()) {
        Text(
            "شاخص‌های ارزیابی‌شده: " + slot.evaluated.joinToString("، "),
            style = MaterialTheme.typography.bodySmall,
        )
    }
    if (slot.blocked.isNotEmpty()) {
        Text(
            "شاخص‌های ارزیابی‌نشده: " + slot.blocked.joinToString("، "),
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
    slot.message?.let {
        Spacer(Modifier.height(4.dp))
        Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
    }
    slot.elapsedMs?.let {
        Text(
            "زمان پردازش روی این دستگاه: " + toPersianDigits(it) + " میلی‌ثانیه",
            style = MaterialTheme.typography.labelSmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
private fun CameraPanel(view: ViewName, busy: Boolean, onImageCaptured: (ByteArray) -> Unit) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var permissionGranted by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) ==
                PackageManager.PERMISSION_GRANTED,
        )
    }
    var bindingError by remember { mutableStateOf<String?>(null) }
    val permissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { granted -> permissionGranted = granted }

    val galleryLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.GetContent(),
    ) { uri ->
        if (uri != null) {
            try {
                val bytes = context.contentResolver.openInputStream(uri)?.use { it.readBytes() }
                if (bytes != null && bytes.isNotEmpty()) onImageCaptured(bytes) else bindingError = "خواندن فایل تصویر ممکن نشد."
            } catch (error: Exception) {
                bindingError = "خواندن فایل تصویر ممکن نشد."
            }
        }
    }

    val imageCapture = remember {
        ImageCapture.Builder()
            .setCaptureMode(ImageCapture.CAPTURE_MODE_MINIMIZE_LATENCY)
            .build()
    }
    val previewView = remember {
        PreviewView(context).apply {
            scaleType = PreviewView.ScaleType.FIT_CENTER
            implementationMode = PreviewView.ImplementationMode.COMPATIBLE
        }
    }
    var cameraProvider by remember { mutableStateOf<ProcessCameraProvider?>(null) }

    LaunchedEffect(permissionGranted) {
        if (!permissionGranted) {
            permissionLauncher.launch(Manifest.permission.CAMERA)
            return@LaunchedEffect
        }
        val future = ProcessCameraProvider.getInstance(context)
        future.addListener({
            try {
                val provider = future.get()
                cameraProvider = provider
                val preview = Preview.Builder().build().also {
                    it.setSurfaceProvider(previewView.surfaceProvider)
                }
                provider.unbindAll()
                provider.bindToLifecycle(
                    lifecycleOwner,
                    CameraSelector.DEFAULT_BACK_CAMERA,
                    preview,
                    imageCapture,
                )
                bindingError = null
            } catch (error: Exception) {
                bindingError = "آماده‌سازی دوربین ناموفق بود: " + error.javaClass.simpleName
            }
        }, ContextCompat.getMainExecutor(context))
    }

    DisposableEffect(Unit) {
        onDispose {
            try {
                cameraProvider?.unbindAll()
            } catch (error: Exception) {
                // the camera may already be released
            }
        }
    }

    SectionCard(title = "دوربین — ${view.labelFa}") {
        Box(
            Modifier
                .fillMaxWidth()
                .height(380.dp)
                .clip(RoundedCornerShape(14.dp))
                .background(Color.Black),
        ) {
            if (permissionGranted) {
                AndroidView(factory = { previewView }, modifier = Modifier.fillMaxSize())
                Box(
                    Modifier
                        .fillMaxSize()
                        .padding(24.dp)
                        .border(1.dp, Color(0x99FFFFFF), RoundedCornerShape(10.dp)),
                )
            } else {
                Text(
                    "برای عکاسی، دسترسی دوربین لازم است.",
                    color = Color.White,
                    style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.align(Alignment.Center),
                )
            }
        }
        bindingError?.let {
            Spacer(Modifier.height(8.dp))
            Text(it, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.error)
        }
        Spacer(Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = {
                    imageCapture.takePicture(
                        ContextCompat.getMainExecutor(context),
                        object : ImageCapture.OnImageCapturedCallback() {
                            override fun onCaptureSuccess(image: ImageProxy) {
                                try {
                                    if (image.format == android.graphics.ImageFormat.JPEG) {
                                        val buffer = image.planes[0].buffer
                                        val bytes = ByteArray(buffer.remaining())
                                        buffer.get(bytes)
                                        if (bytes.isNotEmpty()) onImageCaptured(bytes)
                                    } else {
                                        bindingError = "قالب تصویر دوربین پشتیبانی نمی‌شود."
                                    }
                                } finally {
                                    image.close()
                                }
                            }

                            override fun onError(exception: ImageCaptureException) {
                                bindingError = "عکس‌برداری ناموفق بود: " + (exception.message ?: "خطای دوربین")
                            }
                        },
                    )
                },
                modifier = Modifier.weight(1f),
                enabled = permissionGranted && !busy,
            ) { Text("عکس گرفتن") }

            OutlinedButton(
                onClick = { galleryLauncher.launch("image/*") },
                modifier = Modifier.weight(1f),
                enabled = !busy,
            ) { Text("انتخاب از گالری") }
        }
        Spacer(Modifier.height(6.dp))
        Text(
            "هر سه نما با همین دوربین و از همان فاصله گرفته شود.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

/** Bridge for the module that still uses the platform bitmap type. */
private fun android.graphics.Bitmap.asImageBitmapCompat(): androidx.compose.ui.graphics.ImageBitmap =
    asImageBitmap()
