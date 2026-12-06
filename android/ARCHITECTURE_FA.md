# معماری نسخهٔ اندروید

## ۱. اصل طراحی

موتور پژوهشی پایتون **مرجع رفتار** است، نه چیزی که برای راحتی اندروید ساده شود. بنابراین معماری از دو بخش ساخته شده است:

1. **`:core` — Kotlin/JVM خالص.** بازنویسی وفادار موتور قطعی: هندسه، فهرست شاخص‌ها، دروازهٔ کیفیت، ترتیب تصمیم هر نما، تجمیع چندنمایی، متن فارسی گزارش، اعتبارسنجی خروجی مدل تصویری. این ماژول هیچ وابستگی اندرویدی ندارد و در JVM آزمون می‌شود.
2. **`:app` — اندروید.** فقط آداپتورها: دوربین، رمزگشایی تصویر، MediaPipe، ذخیره‌سازی، چاپ، رابط Compose.

قاعدهٔ حاکم: **هیچ عددی در لایهٔ اندروید ساخته نمی‌شود.** همهٔ اعداد از `:core` می‌آیند، و `:core` تنها اعداد را از فرمول‌های موتور پایتون می‌سازد.

```
                 ┌──────────────────────────── :app (Android) ───────────────────────────┐
 CameraX ──bytes──► ImageDecoder ──bitmap──► QualityRunner ──stats──► :core.assessQuality
 Gar데리 ──bytes──►      │                        │                        │
                         │                        └── quality ─────────────┤
                         └─ scaled bitmap ──► MediaPipePoseExtractor ──────┤
                                                    landmarks              │
                                                          ▼                ▼
                                              :core.analyzeView(view, quality, landmarks)
                                                          │  ViewReport
                                                          ▼
                                              :core.aggregate(map<ViewName, ViewReport>)
                                                          │  MultiViewReport
                                                          ▼
                                   :core.renderMultiviewHtmlFa ──► ReportPrinter (WebView/Print)
                                                          │
                                                          ▼
                                             SessionStore (JSON، حافظهٔ خصوصی)
                 └──────────────────────────────────────────────────────────────────────────┘
```

## ۲. ساختار ماژول‌ها

```
android/
├── settings.gradle.kts, build.gradle.kts, gradle.properties
├── core/                                  # کتابخانهٔ JVM (بدون اندروید)
│   ├── src/main/kotlin/ir/postureai/core/
│   │   ├── Contracts.kt        Landmark, LandmarkSet, Measurement, ImageQuality, …
│   │   ├── GeometryEngine.kt   فرمول‌ها، requireLandmarks، estimateView، framingReasons
│   │   ├── QualityPolicy.kt    آستانه‌ها + assessQuality + برچسب‌های فارسی
│   │   ├── Views.kt            ViewName, CaptureState, MetricStatus, ViewReport, پیام‌ها
│   │   ├── Catalog.kt          فهرست شاخص‌ها + اعتبارسنجی هنگام بارگذاری
│   │   ├── ViewEngine.kt       analyzeView — ترتیب تصمیم یک نما
│   │   ├── Aggregator.kt       aggregate، Conflict، خلاصهٔ فارسی
│   │   ├── ReportHtml.kt       renderMultiviewHtmlFa (HTML یکسان با پایتون)
│   │   ├── PersianText.kt      ارقام فارسی، تاریخ جلالی، escape
│   │   ├── ImageStats.kt       روشنایی/تضاد/وضوح از پیکسل‌ها
│   │   ├── LandmarkJson.kt     ورود/خروج نقاط + بک‌اند بازپخش
│   │   └── Vision.kt           قرارداد مدل تصویری، اعلان‌ها، اعتبارسنجی خروجی
│   └── src/test/kotlin/...     آزمون‌های برابری و ناورداها
├── app/                                   # اپ اندروید
│   └── src/main/kotlin/ir/postureai/android/
│       ├── PostureApplication.kt  ظرف وابستگی دستی
│       ├── MainActivity.kt        ناوبری Compose
│       ├── image/                 ImageDecoder, QualityRunner
│       ├── pose/                  MediaPipePoseExtractor, PoseModelStore
│       ├── pipeline/              AssessmentPipeline
│       ├── data/                  AppSettings, SessionStore, مدل‌های سریال‌پذیر
│       ├── report/                ReportPrinter (چاپ/PDF/اشتراک)
│       ├── vision/                VisionModelStore, GenaiVisionGateway
│       └── ui/                    Theme, Components, ViewModel, screens/*
└── tools/generate_parity_fixtures.py
```

## ۳. ترتیب تصمیم یک نما (همان ترتیب پایتون)

| گام | پایتون (`multiview/engine.py`) | اندروید (`core/ViewEngine.kt`) | نتیجهٔ رد شدن |
|---|---|---|---|
| ۱ | رمزگشایی تصویر | `ImageDecoder` + `analyzeView(decodeFailed=true)` | `PROCESSING_FAILED` + `image_unreadable` |
| ۲ | دروازهٔ کیفیت (`assess_quality`) | `QualityRunner` → `assessQuality` → `qualityBlocksMeasurement` | `NEEDS_RETAKE` با دلایل کیفیت |
| ۳ | استخراج نقاط بدن | `MediaPipePoseExtractor` | `PROCESSING_FAILED` + `pose_landmarks_unavailable` / علت بک‌اند |
| ۴ | شمارش نقاط مشاهده‌شده (< ۵ از ۱۱) | همان شمارش با `observedMin = 0.70` | `PROCESSING_FAILED` + جملهٔ شمارش |
| ۵ | بررسی کادر (`framing_reasons`) | `framingReasons` | `NEEDS_RETAKE` + پیام کادر |
| ۶ | بررسی نما (`estimate_view` + تحمل) | `estimateView` + `VIEW_CHECK_TOLERANCE` | `NEEDS_RETAKE` + `view_mismatch` |
| ۷ | هندسهٔ همان نما | `compute*Measurements` | شاخص‌های مسدود با علت دقیق |

هیچ گامی «برای بهتر شدن نتیجه» تکرار یا نرم نمی‌شود؛ هیچ نقطه‌ای جایگزین نمی‌شود.

## ۴. نگاشت پایتون ↔ Kotlin

| پایتون | Kotlin | چطور سنجیده می‌شود |
|---|---|---|
| `lab/geometry_engine.py` | `core/GeometryEngine.kt` | `measurements.json` (۱۲ سناریو: متقارن، شیب شانه، شیب لگن، سر کج، دید کم، تخمینی، نقطهٔ گمشده، خارج کادر، جانبی، پشت) |
| `lab/image_service.py::assess_quality` | `core/QualityPolicy.kt::assessQuality` | `quality.json` — آمار واقعی ۱۴ تصویر و همان سطح/دلایل |
| `lab/image_service.py` (آماره‌ها) | `core/ImageStats.kt` | `image_stats.json` — تبدیل روشنایی بایت‌به‌بایت + آماره‌ها با تلورانس مستند |
| `lab/multiview/engine.py` | `core/ViewEngine.kt` | `engine.json` — ۱۱ سناریو با وضعیت/پیام/محدودیت یکسان |
| `lab/multiview/catalog.py` | `core/Catalog.kt` | `catalog.json` — ۱۵ ردیف، شامل K01–K06 |
| `lab/multiview/aggregator.py` | `core/Aggregator.kt` | `sessions.json` — هم‌پوشانی، تعارض، خلاصه، محدودیت‌ها |
| `lab/multiview/report.py` | `core/ReportHtml.kt` | `sessions.json` — **HTML بایت‌به‌بایت** |
| `lab/multiview/messages.py` | `core/Views.kt::CaptureMessages` | پیام‌های `engine.json` |
| `lab/pose_engine.py::export_landmarks` | `core/LandmarkJson.kt` | آزمون رفت‌وبرگشت |
| `lab/assessment_engine.py::occlusion_block` | `core/ViewEngine.kt::occlusionBlock` | فیلد `occlusion` در `engine.json` |

جزئیات روش در [`PARITY_FA.md`](PARITY_FA.md).

## ۵. انحراف‌های مستند (و چرا)

| مورد | پایتون | اندروید | دلیل و اثر |
|---|---|---|---|
| اندازهٔ رمزگشایی | تصویر کامل | سقف ۲۰۴۸ پیکسل روی ضلع بزرگ (`ImageDecoder.MAX_ANALYSIS_DIMENSION`) | جلوگیری از مصرف حافظهٔ بی‌مورد؛ هر دو آستانهٔ رزولوشن کیفیت (۷۲۰×۹۶۰ و ۱۰۸۰×۱۴۴۰) بسیار پایین‌ترند، پس سطح کیفیت تغییر نمی‌کند |
| اندازه برای pose | تصویر کامل | سقف ۱۶۰۰ پیکسل | نقاط نرمال‌شده‌اند؛ هندسه مستقل از رزولوشن است |
| آمارهٔ وضوح | Pillow `FIND_EDGES` روی نمونهٔ ۵۱۲ | همان کرنل، همان نمونه، درون‌یابی دوخطی دستی | تفاوت جزئی در بازنمونه‌گیری؛ تلورانس مستند + یکسانی سطح کیفیت آزمون می‌شود |
| بک‌اند pose | MediaPipe Python | MediaPipe Tasks Vision (Android) | همان خانوادهٔ مدل BlazePose؛ نقاط و `visibility` یکسان‌اند ولی اجرای بومی متفاوت است |
| ذخیرهٔ گزارش | SQLite اختیاری | JSON در حافظهٔ خصوصی | سادگی و نبود وابستگی؛ ساختار همان است |
| PDF | HTML چاپ مرورگر | `PrintManager` روی WebView | تنها مسیر مطمئن برای شکل‌دهی حروف فارسی |

## ۶. مدیریت حافظه، گرما و پاسخ‌گویی

- تمام پردازش سنگین در `Dispatchers.Default`؛ رابط کاربری هرگز بلاک نمی‌شود.
- هر تصویر بلافاصله پس از استخراج نقاط `recycle` می‌شود؛ فقط یک بندانگشتی ۴۸۰ پیکسلی برای نمایش می‌ماند.
- تنها یک مدل در حافظه است: Landmarker با کلید منبع (asset یا فایل) کش می‌شود و با تغییر منبع، نمونهٔ قبلی بسته می‌شود (`close()`).
- استنتاج تک‌عکسی است (حالت `IMAGE`)، نه جریان ویدیویی؛ بنابراین گرمای ناشی از استنتاج پیوسته وجود ندارد.
- اگر کیفیت تصویر پایین باشد، مرحلهٔ pose **اجرا نمی‌شود** (صرفه‌جویی در پردازش و گرما).
- پروسهٔ برنامه `largeHeap` است چون رمزگشایی یک عکس ۲۰۴۸ پیکسلی حدود ۱۶ مگابایت ARGB می‌گیرد؛ مدل زبانی در APK نیست.
- `AssessmentViewModel` وضعیت را در `StateFlow` نگه می‌دارد و در چرخش صفحه از دست نمی‌رود؛ عکس‌ها فقط در حافظه‌اند.

## ۷. مدل خطا

هر خطا یک **کد علت** و یک **جملهٔ فارسی** دارد و هرگز به «نتیجهٔ عادی» تبدیل نمی‌شود:

| وضعیت | معنی | نمایش به کاربر |
|---|---|---|
| `ACCEPTED` | تصویر و نما پذیرفته شد | شاخص‌ها با مقدار |
| `NEEDS_RETAKE` | کیفیت/کادر/نما ایراد دارد | پیام دقیق + دکمهٔ عکس دوباره برای همان نما |
| `PROCESSING_FAILED` | نقاط بدن یا فایل قابل استفاده نیست | پیام + هیچ عددی |
| `UNSUPPORTED_VIEW` | نمای لازم گرفته نشده | «نمای لازم موجود نیست» |
| `INSUFFICIENT_VISIBILITY` | نقطهٔ تخمینی/کم‌دیده | «نقاط کافی دیده نشد» |
| `NOT_EVALUABLE` | K01–K06 یا علت ساختاری | دلیل ثابت علمی |

## ۸. نقاط توسعه

- **مدل نقاط بدن**: `PoseModelStore` (asset یا فایل نصب‌شده) و `MediaPipePoseExtractor` جدا هستند؛ جایگزینی مدل با همان رابط ممکن است.
- **مدل تصویری**: `VisionModelGateway` تنها دروازه است. پیاده‌سازی فعلی `GenaiVisionGateway` (پل بازتابی روی MediaPipe GenAI) و `NullVisionModelGateway` است. تعویض مدل/ران‌تایم بدون تغییر در موتور هندسی.
- **گزارش**: `renderMultiviewHtmlFa` تنها تولیدکنندهٔ سند است؛ خروجی‌های دیگر (PDF مستقیم، اشتراک) روی همان سند سوار می‌شوند.
- **ذخیره‌سازی**: `SessionStore` تنها نقطهٔ دیسک است.

## ۹. آنچه آگاهانه پیاده نشد

- سگمنت‌بندی سیلوئت (سیاست پروژهٔ پایتون هنوز `undecided_pending_protocol_comparison` است).
- مدل بینایی به‌عنوان منبع عدد: ممنوع است و در `Vision.kt` با آزمون قفل شده.
- هرگونه آستانهٔ قابل تنظیم توسط کاربر: آستانه‌ها از سیاست پژوهشی می‌آیند.
