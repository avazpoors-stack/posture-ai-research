# Posture AI — ابزار پژوهشی اندازه‌گیری و غربالگری پاسچر

> **وضعیت پروژه: Research Prototype**  
> این پروژه ابزار تشخیص پزشکی نیست و جایگزین معاینهٔ متخصص، رادیولوژی یا تصویربرداری استاندارد نیست.

<p align="center">
  <a href="docs/ROADMAP_FA.md">
    <img src="docs/assets/project-roadmap-fa.svg" alt="نقشه راه گرافیکی فارسی Posture AI" width="100%" />
  </a>
</p>

<p align="center">
  <a href="docs/ROADMAP_FA.md">نقشه راه گرافیکی فارسی</a> ·
  <a href="docs/ROADMAP.md">Roadmap فنی</a> ·
  <a href="docs/intended_use.md">Intended Use</a> ·
  <a href="docs/capture_protocol.md">Capture Protocol</a>

</p>

---

## مشخصات پروژه

| مورد | وضعیت / توضیح |
|---|---|
| نوع محصول | ابزار پژوهشی برای کنترل کیفیت عکس، proxyهای هندسی و ثبت روند پاسچر |
| کاربر هدف | پژوهشگر و فیزیوتراپیست آموزش‌دیده؛ نه استفادهٔ خودکار بیمار |
| ورودی هدف | عکس‌های استانداردشدهٔ `front`، `back`، `side_left` و `side_right` |
| خروجی مجاز فعلی | کیفیت capture، وضعیت landmark، proxy هندسی و `not_assessable` |
| خروجی ممنوع فعلی | تشخیص بیماری، برآورد زاویه رادیولوژیک، توصیهٔ درمان یا ارجاع خودکار |
| وضعیت Featureها | ۴ candidate proxy ثبت شده‌اند؛ همگی تا عبور از Gateهای پژوهشی غیرفعال‌اند |
| وضعیت AI / ML | در مسیر پژوهشی شروع نشده؛ فقط یک مسیر آزمایشی ایزوله برای تک‌عکس وجود دارد (`docs/LAB_MVP_FA.md`) |
| وضعیت دادهٔ متخصص | append-only، مستقل از دادهٔ مشتق‌شده و دارای audit event اولیه |
| حریم خصوصی | دادهٔ عکس، CSV، database، log و model artifact نباید وارد Git شوند |

## مسیر پروژه در یک نگاه

```text
P0  ✅ ایمنی، نام‌گذاری و یکپارچگی داده — کامل
P1  🟡 پروتکل عکسبرداری، Feature Registry و Feasibility Pilot — در حال اجرا
P2  ⛔ SQLite و AI Lab واقعی — بعد از تأیید P1
P3  ⛔ Quality Gate و Baseline شفاف — بعد از P2
P4  ⛔ Reliability و ارزیابی مستقل — بعد از P3
P5  ⛔ ML محدود و API — فقط بعد از شواهد P4
P6  ⛔ Privacy، Risk، Usability و آمادگی حرفه‌ای — بعد از P5
```

## اجرای آسان در ویندوز

بعد از clone کردن repository در Windows، روی این فایل دابل‌کلیک کن:

```text
Launch_Posture_AI_Capture.bat
```

بار اول، فایل EXE محلی ساخته می‌شود. بعد از آن همان فایل با یک کلیک اپ را باز می‌کند:

```text
local_release\Posture AI Capture Intake\Posture AI Capture Intake.exe
```

فایل EXE، عکس‌ها و خروجی‌های محلی وارد GitHub نمی‌شوند.

## ورود عکس از داخل اپ

برای Pilot لازم نیست عکس‌ها را در پوشه‌های پروژه بریزی. بعد از نصب، اجرا کن:

```bash
python -m posture_ai.ui.capture_intake
```

اپ عکس‌ها و metadata را فقط در فضای محلی کاربر نگه می‌دارد و هیچ AI یا assessment اجرا نمی‌کند.

## آزمایشگاه تک‌عکس (مسیر آزمایشی ایزوله) — نسخهٔ ۰.۴

یک مسیر عملی و آزمون‌پذیر در کنار پروتکل پژوهشی: عکس تمام‌قد نمای روبه‌رو ← پاک‌سازی ← کنترل کیفیت ← MediaPipe ← شاخص هندسی ← سیلوئت ← گزارش فارسی (JSON/Markdown/HTML + PDF چاپی) ← ثبت اختیاری در SQLite.

```bash
python -m pip install -e ".[dev,lab]"          # mediapipe==0.10.14 مدل‌ها را همراه دارد
python -m posture_ai.lab.web_ui                # رابط وب روی 127.0.0.1
python tools/run_lab_mvp.py photo.jpg --out ~/lab_reports
python tools/generate_synthetic_data.py        # داده مصنوعی + مقدار مرجع مستقل
python tools/run_dataset_eval.py --dataset ~/posture-ai-datasets/selfmadehumanpose --limit 40
python tools/benchmark_segmentation.py --out /tmp/seg_bench    # مقایسهٔ بک‌اندهای جداسازی
python tools/verify_qwen.py --model qwen3-vl:4b --image photo.jpg   # بررسی واقعی Ollama
python tools/compare_segmentation_protocol.py --images ~/protocol_shots --out /tmp/seg_compare
python tools/audit_datasets.py                 # ممیزی دیتاست‌ها: دسترسی، مجوز، تناسب دامنه
python tools/import_dataset.py --dataset-root ~/posture-ai-datasets/selfmadehumanpose \
    --out ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json --db data/lab/posture_lab.sqlite
python tools/check_dataset_files.py --list     # بررسی فایل‌های دانلودشدهٔ COCO/MPII/Mendeley
python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert   # ساختار دیتاست متخصص
python tools/check_expert_protocol.py        # پروتکل دیتاست متخصص را با schema و policy چک می‌کند
python tools/geometry_uncertainty.py --input ~/…/geometry_agreement.json --out ~/…/uncertainty.json
python tools/import_coco.py --root ~/posture-ai-datasets/coco --splits val2017 \
    --view front_like --max-persons 1 --out ~/posture-ai-datasets/eval/coco/samples.jsonl
python tools/compare_landmark_geometry.py --dataset ~/…/evaluation_dataset.json \
    --images ~/…/images --out /tmp/geometry_agreement/geometry_agreement.json
```

قواعد این مسیر:

- هیچ Feature رجیستری فعال نمی‌شود و `enabled: false` باقی می‌ماند؛
- هیچ ماژول P0/P1 از `posture_ai.lab` استفاده نمی‌کند (`tools/check_lab_isolation.py`)؛
- فقط نسخهٔ پاک‌سازی‌شدهٔ تصویر (بدون EXIF/GPS) به MediaPipe و Qwen می‌رسد؛
- همهٔ اعداد از موتور هندسه می‌آیند؛ متن مدل — در همهٔ فیلدها — از فیلتر عدد و ادعای بیماری عبور می‌کند؛
- عکس ذخیره نمی‌شود؛ در دیتابیس فقط هش SHA-256 و داده‌های مشتق‌شده می‌نشیند؛
- سیلوئت (بدن سیاه روی زمینهٔ سفید) کنار عکس پاک‌شده نمایش داده می‌شود، ولی هندسه فقط از نقاط بدن می‌آید؛
- عکس `q1` برای مدل بینایی فرستاده نمی‌شود و اول درخواست عکس تازه می‌شود؛
- هر مرحله (کیفیت، نقاط، هندسه، سیلوئت، بینایی) وضعیت و سطح اطمینان خودش را در گزارش دارد؛
- دو روش جداسازی بدن (`mediapipe_selfie_segmentation` و `landmark_hull`) مستقل اجرا می‌شوند، نام روش روی هر خروجی ثبت می‌شود و هیچ‌کدام هنوز «پیش‌فرض قطعی» نیست؛
- چهار فایل خروجی فقط با درخواست صریح (دکمه در UI یا endpoint) روی دیسک نوشته می‌شوند؛
- تست فنی با داده مصنوعی و دیتاست عمومی دارای مجوز انجام می‌شود، بدون عکس شخصی؛
- خروجی، گزارش پژوهشی است و ابزار پزشکی نیست؛
- فهرست قطعی دادهٔ قابل استفاده و غیرقابل‌استفاده در [`docs/LAB_DATASETS_AUDIT_FA.md`](docs/LAB_DATASETS_AUDIT_FA.md) آمده و با `tools/audit_datasets.py` بازتولید می‌شود؛
- واردسازی داده فقط برای **ارزیابی** است ([`docs/LAB_DATASET_IMPORT_FA.md`](docs/LAB_DATASET_IMPORT_FA.md)) و برنامهٔ تهیهٔ دادهٔ COCO/MPII/Mendeley در [`docs/LAB_DATA_ACQUISITION_FA.md`](docs/LAB_DATA_ACQUISITION_FA.md) است؛
- توافق هندسهٔ نقاط مرجع و استخراج‌شده اندازه‌گیری می‌شود ([`docs/LAB_GEOMETRY_AGREEMENT_FA.md`](docs/LAB_GEOMETRY_AGREEMENT_FA.md)) — گزارش عددی است، نه ادعای درستی وضعیت بدن؛
- کفایت داده بررسی می‌شود: بازهٔ اطمینان bootstrap روی میانه، نرخ شکست، و حکم `insufficient_n` زیر ۳۰ جفت ([`docs/LAB_GEOMETRY_UNCERTAINTY_FA.md`](docs/LAB_GEOMETRY_UNCERTAINTY_FA.md)) — هیچ گزارشی با `insufficient_n` به تصمیم تبدیل نمی‌شود؛
- مجموعهٔ متخصص پروتکل اجرایی دارد: فاز ۱ فقط نمای روبه‌رو، ۱۲–۲۰ آزمودنی، دو دست لباس، دو راتر و داوری اختلاف ([`docs/LAB_EXPERT_PROTOCOL_FA.md`](docs/LAB_EXPERT_PROTOCOL_FA.md)) — انطباق پروتکل با schema و سیاست کیفیت در CI چک می‌شود؛
- COCO با فیلتر مجوز هر تصویر و فیلتر نمای heuristic وارد می‌شود ([`docs/LAB_COCO_IMPORT_FA.md`](docs/LAB_COCO_IMPORT_FA.md)) و هیچ‌گاه آموزش مدل نیست؛
- هیچ آموزش مدل بینایی در این مسیر انجام نمی‌شود.

مستندات: [`docs/LAB_MVP_FA.md`](docs/LAB_MVP_FA.md) · [`docs/LAB_DATASETS_FA.md`](docs/LAB_DATASETS_FA.md)

## وضعیت فعلی و گام بعدی

**مسیر دادهٔ ارزیابی (۲۰۲۶-۱۲-۰۱) — تا «آماده برای اندازه‌گیری» پیش رفته است:**

| گام | نتیجه |
|---|---|
| ۱. audit دیتاست‌ها | ۱۱ کاندید بررسی شد؛ فهرست قابل‌استفاده/غیرقابل‌استفاده در `datasets/audit_report.json` |
| ۲. واردسازی ارزیابی | SelfMadeHumanPose: ۲۶ کامل / ۴۱۳ ناقص / ۱۱ رد از ۴۵۰ annotation؛ فقط برای ارزیابی، هیچ آموزش مدل |
| ۳. توافق هندسه | ۲۶ نمونه → ۲۰ شکست استخراج، ۱ ناسازگاری فرد، **۵ جفت قابل مقایسه** |
| ۴. واردسازی COCO | فیلتر مجوز هر تصویر (NC/ND رد) + فیلتر نمای heuristic + تک‌نفره؛ روی دادهٔ واقعی هنوز اجرا نشده |
| ۵. کفایت داده | F01: میانه ۹٫۸۹° با بازهٔ ۹۵٪ [۱٫۶۲ , ۷۵٫۴۳] → **مشاهده، نه تخمین**؛ حکم `insufficient_n` |

**گام بعدی:** اجرای پروتکل مجموعهٔ متخصص (فاز ۱: نمای روبه‌رو) — جمع‌آوری وابسته به توست؛ من نمی‌توانم جایش را پر کنم.

**گام بعدی فنی:** اجرای زنجیره روی COCO `val2017` (دانلود با تو؛ در این محیط فقط GitHub قابل دسترسی است) — تا عددها از حالت «مشاهده» بیرون بیایند.

در موازات، پروژه برای اجرای **Feasibility Pilot P1** آماده است:

```text
12 تا 20 فرد رضایت‌داده
↓
ثبت عکس با Capture Protocol v0.1
↓
ثبت metadata برای تمام capture attemptها و retakeها
↓
تولید pilot summary بدون subject_id
↓
بازبینی توسط پژوهشگر / فیزیوتراپیست
↓
تصمیم رسمی برای پایان P1 یا اصلاح پروتکل
```

تا پیش از این بازبینی، هیچ feature، threshold، مدل ML یا ادعای بالینی فعال نخواهد شد.

## کنترل کیفیت توسعه

هر Pull Request باید این موارد را با موفقیت عبور دهد:

```bash
python tools/check_terminology.py
python tools/check_p0_gate.py
python tools/check_feature_registry.py
python tools/check_p1_specification_gate.py
python -m pytest -q
```

## مستندات اصلی

- [نقشه راه گرافیکی فارسی](docs/ROADMAP_FA.md)
- [نقشه راه فنی و Gateها](docs/ROADMAP.md)
- [کاربرد مجاز و محدودیت‌ها](docs/intended_use.md)
- [پروتکل عکسبرداری v0.1](docs/capture_protocol.md)
- [پوشش، مشارکت برابر و حریم خصوصی افراد](docs/participant_clothing_and_privacy.md)
- [برنامهٔ Feasibility Pilot](docs/feasibility_pilot_plan.md)
- [راهنمای GitHub Actions و امنیت](docs/github_actions_setup.md)
- [سیاست نگهداری داده](docs/data_handling.md)

## English summary

Posture AI is a **research prototype** for protocolled image-quality checks, explicitly labelled geometric posture proxies and longitudinal research tracking. It is not a medical diagnostic device and does not replace clinical examination or radiography.
