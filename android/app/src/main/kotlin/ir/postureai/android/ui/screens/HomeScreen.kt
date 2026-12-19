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
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ir.postureai.android.ui.NoticeBox
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.core.LAB_NOTICE_FA

@Composable
fun HomeScreen(
    poseStatusFa: String,
    visionStatusFa: String,
    sessionCount: Int,
    onStart: () -> Unit,
    onHistory: () -> Unit,
    onGuide: () -> Unit,
    onSettings: () -> Unit,
    onAbout: () -> Unit,
) {
    ScreenScaffold(title = "پوستچر ای‌آی") { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            SectionCard(title = "ارزیابی هندسی وضعیت ایستاده") {
                Text(
                    "سه عکس می‌گیرید: نمای روبه‌رو، نمای جانبی و نمای پشت. " +
                        "همهٔ محاسبات روی همین گوشی انجام می‌شود و هیچ عکسی به اینترنت فرستاده نمی‌شود.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                Spacer(Modifier.height(10.dp))
                Button(
                    onClick = onStart,
                    modifier = Modifier.fillMaxWidth(),
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.primary),
                ) { Text("شروع ارزیابی سه‌نما") }
                Spacer(Modifier.height(8.dp))
                OutlinedButton(onClick = onGuide, modifier = Modifier.fillMaxWidth()) {
                    Text("راهنمای عکاسی و آماده‌سازی")
                }
            }

            NoticeBox(LAB_NOTICE_FA)

            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(
                    onClick = onHistory,
                    modifier = Modifier.weight(1f),
                ) { Text("گزارش‌های قبلی ($sessionCount)") }
                OutlinedButton(
                    onClick = onSettings,
                    modifier = Modifier.weight(1f),
                ) { Text("تنظیمات") }
            }

            SectionCard(title = "وضعیت موتورهای روی دستگاه") {
                Text("نقاط بدن: $poseStatusFa", style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(6.dp))
                Text("مدل تصویری: $visionStatusFa", style = MaterialTheme.typography.bodySmall)
                Spacer(Modifier.height(6.dp))
                Text(
                    "تحلیل هندسی به مدل تصویری وابسته نیست؛ اگر مدل تصویری نباشد، گزارش فقط با هندسه ساخته می‌شود.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            SectionCard(title = "چه چیزی ارزیابی می‌شود و چه چیزی نه") {
                Text(
                    "شاخص‌های هندسی دو‌بعدی (شیب خط شانه و لگن، افست مرکزی، نسبت‌های نمای جانبی) محاسبه می‌شوند. " +
                        "کیفوز، لوردوز، اسکولیوز، چرخش لگن، اختلاف طول پا و انحنای ستون فقرات از عکس دوبعدی ارزیابی نمی‌شوند — " +
                        "حتی با سه تصویر.",
                    style = MaterialTheme.typography.bodyMedium,
                )
                Spacer(Modifier.height(10.dp))
                OutlinedButton(onClick = onAbout, modifier = Modifier.fillMaxWidth()) {
                    Text("درباره و محدودیت‌های علمی")
                }
            }
        }
    }
}
