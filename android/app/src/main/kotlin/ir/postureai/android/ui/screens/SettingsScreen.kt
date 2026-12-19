package ir.postureai.android.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ir.postureai.android.ui.BulletText
import ir.postureai.android.ui.NoticeBox
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.core.VisionModels
import ir.postureai.core.toPersianDigits

@Composable
fun SettingsScreen(
    poseStatusFa: String,
    visionStatusFa: String,
    keepImages: Boolean,
    sessionCount: Int,
    onKeepImages: (Boolean) -> Unit,
    onImportPoseModel: () -> Unit,
    onRemovePoseModel: () -> Unit,
    onImportVisionModel: () -> Unit,
    onRemoveVisionModel: () -> Unit,
    onDeleteAllSessions: () -> Unit,
    onBack: () -> Unit,
) {
    var confirmDelete by remember { mutableStateOf(false) }

    ScreenScaffold(title = "تنظیمات", onBack = onBack) { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            SectionCard(title = "مدل استخراج نقاط بدن") {
                Text(poseStatusFa, style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = onImportPoseModel, modifier = Modifier.weight(1f)) {
                        Text("نصب از فایل")
                    }
                    OutlinedButton(onClick = onRemovePoseModel, modifier = Modifier.weight(1f)) {
                        Text("حذف مدل نصب‌شده")
                    }
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "فایل مدل MediaPipe Pose Landmarker با پسوند .task است. " +
                        "این مدل کامل روی دستگاه اجرا می‌شود و به اینترنت نیاز ندارد.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            SectionCard(title = "مدل تصویری (اختیاری)") {
                Text(visionStatusFa, style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(8.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = onImportVisionModel, modifier = Modifier.weight(1f)) {
                        Text("نصب از فایل")
                    }
                    OutlinedButton(onClick = onRemoveVisionModel, modifier = Modifier.weight(1f)) {
                        Text("حذف مدل")
                    }
                }
                Spacer(Modifier.height(8.dp))
                Text("گزینه‌های بررسی‌شده:", style = MaterialTheme.typography.labelLarge)
                VisionModels.candidates.forEach { model ->
                    BulletText(
                        "${model.displayNameFa} — حدود ${toPersianDigits((model.approxSizeBytes / (1024L * 1024L * 1024L)).toInt())} گیگابایت، " +
                            "حداقل حافظهٔ پیشنهادی ${toPersianDigits(model.minRamGb.toInt())} گیگابایت، ${model.quantization}",
                    )
                }
                Spacer(Modifier.height(6.dp))
                NoticeBox(
                    "مدل تصویری هیچ عدد هندسی تولید نمی‌کند و هیچ تشخیصی نمی‌دهد؛ " +
                        "فقط توصیف کیفی می‌نویسد. نبودن آن، گزارش هندسی را متوقف نمی‌کند.",
                )
            }

            SectionCard(title = "نگه‌داری تصاویر") {
                Row(
                    Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Text(
                        "ذخیرهٔ عکس‌ها روی دستگاه",
                        style = MaterialTheme.typography.bodyMedium,
                    )
                    Switch(checked = keepImages, onCheckedChange = onKeepImages)
                }
                Text(
                    "به‌صورت پیش‌فرض خاموش است: پس از تحلیل، تصویر از حافظه پاک می‌شود و تنها نتیجهٔ عددی می‌ماند.",
                    style = MaterialTheme.typography.labelSmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            SectionCard(title = "داده‌های دستگاه") {
                Text(
                    "گزارش‌های ذخیره‌شده: ${toPersianDigits(sessionCount)}",
                    style = MaterialTheme.typography.bodyMedium,
                )
                Spacer(Modifier.height(8.dp))
                Button(onClick = { confirmDelete = true }, modifier = Modifier.fillMaxWidth()) {
                    Text("پاک کردن همهٔ گزارش‌ها")
                }
            }

            NoticeBox(
                "هیچ تنظیمی در این صفحه آستانه‌های علمی را تغییر نمی‌دهد؛ " +
                    "کف دیده‌شدن نقاط، دروازهٔ کیفیت و قواعد نما از سیاست پژوهشی می‌آیند.",
                warning = true,
            )
        }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("پاک کردن همهٔ گزارش‌ها") },
            text = { Text("همهٔ گزارش‌های ذخیره‌شده از این دستگاه حذف می‌شوند. این کار برگشت‌پذیر نیست.") },
            confirmButton = {
                TextButton(onClick = {
                    confirmDelete = false
                    onDeleteAllSessions()
                }) { Text("پاک کن") }
            },
            dismissButton = {
                TextButton(onClick = { confirmDelete = false }) { Text("انصراف") }
            },
        )
    }
}
