# ممیزی معماری — ارتقا به سامانهٔ یکپارچهٔ تحلیل چندنمایی (نسخهٔ ۲.۰)

این سند **مرحلهٔ A** از مأموریت ارتقاست و فقط از کد موجود حرف می‌زند. هر ادعا با
مسیر فایل یا نام تست پشتیبانی می‌شود؛ هر جا قابلیتی وجود ندارد، همان نوشته شده است.

**خط پایهٔ اندازه‌گیری‌شده (۲۰۲۶-۱۲-۰۱، شاخهٔ مبنا `1230ffe`):**

| سنجه | مقدار واقعی |
| --- | --- |
| تست‌ها | ۵۴۸ تست در ۴۴ فایل — همه سبز (`pytest -q`) |
| گیت‌ها | ۷ اسکریپت `tools/check_*.py` — همه PASS |
| کد لابراتوار | ۷٬۶۹۴ خط در ۲۲ ماژول `src/posture_ai/lab/**` |
| مسیرهای HTTP | ۱۱ مسیر در `web_ui.py` |
| متغیرهای محیطی | ۹ متغیر (۸ مورد `POSTURE_AI_*` و `OLLAMA_HOST`) |
| مستندات | ۳۵ سند در `docs/` |

## ۱. معماری موجود

سه لایهٔ مستقل در یک مخزن زندگی می‌کنند:

1. **هستهٔ پژوهش (P0/P1)**: `src/posture_ai/domain`, `features/registry.py`,
   `storage/`, `screening/`, `pilot/`, `ui/capture_intake.py`. رجیستری قابلیت‌ها
   همه `enabled: false` است و گیت `check_feature_registry.py` همین را تضمین می‌کند.
2. **لابراتوار تحلیل (مسیر آزمایشی)**: `src/posture_ai/lab/**` + `tools/*.py` +
   `web_ui.py`. هیچ ماژول هسته‌ای به لابراتوار وابسته نیست (گیت
   `check_lab_isolation.py`).
3. **مستندات و طرح‌ها**: `docs/`, `schemas/`, `datasets/` (فقط شناسنامه، بدونpayload).

### جریان داده — مسیر تک‌عکس (موجود، کامل)

```
POST /api/analyze
  → image_service.load_image (EXIF، فرمت، اندازه)
  → assessment_engine.assess_quality (q0…q3 + دلایل)
  → pose_engine (MediaPipe / replay / unavailable)
  → geometry_engine.compute_* (F01–F03, L01–L02؛ مقدار یا not_assessable)
  → silhouette_engine (اختیاری، بک‌اند نام‌دار)
  → qwen_service | qwen_local (توصیف تصویری، فقط متنی)
  → report_generator.render_html_fa / render_markdown_fa / report_to_dict
```

### جریان داده — مسیر سه‌نما (موجود، بدون Qwen)

```
POST /api/multiview/session            → session_id (در حافظه، ۳۰ دقیقه)
POST /api/multiview/view               → multiview.engine.analyze_view(view)
     decode → quality → pose → شمارش نقاط مشاهده‌شده → framing
           → estimate_view (تشخیص نما) → geometry همان نما
POST /api/multiview/report             → aggregator.aggregate(views) + multiview.report
POST /api/multiview/save               → database.save_multiview_report (فقط با DB صریح)
```

`analyze_view` در هیچ حالتی مدل بینایی را صدا نمی‌زند؛ تست
`test_view_analysis_never_touches_the_vision_model` همین را قفل کرده است.

### وضعیت موتورها (بررسی‌شده در کد)

| موتور | فایل | واقعیت |
| --- | --- | --- |
| MediaPipe Pose | `pose_engine.py` | بک‌اند `mediapipe_solutions`، بک‌اند بازپخش JSON برای تست، و `UnavailableBackend` با دلیل. نقاط با `visibility` ذخیره می‌شوند؛ آستانهٔ مشاهده ۰٫۷۰. |
| هندسه | `geometry_engine.py` | سه مجموعهٔ اندازه‌گیری (جلو/جانبی/پشت)، `_require` برای نقاط واجد شرط، `estimate_view` سه‌حالته، خروجی `Measurement` با `status/provenance/limitations`. |
| Qwen (Ollama) | `qwen_service.py` | کلاینت HTTP، پرامپت نسخه‌دار، فیلتر جمله‌ای (عدد/بیماری)، `parse_vision_payload` با allowlist. |
| Qwen (محلی) | `qwen_local.py` | مسیر `llama_server` (GGUF خودمان) و `transformers` (تنبل). وزن واقعی در این محیط آزموده نشده است. |
| Aggregator | `multiview/aggregator.py` | ۱۵ شاخص، تعارض F01↔B01 و F02↔B02 بالای ۵°، K01–K06 همیشه `NOT_EVALUABLE`، بدون میانگین‌گیری. |
| گزارش | `report_generator.py` + `multiview/report.py` | دو رندر جدا؛ PDF = چاپ مرورگر (iframe + `srcdoc`)، نه تولید سمت سرور. |


> اعداد جدول بالا **وضعیت در تاریخ اجرای ممیزی (مرحلهٔ A)** است، نه وضعیت امروز.
> هر مرحلهٔ بعدی تست اضافه می‌کند و این اعداد بزرگ‌تر می‌شوند؛ تست
> `test_integration_audit.py` هم همین را می‌سنجد: سند باید همان خط پایهٔ مرحلهٔ A را نقل کند
> و مخزن نباید زیر آن کوچک شده باشد.

### فهرست ماژول‌ها (همه بررسی‌شده)

| مسیر | نقش |
| --- | --- |
| `lab/image_service.py` | بارگذاری، EXIF، سیاست پذیرش تصویر |
| `lab/assessment_engine.py` | خط لولهٔ تک‌عکس: کیفیت، pose، هندسه، سایه، بینایی |
| `lab/pose_engine.py` | MediaPipe، بازپخش JSON، بک‌اند ناموجود |
| `lab/geometry_engine.py` | فرمول‌ها، `_require`، `estimate_view`، اندازه‌گیری‌های سه نما |
| `lab/contracts.py` | `Measurement`, `Observation`, `VisionOutput`, `LabReport`, `StageQuality` |
| `lab/qwen_service.py` | کلاینت Ollama + فیلتر متن + `parse_vision_payload` |
| `lab/qwen_local.py` | مسیرهای `llama_server` و `transformers` + مانيفست وزن‌ها |
| `lab/silhouette_engine.py` | بک‌اندهای جداسازی و سایهٔ قابل چاپ |
| `lab/report_generator.py` | گزارش تک‌عکس (HTML/Markdown/dict) |
| `lab/web_ui.py` | صفحهٔ تک‌فایلی، ۱۱ مسیر HTTP، جادوگر سه‌نما |
| `lab/multiview/engine.py` | `analyze_view` برای هر نما، بدون مدل بینایی |
| `lab/multiview/views.py` | `ViewName`, `CaptureState`, `MetricStatus`, `ViewReport` |
| `lab/multiview/catalog.py` | ۱۵ شاخص و نگاشت نقطه↔شاخص |
| `lab/multiview/messages.py` | کد → جملهٔ فارسی؛ شماره‌های فارسی |
| `lab/multiview/session.py` | نشست در حافظه، فقط نتیجه، انقضای ۳۰ دقیقه |
| `lab/multiview/aggregator.py` | تجمیع هندسی، تعارض، خلاصه، پوشش |
| `lab/multiview/report.py` | گزارش چاپی سه‌نما با کارت خلاصه |

## ۲. نقاط قوت

1. **صداقت داده**: هیچ مقدار جای‌گزین (صفر/پیش‌فرض) ساخته نمی‌شود؛ `not_assessable`
   با دلیل ثبت می‌شود (`geometry_engine._require`, `measurement_is_not_assessable`).
2. **تفکیک نماها**: هر نما مستقل پردازش و ذخیره می‌شود؛ خرابی یک نما بقیه را حذف نمی‌کند
   (`test_broken_side_view_keeps_front_and_back_results`).
3. **بدون میانگین‌گیری کور**: تعارض ثبت می‌شود و هر دو مقدار می‌مانند.
4. **کنترل متن مدل**: خروجی Qwen از allowlist و فیلتر جمله‌ای می‌گذرد؛ عدد از مدل به
   گزارش نمی‌رسد (`filter_model_text`, `parse_vision_payload`).
5. **مسیرهای شکست صریح**: نبود MediaPipe، نبود Ollama، فایل ناخوانا، بک‌اند معیوب —
   همه به وضعیت نام‌دار با پیام فارسی تبدیل می‌شوند، نه استثنا.
6. **گیت‌های ایزوله‌سازی**: رجیستری خاموش، مرز هسته/لابراتوار، عدم کامیت داده و
   اصطلاح‌شناسی، همه در CI اجرا می‌شوند.
7. **جدایی ایزولهٔ آزمایشگاه**: هیچ قابلیت کاربری از `enabled: false` بیرون نیامده است.

## ۳. مشکلات معماری (به ترتیب اثر بر مأموریت ۲.۰)

1. **دو خط لولهٔ موازی با واژگان متفاوت.**
   تک‌عکس `LabReport`/`Measurement` می‌سازد؛ سه‌نما `ViewReport`/`AggregatedMetric`.
   هر دو درست کار می‌کنند، اما یک قرارداد مشترک ندارند (بند ۴ مأموریت).
   شاهد: `contracts.py` در برابر `multiview/views.py`.

2. **موتور تلفیق شواهد وجود ندارد.**
   `aggregate()` فقط خروجی هندسه را ترکیب می‌کند؛ هیچ‌جا شاهد تصویری و شاهد هندسی
   به‌ازای یک شاخص تطبیق داده نمی‌شوند. جست‌وجوی `fusion|fuse|Evidence` در `lab/`
   هیچ کلاس یا تابع مرتبطی برنمی‌گرداند.

3. **Qwen از مسیر سه‌نما کاملاً بیرون است.**
   نه فراخوانی می‌شود و نه جایی برای شاهد آن در گزارش چندنمایی هست. در نتیجه
   «شواهد مکمل» که معیار موفقیت مأموریت است، امروز برقرار نیست.

4. **قرارداد خروجی Qwen با نسخهٔ ۲ هم‌خوان نیست.**
   `VisionOutput` فیلدهای `observation/related_view/visual_evidence/possible_occlusion/
   uncertainty/limitations` را ندارد؛ فقط `observations(region,text,confidence)` و
   چهار فهرست متنی. `confidence` هم فقط `low|medium` است.

5. **وضعیت‌های ارزیابی ناقص‌اند.**
   `MetricStatus` شامل `NOT_EVALUABLE`, `LOW_CONFIDENCE`, `INSUFFICIENT_VISIBILITY`,
   `UNSUPPORTED_VIEW`, `PROCESSING_FAILED` است، اما `INSUFFICIENT_EVIDENCE` و
   `CONFLICTING_EVIDENCE` (بند ۹ مأموریت) وجود ندارند. تعارض فقط در سطح جفت‌شاخص
   (`Conflict`) ثبت می‌شود، نه در وضعیت خودِ شاخص.

6. **عدم‌قطعیت در سطح شاخص ثبت نمی‌شود.**
   `Measurement` هیچ فیلد `confidence`/`uncertainty` ندارد؛ `StageQuality` فقط برای
   مراحل خط لوله است. یعنی «اعتمادپذیری هر شاخص جداگانه» امروز قابل بیان نیست.

7. **پاسخ API سه‌نما از گزارش داخلی فقیرتر است.**
   `web_ui._view_response` فقط `state/quality_label/measurements/evaluated/overlay`
   را برمی‌گرداند؛ `occlusion`، `framing`، visibility هر نقطه و `limitations` در پاسخ
   نیستند. UI نمی‌تواند چیزی را نشان دهد که دریافت نمی‌کند.

8. **دو رندر گزارش با دو منطق.**
   `report_generator.py` (تک‌عکس، ۶۹۱ خط) و `multiview/report.py` (۳۰۱ خط) هر کدام
   قواعد خودشان را دارند (شماره‌گذاری، وضعیت‌ها، اعداد فارسی). نگهداری دوگانه، منبع
   واگرایی آینده است.

9. **تنظیمات فنی مدل در مسیر عادی کاربر است.**
   انتخاب Ollama/llama.cpp/transformers در کارت «تحلیل تک‌عکس» و در مسیر اصلی دیده
   می‌شود؛ بند ۱۰ مأموریت می‌خواهد این‌ها در بخش تنظیمات فنی جدا شوند.

10. **مسیر اصلی کاربر هنوز دو حالت دارد.**
    جادوگر سه‌نما پیش‌فرض است، اما «تحلیل تک‌عکس» به‌عنوان یک حالت هم‌ارز در بالای صفحه
    نشسته است؛ مأموریت می‌خواهد تک‌عکس به ابزار عیب‌یابی/آزمایشگاهی تنزل پیدا کند.

11. **فیلد `warnings` در هیچ قراردادی نیست.**
    هشدارها امروز یا در `limitations` گم می‌شوند یا در `messages_fa`؛ تفکیک
    «محدودیت علمی» از «هشدار اجرایی» وجود ندارد.

12. **نبود آزمون یکپارچهٔ سرتاسری برای سه نما + Qwen.**
    تست‌ها هر لایه را جدا می‌پوشانند (۳۵ تست موتور/تجمیع، ۲۱ تست وب چندنمایی، ۲۷ تست
    Qwen محلی)، اما ترکیب «سه نما + شاهد تصویری + تلفیق» هنوز موضوع تست نیست، چون خودِ
    قابلیت وجود ندارد.

## ۴. وابستگی‌های غیرضروری

| وابستگی | وضعیت واقعی | حکم |
| --- | --- | --- |
| `PyYAML` | فقط `features/registry.py` و `tools/check_p0_gate.py`؛ لابراتوار سیاست را با JSON می‌خواند (`configs/lab_quality_policy.json`) | لازم برای هسته، غیرلازم برای لابراتوار |
| `opencv-python-headless` | هیچ `import cv2` در `src/` نیست؛ فقط نیاز غیرمستقیم mediapipe | وابستگی انتقالی — نباید به‌عنوان نیاز مستقیم مستند شود |
| `numpy` | `pose_engine.py`, `silhouette_engine.py` | لازم |
| `Pillow` | `image_service.py`, `silhouette_engine.py`, `synthetic.py`, `web_ui.py` | لازم |
| `mediapipe==0.10.15` | پین دقیق با دلیل مستند (نسخه‌های بعدی API قدیمی را حذف می‌کنند) | لازم، حفظ شود |
| `transformers`/`torch` | فقط مسیر اختیاری `qwen_local`؛ هیچ‌جا import سطح‌بالا نیست | اختیاری، خارج از CI |

## ۵. قابلیت‌های ناقص (که نباید «انجام‌شده» شمرده شوند)

| قابلیت | آنچه واقعاً هست | آنچه نیست |
| --- | --- | --- |
| تلفیق شواهد | `aggregate()` روی هندسه + تعارض جفت‌شاخص | تطبیق شاهد تصویری با شاهد هندسی، وضعیت `CONFLICTING_EVIDENCE` |
| شاهد تصویری در سه‌نما | هیچ | فراخوانی Qwen برای هر نما و اتصال خروجی به شاخص‌ها |
| عدم‌قطعیت شاخص | `StageQuality` سطح‌مرحله | فیلد `confidence`/`uncertainty` در سطح شاخص |
| قرارداد دادهٔ مشترک | دو dataclass جدا | یک schema واحد با `session_id/view_type/warnings/...` |
| گزارش یکپارچه | دو رندر مستقل | یک رندر مشترک با بخش «شواهد» برای هر شاخص |
| مدل چندنمایی | فقط هندسه | Qwen هیچ نقشی در مسیر سه‌نما ندارد |
| پروتکل اعتبارسنجی متخصص | `docs/LAB_EXPERT_PROTOCOL_FA.md`، `datasets/expert/protocol.json` با `phase_1_views: ["front"]` | پروتکل سه‌نمایی، مقایسهٔ سیستم با داور، تکرارپذیری |
| تولید PDF سمت سرور | چاپ مرورگر | فایل PDF تولیدشده در سرور |
| تنظیمات فنی جدا | کنترل بک‌اند در مسیر اصلی | صفحهٔ تنظیمات فنی مستقل |

## ۶. فایل‌هایی که باید تغییر کنند

| فایل | تغییر لازم |
| --- | --- |
| `lab/contracts.py` | افزودن قرارداد شاهد مشترک و فیلدهای عدم‌قطعیت/هشدار (بدون شکستن مصرف‌کننده‌ها) |
| `lab/multiview/views.py` | وضعیت‌های `INSUFFICIENT_EVIDENCE` و `CONFLICTING_EVIDENCE` |
| `lab/multiview/engine.py` | تولید شاهد ساختاریافته برای هر نما (visibility هر نقطه، framing، کیفیت) |
| `lab/multiview/aggregator.py` | تفکیک «تجمیع هندسی» از «تلفیق شواهد»؛ حفظ رفتار فعلی به‌عنوان لایهٔ اول |
| `lab/qwen_service.py` | نسخهٔ ۲ ساختار خروجی (`related_view`, `visual_evidence`, `uncertainty`, `limitations`) + اعتبارسنجی سخت‌گیرانه‌تر |
| `lab/qwen_local.py` | همان قرارداد خروجی با مسیر محلی |
| `lab/web_ui.py` | پاسخ غنی‌تر هر نما، انتقال تنظیمات مدل به بخش فنی، جریان جدید کاربر |
| `lab/multiview/report.py` | هم‌راستاکردن با گزارش یکپارچه و شواهد هر شاخص |
| `docs/*` | سند معماری هدف، قرارداد داده، و به‌روزرسانی ممیزی‌ها |

## ۷. فایل‌هایی که نباید تغییر کنند (بدون دلیل فنی مستند)

- `features/registry.py` و `configs/feature_registry.yaml` — قابلیت‌ها باید خاموش بمانند
  تا گیت P0/P1 و `check_feature_registry.py` سبز بمانند.
- `tools/check_*.py` — گیت‌ها فقط با دلیل مستند و همراه با به‌روزرسانی تست تغییر کنند.
- `lab/database/migrations.py` — مهاجرت‌ها فقط-افزایشی‌اند؛ نسخهٔ موجود باید معتبر بماند.
- `lab/image_service.py` (سیاست پذیرش تصویر) و `lab/geometry_engine.py` (فرمول‌ها) —
  تغییر فرمول فقط با سند و تست جدید، همان‌طور که در مأموریت آمده است.
- `domain/`, `storage/`, `screening/` — خروجی این ممیزی دلیلی برای دست‌زدن به آن‌ها پیدا نکرد.
- `datasets/` — هیچ داده‌ای کامیت نمی‌شود؛ وضعیت فعلی حفظ شود.

## ۸. نقشهٔ مرحله‌های A–H

| مرحله | وضعیت پس از این سند |
| --- | --- |
| A — ممیزی | **همین سند؛ تمام** |
| B — معماری هدف و قرارداد داده | انجام نشده |
| C — موتور تلفیق شواهد | انجام نشده |
| D — اتصال MediaPipe/Geometry به قرارداد مشترک | انجام نشده |
| E — اتصال Qwen به خط لوله | انجام نشده |
| F — گزارش یکپارچه | انجام نشده |
| G — رابط کاربری | انجام نشده |
| H — تست/رگرسیون/مستندسازی نهایی | انجام نشده |

## ۹. ریسک‌ها و فرض‌های تأییدنشده

1. **هیچ وزن واقعی Qwen در این محیط اجرا نشده است**؛ کیفیت توصیف تصویری مسیر محلی
   اعتبارسنجی نشده و نباید در گزارش‌ها به‌عنوان «آزموده‌شده» معرفی شود.
2. **اعتبار بالینی هیچ شاخصی سنجیده نشده است**؛ تنها سنجهٔ موجود، ۵ جفت مقایسه در
   `docs/LAB_GEOMETRY_AGREEMENT_FA.md` است که «کارکردن» را نشان می‌دهد،نه دقت.
3. **آستانه‌ها** (۰٫۷ مشاهده، ۰٫۳۵/۰٫۶/۰٫۸۵ تشخیص نما، ۵ درجه تعارض، حدهای کیفیت)
   انتخاب‌های مهندسی‌اند، نه حدهای اعتبارسنجی‌شده.
4. **سه نما + Qwen هزینهٔ اجرایی دارد** (زمان مدل به‌ازای هر نما)؛ تصمیم دربارهٔ اجرای
   همزمان یا ترتیبی به مرحلهٔ E موکول است و باید در گزارش شفاف شود.

## ۱۰. جمع‌بندی

سامانهٔ فعلی یک **خط لولهٔ هندسی دقیق و صادق** است با کنترل کیفیت و گزارش خوب؛ آنچه
برای «نسخهٔ ۲.۰» کم است، یک **قرارداد دادهٔ مشترک** و یک **موتور تلفیق شواهد** است که
شاهد تصویری (Qwen) و شاهد هندسی را کنار هم بگذارد و در نبودِ شاهد کافی، به‌جای ساختن
نتیجه، محدودیت را اعلام کند. تا آن مرحله، هیچ قابلیت تازه‌ای «تکمیل‌شده» اعلام نمی‌شود.
