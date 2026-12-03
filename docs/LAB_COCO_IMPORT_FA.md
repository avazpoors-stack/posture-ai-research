# واردسازی COCO Keypoints برای ارزیابی — فیلتر مجوز و نما

> **وضعیت:** ابزار ساخته و تست شده است؛ **روی دادهٔ واقعی COCO اجرا نشده**، چون در این محیط فقط GitHub قابل دسترسی است. هیچ عددی از COCO در این سند ادعا نمی‌شود.

## ۱. چرا COCO

تنها منبع از سه منبع برنامهٔ تهیهٔ داده که هر پنج شاخص `F01, F02, F03, L01, L02` را پوشش می‌دهد (۱۷ نقطه شامل `nose`). برای ارزیابی دقت استخراج و توافق هندسه، نمونهٔ هزاران‌تایی می‌دهد — چیزی که ۵ جفت SelfMadeHumanPose نمی‌داد.

## ۲. دو فیلتری که قبل از هر استفاده لازم است

### الف) مجوز تصویر — به‌ازای هر تصویر، نه به‌ازای دیتاست

فایل annotation فهرست `licenses` دارد و هر تصویر با `license` به یکی از آن‌ها اشاره می‌کند. ابزار نام مجوز را می‌خواند (نه شناسه را) و تصمیم می‌گیرد:

| الگوی نام | تصمیم | دلیل |
|---|---|---|
| شامل `NonCommercial` | ❌ رد | استفادهٔ تجاری محدود؛ ریسک حقوقی برای مسیر عمومی |
| شامل `NoDerivs` | ❌ رد | ممنوعیت اثر مشتق؛ محافظه‌کارانه کنار گذاشته می‌شود |
| شامل `Public Domain` / `No known copyright restrictions` / `Government Work` | ✅ قبول | مالکیت عمومی‌گونه |
| شامل `Attribution` | ✅ قبول | انتساب کافی است |
| هر چیز دیگر | ❌ رد | مجوز ناشناخته |

نسخه‌های `ShareAlike` قبول می‌شوند ولی با `share_alike: true` علامت می‌خورند، چون بازتوزیع اثر مشتق را محدود می‌کنند و ما فقط اندازه‌گیری داخلی انجام می‌دهیم. هر رد‌شدن در `report['licence_excluded']` شمرده می‌شود؛ حذف خاموش وجود ندارد.

### ب) نما — heuristic صریح، نه برچسب

COCO برچسب نما ندارد. برای نمونه‌ای که هر ۱۱ نقطهٔ هندسی‌اش دیده می‌شود:

| شرط | آستانهٔ heuristic |
|---|---|
| شیب خط شانه | ≤ ۱۵° |
| شیب خط لگن | ≤ ۱۵° |
| عرض شانه | ≥ ۱۰٪ عرض تصویر |
| نسبت ارتفاع به عرض جعبه | ≥ ۱.۴ (بدن تمام‌قد) |

نتیجه: `front_like`، `side_or_other` (شانه‌های فروریخته) یا `unknown` با دلیل‌های دقیق. این برچسب **مرجع متخصص نیست** و در خروجی هر نمونه با دلایلش ثبت می‌شود؛ `--view` می‌تواند خاموش شود.

## ۳. اجرا

```bash
# دانلود (خارج از مخزن) — جزئیات در LAB_DATA_ACQUISITION_FA.md
mkdir -p ~/posture-ai-datasets/coco && cd ~/posture-ai-datasets/coco
curl -L -O http://images.cocodataset.org/annotations/annotations_trainval2017.zip
unzip -q annotations_trainval2017.zip
curl -L -O http://images.cocodataset.org/zips/val2017.zip && unzip -q val2017.zip
python <repo>/tools/check_dataset_files.py --source coco_keypoints_2017 --root .

# پیش‌نمایش بدون نوشتن
python <repo>/tools/import_coco.py --root . --splits val2017 --dry-run

# واردسازی واقعی: فقط نمای روبه‌رو، یک نفر در کادر، مجوز مجاز
python <repo>/tools/import_coco.py --root . --splits val2017 \
  --view front_like --max-persons 1 --hash-images \
  --out ~/posture-ai-datasets/eval/coco/samples.jsonl \
  --manifest ~/posture-ai-datasets/eval/coco/manifest.json

# و بعد همان مقایسهٔ هندسه روی نمونهٔ بزرگ‌تر
python <repo>/tools/compare_landmark_geometry.py \
  --dataset ~/posture-ai-datasets/eval/coco/samples.jsonl.json \
  --images ~/posture-ai-datasets/coco/images/val2017 \
  --out /tmp/geometry_agreement/coco_geometry.json
```

`--hash-images` هش هر تصویر را هم می‌گیرد (کندتر، ولی provenance کامل). بدون آن `sha256` تصویر `null` می‌ماند و این در خروجی دیده می‌شود، نه پنهان.

## ۴. قالب خروجی

`--out` یک فایل **JSONL** است: هر خط یک نمونه، مرتب‌شده بر اساس `sample_id` تا اجرای دوباره بایت‌به‌بایت یکسان بماند.

```json
{"sample_id": "coco:validation:370000", "dataset_id": "coco", "status": "complete",
 "status_reasons": [], "split": "validation",
 "source_annotation_id": 370000, "source_image_id": 397133,
 "image": {"file_name": "000000397133.jpg", "width": 640, "height": 480, "sha256": null},
 "keypoints": {"nose": {"index": 0, "state": "visible", "x": 0.41, "y": 0.22, "raw": [262, 105, 2], "visibility": 2}},
 "missing_keypoints": [], "invalid_keypoints": [],
 "bbox": [200, 90, 220, 380], "iscrowd": 0, "person_count_in_image": 1,
 "view": {"label": "front_like", "reasons": [], "shoulder_tilt": 1.2, "hip_tilt": -0.8},
 "license": {"id": 4, "name": "Attribution License", "decision": "attribution_only", "share_alike": false},
 "provenance": {"importer_version": "coco-import/1.0", "annotation_file": "annotations/person_keypoints_val2017.json",
                "annotation_sha256": "…", "source_url": "https://cocodataset.org/#keypoints-2017", "imported_at": "…"}}
```

`--manifest` خلاصه است: شمارش هر split، شمارش دلیل‌های رد مجوز، شمارش نماها، نگاشت کامل ۱۷ نقطه، و یادداشت فارسی دربارهٔ heuristic بودن نما.

## ۵. تفاوت‌ها با واردسازی SelfMadeHumanPose

| مورد | SelfMadeHumanPose | COCO |
|---|---|---|
| تقسیم | هش روی `image_id` (۷۰/۱۵/۱۵) — دیتاست شناسهٔ فرد ندارد | split رسمی: `train2017` → `train`، `val2017` → `validation` |
| مجوز | یک مجوز برای کل دیتاست (CC BY 4.0) | مجوز **هر تصویر** جدا؛ NC/ND رد می‌شوند |
| فیلتر نما | ندارد | `front_like` بر اساس هندسه |
| چند نفر در کادر | همهٔ annotationها وارد می‌شوند | پیش‌فرض `--max-persons 1` برای پرهیز از خطای «فرد متفاوت» که در گام ۳ دیده شد |
| خروجی | یک فایل JSON | JSONL + manifest (برای هزاران نمونه) |
| کد مشترک | `src/posture_ai/lab/dataset_format.py` | همان ماژول — یک نگاشت، دو واردکننده |

## ۶. محدودیت‌ها

- برچسب نما heuristic است؛ نمونه‌های `front_like` می‌توانند در واقعیت نمای سه‌چهارم باشند. این در گزارش می‌آید، نه پنهان می‌شود.
- `--max-persons 1` نمونه‌های چندنفره را حذف می‌کند؛ این تصمیم آمار را کوچک‌تر ولی قابل‌اعتمادتر می‌کند. تعداد حذف‌شده در manifest هست.
- شناسهٔ فرد در COCO نیست؛ تقسیم در سطح تصویر است و نشت آزمودنی قابل رد نیست.
- ابزار روی دادهٔ واقعی اجرا نشده؛ اولین اجرا باید با `--dry-run` و بعد `--limit 200` انجام شود تا شمارش‌ها با انتظار بخواند.
- هیچ آموزش مدلی، هیچ Fine-tune و هیچ تغییر Feature Registry در این مسیر نیست.

## ۷. گام بعدی

۱. تو COCO را دانلود کن و `--limit 200 --dry-run` بگیر؛ اعداد split/مجوز/نما را با هم چک می‌کنیم.
۲. بعد `--view front_like --max-persons 1` کامل روی `val2017` اجرا شود.
۳. سپس `compare_landmark_geometry.py` روی همان نمونه: با هزاران جفت، عددهای F01–F03/L01/L02 معنا پیدا می‌کنند و می‌توان دربارهٔ آستانهٔ پذیرش صحبت کرد — با تاریخ ثبت، نه با تنظیم روی ۵ نمونه.
