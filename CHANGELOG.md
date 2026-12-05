# تغییرات

قالب بر اساس [Keep a Changelog](https://keepachangelog.com/fa/1.1.0/). نسخه‌گذاری معنایی از زمان اعلام نسخهٔ انتشار آغاز می‌شود؛ این پروژه فعلاً نمونهٔ پژوهشی است.

## [Unreleased]

### Fixed — گزارش و PDF بر اساس خروجی واقعی چاپ‌شده
- کدهای داخلی از متن کاربر حذف شدند: وضعیت کیفیت، وضعیت رجیستری، وضعیت مدل بینایی، منبع مشاهدات و نام بک‌اند سیلوئت حالا جملهٔ فارسی دارند؛ کدها فقط در «۷. پیوست فنی (برای توسعه‌دهنده)» می‌مانند.
- واحدها فارسی شدند (درجه/نسبت/میلی‌متر) و متن مشاهدات دیگر `degrees`/`ratio` نشان نمی‌دهد.
- جهت‌دهی عدد اصلاح شد: هر مقدار در `unicode-bidi: isolate` قرار می‌گیرد تا علامت منفی در متن راست‌به‌چپ جابه‌جا نشود (`0.015-` ⇒ `-0.015`).
- تاریخ و ساعت شمسی و خوانا شد (`۱۴۰۵/۰۹/۱۴ · ۱۸:۴۲`) با تبدیل تقویم بدون وابستگی جدید.
- PDF: تیتر بخش ۲ دیگر از تصویر اسکلت جدا نمی‌شود (`break-inside: avoid`، `break-after: avoid`) و بخش‌ها از ۱ تا ۷ مرتب شماره خوردند (۳.۱ سیلوئت، ۳.۲ پوشیدگی).
- UI: همان برچسب‌های فارسی سرور استفاده می‌شود؛ دیگر `candidate_proxy_display_only` یا `front_like` خام نمایش داده نمی‌شود.
- `tests/test_report_presentation.py` با ۳۴ تست این قاعده‌ها را قفل می‌کند.

### Added — فاز ۱ ارتقای چندنمایی: مدل داده، کاتالوگ و schema v5
- `posture_ai.lab.multiview`: `ViewName`، `CaptureState` (شش حالت)، `MetricStatus` (شش وضعیت) و `ViewReport`.
- `metric_status_for()` هر نتیجهٔ `geometry_engine` را بدون ساختن مقدار جدید به یکی از شش وضعیت نگاشت می‌کند؛ دلیل ناشناخته هرگز `EVALUATED` نمی‌شود.
- کاتالوگ ۱۵ شاخص: F01–F03/L01–L02 پیاده‌شده؛ B01/B02 و S01/S02 طراحی‌شده ولی `implemented=False`؛ K01–K06 همیشه `evaluable=False` با دلیل ثابت.
- اعتبارسنجی کاتالوگ در زمان import: شناسهٔ تکراری، نمای ناسازگار با پیشوند، نقطهٔ ناشناخته و هرگونه واگرایی از `geometry_engine` را رد می‌کند.
- SQLite schema **v5** فقط-افزایشی: ستون `view` در `analysis_runs` + جدول‌های `multiview_sessions`/`multiview_views`/`multiview_metrics`؛ ردیف‌های v4 با `view = NULL` معتبر می‌مانند.
- ۲۶ تست در `tests/test_multiview_model.py`، شامل اثرانگشت ثابت خروجی تک‌تصویری (بدون تغییر رفتار).

### Added — ممیزی و طرح ارتقای چندنمایی (فاز ۰)
- `docs/MULTIVIEW_AUDIT_FA.md`: baseline ثبت‌شده (۳۶۷ تست، ۷ گیت) و شکاف هر ۱۵ بند مأموریت با شاهد کد.
- `docs/MULTIVIEW_ARCHITECTURE_FA.md`: مدل داده (`ViewName`/`CaptureState`/`MetricStatus`)، کاتالوگ شاخص‌ها (جلو/پشت/پهلو + K01–K06 همیشه ارزیابی‌نشده)، Aggregator بدون میانگین‌گیری، نقشهٔ خطا→پیام فارسی، API چندنمایی، مهاجرت v5 و طرح PDF.
- هیچ کدی برای چندنمایی در این فاز نوشته نشد؛ چیزی Completed اعلام نشد.

### Added — کلیپ انیمیشنی خط لوله (تولید با کد)
- `tools/make_demo_animation.py`: شش صحنه (عکس ← گیت کیفیت ← نقاط ← هندسه ← لباس گشاد ← گزارش) به صورت GIF.
- همهٔ اعداد داخل فریم‌ها از `geometry_engine.compute_measurements` خوانده می‌شوند؛ هیچ عددی دستی نوشته نشده است.
- صحنهٔ ۵ همان قاعدهٔ پوشیدگی را نشان می‌دهد: نقاط لگن حلقهٔ کهربایی می‌شوند و F02/F03/L02 بدون عدد `not_assessable` می‌مانند.
- `docs/assets/lab-demo.gif` (حدود ۵۴۰ کیلوبایت، ۱۲٫۸ ثانیه، ۱۰ fps) و `docs/DEMO_ANIMATION_FA.md`؛ ۱۶ تست در `tests/test_demo_animation.py`.

### Changed — پین MediaPipe روی نسخهٔ موجود در PyPI
- `mediapipe==0.10.14` از PyPI برداشته شده بود و نصب `.[lab]` شکست می‌خورد؛ پین به `0.10.15` (همان API قدیمی، تأییدشده با اجرای کامل تست‌ها) منتقل شد.

### Added — پوشیدگی لباس و نقاط تخمینی
- تفکیک `observed` / `estimated` / `missing` برای هر نقطه (`OBSERVED_VISIBILITY_MIN = 0.70`).
- شاخص وابسته به نقطهٔ تخمینی `not_assessable` می‌شود (`landmark_estimated_not_observed`)، نه محاسبه با حدس.
- بلوک `occlusion` در گزارش JSON/Markdown/HTML، خط «پوشیدگی لباس یا اندام» در فهرست ارزیابی‌نشده‌ها.
- overlay: حلقهٔ کهربایی برای نقطهٔ تخمینی + راهنما؛ نقطهٔ سبز برای مشاهده‌شده.
- SQLite schema v4: ستون `occlusion_json` با مهاجرت فقط-افزودنی.
- رابط و راهنمای نمایشگاه: لباس معمولی کافی است؛ لباس ورزشی یا چسبان اجباری نیست.
- `docs/LAB_CLOTHING_OCCLUSION_FA.md` و ۲۶ تست مستقل (`tests/test_clothing_occlusion.py`).

### Added — Exhibition آزمایشی
- راه‌انداز ویندوز `Launch_Exhibition.bat` و راهنمای فارسی؛ نصب اولیهٔ وابستگی‌ها نیازمند اینترنت است.
- رفع نمایش نتیجهٔ قدیمی پس از تغییر عکس، و روشن‌سازی اینکه PDF شامل تصویر شخص است؛ اجرای واقعی Windows، PDF و Qwen هنوز تأیید نشده است.

### Changed — بازسازی README و هم‌راستاسازی وضعیت‌ها
- `README.md` از نو حول سه مسیر واقعی مخزن نوشته شد: Capture/Pilot، Single-Image Lab و Evaluation/Data.
- وضعیت اجزا با تاریخ `2026-12-03`، تفکیک پیاده‌سازی آزمایشی از Gate رسمی، دستورهای اصلاح‌شده و نشان CI زنده ثبت شد؛ عدد ثابت «تست‌های passing» حذف شد.
- `docs/README_FA.md`، `docs/ROADMAP.md` و `docs/ROADMAP_FA.md` با همین وضعیت هم‌راستا شدند. CI نیز برای اجرای کامل تست‌ها `.[dev,lab]` و کتابخانهٔ سیستمی `libgl1` را نصب می‌کند تا تست‌های وابسته به Lab در محیط کامل اجرا شوند. رفتار کد تغییر نکرد.

### Added — پروتکل مجموعهٔ متخصص (گام ۶)
- `datasets/expert/protocol.json`: فاز ۱ فقط نمای روبه‌رو، ۱۲–۲۰ آزمودنی، ۲ دست لباس، ۲ عکس در هر دست، ۱۱ نقطهٔ هندسی، ۲ راتر با تلورانس ۸ پیکسل و داوری راتر سوم، ۸ بررسی QC، قواعد رضایت و ذخیره‌سازی.
- `docs/LAB_EXPERT_PROTOCOL_FA.md`: پروتکل اجرایی، راهنمای برچسب‌گذاری، داوری اختلاف، محرمانگی و مرزهای ادعا.
- `tools/check_expert_protocol.py` و گیت CI: انطباق پروتکل با schema، مجموعهٔ نقاط، دامنهٔ فاز ۱، سیاست کیفیت و مستند.

### Added — لایهٔ عدم‌قطعیت (گام ۵)
- `tools/geometry_uncertainty.py`: بازهٔ اطمینان bootstrap روی میانه با دانهٔ ثابت، شمارش جفت به‌ازای هر شاخص، نرخ شکست استخراج و ناسازگاری فرد، برآورد تقریبی جفت لازم، حکم `insufficient_n` زیر ۳۰ جفت.
- `docs/LAB_GEOMETRY_UNCERTAINTY_FA.md`: اجرای واقعی روی ۵ جفت؛ F01 با بازهٔ [۱٫۶۲ , ۷۵٫۴۳] درجه.

### Added — واردسازی COCO (گام ۴)
- `tools/import_coco.py`: فیلتر مجوز هر تصویر (NonCommercial/NoDerivs رد، ShareAlike علامت‌دار)، فیلتر نمای heuristic، فیلتر تک‌نفره، خروجی JSONL قطعی + manifest، `--dry-run`، امتناع از نوشتن در مخزن.
- `src/posture_ai/lab/dataset_format.py`: مبدل مشترک COCO → lab.
- `docs/LAB_COCO_IMPORT_FA.md`.

### Added — توافق هندسه (گام ۳)
- `tools/compare_landmark_geometry.py`: ساخت `LandmarkSet` از نقاط مرجع، اجرای موتور هندسه روی دو طرف، دلتای علامت‌دار و قدرمطلق هر شاخص، تطبیق فرد با IoU جعبه، نسبت مقیاس، جدول Markdown و سلب مسئولیت فارسی.
- `docs/LAB_GEOMETRY_AGREEMENT_FA.md` — ۲۶ نمونه، ۲۰ شکست استخراج، ۱ ناسازگاری فرد، ۵ جفت.

### Added — مسیر دادهٔ ارزیابی (گام ۲)
- `tools/import_dataset.py`: واردسازی SelfMadeHumanPose فقط برای ارزیابی، هش و provenance، تشخیص annotation ناقص، جلوگیری از تکرار، dry-run.
- `datasets/acquisition_plan.json`، `tools/check_dataset_files.py`، اسکلت دیتاست متخصص، `docs/LAB_DATASET_IMPORT_FA.md`، `docs/LAB_DATA_ACQUISITION_FA.md`.

### Added — ممیزی دیتاست‌ها (گام ۱)
- `datasets/{candidates,audit_report}.json` و `tools/audit_datasets.py`: ۱۱ کاندید از نظر payload، متن مجوز و تناسب دامنه.
- `docs/LAB_DATASETS_AUDIT_FA.md`.

### Added — آزمایشگاه تک‌عکس v0.2 → v0.4
- v0.2: مسیر تصویر پاک‌سازی‌شده بدون متادیتا، سرور loopback، تطبیق دقیق تگ مدل، فیلتر سراسری متن مدل، مجموعهٔ دادهٔ مصنوعی با پیاده‌سازی مرجع مستقل، repository SQLite.
- v0.3: نمایش سیلوئت، عدم ارسال `q1` به مدل بینایی، وضعیت و اطمینان هر مرحله در همهٔ قالب‌ها، بنچمارک جداسازی، `tools/verify_qwen.py`.
- v0.4: دو بک‌اند جداسازی مستقل با نام روی هر خروجی، `not_assessable` به‌جای fallback خاموش، خروجی صریح artifact، schema v3، پروتکل مقایسه روی عکس‌های خودمان.

### Fixed
- تست شکنندهٔ بازتولیدپذیری در `tests/test_geometry_uncertainty.py` (مقایسه شامل timestamp بود).
- پین شدن `mediapipe==0.10.14`: نسخه‌های جدیدتر 0.10.x API قدیمی را حذف می‌کنند و ماسک سیلوئت بی‌صدا از بین می‌رفت.

## [P0] — 2026-08-06
- ایمنی، واژگان مجاز، یکپارچگی داده و گیت‌های اولیه کامل شد.
