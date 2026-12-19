# Posture AI — Research Workspace

> راهنمای راه‌اندازی نمایشگاه ویندوز و محدودیت‌های فعلی: [EXHIBITION_FA.md](docs/EXHIBITION_FA.md). این نسخه هنوز تأیید نهایی نشده است.

**ثبت استاندارد عکس، اندازه‌گیری هندسی شفاف و ارزیابی پژوهشی — در سه مسیر جدا، با مرزهای صریح و بدون ادعای تشخیص.**

[![CI](https://github.com/avazpoors-stack/posture-ai-research/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/avazpoors-stack/posture-ai-research/actions/workflows/ci.yml)
![status](https://img.shields.io/badge/status-research%20prototype-orange)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-not%20declared-lightgrey)
![data](https://img.shields.io/badge/research%20images-never%20in%20git-critical)

> ⚠️ **این پروژه ابزار تشخیص پزشکی نیست.** جایگزین معاینهٔ متخصص، رادیولوژی یا تصویربرداری استاندارد نیست؛ خروجی آن گزارش پژوهشی است. هیچ توصیهٔ درمان، ارجاع خودکار یا تصمیم بالینی تولید نمی‌کند.

**آخرین بازبینی وضعیت:** `2026-12-03` · **نسخهٔ بسته:** `0.1.0` · **آزمایشگاه تک‌عکس:** `lab-mvp/0.4`

---

## این مخزن امروز چیست؟

Posture AI دیگر فقط یک پروتکل عکس‌برداری یا یک برنامهٔ Capture نیست. مخزن فعلی سه مسیر با بلوغ و کاربرد متفاوت را کنار هم نگه می‌دارد:

| مسیر | کاری که واقعاً انجام می‌دهد | مرز آن |
|---|---|---|
| **۱. Capture و Pilot** | ثبت عکس و metadata به‌صورت محلی، کنترل ورودی، ساخت workspace و خلاصهٔ Pilot؛ همراه اسکریپت‌های ویندوز | هیچ تحلیل پاسچر یا AI در جریان ثبت اجرا نمی‌کند |
| **۲. Single-Image Lab** | تحلیل آزمایشی یک عکس نمای `front`: پاک‌سازی، کیفیت، MediaPipe، هندسهٔ قطعی و تکرارپذیر، سیلوئت، گزارش فارسی و SQLite اختیاری | مسیر ایزوله و پژوهشی؛ فعال‌کنندهٔ Feature یا مدرک عبور P2/P3 نیست |
| **۳. Evaluation و Data** | ممیزی دیتاست، واردسازی، توافق هندسه، فیلتر مجوز COCO، عدم‌قطعیت و پروتکل دادهٔ متخصص | دادهٔ عمومی فقط برای ارزیابی فنی است؛ دادهٔ متخصص هنوز جمع‌آوری نشده |

قرارداد مشترک هر سه مسیر: **عدم جعل داده، عدم صفرگذاری مقدار ناموجود، ثبت دلیل `not_assessable`، و نگه‌داشتن دادهٔ خام بیرون از Git.**

> **مسیر محصولی (جدا از سه مسیر پژوهشی):** بستهٔ `coach/` برنامهٔ تمرینی قاعده‌محور می‌سازد و می‌تواند خلاصه را با یک مدل زبانی محلی و سبک بازنویسی کند. این مسیر هیچ شاخصی را فعال نمی‌کند، برنامهٔ درمانی نمی‌سازد و در Gateهای P2–P6 دخالت ندارد.

> **تفاوت «پیاده‌سازی آزمایشی» و «عبور از Gate رسمی»:** وجود SQLite و رابط کاربری در Lab به معنی کامل‌شدن P2 رسمی نیست. P2 تا P6 همچنان Gateهای علمی جداگانه دارند و در این README هیچ‌کدام گذرانده‌شده اعلام نمی‌شوند.

## وضعیت واقعی اجزا

| جزء | وضعیت در `2026-12-03` | شاهد و محدودیت |
|---|---|---|
| ایمنی و یکپارچگی داده — P0 | ✅ کامل | annotation جدا و تاریخچه‌دار، audit، شناسهٔ پایدار و گیت خودکار؛ [`P0_EXIT_REVIEW.md`](docs/P0_EXIT_REVIEW.md) |
| پروتکل Capture و ابزارهای P1 | 🟡 پیاده‌سازی آماده؛ خروج رسمی انجام نشده | پروتکل، schema، registry، Pilot toolkit، اپ محلی و بستهٔ ویندوز موجودند؛ هنوز capture پروتکلی و بازبینی پژوهشگر لازم است |
| اجرای ویندوز | ✅ پیاده‌سازی و اسکریپت‌های build/run موجود | اجرای موفق روی سیستم کاربر در [`ROADMAP_FA.md`](docs/ROADMAP_FA.md) ثبت شده؛ این مدرک، خروج P1 نیست |
| Lab تک‌عکس | 🧪 نسخهٔ `0.4` ساخته شده و از P0/P1 ایزوله است | [`LAB_MVP_FA.md`](docs/LAB_MVP_FA.md)؛ فقط نمای جلو، بدون اعتبارسنجی بالینی و بدون آموزش مدل |
| پوشیدگی لباس | ✅ ثبت و مسدودسازی شاخص، بدون جعل نقطه | لباس معمولی مجاز؛ نقطهٔ تخمینی (visibility ۰٫۶–۰٫۷) شاخص وابسته را `not_assessable` می‌کند؛ [`LAB_CLOTHING_OCCLUSION_FA.md`](docs/LAB_CLOTHING_OCCLUSION_FA.md) |
| گام ۱ — ممیزی دیتاست | ✅ انجام شده | ۱۱ کاندید؛ [`audit_report.json`](datasets/audit_report.json) |
| گام ۲ — واردسازی SelfMadeHumanPose | ✅ ابزار و اجرای واقعی ثبت شده | ۴۵۰ annotation: ۲۶ کامل، ۴۱۳ ناقص، ۱۱ رد؛ فقط برای ارزیابی فنی |
| گام ۳ — توافق هندسه | ✅ زنجیره اجرا شده | از ۲۶ نمونهٔ کامل: ۲۰ عدم تشخیص pose، ۱ ناسازگاری فرد، **۵ جفت قابل مقایسه** |
| گام ۴ — COCO | 🟡 ابزار ساخته و fixtureها تست شده‌اند | فیلتر مجوز و نما آماده است؛ **روی COCO واقعی اجرا نشده** |
| گام ۵ — عدم‌قطعیت | ✅ محاسبه شده؛ حکم `insufficient_n` | F01 روی ۵ جفت: میانهٔ `9.89°`، بازهٔ ۹۵٪ `[1.62°, 75.43°]`؛ مشاهده است، نه برآورد دقت |
| گام ۶ — دادهٔ متخصص | 🟡 پروتکل آماده؛ داده جمع‌آوری نشده | فاز ۱ فقط `front`؛ [`LAB_EXPERT_PROTOCOL_FA.md`](docs/LAB_EXPERT_PROTOCOL_FA.md) |
| گام ۷ — دروازهٔ آموزش | ⛔ حکم `training_ready: false` | مجوز آموزش (NC/ND و research-only رد) + کف ۵۰۰/۱۰۰/۱۰۰؛ اجرای واقعی: ۲۶ نمونهٔ مجاز از ۴۵۰ (۱۷/۲/۷)؛ [`LAB_TRAINING_READINESS_FA.md`](docs/LAB_TRAINING_READINESS_FA.md) |
| Feature Registry | ⛔ هر چهار candidate غیرفعال | `F01` تا `F04` با `enabled: false`؛ [`feature_registry.yaml`](configs/feature_registry.yaml) |
| آموزش AI/ML | ⛔ انجام نشده | نه مدل پاسچر آموزش دیده و نه Qwen fine-tune شده؛ هیچ آستانه‌ای برای بهترشدن عدد تنظیم نشده |
| P2 تا P6 رسمی | ⛔ عبور Gate اعلام نمی‌شود | ترتیب و شرایط در [`ROADMAP.md`](docs/ROADMAP.md) |

## از کدام مسیر شروع کنم؟

| هدف | نقطهٔ شروع |
|---|---|
| ثبت عکس‌های Pilot در ویندوز | [اجرای Capture](#۱-capture-و-pilot-در-ویندوز) |
| تحلیل پژوهشی یک عکس | [Single-Image Lab](#۲-single-image-lab) |
| بازتولید مسیر ارزیابی دیتاست | [Evaluation و Data](#۳-evaluation-و-data) |
| ساخت برنامهٔ تمرینی از پاسچر + هدف | [مربی برنامهٔ تمرینی](#۴-مربی-برنامهٔ-تمرینی-coach-v1) |
| مشارکت در کد | [کیفیت و CI](#کیفیت-توسعه-و-ci) و [`CONTRIBUTING.md`](CONTRIBUTING.md) |

## نصب پایه

**پیش‌نیاز:** Python 3.10 یا جدیدتر. مسیر پایه GPU نیاز ندارد؛ وابستگی‌های MediaPipe فقط برای Lab نصب می‌شوند.

```bash
git clone https://github.com/avazpoors-stack/posture-ai-research.git
cd posture-ai-research

python -m venv .venv
source .venv/bin/activate                 # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip

python -m pip install -e ".[dev]"         # Capture، قراردادها، ابزارها و تست‌ها
python -m pip install -e ".[dev,lab]"     # + MediaPipe/OpenCV برای Lab
```

نسخهٔ `mediapipe==0.10.15` عمداً pin شده است؛ نسخه‌های جدیدتر ممکن است API لازم برای برخی backendها را حذف کنند.

## ۱. Capture و Pilot در ویندوز

```text
Run_Posture_AI_Capture_Python.bat    اجرای مستقیم با Python؛ مناسب عیب‌یابی
Build_Posture_AI_Capture_Exe.bat     ساخت EXE محلی
Launch_Posture_AI_Capture.bat        ساخت در صورت نیاز و اجرای نسخهٔ محلی
```

- خروجی build در `local_release\` و فایل‌های خصوصی در مسیرهای ignore‌شده می‌مانند.
- اپ، عکس و metadata را محلی نگه می‌دارد و **هیچ assessment یا AI اجرا نمی‌کند**.
- برای شروع مطالعه: [`pilot_start_here.md`](docs/pilot_start_here.md) و [`pilot_operator_runbook.md`](docs/pilot_operator_runbook.md).
- برای ساخت workspace و خلاصه‌سازی:

```bash
python tools/init_pilot_workspace.py --root data/pilot_workspace
python tools/summarize_pilot_captures.py \
  --input-dir data/pilot_workspace/capture_metadata \
  --output data/pilot_workspace/outputs/pilot_001_summary.json \
  --pilot-id pilot_001
```

`data/pilot_workspace/` در `.gitignore` است و نباید commit شود.

## ۲. Single-Image Lab

### رابط وب محلی

```bash
python -m posture_ai.lab.web_ui
# پیش‌فرض: http://127.0.0.1:8000
```

### خط فرمان

```bash
# بدون مدل بینایی؛ مناسب اجرای قطعی و تکرارپذیر
python tools/run_lab_mvp.py path/to/front.jpg --no-vision \
  --out ~/posture-ai-outputs/lab

# گزارش JSON در stdout
python tools/run_lab_mvp.py path/to/front.jpg --no-vision --json

# ثبت اختیاری در SQLite؛ مسیر خروجی باید بیرون از مخزن باشد
python tools/run_lab_mvp.py path/to/front.jpg --no-vision \
  --out ~/posture-ai-outputs/lab \
  --save --db ~/posture-ai-outputs/lab.sqlite
```

### کلیپ خط لوله (تولید با کد)

![نمایش خط لوله: عکس ← کیفیت ← نقاط ← هندسه ← پوشیدگی ← گزارش](docs/assets/lab-demo.gif)

این کلیپ ضبط صفحه نیست؛ با `python tools/make_demo_animation.py` از همان ماژول‌های واقعی ساخته می‌شود
و در صحنهٔ پنجم نشان می‌دهد با مانتو یا لباس گشاد، نقاط لگن «تخمینی» می‌شوند و F02/F03/L02 بدون عدد
`not_assessable` می‌مانند. توضیح کامل: [`docs/DEMO_ANIMATION_FA.md`](docs/DEMO_ANIMATION_FA.md).

**جریان تحلیل:** حذف EXIF/GPS و ساخت نسخهٔ پاک ← کنترل کیفیت ← استخراج landmarks ← بررسی کادر ← محاسبهٔ F01/F02/F03 و نمایش L01/L02 ← سیلوئت با backend نام‌دار ← توصیف اختیاری Qwen ← گزارش JSON/Markdown/HTML و چاپ/PDF از مرورگر.

| موضوع | رفتار فعلی |
|---|---|
| نما | فقط `front`؛ تحلیل چندنما یا چندعکس وجود ندارد |
| Backend نقاط | `mediapipe_tasks` در صورت وجود مدل، سپس `mediapipe_solutions`، وگرنه `unavailable` |
| Backend سیلوئت | `mediapipe_selfie_segmentation` یا `landmark_hull`؛ مستقل و برچسب‌دار، بدون ترکیب خاموش |
| مقدار ناموجود | `not_assessable` با دلیل؛ بدون صفر یا اسکلت/ماسک ساختگی |
| اعداد | فقط از موتور هندسه؛ خروجی مدل بینایی از فیلتر عدد و ادعای پزشکی عبور می‌کند |
| ذخیره‌سازی | تصویر در دیتابیس ذخیره نمی‌شود؛ نوشتن report/artifact نیازمند درخواست صریح است |
| Qwen | اختیاری و جدا از هندسه؛ برای ادعای اجرای واقعی باید `tools/verify_qwen.py` روی همان ماشین اجرا شود |

متغیرهای محیطی، API، قالب گزارش و جزئیات امنیتی در [`LAB_MVP_FA.md`](docs/LAB_MVP_FA.md) مستند شده‌اند.

## ۳. Evaluation و Data

همهٔ خروجی‌ها را بیرون از مخزن بنویسید. مثال مسیرها:

```bash
# گام ۲: واردسازی SelfMadeHumanPose؛ فقط evaluation، نه training
python tools/import_dataset.py \
  --dataset-root ~/posture-ai-datasets/selfmadehumanpose \
  --out ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json

# گام ۳: مقایسهٔ هندسهٔ landmarks مرجع و استخراج‌شده
python tools/compare_landmark_geometry.py \
  --dataset ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \
  --images ~/posture-ai-datasets/selfmadehumanpose/images \
  --out ~/posture-ai-datasets/eval/geometry_agreement.json

# گام ۵: عدم‌قطعیت و کفایت نمونه
python tools/geometry_uncertainty.py \
  --input ~/posture-ai-datasets/eval/geometry_agreement.json \
  --out ~/posture-ai-datasets/eval/uncertainty.json
```

اگر نتیجه `insufficient_n` بود، عدد نباید به threshold، تصمیم محصول یا ادعای دقت تبدیل شود.

### COCO و دادهٔ متخصص

```bash
# گام ۴: ابتدا rehearsal بدون نوشتن خروجی
python tools/import_coco.py \
  --root ~/posture-ai-datasets/coco \
  --splits val2017 --dry-run --limit 200

# اجرای واقعی، در صورت دسترسی به داده و بررسی مجوز هر تصویر
python tools/import_coco.py \
  --root ~/posture-ai-datasets/coco \
  --splits val2017 --view front_like --max-persons 1 \
  --out ~/posture-ai-datasets/eval/coco/samples.jsonl

# گام ۶: ساخت workspace پروتکل متخصص و اعتبارسنجی آن
python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert
python tools/check_expert_protocol.py --json
```

### گام ۷ — دروازهٔ آموزش

```bash
python tools/prepare_training_export.py \
  --input ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \
  --out ~/posture-ai-datasets/training/readiness.json
```

این ابزار هیچ مدلی آموزش نمی‌دهد. سه لایه را می‌سنجد: مجوز آموزش (سخت‌گیرانه‌تر از مجوز ارزیابی؛ NonCommercial، NoDerivs و research-only رد می‌شوند)، اندازه (کف ۵۰۰/۱۰۰/۱۰۰) و برچسب/بهداشت داده (نقاط کامل، بدون صفرگذاری، بدون شناسهٔ تکراری، بدون نشت تصویر بین splitها). تا وقتی هر مانعی باقی است، export انجام نمی‌شود (کد خروج ۳).

اجرای واقعی روی SelfMadeHumanPose: ۲۶ نمونهٔ قابل استفاده از ۴۵۰ — train ۱۷، validation ۲، test ۷ → `training_ready: false`. یعنی دادهٔ فعلی برای آموزش **مجاز است ولی کافی نیست**؛ مسیر درست، اول COCO و اندازه‌گیری، بعد آموزش است.

وضعیت دقیق اجراها و اعداد در مستندات هر گام ثبت شده است؛ جزئیات در [فهرست مستندات](docs/INDEX_FA.md).

## ۴. مربی برنامهٔ تمرینی (Coach v1)

لایهٔ محصولی «بدنه»: از هدف، سطح، تجهیزات، روزهای هفته و زمان جلسه یک برنامهٔ هفتگی می‌سازد؛ گزارش پاسچر آزمایشگاه اختیاری است و فقط انتخاب متغیرهای تمرین را تغییر می‌دهد — بدون ادعای اصلاح وضعیت.

```bash
# CLI: خروجی Markdown در ترمینال
python tools/run_coach_program.py --profile examples/coach_profile.example.json

# با گزارش پاسچر و متن توضیحی (مدل محلی اختیاری)
python tools/run_coach_program.py --profile profile.json --posture lab_report.json \
  --narrative --out ~/coach-outputs

# رابط وب
python -m posture_ai.lab.web_ui     # http://127.0.0.1:8000/coach
```

مدل زبانی پیش‌فرض **خاموش** است و برنامه بدون آن کامل کار می‌کند. برای فعال‌کردن یک مدل سبک محلی (Ollama / llama.cpp / MediaPipe):

```bash
POSTURE_AI_LLM_BACKEND=ollama POSTURE_AI_LLM_MODEL=qwen3:0.6b \
  python -m posture_ai.lab.web_ui
```

مدل فقط خلاصه و یادداشت را بازنویسی می‌کند؛ هر عدد، ادعای درمانی یا لینک در خروجی مدل رد می‌شود و متن قالبی جای آن می‌آید. جزئیات: [`COACH_V1_FA.md`](docs/COACH_V1_FA.md) و [`COACH_LLM_FA.md`](docs/COACH_LLM_FA.md).

## خروجی مجاز و غیرمجاز

| خروجی فعلی | وضعیت |
|---|---|
| کیفیت capture، وضعیت هر مرحله و دلیل `not_assessable` | ✅ مجاز و پیاده‌سازی‌شده |
| proxy هندسی دوبعدی با فرمول و نسخهٔ مشخص | ✅ فقط پژوهشی و نمایشی |
| سیلوئت با نام روش سازنده | ✅ مستقل از هندسهٔ landmarks |
| گزارش روند و دادهٔ مشتق‌شدهٔ بدون تصویر | ✅ در مسیرهای تعریف‌شده |
| زاویهٔ رادیولوژیک/Cobb یا برچسب بیماری | ❌ تولید نمی‌شود |
| توصیهٔ درمان، ارجاع خودکار یا تصمیم برای بیمار | ❌ خارج از کاربرد پروژه |
| ادعای دقت یا تعمیم به جمعیت واقعی | ❌ تا انجام ارزیابی مستقل با دادهٔ کافی |

## معماری و ساختار مخزن

```text
src/posture_ai/
├── domain/          قراردادهای metadata و مدل‌های پایه
├── features/        Feature Registry؛ candidateها همچنان disabled
├── screening/       قراردادهای کیفیت و غربالگری پژوهشی
├── storage/         annotation، audit، sample registry و export
├── ui/              Capture Intake و import محلی
├── pilot/           خلاصه‌سازی Pilot
├── coach/           برنامهٔ تمرینی قاعده‌محور + لایهٔ مدل زبانی محلی (جدا از Gateها)
└── lab/             آزمایشگاه ایزولهٔ تک‌عکس
    ├── image_service.py
    ├── pose_engine.py
    ├── geometry_engine.py
    ├── silhouette_engine.py
    ├── assessment_engine.py
    ├── qwen_service.py
    ├── report_generator.py
    └── database/    SQLite اختیاری

tools/               اجرای Lab، import، evaluation، uncertainty و gateها
tests/               قرارداد، امنیت، هندسه، دیتاست، وب و regression
docs/                پروتکل‌ها، وضعیت Gateها و مستندات فارسی
configs/             registry و policyهای قابل بازبینی
datasets/            فقط manifest، audit، license record و protocol
schemas/             اسکیمای metadata و خلاصهٔ Pilot
```

هیچ ماژول P0/P1 نباید `posture_ai.lab` را import کند؛ این مرز با `tools/check_lab_isolation.py` بررسی می‌شود.

## ایمنی، داده و حریم خصوصی

- **دادهٔ خام وارد Git نمی‌شود:** عکس، CSV، دیتابیس، لاگ، مدل و artifactهای اجرا ignore می‌شوند.
- **تصویر پاک‌سازی‌شده:** EXIF/GPS/ICC پیش از هر پردازش بعدی حذف می‌شود.
- **بدون تصویر در SQLite:** فقط هش، landmarks، دادهٔ مشتق‌شده، نسخه‌ها و audit ثبت می‌شود.
- **شبکهٔ محلی:** Lab به‌صورت پیش‌فرض روی `127.0.0.1` است؛ بازکردن آن روی شبکه تصمیم صریح operator است.
- **دروازهٔ آموزش:** `tools/prepare_training_export.py` مجوز، اندازه و برچسب را پیش از هر export می‌سنجد و تا رفع همهٔ مانع‌ها چیزی بیرون نمی‌دهد؛ هیچ framework آموزش در این مسیر ایمپورت نمی‌شود.
- **مدل بینایی محدود:** فقط توصیف allow-list‌شده؛ عدد، واحد و ادعای بیماری/درمان حذف و ثبت می‌شود.
- **عدم fallback خاموش:** backend ناموفق یا landmarks ناکافی نباید با نتیجهٔ ساختگی پوشانده شود.
- **رضایت و حداقل داده:** پروتکل پوشش، مشارکت و حریم خصوصی در [`participant_clothing_and_privacy.md`](docs/participant_clothing_and_privacy.md) آمده است.

## کیفیت توسعه و CI

CI روی Python `3.10`، `3.11` و `3.12` اجرا می‌شود. وضعیت لحظه‌ای را **نشان CI بالای README** نشان می‌دهد؛ عمداً عدد ثابت «همهٔ تست‌ها پاس» در نشان نوشته نشده تا با تغییر مخزن کهنه نشود.

هفت gate و مجموعه‌آزمون:

```bash
python tools/check_terminology.py
python tools/check_p0_gate.py
python tools/check_feature_registry.py
python tools/check_p1_specification_gate.py
python tools/check_lab_isolation.py
python tools/validate_dataset.py
python tools/check_expert_protocol.py
python tools/check_coach_policy.py
python -m pytest -q
```

برای اجرای کامل تست‌های وابسته به Lab، ابتدا `.[dev,lab]` را نصب کنید. جزئیات CI در [`.github/workflows/ci.yml`](.github/workflows/ci.yml) است.

## مستندات اصلی

| پرسش | سند |
|---|---|
| کاربرد مجاز و مرز ابزار پزشکی چیست؟ | [`intended_use.md`](docs/intended_use.md) |
| Gateهای رسمی و وضعیت فازها کجاست؟ | [`ROADMAP.md`](docs/ROADMAP.md) · [`ROADMAP_FA.md`](docs/ROADMAP_FA.md) |
| Capture استاندارد چطور انجام می‌شود؟ | [`capture_protocol.md`](docs/capture_protocol.md) |
| Pilot را چطور اجرا کنم؟ | [`pilot_start_here.md`](docs/pilot_start_here.md) |
| Lab دقیقاً چه می‌کند و چه نمی‌کند؟ | [`LAB_MVP_FA.md`](docs/LAB_MVP_FA.md) |
| دیتاست‌ها از نظر مجوز و دامنه چه وضعیتی دارند؟ | [`LAB_DATASETS_AUDIT_FA.md`](docs/LAB_DATASETS_AUDIT_FA.md) |
| واردسازی و ارزیابی چطور بازتولید می‌شود؟ | [`LAB_DATASET_IMPORT_FA.md`](docs/LAB_DATASET_IMPORT_FA.md) · [`LAB_GEOMETRY_AGREEMENT_FA.md`](docs/LAB_GEOMETRY_AGREEMENT_FA.md) |
| چرا با پنج جفت نمی‌شود ادعای دقت کرد؟ | [`LAB_GEOMETRY_UNCERTAINTY_FA.md`](docs/LAB_GEOMETRY_UNCERTAINTY_FA.md) |
| دادهٔ متخصص چطور جمع‌آوری شود؟ | [`LAB_EXPERT_PROTOCOL_FA.md`](docs/LAB_EXPERT_PROTOCOL_FA.md) |
| چرا همین حالا آموزش نمی‌دهیم و چه چیزی لازم است؟ | [`LAB_TRAINING_READINESS_FA.md`](docs/LAB_TRAINING_READINESS_FA.md) |
| لباس گشاد یا مانتو چه اثری دارد؟ | [`LAB_CLOTHING_OCCLUSION_FA.md`](docs/LAB_CLOTHING_OCCLUSION_FA.md) |
| ارتقای چندنمایی از کجا شروع شد و چه چیزی هنوز ساخته نشده؟ | [`MULTIVIEW_AUDIT_FA.md`](docs/MULTIVIEW_AUDIT_FA.md) · [`MULTIVIEW_ARCHITECTURE_FA.md`](docs/MULTIVIEW_ARCHITECTURE_FA.md) |
| برنامهٔ تمرینی چطور ساخته می‌شود و چه محدودیتی دارد؟ | [`COACH_V1_FA.md`](docs/COACH_V1_FA.md) |
| مدل زبانی سبک چطور و با چه گاردریلی اجرا می‌شود؟ | [`COACH_LLM_FA.md`](docs/COACH_LLM_FA.md) |
| سیاست نگهداری و حذف داده چیست؟ | [`data_handling.md`](docs/data_handling.md) |
| فهرست کامل اسناد | [`INDEX_FA.md`](docs/INDEX_FA.md) |

## پرسش‌های کوتاه

<details>
<summary><b>Lab ساخته شده؛ پس چرا P2 را کامل اعلام نمی‌کنید؟</b></summary>

Lab یک مسیر آزمایشی ایزوله است. P2 رسمی تعریف و شواهد خروج خودش را دارد؛ پیاده‌سازی بخشی از زیرساخت در Lab، Gate رسمی را خودبه‌خود عبور نمی‌دهد.
</details>

<details>
<summary><b>آیا الان می‌توان دقت اندازه‌گیری را گزارش کرد؟</b></summary>

نه. پنج جفت فقط عملکرد فنی زنجیره را نشان می‌دهد. حجم ناکافی، نرخ بالای عدم تشخیص و بازهٔ بسیار پهن، مانع برآورد دقت یا تنظیم آستانه است.
</details>

<details>
<summary><b>آیا دیتاست متخصص جمع‌آوری شده است؟</b></summary>

نه. پروتکل و ابزار آن آماده است؛ وضعیت فاز ۱ «طراحی‌شده، جمع‌آوری‌نشده» است.
</details>

<details>
<summary><b>آیا Qwen بخشی از محاسبهٔ زاویه است؟</b></summary>

نه. اعداد فقط از `geometry_engine` می‌آیند. Qwen اختیاری و توصیفی است و هیچ عدد یا ادعای بالینی آن پذیرفته نمی‌شود.
</details>

<details>
<summary><b>دیتاست‌های گیت‌هابی برای آموزش استفاده شده‌اند؟</b></summary>

نه. `tools/prepare_training_export.py` سه شرط را می‌سنجد: مجوز آموزش، اندازه و برچسب. SelfMadeHumanPose از نظر مجوز (CC BY 4.0) مجاز است ولی فقط ۲۶ نمونهٔ قابل استفاده دارد (۱۷/۲/۷) در برابر کف ۵۰۰/۱۰۰/۱۰۰؛ MPII بازتوزیع مدل را اجازه نمی‌دهد؛ COCO هم هنوز دانلود و فیلتر نشده است. حکم: `training_ready: false` و بنابراین export انجام نمی‌شود.
</details>

<details>
<summary><b>مجوز استفاده از پروژه چیست؟</b></summary>

هنوز مجوز رسمی اعلام نشده است. تا اعلام مالک پروژه، استفادهٔ مجدد، بازتوزیع یا استفادهٔ تجاری مجاز نیست.
</details>

## مشارکت و امنیت

- راهنمای مشارکت: [`CONTRIBUTING.md`](CONTRIBUTING.md)
- گزارش امنیتی و ممنوعیت ارسال دادهٔ شخصی در Issue: [`SECURITY.md`](SECURITY.md)
- تغییرات: [`CHANGELOG.md`](CHANGELOG.md)
- آیین‌نامهٔ رفتاری: [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)

## English summary

Posture AI is a **research workspace**, not a medical device. It now contains three distinct tracks:

1. a local capture/pilot application and protocol toolkit;
2. an isolated single-image lab (`lab-mvp/0.4`) for sanitized image-quality checks, MediaPipe landmarks, deterministic 2D geometry, named silhouette backends, optional filtered Qwen descriptions, Persian reports and optional SQLite persistence;
3. an evaluation-data pipeline covering dataset/licence audit, evaluation-only import, landmark-geometry agreement, a COCO importer, bootstrap uncertainty and an expert-dataset protocol.

The current evidence does **not** support an accuracy or clinical claim. Only five comparable geometry pairs are available, the uncertainty verdict is `insufficient_n`, real COCO import has not been run, expert data has not been collected, all four registry features remain disabled, and no posture model has been trained. Experimental lab functionality does not imply passage of the official P2–P6 gates.

CI status is reported by the live workflow badge rather than a hard-coded test count. Raw research images, databases, generated reports and model artifacts stay outside Git.
