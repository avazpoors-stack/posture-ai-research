# Posture AI — ابزار پژوهشی اندازه‌گیری و غربالگری پاسچر

**کنترل کیفیت عکس، شاخص‌های هندسی شفاف و ردیابی روند — برای پژوهش، نه تشخیص.**

![status](https://img.shields.io/badge/status-research%20prototype-orange)
![tests](https://img.shields.io/badge/tests-291%20passing-brightgreen)
![gates](https://img.shields.io/badge/quality%20gates-7%20passing-brightgreen)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![license](https://img.shields.io/badge/license-not%20declared-lightgrey)
![data](https://img.shields.io/badge/patient%20data-never%20in%20git-critical)

> ⚠️ **این پروژه ابزار تشخیص پزشکی نیست.** جایگزین معاینهٔ متخصص، رادیولوژی یا تصویربرداری استاندارد نیست. خروجی آن گزارش پژوهشی است و هیچ ادعای بالینی ندارد.

<p align="center">
  <a href="docs/ROADMAP_FA.md">
    <img src="docs/assets/project-roadmap-fa.svg" alt="نقشه راه گرافیکی Posture AI" width="100%" />
  </a>
</p>

<p align="center">
  <a href="docs/ROADMAP_FA.md">نقشه راه گرافیکی</a> ·
  <a href="docs/ROADMAP.md">Roadmap فنی</a> ·
  <a href="docs/intended_use.md">کاربرد مجاز</a> ·
  <a href="docs/capture_protocol.md">پروتکل عکس‌برداری</a> ·
  <a href="docs/INDEX_FA.md">فهرست مستندات</a> ·
  <a href="CONTRIBUTING.md">مشارکت</a>
</p>

---

## فهرست

- [این پروژه چیست و چه نیست](#این-پروژه-چیست-و-چه-نیست)
- [وضعیت فعلی](#وضعیت-فعلی)
- [مسیر پروژه](#مسیر-پروژه)
- [شروع سریع](#شروع-سریع)
- [آموزش استفاده — چهار مسیر](#آموزش-استفاده--چهار-مسیر)
- [معماری و ساختار مخزن](#معماری-و-ساختار-مخزن)
- [قواعد ایمنی و حریم خصوصی](#قواعد-ایمنی-و-حریم-خصوصی)
- [کیفیت توسعه و CI](#کیفیت-توسعه-و-ci)
- [مستندات](#مستندات)
- [پرسش‌های متداول](#پرسش‌های-متداول)
- [مشارکت، امنیت و مجوز](#مشارکت-امنیت-و-مجوز)
- [English summary](#english-summary)

## این پروژه چیست و چه نیست

| ✅ هست | ❌ نیست |
|---|---|
| ابزار کنترل کیفیت عکس برای عکس‌های استانداردشده | ابزار تشخیص بیماری |
| محاسبهٔ شاخص‌های هندسی دوبعدی از نقاط بدن، با فرمول مکتوب | برآورد زاویهٔ رادیولوژیک |
| ثبت روند در طول زمان برای پژوهش | توصیهٔ درمان یا ارجاع خودکار |
| مسیر ارزیابی داده با آمار عدم‌قطعیت | مجموعهٔ آموزشی برای مدل بالینی |
| گزارش فارسی خوانا برای پژوهشگر و فیزیوتراپیست | جایگزین معاینهٔ متخصص |

| مورد | وضعیت / توضیح |
|---|---|
| نوع محصول | ابزار پژوهشی برای کنترل کیفیت عکس، proxyهای هندسی و ثبت روند پاسچر |
| کاربر هدف | پژوهشگر و فیزیوتراپیست آموزش‌دیده؛ نه استفادهٔ خودکار بیمار |
| ورودی هدف | عکس‌های استانداردشدهٔ `front`، `back`، `side_left`، `side_right` |
| خروجی مجاز فعلی | کیفیت capture، وضعیت landmark، proxy هندسی، سیلوئت و `not_assessable` |
| خروجی ممنوع فعلی | تشخیص بیماری، برآورد زاویهٔ رادیولوژیک، توصیهٔ درمان، ارجاع خودکار |
| وضعیت Featureها | ۴ candidate proxy ثبت شده؛ همگی `enabled: false` تا عبور از Gateهای پژوهشی |
| وضعیت AI / ML | هیچ آموزش مدلی انجام نشده؛ فقط یک آزمایشگاه تک‌عکس ایزوله (`docs/LAB_MVP_FA.md`) |
| وضعیت دادهٔ متخصص | پروتکل آماده، مجموعه **جمع‌آوری نشده** (`docs/LAB_EXPERT_PROTOCOL_FA.md`) |
| مجوز | هنوز اعلام نشده — تصمیم مالک پروژه لازم است؛ تا آن زمان استفادهٔ مجدد مجاز نیست |
| حریم خصوصی | عکس، CSV، دیتابیس، لاگ و وزن مدل هرگز وارد Git نمی‌شوند |

## وضعیت فعلی

| شاخص | مقدار | منبع |
|---|---|---|
| تست‌ها | **۲۹۱ پاس** | `python -m pytest -q` |
| گیت‌های کیفیت | **۷ پاس** | بخش [کیفیت توسعه](#کیفیت-توسعه-و-ci) |
| آزمایشگاه تک‌عکس | نسخهٔ ۰.۴، ایزوله از P0/P1 | `docs/LAB_MVP_FA.md` |
| مسیر دادهٔ ارزیابی | گام‌های ۱ تا ۶ کامل | جدول زیر |
| Feature Registry | دست‌نخورده، `enabled: false` | `configs/feature_registry.yaml` |
| آموزش مدل | انجام نشده | — |

**مسیر دادهٔ ارزیابی — تا «آماده برای اندازه‌گیری» پیش رفته است:**

| گام | کاری که شد | نتیجهٔ واقعی |
|---|---|---|
| ۱. ممیزی دیتاست | ۱۱ کاندید از نظر دسترسی، متن مجوز و تناسب دامنه | `datasets/audit_report.json` |
| ۲. واردسازی ارزیابی | SelfMadeHumanPose، فقط برای ارزیابی | ۲۶ کامل / ۴۱۳ ناقص / ۱۱ رد از ۴۵۰ annotation |
| ۳. توافق هندسه | نقاط مرجع دیتاست در برابر نقاط استخراج‌شده | ۲۶ نمونه → ۲۰ شکست استخراج، ۱ ناسازگاری فرد، **۵ جفت** |
| ۴. واردسازی COCO | فیلتر مجوز هر تصویر + فیلتر نمای heuristic | ساخته و تست‌شده؛ **روی دادهٔ واقعی اجرا نشده** |
| ۵. کفایت داده | bootstrap روی میانه + نرخ شکست | F01: میانه ۹٫۸۹° با بازهٔ ۹۵٪ [۱٫۶۲ , ۷۵٫۴۳] → `insufficient_n` |
| ۶. پروتکل متخصص | پروتکل اجرایی فاز ۱ | آماده؛ **داده جمع‌آوری نشده** |
| ۷. دروازهٔ آموزش | مجوز + اندازه + برچسب پیش از هر آموزش | ۲۶ نمونهٔ مجاز از ۴۵۰ → **`training_ready: false`** |

> **حکم صادقانه:** زنجیرهٔ داده → مرجع → هندسه کار می‌کند و قابل بازتولید است. هیچ عددی دربارهٔ دقت هندسه اثبات نشده — با ۵ جفت، عددها مشاهده‌اند نه تخمین. هیچ آستانه‌ای تنظیم نشد.

## مسیر پروژه

```text
P0  ✅ ایمنی، نام‌گذاری و یکپارچگی داده — کامل
P1  🟡 پروتکل عکس‌برداری، Feature Registry و Feasibility Pilot — در حال اجرا
P2  ⛔ SQLite و AI Lab واقعی — بعد از تأیید P1
P3  ⛔ Quality Gate و Baseline شفاف — بعد از P2
P4  ⛔ Reliability و ارزیابی مستقل — بعد از P3
P5  ⛔ ML محدود و API — فقط بعد از شواهد P4
P6  ⛔ Privacy، Risk، Usability و آمادگی حرفه‌ای — بعد از P5

🧪 مسیر آزمایشی (بیرون از Gateها): آزمایشگاه تک‌عکس v0.4 + مسیر دادهٔ ارزیابی گام ۱–۶
```

## شروع سریع

**پیش‌نیازها:** Python ≥ 3.10 (روی ۳٫۱۱ تست شده)، ویندوز/لینوکس، بدون GPU.

```bash
git clone https://github.com/avazpoors-stack/posture-ai-research.git
cd posture-ai-research

python -m venv .venv
source .venv/bin/activate            # ویندوز: .venv\Scripts\activate

python -m pip install -e ".[dev]"          # مسیر پژوهشی P0/P1
python -m pip install -e ".[dev,lab]"      # + آزمایشگاه تک‌عکس (mediapipe==0.10.14)
```

**بررسی سلامت نصب:**

```bash
python -m pytest -q                        # باید ۲۹۱ تست پاس شود
python tools/check_lab_isolation.py        # ایزوله بودن آزمایشگاه
python tools/check_expert_protocol.py      # انطباق پروتکل متخصص
```

### اجرا در ویندوز (بدون خط فرمان)

```text
Launch_Posture_AI_Capture.bat        ← دابل‌کلیک؛ بار اول EXE محلی می‌سازد
```

خروجی در `local_release\Posture AI Capture Intake\` ساخته می‌شود و وارد Git نمی‌شود.

## آموزش استفاده — چهار مسیر

### مسیر A — یک عکس، گزارش کامل (آزمایشگاه تک‌عکس)

```bash
python -m posture_ai.lab.web_ui                    # رابط وب روی 127.0.0.1
python tools/run_lab_mvp.py photo.jpg --out ~/lab_reports
```

جریان کار: پاک‌سازی تصویر (حذف EXIF/GPS) ← کنترل کیفیت ← نقاط بدن (MediaPipe) ← شاخص هندسی ← سیلوئت ← توصیف اختیاری Qwen ← گزارش فارسی (JSON/Markdown/HTML + PDF چاپی) ← ثبت اختیاری در SQLite.

**بک‌اندهای نقاط:** `mediapipe_tasks` (نیازمند فایل `.task`) → `mediapipe_solutions` (مدل همراه ۰٫۱۰.x) → `unavailable`.
**بک‌اندهای سیلوئت:** `mediapipe_selfie_segmentation` و `landmark_hull` — مستقل، نام روش روی هر خروجی، **هیچ‌کدام پیش‌فرض قطعی نیست**.

خروجی‌های نمونه: [`docs/LAB_MVP_FA.md`](docs/LAB_MVP_FA.md)

### مسیر B — ارزیابی روی دیتاست عمومی

```bash
# ۱) واردسازی (خروجی همیشه بیرون از مخزن)
python tools/import_dataset.py --dataset-root ~/posture-ai-datasets/selfmadehumanpose \
    --out ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json

# ۲) مقایسهٔ هندسهٔ نقاط مرجع با نقاط استخراج‌شده
python tools/compare_landmark_geometry.py \
    --dataset ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \
    --images ~/posture-ai-datasets/selfmadehumanpose/images \
    --out ~/posture-ai-datasets/eval/geometry.json

# ۳) کفایت داده و عدم‌قطعیت
python tools/geometry_uncertainty.py --input ~/posture-ai-datasets/eval/geometry.json \
    --out ~/posture-ai-datasets/eval/uncertainty.json
```

قاعدهٔ سخت: اگر حکم `insufficient_n` بود، عدد به تصمیم تبدیل نمی‌شود.

### مسیر C — COCO با فیلتر مجوز و نما

```bash
python tools/check_dataset_files.py --list
python tools/import_coco.py --root ~/posture-ai-datasets/coco --splits val2017 --dry-run --limit 200
python tools/import_coco.py --root ~/posture-ai-datasets/coco --splits val2017 \
    --view front_like --max-persons 1 --out ~/posture-ai-datasets/eval/coco/samples.jsonl
```

مجوز **هر تصویر** جدا بررسی می‌شود: NonCommercial و NoDerivs رد، Attribution و Public-Domain-like قبول، ShareAlike علامت می‌خورد. نما با heuristic هندسی برچسب می‌خورد، نه با ادعای مرجع.

### مسیر D — مجموعهٔ متخصص خودمان (فاز ۱: نمای روبه‌رو)

```bash
python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert
python tools/check_expert_protocol.py --json
```

پروتکل: ۱۲–۲۰ آزمودنی، ۲ دست لباس، ۲ عکس در هر دست، ۱۱ نقطهٔ هندسی، ۲ راتر مستقل، اختلاف بیش از ۸ پیکسل → راتر سوم. جزئیات: [`docs/LAB_EXPERT_PROTOCOL_FA.md`](docs/LAB_EXPERT_PROTOCOL_FA.md)

### مسیر E — دروازهٔ آموزش (بدون آموزش)

```bash
python tools/prepare_training_export.py \
    --input ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \
    --out ~/posture-ai-datasets/training/readiness.json
```

این ابزار هیچ مدلی آموزش نمی‌دهد: مجوز (NC/ND/research-only رد)، اندازه (کف ۵۰۰/۱۰۰/۱۰۰) و برچسب را می‌سنجد و تا وقتی مانعی هست از export امتناع می‌کند. نتیجهٔ اجرای واقعی: ۲۶ نمونهٔ قابل استفاده از ۴۵۰ → `training_ready: false`. جزئیات: [`docs/LAB_TRAINING_READINESS_FA.md`](docs/LAB_TRAINING_READINESS_FA.md)

### مسیر F — Pilot پژوهشی P1

```bash
python -m posture_ai.ui.capture_intake
```

اپ عکس و metadata را فقط محلی نگه می‌دارد و هیچ AI یا assessment اجرا نمی‌کند. راهنما: [`docs/pilot_start_here.md`](docs/pilot_start_here.md)

## معماری و ساختار مخزن

```text
src/posture_ai/
├── domain/        مدل‌های دامنه و قواعد
├── features/      Feature Registry (همه غیرفعال)
├── screening/     منطق غربالگری و کیفیت
├── storage/       SQLite و repository
├── ui/            Capture Intake (P1)
├── pilot/         ابزار Pilot
└── lab/           🧪 آزمایشگاه تک‌عکس — از P0/P1 ایزوله
    ├── image_service.py       پاک‌سازی و کنترل کیفیت
    ├── pose_engine.py         بک‌اندهای نقاط بدن
    ├── geometry_engine.py     F01/F02/F03/L01/L02
    ├── silhouette_engine.py   دو بک‌اند جداسازی
    ├── assessment_engine.py   مونتاژ گزارش
    ├── qwen_service.py        توصیف اختیاری (فیلترشده)
    ├── dataset_format.py      مبدل مشترک COCO → lab
    └── database/              SQLite schema v3

tools/         واردسازی، ارزیابی، عدم‌قطعیت، گیت‌های CI
tests/         ۲۹۱ تست
docs/          مستندات فارسی و فنی
configs/       feature_registry.yaml، lab_quality_policy.json
datasets/      ممیزی، برنامهٔ تهیهٔ داده، پروتکل متخصص
schemas/       اسکیمای metadata و pilot summary
```

## قواعد ایمنی و حریم خصوصی

- **Feature Registry دست‌نخورده**: هر چهار candidate با `enabled: false` می‌مانند.
- **ایزوله بودن**: هیچ ماژول P0/P1 از `posture_ai.lab` استفاده نمی‌کند — با `tools/check_lab_isolation.py` در CI.
- **تصویر پاک‌سازی‌شده**: فقط نسخهٔ بدون EXIF/GPS به MediaPipe و Qwen می‌رود.
- **اعداد فقط از موتور هندسه**: متن مدل از فیلتر عدد و ادعای بیماری عبور می‌کند؛ هرچه رد شود ثبت می‌شود.
- **عکس ذخیره نمی‌شود**: در دیتابیس فقط هش SHA-256 و داده‌های مشتق‌شده.
- **دو روش جداسازی ترکیب نمی‌شوند**: خروجی هر روش نام خودش را دارد؛ نقاط ناکافی ⇒ `not_assessable`، بدون fallback خاموش.
- **خروجی فقط با درخواست صریح**: چهار فایل خروجی با دکمه/endpoint نوشته می‌شوند، نه در جریان تحلیل.
- **هیچ دادهٔ خام در Git**: عکس، CSV، دیتابیس، لاگ، مدل — همه بیرون از مخزن.
- **هیچ آموزش مدل**: تا وقتی مسیر اندازه‌گیری کافی نشده، آموزش Qwen یا هر مدل دیگری شروع نمی‌شود؛ `tools/prepare_training_export.py` این قاعده را به کد تبدیل می‌کند و تا رفع همهٔ مانع‌ها export نمی‌دهد.

## کیفیت توسعه و CI

هر Pull Request باید هر هفت گیت و همهٔ تست‌ها را پاس کند:

```bash
python tools/check_terminology.py            # واژگان مجاز محصول
python tools/check_p0_gate.py                # گیت ایمنی P0
python tools/check_feature_registry.py       # اعتبار رجیستری
python tools/check_p1_specification_gate.py  # مشخصات P1
python tools/check_lab_isolation.py          # ایزوله بودن آزمایشگاه
python tools/validate_dataset.py             # manifest و مجوز دیتاست‌ها
python tools/check_expert_protocol.py        # انطباق پروتکل متخصص
python -m pytest -q                          # ۲۹۱ تست
```

CI همین‌ها را روی GitHub Actions اجرا می‌کند ([`.github/workflows/ci.yml`](.github/workflows/ci.yml)).

## مستندات

| پرسش | سند |
|---|---|
| این ابزار چه کاری مجاز است بکند؟ | [`docs/intended_use.md`](docs/intended_use.md) |
| چطور عکس بگیرم؟ | [`docs/capture_protocol.md`](docs/capture_protocol.md) |
| نقشهٔ راه و Gateها | [`docs/ROADMAP.md`](docs/ROADMAP.md) · [نسخهٔ گرافیکی](docs/ROADMAP_FA.md) |
| آزمایشگاه تک‌عکس چطور کار می‌کند؟ | [`docs/LAB_MVP_FA.md`](docs/LAB_MVP_FA.md) |
| کدام دیتاست‌ها قابل استفاده‌اند؟ | [`docs/LAB_DATASETS_AUDIT_FA.md`](docs/LAB_DATASETS_AUDIT_FA.md) |
| داده را چطور وارد کنم؟ | [`docs/LAB_DATASET_IMPORT_FA.md`](docs/LAB_DATASET_IMPORT_FA.md) |
| برنامهٔ تهیهٔ دادهٔ COCO/MPII/Mendeley | [`docs/LAB_DATA_ACQUISITION_FA.md`](docs/LAB_DATA_ACQUISITION_FA.md) |
| COCO چطور با فیلتر مجوز وارد می‌شود؟ | [`docs/LAB_COCO_IMPORT_FA.md`](docs/LAB_COCO_IMPORT_FA.md) |
| هندسهٔ استخراج‌شده چقدر با مرجع می‌خواند؟ | [`docs/LAB_GEOMETRY_AGREEMENT_FA.md`](docs/LAB_GEOMETRY_AGREEMENT_FA.md) |
| با این داده چقدر می‌شود حرف زد؟ | [`docs/LAB_GEOMETRY_UNCERTAINTY_FA.md`](docs/LAB_GEOMETRY_UNCERTAINTY_FA.md) |
| مجموعهٔ متخصص را چطور جمع کنم؟ | [`docs/LAB_EXPERT_PROTOCOL_FA.md`](docs/LAB_EXPERT_PROTOCOL_FA.md) |
| چرا هنوز آموزش نمی‌دهیم؟ | [`docs/LAB_TRAINING_READINESS_FA.md`](docs/LAB_TRAINING_READINESS_FA.md) |
| Pilot را چطور اجرا کنم؟ | [`docs/pilot_start_here.md`](docs/pilot_start_here.md) · [`docs/pilot_operator_runbook.md`](docs/pilot_operator_runbook.md) |
| سیاست نگهداری داده | [`docs/data_handling.md`](docs/data_handling.md) |
| فهرست کامل | [`docs/INDEX_FA.md`](docs/INDEX_FA.md) |

## پرسش‌های متداول

<details>
<summary><b>آیا این ابزار می‌تواند بیماری را تشخیص دهد؟</b></summary>

نه. هیچ feature تشخیصی فعال نیست و خروجی هیچ ادعای بالینی ندارد. شاخص‌ها proxy هندسی دوبعدی‌اند.
</details>

<details>
<summary><b>چرا Featureها همه غیرفعال‌اند؟</b></summary>

چون Gateهای پژوهشی P1 تا P4 عبور نکرده‌اند. فعال‌سازی فقط با شواهد ارزیابی، نه با تصمیم محصول.
</details>

<details>
<summary><b>آیا Qwen آموزش داده می‌شود؟</b></summary>

نه. تصمیم پروژه این است: اول اثبات اینکه داده می‌تواند کیفیت موتور بینایی و هندسه را بسنجد، بعد ساخت مجموعهٔ متخصص، و فقط بعد از آن گفت‌وگو دربارهٔ آموزش. امروز دروازهٔ آموزش صریحاً «نه» می‌گوید: ۲۶ نمونهٔ مجاز از ۴۵۰، در برابر کف ۵۰۰/۱۰۰/۱۰۰.
</details>

<details>
<summary><b>چرا عددهای دقت ندارید؟</b></summary>

چون ۵ جفت قابل مقایسه داریم و بازهٔ اطمینان F01 از ۱٫۶ تا ۷۵ درجه است. عدد در آن شرایط مشاهده است، نه تخمین. `tools/geometry_uncertainty.py` دقیقاً برای همین ساخته شد.
</details>

<details>
<summary><b>عکس‌های من کجا می‌روند؟</b></summary>

در حافظه پردازش می‌شوند؛ در دیتابیس فقط هش SHA-256 و داده‌های مشتق‌شده می‌نشیند. هیچ عکسی در Git نوشته نمی‌شود.
</details>

<details>
<summary><b>مجوز پروژه چیست؟</b></summary>

هنوز اعلام نشده است. تا اعلام رسمی، استفادهٔ مجدد، بازتوزیع یا استفادهٔ تجاری مجاز نیست. تصمیمش با مالک پروژه است.
</details>

## مشارکت، امنیت و مجوز

- **مشارکت:** [`CONTRIBUTING.md`](CONTRIBUTING.md) — شاخه، گیت‌ها، سبک کامیت، قاعدهٔ «هیچ دادهٔ خامی در PR».
- **امنیت:** [`SECURITY.md`](SECURITY.md) — گزارش خصوصی، ممنوعیت دادهٔ شخصی در Issue.
- **تغییرات:** [`CHANGELOG.md`](CHANGELOG.md)
- **رفتار حرفه‌ای:** [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md)
- **مجوز:** اعلام نشده (به بخش پرسش‌های متداول نگاه کن).

## English summary

Posture AI is a **research prototype** for protocolled image-quality checks, explicitly labelled 2D geometric posture proxies and longitudinal research tracking. It is **not** a medical diagnostic device and does not replace clinical examination or radiography.

- **Phase gates:** P0 complete; P1 (capture protocol, feature registry, feasibility pilot) in progress; P2–P6 blocked behind their evidence requirements.
- **Isolated lab:** a single-image experimental track (sanitisation → quality gate → MediaPipe landmarks → deterministic geometry → named silhouette backend → optional filtered Qwen description → Persian report → optional SQLite). No P0/P1 module imports it, and it is enforced in CI.
- **Evaluation track:** dataset audit → evaluation-only importer → geometry agreement with person matching → per-image licence filtering for COCO → bootstrap uncertainty with an explicit `insufficient_n` verdict → expert-dataset capture protocol (front view, not yet collected).
- **No model has been trained.** All four registry features stay `enabled: false`.
- **Honest status:** the measurement chain works; no accuracy claim is supported yet. F01 median 9.89° has a 95% interval of [1.62°, 75.43°] on five pairs.

Quality: 291 tests, 7 gates, run locally with `python -m pytest -q` and the `tools/check_*.py` scripts.
