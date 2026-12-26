# Posture AI — آزمایشگاه پاسچر (نسخهٔ پایتون)

> ⚠️ **این پروژه ابزار تشخیص پزشکی نیست.** جایگزین معاینهٔ متخصص، رادیولوژی یا تصویربرداری استاندارد نیست؛ خروجی آن گزارش پژوهشی است و هیچ توصیهٔ درمان، ارجاع خودکار یا تصمیم بالینی تولید نمی‌کند.

[![CI](https://github.com/avazpoors-stack/posture-ai-research/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/avazpoors-stack/posture-ai-research/actions/workflows/ci.yml)
![status](https://img.shields.io/badge/status-research%20prototype-orange)
![python](https://img.shields.io/badge/python-3.10%2B-blue)
![data](https://img.shields.io/badge/research%20images-never%20in%20git-critical)

**این مخزن اکنون یک مسیر واحد دارد: آزمایشگاه پاسچر پایتون.** تحلیل پژوهشی عکس تمام‌قد (تک‌نما و چندنما)، هندسهٔ قطعی و تکرارپذیر، کنترل کیفیت تصویر، سیلوئت، گزارش فارسی و ذخیره‌سازی اختیاری SQLite.

---

## چه چیزی در این مخزن هست و چه چیزی نیست

| هست ✅ | نیست ⛔ |
|---|---|
| آزمایشگاه پاسچر پایتون: `src/posture_ai/lab/` (تک‌عکس + چندنما) | اپ موبایل اندروید/فلاتر — از این شاخه حذف شد |
| رابط وب محلی فارسی (`python -m posture_ai.lab.web_ui`) | برنامهٔ تمرینی (coach) و بازنویسی با مدل زبانی — حذف شد |
| ابزارهای خط فرمان تک‌نما و چندنما | Capture/Pilot، نمایشگاه ویندوز و اسکریپت‌های `.bat` — حذف شد |
| سرویس HTTP پاسچر (FastAPI) در `lab/api.py` | ممیزی و واردسازی دیتاست‌های عمومی و پروتکل دادهٔ متخصص — حذف شد |
| گیت‌های کیفیت: واژگان، P0، ایزولاسیون آزمایشگاه | آموزش مدل، fine-tune و هر ادعای دقت — انجام نشده و ادعا نمی‌شود |

> بخش‌های حذف‌شده پاک نشده‌اند؛ در **تاریخچهٔ گیت** همین مخزن باقی‌اند و در صورت نیاز با `git log --diff-filter=D -- <path>` یا `git checkout <commit> -- <path>` برمی‌گردند. تصمیم این شاخه: «فقط آخرین نسخهٔ پاسچر، بدون شلوغی».

## نصب و اجرا (پیشنهادی — یک کلیک)

فقط Python 3.10+ لازم است. لانچر خودش venv می‌سازد، وابستگی‌ها را نصب
می‌کند، مدل هوش مصنوعی (MediaPipe) را دانلود و وصل می‌کند و سرور را بالا
می‌آورد — از **هر پوشه‌ای**:

- ویندوز: دابل‌کلیک روی `Launch_Lab.bat`
- لینوکس/مک: `./Launch_Lab.sh`

## نصب دستی

```bash
git clone https://github.com/avazpoors-stack/posture-ai-research.git
cd posture-ai-research

python -m venv .venv
source .venv/bin/activate          # ویندوز: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e ".[dev,lab]"     # dev: تست و FastAPI · lab: MediaPipe/OpenCV
```

نسخهٔ `mediapipe==0.10.15` عمداً pin شده است؛ نسخه‌های بعدی API لازم برای بعضی backendها را حذف می‌کنند و ماسک سیلوئت بی‌صدا از دست می‌رود.

مدل هوش مصنوعی (MediaPipe Tasks) را لانچرها خودکار می‌گیرند؛ دستی هم می‌شود:
فایل `pose_landmarker_full.task` را در پوشهٔ `models/` بگذارید یا مسیرش را در
`POSTURE_AI_POSE_MODEL` بدهید — موتور از هر پوشه‌ای آن را پیدا می‌کند.

## اجرا

### ۱) رابط وب محلی

```bash
python -m posture_ai.lab.web_ui
# پیش‌فرض: http://127.0.0.1:8000   ·   تغییر پورت: PORT=9000 python -m posture_ai.lab.web_ui
```

دیتابیس همیشه در `data/lab/` داخل همین ریپو ساخته می‌شود، مهم نیست سرور از
کدام پوشه اجرا شده باشد (مگر `POSTURE_AI_LAB_DB` را صریحاً بدهید).

روی `127.0.0.1` هیچ تنظیمی لازم نیست. اگر سرور را روی آدرس شبکه باز می‌کنید، توکن
لازم است — بدون توکن سرور بالا نمی‌آید:

```bash
POSTURE_AI_LAB_HOST=0.0.0.0 POSTURE_AI_LAB_TOKEN=<secret> \
POSTURE_AI_LAB_RATE_LIMITING=1 python -m posture_ai.lab.web_ui
# یا: make serve TOKEN=<secret>
```

`make run` برای دموی محلی روی آدرس شبکه از `POSTURE_AI_LAB_ALLOW_NO_AUTH=1` استفاده
می‌کند و همین را در دستور نشان می‌دهد. جزئیات در `SECURITY.md` و `docs/data_handling.md`.

صفحهٔ فارسی با **چهار گام مسیر واحد** باز می‌شود: عکس‌ها (هر تعداد) ← تحلیل هر عکس ← پرونده و ذخیره ←
برنامهٔ تمرینی. جادوگر سه‌نما (جلو/جانبی/پشت) و تحلیل تک‌عکس هم زیر «پیشرفته» در همین رابط هستند.
در ویندوز می‌توانید `Launch_Lab.bat` را اجرا کنید؛ همان دستور را اجرا و مرورگر را باز می‌کند.

### ۲) مسیر واحد: عکس‌ها → پرونده → برنامه (تازه)

```bash
# هر تعداد عکس؛ تکراری‌ها نادیده گرفته می‌شوند، سقف نرم ۱۲ عکس است
python tools/run_pipeline.py ~/photos/*.jpg \
    --person-key p_01 --goal corrective --days 3 \
    --out ~/posture-ai-outputs/run1 --save
```

نام نمایشی به‌صورت محلی می‌ماند، تصویر در دیتابیس نوشته نمی‌شود (فقط `sha256`)، و برنامه از
همان پرونده ساخته می‌شود. شرح کامل: [`docs/DOSSIER_AND_PROGRAM_FA.md`](docs/DOSSIER_AND_PROGRAM_FA.md).

برنامه را **هستهٔ تمرکز coaching** می‌سازد (`src/posture_ai/lab/coach/`): یک مربی با یک پرونده،
یک قاعدهٔ ایمنی و شش مسیر تخصصی (`health`, `corrective`, `general_fitness`, `fat_loss`,
`hypertrophy`, `strength`). می‌توانی هدف را عوض کنی و همان شخص بمانی:

```bash
# هدف همین شخص را از health به strength عوض کن؛ پرونده، سابقه و ایمنی دست‌نخورده می‌ماند
curl -X POST http://127.0.0.1:8000/api/dossier/dos_xxx/program \
     -H 'Content-Type: application/json' -d '{"goal": "strength"}'
```

هویت شخص (`person_key` + fingerprint)، سابقهٔ هدف‌ها و تصمیم هر تحویل در SQLite می‌مانند و هر برنامه
با برگهٔ «چرا این برنامه؟» (شاهد، قواعد مشترک، گزینه‌های پنج هدف دیگر) تحویل می‌شود. قاعدهٔ ایمنی
حق وتو دارد و هیچ هدف، استراتژی یا مدل زبانی نمی‌تواند آن را دور بزند. معماری:
[`docs/COACHING_CORE_FA.md`](docs/COACHING_CORE_FA.md).

### ۳) تحلیل تک‌عکس از خط فرمان

```bash
# اگر مدل بینایی محلی نصب باشد، برنامه خودش صدایش می‌زند؛ برای اجرای فقط-هندسی:
python tools/run_lab_mvp.py ~/photos/front.jpg --no-vision --out ~/posture-ai-outputs/lab

# عکس گوشی (HEIC) هم پذیرفته می‌شود؛ نصب لازم: pillow-heif (در وابستگی‌های اصلی است)
python tools/run_lab_mvp.py ~/photos/IMG_20261201.heic --out ~/posture-ai-outputs/lab

# گزارش JSON در stdout
python tools/run_lab_mvp.py ~/photos/front.jpg --no-vision --json

# ثبت اختیاری در SQLite (خروجی را بیرون از مخزن نگه دارید)
python tools/run_lab_mvp.py ~/photos/front.jpg --no-vision \
  --out ~/posture-ai-outputs/lab --save --db ~/posture-ai-outputs/lab.sqlite
```

### ۳) تحلیل چندنما (جلو، جانبی، پشت)

```bash
python tools/run_multiview.py \
  --front ~/photos/front.jpg --side ~/photos/side.jpg --back ~/photos/back.jpg \
  --out ~/posture-ai-outputs/multiview
```

هر نما مستقل ارزیابی می‌شود؛ شاخص هر نما فقط از همان نما می‌آید و **میانگین‌گیری بین نماها ممنوع است**. نقطهٔ پوشیده با لباس ⇒ شاخص وابسته `not_assessable`، نه صفر.

```bash
python tools/run_multiview.py --front ~/photos/front.jpg --json     # فقط نمای جلو هم کافی است
```

### ۴) ابزارهای کمکی

```bash
python tools/generate_synthetic_data.py --help            # ساخت تصویر/لندمارک مصنوعی برای تست خط لوله
python tools/make_demo_animation.py --help                # ساخت docs/assets/lab-demo.gif از همان ماژول‌ها
python tools/prepare_qwen_local.py --help                 # آماده‌سازی Qwen3-VL-4B بدون Ollama
python tools/verify_qwen.py --help                        # اثبات اجرای واقعی مدل بینایی روی همین ماشین
python tools/compare_landmark_geometry.py --help          # مقایسهٔ لندمارک مرجع و استخراج‌شده
python tools/compare_segmentation_protocol.py --help      # مقایسهٔ پروتکل‌های سیلوئت
```

### ۵) سرویس HTTP (FastAPI)

```python
from posture_ai.lab.api import create_posture_router

# سقف پیش‌فرض ۳۲ مگابایت است؛ برای سرویس خودتان می‌توانید کم یا زیاد کنید
router = create_posture_router(max_image_bytes=32 * 1024 * 1024)
```

قالب ورودی/خروجی و قواعد خطا (۴۰۰ برای تصویر نامعتبر، ۴۱۳ برای حجم، ۴۲۲ برای base64 خراب) در [`docs/LAB_MVP_FA.md`](docs/LAB_MVP_FA.md) توضیح داده شده است.

## رفتار فعلی آزمایشگاه

| موضوع | رفتار |
|---|---|
| نماها | تک‌نما (`front`) و سه‌نما (`front`/`side`/`back`)؛ ویدئو پشتیبانی نمی‌شود |
| Backend نقاط | `mediapipe_tasks` در صورت وجود مدل، سپس `mediapipe_solutions`، وگرنه `unavailable` |
| Backend سیلوئت | `mediapipe_selfie_segmentation` یا `landmark_hull`؛ برچسب‌دار و بدون ترکیب خاموش |
| مقدار ناموجود | `not_assessable` با دلیل فارسی؛ هیچ عدد یا نقطهٔ جعلی ساخته نمی‌شود |
| اعداد | فقط از موتور هندسه؛ خروجی مدل بینایی از فیلتر عدد و ادعای پزشکی عبور می‌کند |
| متادیتا | EXIF/GPS و ICC در همان مرحلهٔ ورودی حذف می‌شوند |
| ذخیره‌سازی | تصویر در دیتابیس ذخیره نمی‌شود؛ نوشتن گزارش فقط با درخواست صریح |
| Qwen | خودکار: اگر Ollama / سرور llama.cpp / مدل درون‌برنامه‌ای در دسترس باشد خودش صدا زده می‌شود (`POSTURE_AI_LAB_VISION_BACKEND=auto`)؛ ادعای اجرای واقعی فقط با `tools/verify_qwen.py` |
| قالب عکس | JPEG/MPO، PNG، WEBP، HEIC/HEIF (سامسونگ و آیفون)، AVIF، TIFF، BMP، GIF |
| سقف حجم | ۳۲ مگابایت برای هر عکس (`POSTURE_AI_LAB_MAX_IMAGE_BYTES`) و ۸۰ مگاپیکسل (`POSTURE_AI_LAB_MAX_PIXELS`)؛ بالاتر از آن پیام فارسی روشن می‌دهد |
| مسیر واحد | `POST /api/capture/{set,add,analyze,view,remove}` → `POST /api/dossier` → `GET|DELETE /api/dossier/{id}` → `POST /api/dossier/{id}/program` |
| پرونده | یک شخص، یک پرونده؛ `dossier_id` + `content_sha256`؛ نام نمایشی در خروجی بیرونی پنهان است |
| سقف عکس | نرم: ۱۲ عکس در کل و ۴ برای هر نما، از `configs/lab_capture_policy.json`؛ عکس تکراری (`sha256`) دوباره تحلیل نمی‌شود |
| برنامهٔ تمرینی | قاعده‌محور و تکرارپذیر (`prog_<hash>`)، بدون LLM؛ پرچم قرمز ⇒ `withheld_for_safety` بدون هیچ روز تمرین |
| دیتابیس | SQLite نسخهٔ **۷**: `people`, `dossiers`, `dossier_captures`, `program_runs` |
| حافظه | `GET /api/dossier` فهرست می‌دهد، `GET /api/dossier/{id}` باز می‌کند و `GET /api/dossier/{id}/program` برنامه را بدون نوشتن نشان می‌دهد؛ در صفحه، بخش «پرونده‌های ذخیره‌شده» |
| آموزش مدل | انجام نشده؛ هیچ threshold برای «بهتر شدن» تنظیم نمی‌شود |

## تست و گیت‌ها

```bash
python -m pytest -q                    # کل تست‌های آزمایشگاه
python tools/check_terminology.py      # واژگان ممنوع محصول
python tools/check_p0_gate.py          # اسناد ایمنی + هیچ Feature فعال
python tools/check_lab_isolation.py    # فقط یک مسیر پاسچر و کاملاً خودبسنده
```

یا با Make: `make test` / `make cover` (پوشش با کف ۹۰٪) / `make lint` (ruff + mypy) /
`make gates`. عملیات داده هم هدف دارد: `make backup`، `make purge DAYS=90`،
`make forget PERSON=<key>`. پایلوت هم: `make pilot ROOT=~/pilot-2026`.

خط تولید آموزش (ایزوله، خارج از مسیر محصول) هم CLI دارد:

```bash
python -m posture_ai.lab.training.cli audit --manifest <manifest.json>
python -m posture_ai.lab.training.cli run   --manifest <manifest.json> --out runs/run1 --registry models
```

هیچ مدلی بدون گذشتن از دروازه‌ها و امضای بازبین `promoted` نمی‌شود؛ جزئیات در
[`docs/TRAINING_PIPELINE_FA.md`](docs/TRAINING_PIPELINE_FA.md).

گیت ایزولاسیون سه چیز را تضمین می‌کند: هیچ بسته‌ای جز `lab` زیر `src/posture_ai` نباشد، ماژول‌های lab چیزی بیرون از `posture_ai.lab` ایمپورت نکنند، و هیچ Feature در رجیستری فعال نشود.

## ساختار مخزن

```text
src/posture_ai/lab/
  web_ui.py            رابط وب فارسی (تحلیل تک‌عکس + جادوگر سه‌نما)
  api.py               سرویس HTTP اختیاری (FastAPI)
  image_service.py     پاک‌سازی تصویر، حذف متادیتا، کنترل کیفیت
  pose_engine.py       backendهای MediaPipe و replay لندمارک
  geometry_engine.py   هندسهٔ قطعی و تکرارپذیر (F01–F03، L01–L02، …)
  silhouette_engine.py ماسک سیلوئت با برچسب backend
  multiview/           کاتالوگ، موتور هر نما، fusion، aggregator، گزارش
  qwen_local.py        اتصال اختیاری به مدل بینایی محلی
  database/            SQLite اختیاری (schema + migrations)
  report_generator.py  گزارش Markdown/JSON/HTML فارسی
configs/               سیاست کیفیت تصویر و رجیستری Feature (همه غیرفعال)
docs/                  مستندات فارسی (فهرست: docs/INDEX_FA.md)
tests/                 تست‌های آزمایشگاه و گیت‌ها
tools/                 ورودی‌های خط فرمان و گیت‌های CI
```

## مستندات

- فهرست کامل: [`docs/INDEX_FA.md`](docs/INDEX_FA.md)
- کاربرد مجاز و مرزها: [`docs/intended_use.md`](docs/intended_use.md) · واژگان: [`docs/terminology.md`](docs/terminology.md) · داده: [`docs/data_handling.md`](docs/data_handling.md)
- آزمایشگاه تک‌عکس: [`docs/LAB_MVP_FA.md`](docs/LAB_MVP_FA.md) · چندنما: [`docs/MULTIVIEW_ARCHITECTURE_FA.md`](docs/MULTIVIEW_ARCHITECTURE_FA.md) و [`docs/MULTIVIEW_V2_ARCHITECTURE_FA.md`](docs/MULTIVIEW_V2_ARCHITECTURE_FA.md)
- قرارداد علمی: [`docs/SCIENTIFIC_INTEGRITY_FA.md`](docs/SCIENTIFIC_INTEGRITY_FA.md) · راهنمای عکس: [`docs/IMAGE_QUALITY_GUIDE_FA.md`](docs/IMAGE_QUALITY_GUIDE_FA.md)
- خلاصهٔ فارسی: [`docs/README_FA.md`](docs/README_FA.md) · مشارکت: [`CONTRIBUTING.md`](CONTRIBUTING.md) · تغییرات: [`CHANGELOG.md`](CHANGELOG.md)

## English summary

This repository now ships **one Python product line: the posture lab** (`src/posture_ai/lab`) — single-image and multi-view research analysis with deterministic geometry, image-quality gating, silhouette backends, a Persian web UI, an optional FastAPI adapter, optional local SQLite storage, and an opt-in local vision model. The Android/Flutter app, the rule-based training-program path, the capture/pilot tooling and the dataset-evaluation pipeline were removed from this branch to keep a single, current posture codebase; they remain retrievable from git history. Not a diagnostic device; no model training is claimed. Run `python -m pytest -q` (the full lab suite) and the three gates before any change.
