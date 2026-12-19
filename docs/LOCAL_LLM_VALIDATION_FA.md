# اعتبارسنجی هوش مصنوعی محلی بدنه — بدون گوشی و بدون APK

- **تاریخ:** ۲۰۲۶-۱۲-۱۳
- **دامنه:** `LlmBridge.kt`، `local_llm.dart`، مدل‌های `.task` در `manifest.json`، مسیر دانلود سمت سرور
- **قاعدهٔ گزارش:** هر جا اجرای واقعی ممکن نبوده، صریح نوشته شده. هیچ نتیجهٔ Linux به‌عنوان «اجرا روی اندروید» گزارش نشده است.

---

## ۰. خلاصهٔ مدیریتی

| پرسش | پاسخ |
|---|---|
| آیا کد کاتلین با API واقعی MediaPipe می‌خواند؟ | **نه — یک ایراد واقعی پیدا و رفع شد.** سه متد `setTopK`/`setTemperature`/`setRandomSeed` روی `LlmInferenceOptions` (سطح موتور) وجود ندارند و بیلد را می‌شکستند. حالا روی `LlmInferenceSessionOptions` تنظیم می‌شوند. |
| آیا مدل `.task` واقعاً روی گوشی اجرا می‌شود؟ | **هنوز اثبات نشده.** نه وزن مدل در دسترس است، نه MediaPipe روی Linux استنتاج دارد، نه JVM هست. |
| آیا خروجی مدل فیلتر می‌شود و در خطا متن آماده می‌آید؟ | **بله، منطق بررسی شد** — ۲۰ نمونهٔ گارد، ۸ سناریوی خطا، همه به متن آماده برمی‌گردند. (mirror پایتون؛ Dart اجرا نشد) |
| آیا فایل مدل سالم و سازگار است؟ | **ابزار بررسی اضافه شد** که GGUF تغییرنام‌یافته، دانلود ناقص و بستهٔ بدون بخش‌های استاندارد را رد می‌کند. |
| آیا دانلود مدل درست کار می‌کند؟ | **بله، سمت سرور تست شد** — `fileName`, حجم, SHA-256 و ادامهٔ دانلود با Range (۲۰۶). |

---

## ۱. جدول اصلی تست‌ها

| # | تست | روش اجرا | نتیجهٔ واقعی | شواهد و لاگ | مشکلات باقی‌مانده | اطمینان |
|---|---|---|---|---|---|---|
| ۱ | نحو کاتلین | `tree-sitter-kotlin` روی `LlmBridge.kt` و `MainActivity.kt` | **PASS** — ۰ خطای نحوی | `[PASS] kotlin syntax: LlmBridge.kt` | تحلیل نوع (type checking) انجام نشده؛ فقط نحو | بالا |
| ۲ | تطابق با API واقعی MediaPipe | مقایسهٔ زنجیره‌های builder با سورس رسمی `LlmInference.java` و `LlmInferenceSession.java` (ref `v0.10.26`) | **FAIL اولیه → رفع شد → PASS** | ایراد: `setTemperature` روی `LlmInferenceOptions` وجود ندارد. حالا `LlmInferenceOptions`: `setModelPath/setMaxTokens/setMaxTopK`؛ `LlmInferenceSessionOptions`: `setTopK/setTopP/setTemperature/setRandomSeed` | نسخهٔ ۰.۱۰.۲۷ از طریق Maven قابل تأیید نبود (شبکه بسته) | بالا برای نام متدها |
| ۳ | Gradle | بررسی `build.gradle` | **PASS** | `implementation "com.google.mediapipe:tasks-genai:0.10.27"`، `minSdkVersion = 24`، `flutter.minSdkVersion` حذف شده | واقعی‌بودن نسخهٔ آرتیفکت روی Maven تأیید نشده | متوسط |
| ۴ | ProGuard / Manifest | بررسی فایل‌ها | **PASS** | `-keep class com.google.mediapipe.**`، `native <methods>`، `largeHeap="true"`، `INTERNET` | رفتار واقعی R8 فقط با بیلد معلوم می‌شود | متوسط |
| ۵ | قرارداد کانال Dart↔Kotlin | استخراج نام متدها و کلید آرگومان‌ها از هر دو فایل | **PASS** | `status/load/generate/unload` در هر دو؛ کلیدها `path`, `prompt`؛ کانال `ir.badane/llm` | — | بالا |
| ۶ | جداسازی رشتهٔ اصلی | بررسی ساختاری بلوک‌های `worker.execute` | **PASS** | ۳ بلوک کاری، ۵ `main.post`، هیچ `result.*` بیرون از `main.post` | اجرای واقعی تردها تست نشد | بالا برای ساختار |
| ۷ | مدیریت درخواست هم‌زمان | خواندن کد + تست منفی گیت | **PASS (طراحی)** | `AtomicBoolean.compareAndSet` در `load` و `generate`؛ درخواست دوم `busy` می‌گیرد | رفتار واقعی هم‌زمانی روی گوشی تست نشد | متوسط |
| ۸ | سازگاری فایل مدل | `local_llm_harness.py inspect` روی ۴ فایل ساختگی | **PASS** | `good.task` پذیرفته؛ `fake-gguf.task` رد (بدون امضای ZIP)؛ `wrong-entries.task` رد؛ `truncated.task` رد | فایل واقعی موجود نیست | بالا برای سازه، صفر برای مدل واقعی |
| ۹ | manifest | `inspect --manifest` | **PASS** | ۲ مدل، هر دو `.task`؛ فایل‌ها غایب → فقط متادیتا | فایل وزن‌ها باید توسط مدیر گذاشته شود | بالا |
| ۱۰ | دانلود واقعی مدل | `curl` به Hugging Face و storage.googleapis.com | **FAIL (محیط)** | `SSL_ERROR_SYSCALL` — پروکسی خروجی sandbox فقط چند دامنه را اجازه می‌دهد؛ ۰ بایت دانلود شد | نیاز به اجرای بیرون از sandbox | بالا (علت قطعی) |
| ۱۱ | استنتاج واقعی روی Linux | `harness run` با mediapipe 0.10.21 در venv جدا | **غیرممکن** | `زیرماژول‌های genai: ['bundler', 'converter']` — `LlmInference` در پایتون وجود ندارد؛ AAR هم JVM می‌خواهد | فقط روی اندروید قابل اجراست | بالا (علت قطعی) |
| ۱۲ | گارد خروجی | `harness guard` روی ۲۰ نمونهٔ مشترک | **PASS** | ۱۶ رد / ۴ پذیرش؛ شمارش رقم فارسی/عربی، درصد، لینک، انگلیسی، واژه‌های پزشکی، خالی، بلندتر از ۱۲۰۰ | mirror پایتون است، نه Dart | متوسط تا بالا |
| ۱۳ | هم‌نظری regex با ECMAScript | استخراج verbatim الگوهای Dart و اجرا در Node | **PASS** | ۶ الگو؛ `رقم: ۰ اختلاف`، `لینک: ۰ اختلاف` روی ۲۰ نمونه | خودِ Dart اجرا نشد | متوسط تا بالا |
| ۱۴ | متن آماده و پرامپت | `harness contract` | **PASS** | بدون رقم، بازتولیدپذیر، شامل نام جلسه‌ها، از گارد می‌گذرد | — | بالا |
| ۱۵ | ماتریس جایگزینی | `harness fallback` روی ۸ سناریو | **PASS** | مدل نیست / فایل نیست / پلتفرم / حافظه / بارگذاری / timeout / خروجی بد → همه متن آماده + دلیل فارسی؛ خروجی سالم → متن مدل | mirror است | متوسط تا بالا |
| ۱۶ | API مدل‌ها + Range | `pytest tests/test_models_api.py` | **PASS (۸ تست)** | `fileName` درست، `available: true`، `206` با `bytes=1000-` و محتوای دقیق | — | بالا |
| ۱۷ | تست‌های Dart | `flutter test` | **اجرا نشد** | فایل `test/local_llm_test.dart` + fixture نوشته شد؛ Dart SDK در محیط نیست | باید روی ماشین تو اجرا شود | — |
| ۱۸ | بیلد Gradle | `./gradlew assembleDebug` | **اجرا نشد** | JDK/Android SDK نیست | اولین قدم بعدی تو | — |
| ۱۹ | اجرا روی گوشی | — | **انجام نشد** | — | بعد از بیلد | — |

---

## ۲. ایراد واقعی که پیدا شد

در نسخهٔ قبلی `LlmBridge.kt`:

```kotlin
LlmInference.LlmInferenceOptions.builder()
    .setModelPath(path)
    .setMaxTokens(1024)
    .setTopK(40)          // ❌ این متد روی LlmInferenceOptions نیست
    .setTemperature(0.7f) // ❌
    .setRandomSeed(101)   // ❌
    .build()
```

سورس رسمی نشان می‌دهد این سه متد فقط روی `LlmInferenceSession.LlmInferenceSessionOptions` هستند
(`setTopK`, `setTopP`, `setTemperature`, `setRandomSeed`). نتیجه: **بیلد شکست می‌خورد** و زودتر از آن
هم معلوم نبود، چون هیچ‌جا کامپایل نمی‌شد.

اصلاح: تنظیمات نمونه‌برداری به ساخت نشست منتقل شد و برای هر درخواست یک نشست تازه با seed ثابت
ساخته و در `finally` بسته می‌شود.

```kotlin
LlmInferenceSession.createFromOptions(
    current,
    LlmInferenceSession.LlmInferenceSessionOptions.builder()
        .setTopK(TOP_K).setTopP(TOP_P)
        .setTemperature(TEMPERATURE).setRandomSeed(RANDOM_SEED)
        .build()
).use { session -> ... }
```

## ۳. ایراد دومی که پیدا شد

سمت Dart، انتخاب مدل هر فایلی با `kind == llm` را قبول می‌کرد، حتی `.bin`/`.gguf`. با فایل اشتباه،
خطا فقط روی گوشی و بعد از تلاش بارگذاری دیده می‌شد. حالا:

- فقط `.task` انتخاب می‌شود؛
- اگر مدلی دانلود شده ولی `.task` نیست، دلیل فارسی صریح می‌آید: «فایل مدل پسوند .task ندارد و روی گوشی اجرا نمی‌شود…»؛
- فایل `.task` نبودن با «مدلی نیست» قاطی نمی‌شود.

## ۴. ابزارهای تازه (قابل اجرا در CI)

```bash
python tools/check_local_llm_android.py     # ۳۵ چک: کاتلین، Gradle، ProGuard، قرارداد کانال
python tools/local_llm_harness.py guard     # ۲۰ نمونهٔ گارد + ۴ نمونهٔ پاک‌سازی
python tools/local_llm_harness.py node      # الگوهای Dart در موتور ECMAScript
python tools/local_llm_harness.py contract  # پرامپت و متن آماده
python tools/local_llm_harness.py fallback  # ماتریس خطا → متن آماده
python tools/local_llm_harness.py inspect --model <file.task>
python tools/local_llm_harness.py inspect --manifest server/models/manifest.json
```

`check_local_llm_android.py` یک تست منفی هم دارد: اگر دوباره کسی `setTemperature` را روی
`LlmInferenceOptions` بگذارد یا `result.*` را از ترد کارگر صدا بزند، در CI قرمز می‌شود.

## ۵. آنچه هنوز نمی‌دانیم

1. **آیا مدل واقعاً بارگذاری می‌شود؟** نیاز به گوشی. روی شبیه‌ساز هم قابل اتکا نیست.
2. **کیفیت فارسی Gemma 3 1B** با این پرامپت کوتاه. ممکن است همیشه از گارد رد شود و متن آماده بماند؛
   این «خرابی» نیست، ولی باید اندازه‌گیری شود.
3. **قالب پرامپت داخل `.task`**: بستهٔ Gemma معمولاً `prompt_template` را در `METADATA` دارد.
   ما متن خام می‌فرستیم؛ اگر بسته قالب نداشته باشد، کیفیت پایین می‌آید. تست: یک‌بار `generate` با
   پرامپت ساده روی گوشی، و مقایسه با/بدون قالب.
4. **نسخهٔ آرتیفکت** `0.10.27` از Maven تأیید نشد (شبکه بسته). شاهد غیرمستقیم: چند مخزن عمومی
   همین مختصات را در `build.gradle` دارند. اگر بیلد «Could not find tasks-genai:0.10.27» داد،
   به `0.10.26` برگردان — همان API است.
5. **حافظه**: `maxTokens = 1024` با موتور ۱B روی گوشی ۴ گیگی می‌تواند تنگ باشد؛ مقدار `min_ram_mb`
   در manifest همین را کنترل می‌کند (۴۰۹۶ برای Gemma، ۳۰۷۲ برای Qwen).

## ۶. قدم بعدی پیشنهادی (به ترتیب)

1. `flutter pub get && flutter analyze && flutter test` — تست‌های Dart همین حالا آماده‌اند.
2. `cd android && ./gradlew assembleDebug` — اگر خطای نسخهٔ آرتیفکت بود، `0.10.26`.
3. یک فایل `.task` واقعی در `server/models/` + `python tools/local_llm_harness.py inspect --model …`.
4. نصب روی گوشی، «آزمایش اجرا روی گوشی»، بعد «بنویس» در صفحهٔ مربی.
