# راهنمای ساخت APK

این سند دقیقاً همان چیزی است که در این مخزن اجرا شده است؛ نه دستور «به‌طور کلی درست»، بلکه دستورهایی که خروجی واقعی داشته‌اند.

## ۱. پیش‌نیازها

| ابزار | نسخهٔ استفاده‌شده | توضیح |
|---|---|---|
| JDK | 17 (Temurin) | Gradle 8.7 با JDK 17 کار می‌کند؛ JDK 21 هم معمولاً بی‌مشکل است ولی آزمایش نشده |
| Gradle | 8.7 | از `gradle/actions/setup-gradle@v3` در CI |
| Android SDK | Platform 34 + Build-Tools | `compileSdk = 34`، `minSdk = 26`، `targetSdk = 34` |
| AGP / Kotlin | 8.5.2 / 1.9.24 | در `android/build.gradle.kts` قفل شده‌اند |
| شبکه | فقط برای بار اول | برای گرفتن مدل MediaPipe (۹٬۳۹۸٬۱۹۸ بایت) و وابستگی‌های Gradle |

`ANDROID_HOME` یا `local.properties` با `sdk.dir=…` لازم است. `local.properties` در `.gitignore` است و هرگز commit نمی‌شود.

## ۲. ساخت گام‌به‌گام

```bash
cd android

# ۱) آزمون‌های برابری هستهٔ Kotlin با موتور پایتون (JVM خالص، بدون گوشی)
gradle --no-daemon :core:test
#    گزارش: core/build/reports/tests/test/index.html

# ۲) گرفتن مدل نقاط بدن به assets (اگر نباشد دانلود می‌کند)
gradle --no-daemon :app:downloadPoseModel
#    خروجی نمونه: pose model saved: 9398198 bytes
#    مسیر: app/src/main/assets/models/pose_landmarker_full.task

# ۳) ساخت APK دیباگ
gradle --no-daemon :app:assembleDebug
#    خروجی: app/build/outputs/apk/debug/app-debug.apk
```

اندازهٔ APK ساخته‌شده در CI (با مدل نقاط بدن، بدون مدل تصویری):

```
path : android/app/build/outputs/apk/debug/app-debug.apk
bytes: 67127883
```

## ۳. ساخت بدون شبکه (آفلاین)

سه چیز باید از قبل حاضر باشد:

1. **مدل نقاط بدن** را دستی در `app/src/main/assets/models/pose_landmarker_full.task` بگذارید
   (همان فایل `pose_landmarker_full/float16/1` از `storage.googleapis.com/mediapipe-models`).
   بعد از آن `:app:downloadPoseModel` می‌بیند فایل هست و کاری نمی‌کند.
2. **وابستگی‌های Gradle** باید در کش باشند (`~/.gradle/caches`). با `--offline` بسازید:
   `gradle --offline :app:assembleDebug`.
3. اگر مدل نقاط بدن نباشد، **برنامه باز هم ساخته می‌شود و اجرا می‌شود**؛ فقط تحلیل هندسی انجام نمی‌شود و
   دلیل `pose_model_file_missing` گزارش می‌شود. این عمدی است: نبود مدل نباید ساخت را بشکند.

آدرس مدل را می‌توان بدون تغییر کد عوض کرد:

```bash
gradle :app:downloadPoseModel -PposeModelUrl="https://…/pose_landmarker_heavy.task"
```

## ۴. مدل تصویری اختیاری (Gemma 3n)

به‌طور پیش‌فرض APK **هیچ کتابخانهٔ اجرای مدل زبانی-تصویری ندارد**؛ نه دانلود می‌شود و نه در اندازهٔ بالا حساب شده است.
جزئیات در [`MODEL_INTEGRATION_FA.md`](MODEL_INTEGRATION_FA.md). اگر خواستید آن را در بیلد بگنجانید:

```bash
gradle :app:assembleDebug -PwithGenai=true
```

این کلید فقط وابستگی `com.google.mediapipe:tasks-genai` را به بیلد اضافه می‌کند؛ باز هم **مدل وزنی** همراه APK نمی‌شود
(هیچ نسخهٔ Gemma 3n E4B در مخزن نیست) و کاربر خودش فایل مدل را از صفحهٔ «مدل تصویری» وارد می‌کند.

## ۵. امضا و انتشار

- APK تحویلی **دیباگ و با کلید دیباگ** است؛ برای نصب دستی روی گوشی کافی است، برای انتشار در فروشگاه نه.
- کلید release در مخزن نیست و ساخته نشد. برای انتشار واقعی باید `keystore.properties` محلی بسازید و
  `signingConfigs` را در `app/build.gradle.kts` اضافه کنید. این کار انجام نشده و ادعا هم نمی‌شود.
- گردش‌کار `.github/workflows/android.yml` در هر push روی شاخه‌های `main`، `arena/**` و `feature/**`:
  1. `python -m pytest tests/ -q` (۵۰۵ آزمون) و `generate_parity_fixtures.py --check`
  2. `:core:test` → `:app:downloadPoseModel` → `:app:assembleDebug`
  3. APK را به‌عنوان artifact و به‌عنوان asset در Release با برچسب `android-debug-<sha>` می‌گذارد
     و SHA-256 را در توضیح Release می‌نویسد.

## ۶. خطاهایی که واقعاً رخ دادند (و رفع شدند)

این‌ها را نگه داشته‌ام چون هر کدام یک بار کل بیلد را شکستند:

| خطا | علت | رفع |
|---|---|---|
| `Unresolved reference: net` در `app/build.gradle.kts` | داخل بلوک `android { }`، نام `java` به افزونهٔ Gradle اشاره می‌کند نه به بستهٔ جاوا | `import java.net.URI` در بالای فایل و استفاده از `URI(...)` |
| ده‌ها `Expecting an element` در `ReportHtml.kt` | رشتهٔ HTML با دو سطح escape نوشته شده بود (`\\"`) | بازنویسی رشته با یک سطح escape و `${…}` |
| `Expression 'size' of type 'Int' cannot be invoked as a function` | `kotlinx.serialization.json.JsonArray` از `AbstractList` ارث می‌برد؛ `size` خاصیت است نه تابع | `expected.size` |
| `Unresolved reference. None of the following candidates is applicable` روی `asList()` | روی `JsonArray` معنا ندارد | `photos.isNotEmpty()` |
| `Returns are not allowed for functions with expression body` | `fun install(...) = try { … ?: return null }` | بدنهٔ بلوکی `fun install(...) { return try { … } }` |
| `Unresolved reference: NONE` | `PrintAttributes.Margins.NONE` وجود ندارد | `PrintAttributes.Margins(0, 0, 0, 0)` |
| `Unresolved reference: asImageBitmap` | تابع الحاقی را نمی‌توان با نام کامل صدا زد | `import androidx.compose.ui.graphics.asImageBitmap` |

## ۷. زمان‌ها

| مرحله | زمان تقریبی در CI (اجرای سرد) |
|---|---|
| `pytest` کامل | ۳۳ ثانیه |
| `:core:test` | ۶۵ ثانیه |
| `:app:downloadPoseModel` | ۶ ثانیه (۹٫۴ مگابایت) |
| `:app:assembleDebug` | ۳ تا ۵ دقیقه |
| کل گردش‌کار | ۶ تا ۸ دقیقه |

این اعداد از زمان‌بندی runnerهای GitHub هستند، نه از گوشی. زمان نصب و اجرا روی گوشی اندازه‌گیری نشده است
(بخش «وضعیت دستگاه» در [`TEST_REPORT_FA.md`](TEST_REPORT_FA.md)).
