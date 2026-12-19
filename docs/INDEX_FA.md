# فهرست مستندات

همهٔ اسناد این مخزن، دسته‌بندی‌شده با یک جملهٔ «چه سؤالی را جواب می‌دهد».

## ۱. پایه — این پروژه چه هست و چه نیست

| سند | پاسخ به |
|---|---|
| [`README.md`](../README.md) | نمای کلی، وضعیت، شروع سریع و آموزش استفاده |
| [`intended_use.md`](intended_use.md) | کاربرد مجاز، محدودیت‌ها و مرز ابزار پزشکی |
| [`terminology.md`](terminology.md) | واژگان مجاز و ممنوع محصول |
| [`ROADMAP.md`](ROADMAP.md) | فازهای P0–P6، Gateها و شرایط عبور |
| [`ROADMAP_FA.md`](ROADMAP_FA.md) | نقشهٔ راه گرافیکی فارسی |
| [`P0_EXIT_REVIEW.md`](P0_EXIT_REVIEW.md) | شواهد بسته‌شدن فاز P0 |

## ۲. پروتکل پژوهش و Pilot

| سند | پاسخ به |
|---|---|
| [`capture_protocol.md`](capture_protocol.md) | عکس چطور گرفته شود (نما، فاصله، نور، قاب) |
| [`participant_clothing_and_privacy.md`](participant_clothing_and_privacy.md) | پوشش آزمودنی، مشارکت برابر و حریم خصوصی |
| [`feasibility_pilot_plan.md`](feasibility_pilot_plan.md) | طرح Pilot، اندازهٔ نمونه و معیار خروج |
| [`pilot_start_here.md`](pilot_start_here.md) | از کجا شروع کنم (اپراتور Pilot) |
| [`pilot_operator_runbook.md`](pilot_operator_runbook.md) | اجرای گام‌به‌گام یک جلسهٔ Pilot |
| [`P1_RESEARCH_PLAN.md`](P1_RESEARCH_PLAN.md) | مشخصات فاز P1 |
| [`data_handling.md`](data_handling.md) | داده کجا ذخیره می‌شود، چقدر می‌ماند، چطور حذف می‌شود |
| [`github_actions_setup.md`](github_actions_setup.md) | CI، امنیت و تنظیمات GitHub |

## ۳. آزمایشگاه تک‌عکس (مسیر آزمایشی ایزوله)

| سند | پاسخ به |
|---|---|
| [`LAB_MVP_FA.md`](LAB_MVP_FA.md) | معماری، خروجی‌ها، بنچمارک و محدودیت‌های آزمایشگاه v0.4 |
| [`LAB_CLOTHING_OCCLUSION_FA.md`](LAB_CLOTHING_OCCLUSION_FA.md) | لباس معمولی، نقاط تخمینی و قاعدهٔ «هیچ نقطه‌ای جعل نمی‌شود» |
| [`DEMO_ANIMATION_FA.md`](DEMO_ANIMATION_FA.md) | کلیپ انیمیشنی خط لوله: شش صحنه، تولید با کد، `docs/assets/lab-demo.gif` |
| [`MULTIVIEW_AUDIT_FA.md`](MULTIVIEW_AUDIT_FA.md) | ممیزی معماری موجود و شکاف‌ها برای ارتقای چندنمایی (فاز ۰) |
| [`INTEGRATION_AUDIT_FA.md`](INTEGRATION_AUDIT_FA.md) | ممیزی کد موجود برای ارتقا به معماری یکپارچهٔ نسخهٔ ۲.۰ (مرحلهٔ A) |
| [`MULTIVIEW_V2_ARCHITECTURE_FA.md`](MULTIVIEW_V2_ARCHITECTURE_FA.md) | معماری هدف نسخهٔ ۲.۰: جریان هشت‌مرحله‌ای، قرارداد شواهد مشترک، معناشناسی شکست (مرحلهٔ B) |
| [`MULTIVIEW_ARCHITECTURE_FA.md`](MULTIVIEW_ARCHITECTURE_FA.md) | طرح فنی چندنمایی: مدل داده، کاتالوگ شاخص، Aggregator، UI، DB v5 |
| [`IMAGE_QUALITY_GUIDE_FA.md`](IMAGE_QUALITY_GUIDE_FA.md) | راهنمای عکس‌برداری سه نما و اینکه تصویر نامناسب چه می‌شود |
| [`SCIENTIFIC_INTEGRITY_FA.md`](SCIENTIFIC_INTEGRITY_FA.md) | قرارداد علمی: نماهای مستقل، بدون میانگین، شاخص‌های ارزیابی‌نشدنی، بدون تشخیص |
| [`UPGRADE_CHANGELOG_FA.md`](UPGRADE_CHANGELOG_FA.md) | تغییرات ارتقای چندنمایی فاز به فاز و کارهای انجام‌نشده |
| [`LAB_DATASETS_FA.md`](LAB_DATASETS_FA.md) | دیتاست‌های عمومی و نحوهٔ استفاده از آن‌ها |
| [`LAB_QWEN_LOCAL_FA.md`](LAB_QWEN_LOCAL_FA.md) | اجرای Qwen3-VL-4B بدون Ollama: وزن‌ها بیرون از مخزن، سه مسیر اجرا و آماده‌سازی |

## ۴. مسیر دادهٔ ارزیابی (گام‌های ۱–۶)

| سند | پاسخ به | گام |
|---|---|---|
| [`LAB_DATASETS_AUDIT_FA.md`](LAB_DATASETS_AUDIT_FA.md) | کدام دیتاست‌ها از نظر مجوز و دامنه قابل استفاده‌اند؟ | ۱ |
| [`LAB_DATASET_IMPORT_FA.md`](LAB_DATASET_IMPORT_FA.md) | داده چطور وارد مسیر ارزیابی می‌شود و چه چیزی رد می‌شود؟ | ۲ |
| [`LAB_DATA_ACQUISITION_FA.md`](LAB_DATA_ACQUISITION_FA.md) | برنامهٔ تهیهٔ COCO/MPII/Mendeley، حجم، مجوز و تقسیم داده | ۲ |
| [`LAB_GEOMETRY_AGREEMENT_FA.md`](LAB_GEOMETRY_AGREEMENT_FA.md) | هندسهٔ استخراج‌شده چقدر با نقاط مرجع می‌خواند؟ | ۳ |
| [`LAB_COCO_IMPORT_FA.md`](LAB_COCO_IMPORT_FA.md) | COCO با چه فیلتر مجوز و نمایی وارد می‌شود؟ | ۴ |
| [`LAB_GEOMETRY_UNCERTAINTY_FA.md`](LAB_GEOMETRY_UNCERTAINTY_FA.md) | با این داده چقدر می‌شود حرف زد و چند نمونه لازم است؟ | ۵ |
| [`LAB_EXPERT_PROTOCOL_FA.md`](LAB_EXPERT_PROTOCOL_FA.md) | مجموعهٔ متخصص خودمان چطور جمع‌آوری و برچسب‌گذاری شود؟ | ۶ |
| [`LAB_TRAINING_READINESS_FA.md`](LAB_TRAINING_READINESS_FA.md) | آیا دادهٔ فعلی برای آموزش مجاز و کافی است؟ (پاسخ: نه، با اعداد) | ۷ |

## ۵. داده و سیاست

| سند | پاسخ به |
|---|---|
| [`../datasets/audit_report.json`](../datasets/audit_report.json) | خروجی ماشین‌خوان ممیزی ۱۱ دیتاست |
| [`../datasets/acquisition_plan.json`](../datasets/acquisition_plan.json) | برنامهٔ تهیهٔ داده به‌صورت ماشین‌خوان |
| [`../datasets/expert/protocol.json`](../datasets/expert/protocol.json) | پروتکل مجموعهٔ متخصص به‌صورت ماشین‌خوان |
| [`../datasets/expert/schema.json`](../datasets/expert/schema.json) | اسکیمای برچسب مجموعهٔ متخصص |

## ۶. برنامهٔ تمرینی و مدل زبانی (مسیر محصولی)

| سند | پاسخ به |
|---|---|
| [`COACH_V1_FA.md`](COACH_V1_FA.md) | برنامهٔ تمرینی چطور ساخته می‌شود، چه ایمنی‌ای دارد و چه چیزی نیست؟ |
| [`COACH_LLM_FA.md`](COACH_LLM_FA.md) | مدل زبانی سبک چطور محلی اجرا می‌شود، چه گاردریل‌هایی دارد و اپلیکیشن چطور به آن وصل شود؟ |
| [`BADANE_INTEGRATION_FA.md`](BADANE_INTEGRATION_FA.md) | اپ «بدنه» چه دارد، چه چیزی برای اتصال مربی کم است و فازهای اتصال چیست؟ |
| [`BADANE_PHASES_STATUS_FA.md`](BADANE_PHASES_STATUS_FA.md) | کدام فاز اتصال بدنه انجام شده و شاهدش کجاست؟ |
| [`COACH_TRAINEE_PRIVACY_FA.md`](COACH_TRAINEE_PRIVACY_FA.md) | مربی دقیقاً چه چیزی از شاگرد می‌بیند و چه چیزی هرگز نمی‌بیند؟ |
| [`DEDICATED_ANALYSIS_FA.md`](DEDICATED_ANALYSIS_FA.md) | سه تحلیل اختصاصی پاسچر چیست، کدامش واقعاً سنجیده می‌شود و کدام صادقانه «سنجیده نمی‌شود»؟ |

## ۷. تست و سلامت کد

| سند | پاسخ به |
|---|---|
| [`COLAB_TEST_FA.md`](COLAB_TEST_FA.md) | تست کلی اپ (Flutter/بک‌اند/موتور) در Google Colab چطور اجرا می‌شود و چه چیزی را اثبات می‌کند؟ |

## قاعدهٔ مستندات

- هر سند محصولی باید جملهٔ «ابزار تشخیص پزشکی نیست» را داشته باشد.
- هر ادعای عددی باید ابزار بازتولیدکننده و فایل خروجی را نام ببرد.
- اگر عددی از نمونهٔ کوچک آمده، محدودیتش در همان سند نوشته می‌شود.
- سند بدون تاریخ و وضعیت («انجام‌شده»/«طراحی‌شده»/«اجرا نشده») منتشر نمی‌شود.
