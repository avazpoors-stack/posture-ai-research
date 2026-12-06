package ir.postureai.android.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ir.postureai.android.ui.BulletText
import ir.postureai.android.ui.NoticeBox
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.core.BACK_MIRROR_LIMITATION
import ir.postureai.core.LAB_NOTICE_FA
import ir.postureai.core.LAB_VERSION
import ir.postureai.core.NOT_EVALUABLE_REASONS_FA
import ir.postureai.core.OCCLUSION_NOTE_FA
import ir.postureai.core.SIDE_PROXY_LIMITATION
import ir.postureai.core.SIGN_LIMITATION

@Composable
fun AboutScreen(onBack: () -> Unit) {
    ScreenScaffold(title = "درباره و محدودیت‌های علمی", onBack = onBack) { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            NoticeBox(LAB_NOTICE_FA, warning = true)

            SectionCard(title = "این برنامه چه می‌کند") {
                BulletText("سه تصویر (روبه‌رو، جانبی، پشت) را روی دستگاه تحلیل می‌کند.")
                BulletText("نقاط بدن با MediaPipe Pose Landmarker استخراج می‌شوند.")
                BulletText("شاخص‌ها فقط با موتور هندسی و از همین نقاط محاسبه می‌شوند.")
                BulletText("دروازهٔ کیفیت پیش از هر محاسبه اجرا می‌شود؛ تصویر ضعیف هرگز به هندسه نمی‌رسد.")
                Text(
                    "نسخهٔ موتور: $LAB_VERSION (هم‌ارز موتور پژوهشی پایتون)",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
            }

            SectionCard(title = "چه چیزی اندازه‌گیری نمی‌شود") {
                NOT_EVALUABLE_REASONS_FA.entries.sortedBy { it.key }.forEach { (id, reason) ->
                    BulletText("$id — $reason")
                }
                Spacer(Modifier.height(6.dp))
                Text(
                    "این محدودیت‌ها با گرفتن سه عکس برطرف نمی‌شوند.",
                    style = MaterialTheme.typography.labelMedium,
                    color = MaterialTheme.colorScheme.error,
                )
            }

            SectionCard(title = "محدودیت‌های هندسهٔ دوبعدی") {
                SIGN_LIMITATION.forEach { BulletText(it) }
                SIDE_PROXY_LIMITATION.forEach { BulletText(it) }
                BACK_MIRROR_LIMITATION.forEach { BulletText(it) }
            }

            SectionCard(title = "پوشش و لباس") {
                Text(OCCLUSION_NOTE_FA, style = MaterialTheme.typography.bodyMedium)
            }

            SectionCard(title = "حریم خصوصی") {
                BulletText("هیچ تصویری به اینترنت فرستاده نمی‌شود؛ نیازی به حساب کاربری یا کلید API نیست.")
                BulletText("فراداده‌های تصویر (از جمله مکان GPS) در همان لحظهٔ خواندن حذف می‌شوند.")
                BulletText("عکس خام پس از تحلیل پاک می‌شود، مگر اینکه خودتان «ذخیرهٔ عکس‌ها» را روشن کنید.")
                BulletText("گزارش‌ها در حافظهٔ خصوصی برنامه ذخیره می‌شوند و از پشتیبان‌گیری ابری بیرون می‌مانند.")
            }

            SectionCard(title = "نرم‌افزار و مجوزها") {
                BulletText("فونت Vazirmatn — مجوز SIL Open Font License 1.1.")
                BulletText("MediaPipe Tasks (Vision / GenAI) — Apache License 2.0.")
                BulletText("Kotlin، Jetpack Compose و CameraX — Apache License 2.0.")
                BulletText("مدل نقاط بدن MediaPipe Pose Landmarker — Apache License 2.0.")
                Spacer(Modifier.height(6.dp))
                Text(
                    "کد موتور تحلیل به‌صورت مستقل از پروژهٔ پژوهشی پایتون نگه‌داری می‌شود و " +
                        "تطابق رفتاری آن با آزمون‌های برابری سنجیده می‌شود.",
                    style = MaterialTheme.typography.labelSmall,
                )
            }
        }
    }
}
