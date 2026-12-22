# فهرست مستندات

این مخزن اکنون فقط **آزمایشگاه پاسچر پایتون** را نگه می‌دارد. هر سند اینجا یک سؤال مشخص را جواب می‌دهد؛
مستندات مسیرهای حذف‌شده (اپ موبایل، برنامهٔ تمرینی، Capture/Pilot، ارزیابی دیتاست) در تاریخچهٔ گیت باقی‌اند.

## ۱. پایه — این پروژه چه هست و چه نیست

| سند | پاسخ به |
|---|---|
| [`README.md`](../README.md) | نمای کلی، نصب، اجرا و وضعیت واقعی |
| [`README_FA.md`](README_FA.md) | خلاصهٔ یک‌صفحه‌ای فارسی |
| [`intended_use.md`](intended_use.md) | کاربرد مجاز، محدودیت‌ها و مرز ابزار پزشکی |
| [`terminology.md`](terminology.md) | واژگان مجاز و ممنوع محصول |
| [`data_handling.md`](data_handling.md) | داده کجا ذخیره می‌شود، چقدر می‌ماند، چطور حذف می‌شود |
| [`participant_clothing_and_privacy.md`](participant_clothing_and_privacy.md) | پوشش آزمودنی، مشارکت برابر و حریم خصوصی |
| [`github_actions_setup.md`](github_actions_setup.md) | CI، امنیت و تنظیمات GitHub |
| [`ROADMAP.md`](ROADMAP.md) · [`ROADMAP_FA.md`](ROADMAP_FA.md) | نقشهٔ راه و وضعیت Gateهای علمی |
| [`UPGRADE_REPORT_FA.md`](UPGRADE_REPORT_FA.md) | هفت فاز A–G: چه ساخته شد، چه نشد و چرا، با اعداد تست |
| [`PRINTING_FA.md`](PRINTING_FA.md) | چاپ و PDF: چرا PDF سمت سرور ساخته نشد و مسیر درست چیست |
| [`PILOT_20_FA.md`](PILOT_20_FA.md) | برنامهٔ پایلوت ۲۰ نفر: رضایت، پروتکل، Colab و چرخهٔ خودکار |
| [`PILOT_CONSENT_FA.md`](PILOT_CONSENT_FA.md) | فرم رضایت آگاهانهٔ پایلوت (کاغذی، بیرون از مخزن) |
| [`PILOT_PROTOCOL_FA.md`](PILOT_PROTOCOL_FA.md) | پروتکل عکس‌برداری v0.1، طرح متادیتا و چک‌لیست روز |
| [`COLAB_LANDMARK_AUDIT_FA.md`](COLAB_LANDMARK_AUDIT_FA.md) | Colab و ۳۳ نقطه: چرا آموزش مدل نه، و گزارش اطمینان چطور خوانده می‌شود |
| [`TRAINING_PIPELINE_FA.md`](TRAINING_PIPELINE_FA.md) | خط تولید آموزش: مانیفست، تقسیم در سطح نفر، دروازه‌ها، کارت مدل و نردبان حکم |
| [`PRIVATE_DATASET_FA.md`](PRIVATE_DATASET_FA.md) | عکس‌های خصوصی: تقسیم زیپ، سیلوئت سیاه‌سفید، برچسب و manifest |

## ۲. آزمایشگاه پاسچر (مسیر اصلی)

| سند | پاسخ به |
|---|---|
| [`LAB_MVP_FA.md`](LAB_MVP_FA.md) | معماری، خروجی‌ها، بنچمارک و محدودیت‌های آزمایشگاه |
| [`LAB_CLOTHING_OCCLUSION_FA.md`](LAB_CLOTHING_OCCLUSION_FA.md) | لباس معمولی، نقاط تخمینی و قاعدهٔ «هیچ نقطه‌ای جعل نمی‌شود» |
| [`LAB_QWEN_LOCAL_FA.md`](LAB_QWEN_LOCAL_FA.md) | اجرای Qwen3-VL-4B بدون Ollama: وزن‌ها بیرون از مخزن و سه مسیر اجرا |
| [`IMAGE_QUALITY_GUIDE_FA.md`](IMAGE_QUALITY_GUIDE_FA.md) | راهنمای عکس‌برداری سه نما و اینکه تصویر نامناسب چه می‌شود |
| [`SCIENTIFIC_INTEGRITY_FA.md`](SCIENTIFIC_INTEGRITY_FA.md) | قرارداد علمی: نماهای مستقل، بدون میانگین، شاخص‌های ارزیابی‌نشدنی، بدون تشخیص |
| [`DEMO_ANIMATION_FA.md`](DEMO_ANIMATION_FA.md) | کلیپ انیمیشنی خط لوله: شش صحنه، تولید با کد، `docs/assets/lab-demo.gif` |
| [`UPGRADE_CHANGELOG_FA.md`](UPGRADE_CHANGELOG_FA.md) | تغییرات ارتقای چندنمایی فاز به فاز و کارهای انجام‌نشده |
| [`DOSSIER_PROGRAM_PLAN_FA.md`](DOSSIER_PROGRAM_PLAN_FA.md) | **نقشهٔ اجرایی مسیر واحد (تأییدشده):** عکس‌ها تا سقف نرم ۱۲ → پرونده → ذخیره در حافظه → برنامهٔ ورزشی قاعده‌محور |
| [`DOSSIER_AND_PROGRAM_FA.md`](DOSSIER_AND_PROGRAM_FA.md) | **وضعیت اجراشدهٔ مسیر واحد:** ماژول‌ها، API، CLI، طرح v8 و تست‌ها |
| [`COACHING_CORE_FA.md`](COACHING_CORE_FA.md) | **هستهٔ تمرکز coaching:** یک مربی و شش مسیر تخصصی؛ جریان تصمیم، وتوی ایمنی، اعتبارسنجی، تداوم و برگهٔ «چرا این برنامه؟» |

## ۳. معماری چندنمایی

| سند | پاسخ به |
|---|---|
| [`MULTIVIEW_AUDIT_FA.md`](MULTIVIEW_AUDIT_FA.md) | ممیزی معماری موجود و شکاف‌ها پیش از ارتقا (فاز ۰) |
| [`MULTIVIEW_ARCHITECTURE_FA.md`](MULTIVIEW_ARCHITECTURE_FA.md) | طرح فنی: مدل داده، کاتالوگ شاخص، Aggregator، UI، DB |
| [`MULTIVIEW_V2_ARCHITECTURE_FA.md`](MULTIVIEW_V2_ARCHITECTURE_FA.md) | معماری هدف نسخهٔ ۲.۰: جریان هشت‌مرحله‌ای، قرارداد شواهد مشترک، معناشناسی شکست |

## ۴. کد و تست

| مسیر | پاسخ به |
|---|---|
| `src/posture_ai/lab/` | تنها مسیر محصول: تک‌عکس، چندنما، رابط وب، سرویس HTTP، دیتابیس اختیاری |
| `tests/` | تست‌های آزمایشگاه و گیت‌ها (`python -m pytest -q`) |
| `tools/check_terminology.py` | واژگان ممنوع محصول |
| `tools/check_p0_gate.py` | وجود اسناد ایمنی و غیرفعال‌بودن Featureها |
| `tools/check_lab_isolation.py` | فقط یک مسیر پاسچر و کاملاً خودبسنده |
| `tools/train_mmd_cva.py` | آموزش کالیبراسیون نشانگرها روی MMD-MSD (ورودی: pose landmarks) |
| `tools/train_swarm.py` | سوارم چندایجنتی آموزش: مربی‌های موازی + منتقد + داور گیت‌های صداقت |
| `notebooks/colab_train_mmd.ipynb` | بازتولید کامل آموزش MMD-MSD در Colab بدون دخالت کاربر |
| `notebooks/colab_train_swarm.ipynb` | اجرای یک‌کلیکی سوارم آموزش در Colab |
| [`MMD_TRAINING_FA.md`](MMD_TRAINING_FA.md) | گزارش صادقانهٔ آموزش روی دادهٔ عمومی: نتایج، محدودیت‌ها، نحوهٔ بازتولید |
| [`SWARM_FA.md`](SWARM_FA.md) | معماری سوارم، پروتکل ایجنت‌ها، نتایج مقایسهٔ مدل‌ها |

## ۳. اجرا، دمو و کیفیت

| سند / ابزار | پاسخ به |
|---|---|
| [`PLAN_PRECISION_FA.md`](PLAN_PRECISION_FA.md) | چه ورودی‌ای واقعاً برنامه را دقیق می‌کند؛ شکاف‌ها و فازهای بعدی |
| `tools/seed_demo.py` | ساخت پایگاه دادهٔ دمو با چهار شخص ساختگی (چرخه، بازخورد، یک «صادر نشد») بدون هیچ دادهٔ واقعی |
| `tools/run_pipeline.py` | همان مسیر واحد از خط فرمان: `--weeks`، `cycle.md` و `cycle.json` |
| `.github/workflows/ci.yml` | سه گیت سیاست + lint (ruff) + type-check هستهٔ مربی (mypy) + کف پوشش ۸۵٪ |
| `pyproject.toml` | محل تعریف همان گیت‌ها (`[tool.ruff]`، `[tool.mypy]`، `[tool.coverage]`) |
