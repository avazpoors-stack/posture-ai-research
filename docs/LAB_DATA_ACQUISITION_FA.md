# برنامهٔ عملیاتی تهیهٔ داده — COCO، MPII، Mendeley

> **تصمیم این مرحله:** Qwen آموزش نمی‌بینیم. اول باید ثابت شود داده کیفیت موتور بینایی و هندسه را *اندازه‌گیری* می‌کند؛ بعد سراغ ساخت دیتاست تخصصی می‌رویم.
>
> هیچ دانلود انبوهی در این مرحله انجام نشد. هیچ Feature فعال نشد. هیچ تصویری در Git نیست.

## ۱. خلاصهٔ اجرایی

| اولویت | منبع | نقش در پروژه | حجم تقریبی | مجوز | وضعیت تأیید |
|---|---|---|---|---|---|
| ۱ | **COCO Keypoints 2017** | تنها منبعی که هر پنج شاخص F01–F03/L01/L02 را پوشش می‌دهد (bینی دارد) | ۲۰.۲ GB تصویر + ۰.۲۵ GB annotation | annotation: CC BY 4.0 · تصاویر: مجوز هر تصویر جداگانه | مستند، تأییدنشده |
| ۲ | **MPII Human Pose** | تنوع تصویر و نما برای مقاومت مسیر؛ ۱۲ نقطهٔ نگاشت‌شدنی | ۱۲.۹ GB تصویر + ۰.۰۹ GB annotation | پژوهشی/غیرتجاری؛ بازتوزیع ممنوع | مستند، تأییدنشده |
| ۳ | **Mendeley Posture (۱۰–۶۹ سال)** | مرجع عددی شاخص‌های پاسچر (بدون تصویر) | ~۰.۱ GB | ادعای CC BY 4.0 | بازبینی دستی لازم |

اعداد حجم، «مستندشده» هستند نه اندازه‌گیری‌شده: در این محیط فقط GitHub در دسترس است، پس نه دانلود و نه تأیید مستقیم ممکن بود. پس از دانلود، `tools/check_dataset_files.py` همین اعداد را با فایل واقعی مقایسه می‌کند و اختلاف بیش از ۳۵٪ را گزارش می‌دهد.

## ۲. COCO Keypoints 2017

**لینک رسمی:** <https://cocodataset.org/#keypoints-2017> · **دانلود:** <https://cocodataset.org/#download>

| فایل | لینک | حجم تقریبی | چه چیزی دارد |
|---|---|---|---|
| `annotations_trainval2017.zip` | `http://images.cocodataset.org/annotations/annotations_trainval2017.zip` | ۲۴۱ MB | `person_keypoints_train2017.json` و `..._val2017.json` |
| `val2017.zip` | `http://images.cocodataset.org/zips/val2017.zip` | ۸۱۵ MB | ۵٬۰۰۰ تصویر |
| `train2017.zip` | `http://images.cocodataset.org/zips/train2017.zip` | ۱۹.۳ GB | ۱۱۸٬۲۸۷ تصویر |

پیشنهاد عملی: با `val2017` + annotation شروع کن (حدود ۱ GB)؛ `train2017` فقط اگر واقعاً به نمونهٔ بزرگ‌تر نیاز شد.

**مجوز — سه‌تکه، جدا:**

| بخش | مجوز | پیامد برای ما |
|---|---|---|
| annotationها | CC BY 4.0 | استفاده + انتساب مجاز است |
| تصاویر | هر تصویر در فیلد `license` یکی از مجوزهای Flickr/CC را دارد؛ شامل نسخه‌های NonCommercial و NoDerivs | باید فیلتر شود؛ NC و ND برای این پروژه پذیرفته نمی‌شوند |
| کد (pycocotools) | BSD | در این پروژه استفاده نمی‌شود |

**ساختار annotation:** کلیدهای `info, licenses, images, annotations, categories`؛ هر annotation شامل `keypoints` (۱۷ سه‌گانهٔ x,y,v)، `num_keypoints`، `bbox`، `iscrowd`. ترتیب نقاط همان COCO-17 است.

**نگاشت:** هر ۱۷ نقطه با نام یکسان به قالب داخلی می‌رود (`selfmadehumanpose-import` همین نگاشت را استفاده می‌کند؛ برای COCO همان کد با نام دیتاست دیگر قابل استفاده است). شاخص‌های قابل محاسبه: **F01، F02، F03، L01، L02**.

**نماها:** برچسب نما وجود ندارد. فیلتر پیشنهادی: هر ۱۱ نقطهٔ هندسی با `v=2`، تقارن افقی شانه/لگن، و نسبت ابعاد باند جعبه. نمای پهلو از روی هم‌افتادن شانه‌ها قابل تفکیک است، ولی F01–F03 برای پهلو معنا ندارد. سهم واقعی نماها **پس از دانلود اندازه‌گیری می‌شود، نه حدس**.

**تقسیم:** واحد = `image_id`؛ `person_ids_available: false`. تقسیم ۷۰/۱۵/۱۵ با هش پایدار. COCO شناسهٔ فرد منتشر نمی‌کند، پس نشتِ آزمودنی قابل رد نیست و باید در گزارش قید شود.

## ۳. MPII Human Pose

**لینک رسمی:** صفحهٔ MPII Human Pose در سایت MPI-INF (بخش Download). نام فایل‌ها: `mpii_human_pose_v1.tar.gz` (تصاویر، ~۱۲.۹ GB) و `mpii_human_pose_v1_u12_1.tar.gz` (annotation، ~۹۰ MB).

**مجوز:** پژوهشی/غیرتجاری. تصاویر از YouTube گرفته شده‌اند و **بازتوزیع ممنوع** است؛ استفادهٔ تجاری ممنوع. برای این پروژه (پژوهشی) قابل قبول است، به شرط دانلود از منبع رسمی و عدم انتشار تصویر.

**ساختار:** فایل `.mat` با `RELEASE.annolist` (به‌ازای هر تصویر: `image.name`, `annorect.annopoints.point.x/y`, `objpos`, `scale`)، پرچم `img_train` و `single_person`. ۱۶ نقطه، ۲۴٬۹۲۰ تصویر، ~۴۰٬۰۰۰ نمونهٔ فرد.

**نگاشت — صادقانه ناقص:**

| نقطهٔ MPII | مقصد داخلی |
|---|---|
| `right_ankle, right_knee, right_hip, left_hip, left_knee, left_ankle` | همان نام‌ها |
| `right_wrist, right_elbow, right_shoulder, left_shoulder, left_elbow, left_wrist` | همان نام‌ها |
| `pelvis, thorax, upper_neck, head_top` | **بدون مقصد** — پر نمی‌شوند |

نتیجه: ۱۲ نقطه نگاشت می‌شود؛ **F01، F02، F03 و L02** قابل محاسبه‌اند؛ **L01 قابل محاسبه نیست** چون به `nose` نیاز دارد و MPII فقط `head_top` دارد. هیچ جایگزینی انجام نمی‌شود.

**نماها:** تنوع بالا (YouTube، فعالیت‌های روزمره)؛ برای مقاومت مسیر و استخراج نقاط خوب است، برای هندسهٔ ایستاده محدود.

**تقسیم:** ابتدا پرچم رسمی `img_train` حفظ می‌شود؛ در صورت نمونه‌گیری، تقسیم داخلی روی `image_id`. شناسهٔ فرد وجود ندارد.

## ۴. Mendeley Posture Data (۱۰ تا ۶۹ سال)

**لینک:** <https://data.mendeley.com/datasets/5tv354mhs3/2>

- محتوا: CSV اندازه‌گیری stereophotogrammetry برای ۱٬۱۴۹ نفر، با شاخص‌های کیفوز/لوردوز و پارامترهای ستون فقرات.
- مجوز: ادعای CC BY 4.0 — **از این محیط تأیید نشد**؛ متن مجوز صفحه باید ذخیره شود (`LICENSE-from-source.txt`).
- نقش: **فقط مرجع عددی**. keypoint ندارد، تصویر ندارد، و برای آموزش یا ارزیابی استخراج نقاط استفاده نمی‌شود.
- تقسیم train/test برای آن معنا ندارد؛ فقط توزیع توصیفی برای مقایسه گزارش می‌شود.

## ۵. دستور دانلود قابل اجرا

```bash
mkdir -p ~/posture-ai-datasets && cd ~/posture-ai-datasets

# COCO — شروع سبک با val2017
mkdir -p coco && cd coco
curl -L -O http://images.cocodataset.org/annotations/annotations_trainval2017.zip
unzip -q annotations_trainval2017.zip
curl -L -O http://images.cocodataset.org/zips/val2017.zip && unzip -q val2017.zip
python <repo>/tools/check_dataset_files.py --source coco_keypoints_2017 --root .
cd ..

# MPII — لینک‌ها را از صفحهٔ رسمی بردار (پذیرش شرایط پژوهشی)
mkdir -p mpii && cd mpii
# curl -L -o mpii_human_pose_v1_u12_1.tar.gz '<annotation-link>'
# curl -L -o mpii_human_pose_v1.tar.gz '<images-link>'
tar -xzf mpii_human_pose_v1_u12_1.tar.gz 2>/dev/null || true
python <repo>/tools/check_dataset_files.py --source mpii_human_pose --root .

# Mendeley — دستی از صفحهٔ رسمی
mkdir -p mendeley_posture && cd mendeley_posture
sha256sum * > SHA256SUMS.txt      # پس از دانلود
# متن مجوز صفحه را در LICENSE-from-source.txt ذخیره کن
```

بررسی کلی: `python tools/check_dataset_files.py --list` و سپس `--source <id> --root <path>`.

## ۶. روش تقسیم داده (یکسان برای هر سه)

| قاعده | توضیح |
|---|---|
| واحد تقسیم | تصویر (`image_id`)، نه annotation — تا چند نفر در یک عکس به دو split نیفتند |
| نسبت | ۷۰/۱۵/۱۵ با هش پایدار `sha256(seed:image_id)` |
| seed | ثابت در تنظیمات (`20261201`) و ثبت‌شده در خروجی |
| شناسهٔ فرد | در هیچ‌کدام از سه منبع موجود نیست؛ محدودیت صریح ثبت می‌شود |
| جلوگیری از نشت | حداکثر می‌توان بر اساس منبع/تاریخ/فایل خوشه‌بندی کرد؛ ادعای «تقسیم در سطح آزمودنی» داده نمی‌شود |
| بازتولید | همان seed + همان فهرست ورودی = همان split |

## ۷. Expert Dataset — ساختار اولیه (بدون جمع‌آوری)

```bash
python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert
```

ساختار: `consent/` (فرم رضایت، بیرون Git)، `captures/<S###>/<front|side|back>/`، `labels.csv`، `README_FA.md`.

ستون‌های `labels.csv` (از `datasets/expert/schema.json`): `sample_id, subject_code, view, outfit_id, capture_date, image_file, image_sha256, expert_id, expert_label, expert_confidence, expert_limitations, consent_reference`.

قواعد: کد شبه‌نام، دو دست لباس برای هر آزمودنی، حداقل دو عکس در هر نما، برچسب توصیفی (نه تشخیص)، ثبت محدودیت و اطمینان، و بازبینی با:

```bash
python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert --validate
```

## ۸. چه چیزی *امروز* ممکن است و چه چیزی نه

| کار | وضعیت |
|---|---|
| واردسازی SelfMadeHumanPose برای ارزیابی | ✅ انجام شد (`tools/import_dataset.py`) |
| دانلود COCO/MPII/Mendeley | ⛔ در این محیط ممکن نیست؛ برای تو ممکن است |
| آموزش Qwen | ⛔ تصمیم پروژه: فعلاً نه |
| فعال‌سازی Feature Registry | ⛔ هر چهار مورد `enabled: false` ماندند |
| ساخت دیتاست تخصصی | ⏳ فقط ساختار و پروتکل آماده است |

## ۹. گام بعدی

> **به‌روزرسانی:** `tools/import_coco.py` ساخته شد (فیلتر مجوز هر تصویر + فیلتر نمای heuristic + `--max-persons`). جزئیات: [`LAB_COCO_IMPORT_FA.md`](LAB_COCO_IMPORT_FA.md). برای اجرا فقط دانلود داده لازم است.

۱. تو COCO `val2017` + annotation را دانلود کن و `check_dataset_files.py` را اجرا کن؛
۲. `tools/import_coco.py --dry-run --limit 200` بگیر تا شمارش‌ها را با هم چک کنیم؛
۳. سپس `tools/compare_landmark_geometry.py` برای مقایسهٔ F01–F03/L01/L02 از نقاط مرجع و استخراج‌شده.
