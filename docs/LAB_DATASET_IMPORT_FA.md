# واردسازی SelfMadeHumanPose — قالب، وضعیت‌ها و نتیجهٔ اجرای واقعی

> این ابزار در مسیر **ارزیابی** است، نه آموزش. هیچ تصویری کپی نمی‌شود، هیچ مدلی آموزش نمی‌بیند، هیچ Feature رجیستری فعال نمی‌شود. تغییرات فقط روی شاخهٔ `arena/fc89077d-posture-ai-research` است.

## ۱. اجرا

```bash
# یک بار دانلود داده بیرون از مخزن:
python tools/check_dataset_files.py --list
mkdir -p ~/posture-ai-datasets && cd ~/posture-ai-datasets
curl -L -o smhp.tar.gz https://codeload.github.com/Super-Zuo-Tian/SelfMadeHumanPose-Dataset/tar.gz/refs/heads/main
tar -xzf smhp.tar.gz && mv SelfMadeHumanPose-Dataset-main selfmadehumanpose

# واردسازی واقعی:
python tools/import_dataset.py \
  --dataset-root ~/posture-ai-datasets/selfmadehumanpose \
  --out ~/posture-ai-datasets/eval/selfmadehumanpose/evaluation_dataset.json \
  --db data/lab/posture_lab.sqlite \
  --report /tmp/import_report.json

# پیش‌نمایش بدون نوشتن:
python tools/import_dataset.py --dataset-root ~/posture-ai-datasets/selfmadehumanpose --dry-run
```

خروجی‌ها: `evaluation_dataset.json` (بیرون Git)، ردیف‌های `dataset_samples` در SQLite، و گزارش JSON. اگر `--out` داخل مخزن باشد، ابزار با کد ۲ رد می‌کند.

## ۲. ورودی — ساختار واقعی (نه حدس)

بررسی‌شده روی فایل‌های اصلی دیتاست:

| مورد | مقدار واقعی |
|---|---|
| فایل annotation | `annotations/person_keypoints.json` (۳۰۷ KB) |
| کلیدهای سطح بالا | `info, licenses, categories, images, annotations` |
| دسته‌ها | `person_bbox` (id ۱، بدون keypoint) و `person_pose` (id ۲، با ۱۷ keypoint) |
| ترتیب keypointها | همان COCO-17 اعلام‌شده در خود فایل (ابزار با ثابت مقایسه می‌کند و در صورت اختلاف متوقف می‌شود) |
| تصاویر | ۷۷۴ رکورد، ۷۷۴ فایل روی دیسک، بدون فایل گم‌شده |
| annotationهای pose | ۴۵۰ رکورد روی ۳۹۱ تصویر (برخی تصاویر ۲ تا ۴ نفر) |
| فیلدهای annotation | `id, image_id, category_id, keypoints, num_keypoints, bbox, area, iscrowd, attributes, segmentation` |
| `iscrowd` | همه صفر |
| visibility | ۵٬۶۰۱ نقطه `v=2`، ۱۰۳ نقطه `v=1`، ۱٬۹۴۶ نقطه `v=0` |
| مجوز | فایل `LICENSE` با متن صریح CC BY 4.0 (هش `e6a94879…`) |

## ۳. خروجی — قالب داخلی

```json
{
  "schema_version": "1",
  "purpose": "evaluation_only",
  "dataset": {"id": "selfmadehumanpose", "licence": "CC BY 4.0", "annotation_sha256": "...", "images_in_source": 774, "pose_annotations_in_source": 450},
  "mapping": {"pairs": [{"source_index": 0, "source_name": "nose", "target_name": "nose"}], "unmapped_target_landmarks": ["left_pinky", "..."]},
  "split_policy": {"method": "deterministic hash of image_id", "seed": 20261201, "ratios_percent": {"train": 70, "validation": 15, "test": 15}},
  "samples": [
    {
      "sample_id": "selfmadehumanpose:10",
      "status": "complete",
      "split": "train",
      "image": {"file_name": "...jpg", "width": 1366, "height": 768},
      "keypoints": {"nose": {"index": 0, "state": "visible", "x": 0.341274, "y": 0.198919, "raw": [466.18, 152.77, 2], "visibility": 2}},
      "missing_keypoints": [],
      "invalid_keypoints": [],
      "bbox": [432.69, 237.46, 270.68, 249.18],
      "license": "CC BY 4.0",
      "provenance": {"importer_version": "selfmadehumanpose-import/1.0", "annotation_sha256": "...", "licence_sha256": "...", "image_sha256": "...", "imported_at": "..."}
    }
  ],
  "summary": {"counts": {"complete": 26, "partial": 413, "rejected": 11}, "reason_histogram": {}, "splits": {}, "keypoint_coverage": {}}
}
```

نگاشت صریح: هر ۱۷ نقطهٔ COCO با نام یکسان به قالب داخلی نگاشت می‌شود (`mapping.pairs`). ۱۶ نقطهٔ داخلی که COCO ندارد (`left_pinky`, `mouth_left`, `left_heel`, …) در `unmapped_target_landmarks` فهرست می‌شوند و **هیچ‌گاه با صفر پر نمی‌شوند**.

قواعد مقدار:

| حالت در COCO | خروجی | چرا |
|---|---|---|
| `v=2` | `state: visible` + `x,y` نرمال‌شده + `raw` | نقطهٔ دیده‌شده |
| `v=1` | `state: occluded` + `x,y` + `raw` | برچسب‌گذاری‌شده ولی پنهان |
| `v=0` | `state: missing`، **بدون `x,y`**، با `raw: [0,0,0]` | صفر در COCO یعنی «برچسب ندارد»، نه «مختصات صفر» |
| بیرون کادر | `invalid_keypoints` + دلیل `coordinate_out_of_frame` | مختصات نامعتبر پذیرفته نمی‌شود |
| `v>0` ولی `x=y=0` | `invalid_keypoints` + دلیل `placeholder_with_visibility` | تناقض برچسب |
| طول ≠ ۵۱ | کل نمونه رد می‌شود (`keypoint_length`) | ساختار خراب |

وضعیت نمونه:

| وضعیت | شرط |
|---|---|
| `complete` | هر ۱۱ نقطهٔ هندسی `x,y` دارند و هیچ نقطهٔ گم‌شده/نامعتبر نیست |
| `partial` | ≥ ۸ نقطهٔ قابل‌استفاده، ولی برخی نقاط گم/پنهان/نامعتبر یا یکی از ۱۱ نقطهٔ هندسی ناقص |
| `rejected` | < ۸ نقطهٔ قابل‌استفاده، `iscrowd`، تصویر گم‌شده، یا نبود رکورد تصویر |

## ۴. هش و provenance

| فیلد | منبع |
|---|---|
| `image_sha256` | هش بایت‌های همان فایل تصویر (کش‌شده در یک اجرا) |
| `annotation_sha256` | هش فایل `person_keypoints.json` |
| `licence_sha256` | هش فایل `LICENSE` |
| `imported_at` | زمان اجرای import (UTC) |
| `importer_version` | `selfmadehumanpose-import/1.0` |
| `annotation_file`, `image_file` | مسیر نسبی، بدون مسیر مطلق دستگاه |

در دیتابیس: `dataset_samples` (schema v3) با ستون‌های `sample_id, source, source_url, license, image_sha256, annotation_sha256, status, split, provenance_json, notes, created_at`. `created_at` زمان نخستین import است و در اجرای مجدد بازنویسی نمی‌شود.

## ۵. اجرای واقعی — گزارش تعداد

روی دادهٔ واقعی (۴۵۰ annotation):

| شمارش | مقدار |
|---|---|
| نمونهٔ کامل | **۲۶** (۵.۸٪) |
| نمونهٔ ناقص | **۴۱۳** |
| رد‌شده | **۱۱** (همه `too_few_usable_keypoints`) |
| تصاویر ارجاع‌داده‌شده | ۳۹۱ |
| تقسیم | train ۳۲۱ · validation ۶۵ · test ۶۴ |
| زمان اجرا | ~۱.۱ ثانیه |

پوشش نقاط (از ۴۵۰ نمونه): شانه‌ها ۴۳۹/۴۴۳، لگن‌ها ۴۴۱/۴۴۳، زانوها ۳۹۴/۳۹۰، مچ‌ها ۳۲۶/۳۱۱، **بینی فقط ۲۰۰**.

دلیل اصلی «ناقص» بودن: `geometry_landmarks_incomplete` (۴۱۰ مورد). یعنی اتکای دیتاست به نمای کامل بدن کم است؛ بسیاری از عکس‌ها نیم‌تنه یا با پوشیدگی سر هستند.

اجرای دوباره: تعداد ردیف‌ها همان ۴۵۰ ماند، `sample_id`ها یکتا، و نمونه‌ها بایت‌به‌بایت یکسان (تست دارد). dry-run هیچ فایل و هیچ ردیفی نمی‌سازد.

## ۶. آیا داده واقعاً برای «ارزیابی هندسه» قابل استفاده است؟

دو چیز را جدا کن:

**الف) از نظر فنی وارد شد — بله.** ۴۵۰ نمونه با هش، مجوز، وضعیت و provenance در قالب داخلی و در SQLite موجودند و بازتولیدپذیرند.

**ب) برای ارزیابی هندسه — مشروط و محدود.**

| کاربرد | وضعیت | دلیل عددی |
|---|---|---|
| سنجش دقت استخراج نقاط (خطای keypoint) | ✅ قابل استفاده | ۴۳۹ نمونهٔ دارای ≥۸ نقطه؛ همان چیزی که `run_dataset_eval.py` روی ۳۹۱ تصویر سنجید (نرخ تشخیص ۰.۳۲، خطای میانه ۰.۰۰۸۵) |
| اجرای F01–F03/L01/L02 از نقاط مرجع و مقایسه با نقاط استخراج‌شده | ⚠️ فقط روی ۲۶ نمونه کامل | ۴۱۰ نمونه دست‌کم یک نقطهٔ هندسی ندارند |
| ارزیابی «درستی پاسچر» یا اعتبار بالینی | ❌ نه | دیتاست برچسب وضعیت بدن یا مرجع متخصص ندارد |
| مرجع نمای جلو/پهلو/پشت | ❌ نه | نما برچسب‌گذاری نشده؛ فقط می‌توان با فیلتر هندسی حدس زد |

نتیجهٔ صریح: **داده به‌صورت فنی import شده، ولی برای ارزیابی شاخص‌های هندسی به‌عنوان «وضعیت بدن» قابل استفاده نیست.** حداکثر کاری که اخلاقاً و فنی درست است: ارزیابی دقت نقاط و اجرای مقایسهٔ «هندسه از مرجع» در برابر «هندسه از استخراج» روی همان ۲۶ نمونهٔ کامل (و بعد COCO برای نمونهٔ بزرگ‌تر).

## ۷. محدودیت‌ها

- شناسهٔ فرد وجود ندارد ⇒ تقسیم در سطح تصویر است و نشت آزمودنی قابل رد نیست (در `split_policy.limitation_fa` ثبت شده).
- visibility=0 در COCO به معنای «برچسب‌نشده» است، نه «نقطهٔ وجود ندارد»؛ آمار «گم‌شده» را نباید نرخ خطای مدل خواند.
- مجوز CC BY 4.0 از متن فایل تأیید شده، ولی attribution در هر انتشار الزامی است.
- عکس‌ها پروتکل تمام‌قد روبه‌رو نیستند؛ گیت کیفیت روی آن‌ها صفر عبور می‌دهد و این طبیعی است.

## ۸. گام بعدی

`tools/compare_landmark_geometry.py` (گام ۳ پیشنهادی): برای هر نمونهٔ کامل، F01–F03/L01/L02 را از نقاط مرجع و از نقاط MediaPipe محاسبه و اختلاف را گزارش کند — بدون هیچ ادعای بالینی، و با ثبت نسخه‌ها برای بازتولید.
