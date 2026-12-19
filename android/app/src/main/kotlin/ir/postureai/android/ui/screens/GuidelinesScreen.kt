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
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import ir.postureai.android.ui.BulletText
import ir.postureai.android.ui.NoticeBox
import ir.postureai.android.ui.ScreenScaffold
import ir.postureai.android.ui.SectionCard
import ir.postureai.core.OCCLUSION_NOTE_FA

@Composable
fun GuidelinesScreen(onBack: () -> Unit, onContinue: () -> Unit) {
    ScreenScaffold(title = "آماده‌سازی عکاسی", onBack = onBack) { modifier ->
        Column(
            modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState())
                .padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            SectionCard(title = "چطور بایستید") {
                BulletText("صاف و راحت بایستید، پاها به عرض لگن و وزن روی هر دو پا.")
                BulletText("دست‌ها آزاد کنار بدن؛ آن‌ها را روی هم نیاورید.")
                BulletText("سر رو به دوربین و نگاه افقی؛ چانه بالا یا پایین نباشد.")
                BulletText("در هر سه عکس همان حالت ایستادن را نگه دارید.")
            }

            SectionCard(title = "دوربین و کادر") {
                BulletText("دوربین را روی سه‌پایه یا جایی ثابت بگذارید؛ ارتفاع آن حدود فاصلهٔ سینه تا کمر باشد.")
                BulletText("کل بدن از بالای سر تا کف پا در کادر باشد و کمی فضا بالای سر و زیر پا بماند.")
                BulletText("فاصلهٔ حدود ۲ تا ۳ متر مناسب است؛ بدن دست‌کم نیمی از ارتفاع کادر را پر کند.")
                BulletText("گوشی را کاملاً افقی نگه دارید؛ کج‌گرفتن گوشی، شیب‌های اندازه‌گیری‌شده را تغییر می‌دهد.")
            }

            SectionCard(title = "نور و پس‌زمینه") {
                BulletText("نور یکنواخت از روبه‌رو یا کنار؛ از نور مستقیم پشت سر پرهیز کنید.")
                BulletText("پس‌زمینهٔ ساده که بدن را از آن جدا کند.")
                BulletText("از عکس با فلش مستقیم و سایهٔ سخت پرهیز کنید.")
            }

            SectionCard(title = "پوشش") {
                Text(OCCLUSION_NOTE_FA, style = MaterialTheme.typography.bodyMedium)
            }

            SectionCard(title = "سه نمای لازم") {
                BulletText("نمای روبه‌رو: صورت و جلوی بدن به سمت دوربین.")
                BulletText("نمای جانبی: بدن کاملاً از پهلو؛ دست نزدیک به دوربین جلوی بدن نیاید.")
                BulletText("نمای پشت: پشت بدن به سمت دوربین؛ پاشنه‌ها و پشت سر در کادر.")
                Spacer(Modifier.height(8.dp))
                NoticeBox("اگر یک عکس رد شود، فقط همان نما دوباره گرفته می‌شود؛ دو نمای دیگر از بین نمی‌روند.")
            }

            Button(onClick = onContinue, modifier = Modifier.fillMaxWidth()) {
                Text("متوجه شدم، برو به دوربین")
            }
            Spacer(Modifier.height(8.dp))
        }
    }
}
