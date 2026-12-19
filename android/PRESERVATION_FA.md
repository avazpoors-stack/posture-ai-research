# گزارش حفاظت از پروژهٔ اصلی

این سند اثبات می‌کند که کار اندروید **افزایشی** بوده است: هیچ ماژول پایتون، آزمون، پیکربندی، دادگان یا سند پژوهشی حذف، بازنویسی، تغییر نام یا ساده‌سازی نشده است.

## ۱. نقطهٔ شروع

| مورد | مقدار |
|---|---|
| شاخهٔ کار | `arena/4165e9ae-posture-ai-research` |
| مبنای انشعاب | `d26e752095b75e8ea37701e3b6b2cf666828ffde` (شاخهٔ `main`) |
| تعداد فایل‌های ردیابی‌شده در مبنا | ۱۹۶ فایل |
| وضعیت آزمون‌های پایتون در مبنا | **۵۰۵ آزمون، همه موفق** (`python -m pytest tests/ -q`) |

## ۲. فایل‌هایی که بررسی و مستند شدند (بدون تغییر)

پیش از هر نوشتن کدی، این بخش‌ها خوانده و رفتارشان مستند شد:

- `src/posture_ai/lab/contracts.py` — قراردادهای داده، `OBSERVED_VISIBILITY_MIN = 0.70`
- `src/posture_ai/lab/geometry_engine.py` — تمام فرمول‌ها، `fold_line_angle`، `requireLandmarks`، `estimate_view`، `framing_reasons`
- `src/posture_ai/lab/image_service.py` — رمزگشایی، حذف EXIF، حذف GPS، دروازهٔ کیفیت
- `src/posture_ai/lab/pose_engine.py` — بک‌اندهای pose و `export_landmarks`
- `src/posture_ai/lab/multiview/{views,catalog,engine,aggregator,messages,report,session}.py` — ماشین حالت هر نما، فهرست شاخص‌ها، ترتیب تصمیم، قواعد تجمیع، پیام‌های فارسی، گزارش چاپی
- `src/posture_ai/lab/assessment_engine.py` — `occlusion_block`، برچسب‌های کیفیت و واحدها
- `src/posture_ai/lab/report_generator.py` — تبدیل تاریخ جلالی و `format_datetime_fa`
- `configs/lab_quality_policy.json` — آستانه‌های کیفیت و کادر (عیناً در `android/core/.../QualityPolicy.kt` بازتولید و با آزمون قفل شده)
- `configs/feature_registry.yaml` — وضعیت `enabled: false` دست‌نخورده مانده است
- `tests/**` — همهٔ ۶۰ فایل آزمون
- `docs/**`, `datasets/**`, `schemas/**`, `tools/**`, `examples/**`

## ۳. اثبات با Git

```
$ git diff --quiet d26e752..HEAD -- src tests configs schemas tools docs datasets examples
src/tests/configs/schemas/tools/docs/datasets/examples: UNCHANGED

$ git diff --stat d26e752..HEAD -- . ':!android'
 .github/workflows/android.yml | 124 ++++++++++++++++++++++++++++
 .gitignore                    |  14 +++
 2 files changed, 138 insertions(+)
```

تنها تغییر بیرون از پوشهٔ `android/`:

1. **افزودن** یک گردش‌کار جدید: `.github/workflows/android.yml` (فایل تازه، هیچ گردش‌کار موجودی تغییر نکرد).
2. **افزودن** چند خط به انتهای `.gitignore` برای خروجی‌های بیلد اندروید و بستهٔ مدل. هیچ قاعدهٔ قبلی حذف یا تغییر نکرد.

هیچ فایل موجودی ویرایش، حذف، تغییر نام یا جابه‌جا نشد.

## ۴. چه چیزی اضافه شد

```
android/
├── core/                     # Kotlin/JVM خالص: پورت موتور قطعی + آزمون‌های برابری
├── app/                      # اپ اندروید: Compose، CameraX، MediaPipe، ذخیرهٔ محلی، گزارش
├── tools/generate_parity_fixtures.py
└── *.md                      # مستندات فارسی
```

## ۵. قواعد علمی‌ای که عیناً حفظ شدند

| قاعده | در پایتون | در اندروید |
|---|---|---|
| نقطهٔ «تخمینی» عدد نمی‌سازد | `_require` → `landmark_estimated_not_observed` | `requireLandmarks` (همان ترتیب بررسی) |
| کف دیده‌شدن ۰٫۷۰، کف اندازه‌گیری ۰٫۶ | `contracts.py`, policy | `Contracts.kt`, `QualityPolicy.kt` |
| کیفیت زیر `q2` به هندسه نمی‌رسد | `engine.analyze_view` | `analyzeView` / `AssessmentPipeline` |
| نمای نادرست رد می‌شود | `VIEW_CHECK_TOLERANCE` | همان نقشه و همان آستانه |
| هر شاخص فقط از نمای خودش | `catalog` + `aggregator` | همان فهرست، همان قاعده |
| تعارض میانگین گرفته نمی‌شود | `Conflict` + آستانهٔ ۵ درجه | `aggregate` + `Conflict` |
| K01–K06 هرگز ارزیابی نمی‌شوند | `evaluable=False` | `evaluable=false` + آزمون ناوردا |
| `NOT_EVALUABLE` هرگز عدد نمی‌شود | `MeasurementStatus` | `MeasurementStatus` + آزمون |
| گزارش فارسی با اعداد فارسی و تاریخ جلالی | `render_multiview_html_fa` | `renderMultiviewHtmlFa` (HTML بایت‌به‌بایت یکسان) |

## ۶. آزمون‌های پایتون پس از تغییرات

پس از افزودن پوشهٔ `android/`، همان فرمان مبنا دوباره اجرا شد:

```
$ python -m pytest tests/ -q
505 passed
```

هیچ آزمونی حذف، غیرفعال (`skip`) یا تغییر داده نشد. گردش‌کار CI نیز در هر اجرا همین مجموعه را دوباره اجرا می‌کند.
