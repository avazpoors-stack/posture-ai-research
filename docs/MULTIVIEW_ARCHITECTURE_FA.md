# معماری ارزیابی چندنمایی — طرح فنی

**فاز ۰ · طرح پیش از پیاده‌سازی · مبنا `bda7477`**

این سند طراحی است، نه گزارش پیاده‌سازی. هر بخشی که هنوز کد ندارد، در فاز مربوط
علامت‌گذاری شده است. ممیزی وضعیت فعلی: [`MULTIVIEW_AUDIT_FA.md`](MULTIVIEW_AUDIT_FA.md).

## ۰. وضعیت پیاده‌سازی

| فاز | وضعیت |
| --- | --- |
| ۰ · ممیزی و طرح | ✅ پیاده‌شده (سند) |
| ۱ · مدل داده، کاتالوگ، schema v5 | ✅ پیاده‌شده: `src/posture_ai/lab/multiview/` (`views.py`، `catalog.py`) + `tests/test_multiview_model.py` |
| ۲ · موتور هر نما | ✅ پیاده‌شده: `multiview/engine.py`، `multiview/messages.py`، شاخص‌های B01/B02/S01/S02 + `tests/test_multiview_engine.py` |
| ۳ · Aggregator و کارت خلاصه | ✅ پیاده‌شده: `multiview/aggregator.py` + `tools/run_multiview.py` + دو فایل تست |
| ۴ · UI شش‌مرحله‌ای و PDF | ⏳ شروع نشده |
| ۵ · مستندسازی نهایی | ⏳ شروع نشده |

«پیاده‌شده» فقط یعنی همان فاز در کد هست و تست دارد؛ هیچ شاخص نمای پشت یا پهلو
هنوز محاسبه نمی‌شود (`implemented=False` در کاتالوگ).

## ۱. اصول حاکم

1. **هر نما مستقل پردازش می‌شود.** خرابی یک نما، نماهای دیگر را از بین نمی‌برد.
2. **هیچ میانگین‌گیری خودکار بین نماها.** اگر دو نما یک شاخص را بدهند، هر دو جدا ثبت
   می‌شوند و اختلاف به‌عنوان «تعارض» گزارش می‌شود؛ عدد نهایی ساخته نمی‌شود.
3. **وجود سه تصویر، اعتبار نمی‌سازد.** شاخصی که از تصویر دوبعدی قابل اندازه‌گیری نیست،
   با سه تصویر هم `NOT_EVALUABLE` می‌ماند.
4. **مقدار فقط از موتور هندسه.** همین قاعده‌ای که امروز در تک‌تصویری اجرا می‌شود.
5. **حفظ سازگاری**: `analyze_image`، `LabReport`، `/api/analyze` و schema v4 نمی‌شکنند.

## ۲. مدل داده (فاز ۱)

```python
class ViewName(str, Enum):
    FRONT = "front"
    SIDE  = "side"
    BACK  = "back"

class CaptureState(str, Enum):          # وضعیت هر تصویر، مستقل
    NOT_UPLOADED = "NOT_UPLOADED"
    UPLOADED = "UPLOADED"
    QUALITY_CHECKING = "QUALITY_CHECKING"
    ACCEPTED = "ACCEPTED"
    NEEDS_RETAKE = "NEEDS_RETAKE"
    PROCESSING_FAILED = "PROCESSING_FAILED"

class MetricStatus(str, Enum):          # وضعیت هر شاخص
    EVALUATED = "EVALUATED"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    INSUFFICIENT_VISIBILITY = "INSUFFICIENT_VISIBILITY"
    UNSUPPORTED_VIEW = "UNSUPPORTED_VIEW"
    PROCESSING_FAILED = "PROCESSING_FAILED"
```

`MeasurementStatus` فعلی (`valid` / `not_assessable`) دست‌نخورده می‌ماند تا ۳۶۷ تست و
گزارش‌های ذخیره‌شده معتبر بمانند؛ `MetricStatus` لایهٔ چندنمایی است و از روی
`Measurement` + دلیلش **مشتق** می‌شود:

| وضعیت موجود | دلیل | `MetricStatus` |
| --- | --- | --- |
| `valid` | — | `EVALUATED` |
| `not_assessable` | `landmark_missing:*` | `INSUFFICIENT_VISIBILITY` |
| `not_assessable` | `landmark_out_of_frame:*` | `NOT_EVALUABLE` |
| `not_assessable` | `landmark_estimated_not_observed:*` | `INSUFFICIENT_VISIBILITY` |
| `not_assessable` | `landmark_visibility_below_threshold:*` | `INSUFFICIENT_VISIBILITY` |
| `not_assessable` | `pose_landmarks_unavailable` | `PROCESSING_FAILED` |
| `not_assessable` | `capture_quality_below_q2_measurement_blocked` | `NOT_EVALUABLE` |
| `not_assessable` | `degenerate_geometry` | `PROCESSING_FAILED` |
| — | شاخص متعلق به نمای دیگر | `UNSUPPORTED_VIEW` |
| — | شاخص خارج از توان تصویر دوبعدی | `NOT_EVALUABLE` |

`LOW_CONFIDENCE` فقط جایی مجاز است که **دلیل عددی مستند** داشته باشد (مثلاً کیفیت q2 با
مرز پایین آستانه، یا تطابق ضعیف بین دو نما) — نه به‌عنوان حدس.

```python
@dataclass(frozen=True)
class ViewReport:
    view: ViewName
    state: CaptureState
    quality: Optional[ImageQuality]
    pose: Optional[PoseEstimate]
    measurements: tuple[Measurement, ...]
    occlusion: dict[str, object]
    messages_fa: tuple[str, ...]      # پیام‌های کاربر، بدون شناسهٔ فنی
    limitations: tuple[str, ...]

@dataclass(frozen=True)
class MultiViewReport:
    views: dict[ViewName, ViewReport]
    metrics: tuple[AggregatedMetric, ...]   # هر شاخص: مقدار یا دلیل، منبع، نما
    coverage: dict[str, int]                # evaluated / not_evaluated
    conflicts: tuple[Conflict, ...]
    summary_fa: str                          # از داده ساخته می‌شود، نه متن ثابت
    generated_at: str
```

## ۳. کاتالوگ شاخص‌ها (فاز ۱)

هر ورودی کاتالوگ: شناسه، نام فارسی، واحد، نمای لازم، نقاط لازم، فرمول، محدودیت‌ها،
و «حداقل اعتماد ساختاری» (آیا از تصویر دوبعدی قابل دفاع است یا نه).

### نمای جلو (موجود، بدون تغییر فرمول)

| شناسه | نام | وضعیت |
| --- | --- | --- |
| F01 | شیب خط شانه | موجود |
| F02 | شیب خط لگن | موجود |
| F03 | انحراف افقی مرکز شانه از مرکز لگن | موجود |
| L01 | انحراف جانبی سر نسبت به شانه | موجود (نمایشی) |
| L02 | شیب جانبی تنه | موجود (نمایشی) |

### نمای پشت (فاز ۲) — دو شاخص، با یک هشدار جدی

| شناسه | نام | فرمول | محدودیت اصلی |
| --- | --- | --- | --- |
| B01 | شیب خط شانه در نمای پشت | همان F01 | **قرینه‌شدن چپ/راست در نمای پشت**؛ علامت مقدار بدون تبدیل صریح گمراه‌کننده است |
| B02 | شیب خط لگن در نمای پشت | همان F02 | همان قرینه‌شدن + پوشیدگی لگن |

در نمای پشت، سمت چپ بدن در سمت راست تصویر می‌افتد. اگر بک‌اند pose برچسب چپ/راست را
محافظه‌کارانه بدهد (که MediaPipe در نمای پشت اغلب همین کار را می‌کند)، علامت شیب
معکوس می‌شود. بنابراین B01/B02 مقدار را گزارش می‌کنند ولی **محدودیت قرینه‌سازی** را
همیشه همراه دارند، و در صورت اطمینان پایین نقاط، `INSUFFICIENT_VISIBILITY` می‌شوند.

### نمای پهلو (فاز ۲) — دو پراکسی، نه زاویهٔ ستون فقرات

| شناسه | نام | فرمول | محدودیت |
| --- | --- | --- | --- |
| S01 | افست افقی سر نسبت به شانه | `|nose.x − mid(shoulders).x| / (hip.y − shoulder.y)` | نسبت در صفحهٔ تصویر؛ با فاصلهٔ کانونی و ارتفاع دوربین تغییر می‌کند |
| S02 | افست افقی شانه نسبت به لگن | `|mid(shoulders).x − mid(hips).x| / (hip.y − shoulder.y)` | همان + حساس به چرخش جزئی بدن |

این دو **نسبت صفحهٔ تصویر** هستند، نه زاویهٔ ساژیتال واقعی. هیچ‌کدام «کیفوز»، «لوردوز» یا
«انحنای ستون فقرات» نامیده نمی‌شوند.

### شاخص‌های غیرقابل‌ارزیابی (همیشه در کاتالوگ، همیشه `NOT_EVALUABLE`)

| شناسه | دلیل ثابت |
| --- | --- |
| K01 کیفوز | زاویهٔ کیفوز نیازمند نمای جانبی استاندارد با کالیبراسیون یا تصویربرداری/معاینه است؛ یک عکس دوبعدی غیرکالیبره این زاویه را نمی‌دهد |
| K02 لوردوز | همان |
| K03 اسکولیوز | نیازمند معاینه/رادیوگرافی و اندازه‌گیری زاویهٔ کاب؛ چرخش محوری تنه در عکس دوبعدی قابل تفکیک نیست |
| K04 چرخش لگن | نیازمند نشانه‌های استخوانی یا تصویربرداری؛ از نقاط سطحی پوستی قابل جداسازی از چرخش تنه نیست |
| K05 اختلاف طول پا | از عکس ایستاده بدون کنترل جابه‌جایی لگن و کف پا قابل اندازه‌گیری نیست؛ خطای اندازه‌گیری بزرگ‌تر از خود اختلاف است |
| K06 انحنای ستون فقرات | ستون فقرات در تصویر تمام‌بدن دیده نمی‌شود؛ نقاط موجود فقط سطح بدن‌اند |

این شاخص‌ها در گزارش **حذف نمی‌شوند**: با همان شش فیلد خواسته‌شده (مقدار، واحد، منبع،
نمای لازم، وضعیت، دلیل، محدودیت) می‌آیند تا کاربر بداند چه چیزی ارزیابی نشده و چرا.

## ۴. جریان هر نما (فاز ۲)

```
upload(bytes)
  → sanitize_image()            # بدون ذخیره، بدون EXIF
  → load_image() + assess_quality()
  → pose backend → PoseEstimate
  → framing_reasons() + view check
  → compute_measurements(view=...)
  → ViewReport(state=ACCEPTED | NEEDS_RETAKE | PROCESSING_FAILED)
```

**قاعدهٔ توقف:** اگر `state != ACCEPTED`، آن نما به موتور هندسه نمی‌رود و شاخص‌هایش
`NOT_EVALUABLE` می‌شوند با دلیل مشخص؛ ولی نماهای دیگر ادامه می‌دهند.

### کنترل کیفیت مستقل (فاز ۲)

برای هر نما، جداگانه بررسی می‌شود: وضوح، نور، کنتراست، اندازهٔ بدن در کادر، کامل بودن
بدن، وضوح نقاط کلیدی، پوشیدگی، زاویهٔ دوربین، موفقیت pose، و `visibility`/`presence`
نقاط لازم **همان شاخص**. آستانه‌ها همه از `configs/lab_quality_policy.json` می‌آیند و
یک‌جا متمرکز می‌مانند (هیچ عدد جادویی در کد UI یا موتور).

### نقشهٔ خطا → پیام فارسی (فاز ۲)

| کد داخلی | پیام کاربر |
| --- | --- |
| `feet_not_visible` | «پاها در تصویر کامل نیستند. لطفاً تصویر را طوری بگیرید که تمام بدن در کادر باشد.» |
| `feet_touch_frame_edge` | «پاها لبهٔ کادر را لمس می‌کنند. کمی عقب‌تر بروید تا فاصلهٔ کافی زیر پاها بماند.» |
| `head_not_visible` / `head_outside_frame` | «سر کامل در کادر نیست. ارتفاع دوربین را تنظیم کنید و دوباره عکس بگیرید.» |
| `body_too_small_in_frame` | «بدن نسبت به کادر کوچک است. کمی به دوربین نزدیک‌تر شوید.» |
| `pose_landmarks_unavailable` | «نقاط کلیدی بدن با اطمینان کافی استخراج نشدند. لطفاً تصویر واضح‌تری تهیه کنید.» |
| `low_sharpness` / `low_brightness` / `low_contrast` | «تصویر تار یا کم‌نور است. نور و فوکوس را بررسی کنید.» |
| `view_mismatch` | «این تصویر شبیه نمای خواسته‌شده نیست. برای هر مرحله تصویر همان نما را بفرستید.» |
| `landmark_estimated_not_observed:*` | «بخشی از نقاط بدن با لباس پوشیده شده است؛ شاخص‌های وابسته به آن ارزیابی نمی‌شوند.» |

شناسه‌های فنی (`ollama_unreachable`، `candidate_proxy_display_only`،
`not_registered_display_only`) هرگز در UI نمایش داده نمی‌شوند؛ فقط نگاشت فارسی بالا.

## ۴.۱. آنچه در فاز ۲ ساخته شد و چه چیزی تقریبی است

`analyze_view(image, view)` هر تصویر را مستقل پردازش می‌کند و همیشه یک
`ViewReport` برمی‌گرداند — حتی برای فایل خراب یا بک‌اند معیوب (بدون exception).

| مرحله | قاعدهٔ اجراشده | کد |
| --- | --- | --- |
| رمزگشایی | فایل ناخوانا ⇒ `PROCESSING_FAILED` و پیام «فایل تصویر خوانده نشد» | `engine.analyze_view` |
| کیفیت | پایین‌تر از `q2` ⇒ `NEEDS_RETAKE`؛ هندسه اجرا نمی‌شود | `_quality_blocks_measurement` |
| نقاط بدن | بک‌اند معیوب یا نقاط ناکافی ⇒ `PROCESSING_FAILED` | `engine.analyze_view` |
| شمارش نقاط | کمتر از نصف ۱۱ نقطه «مشاهده‌شده» ⇒ پردازش ناموفق، نه محاسبهٔ حدسی | `observed < len(FRONT_VIEW_LANDMARKS) // 2` |
| کادر | سر/پا/اندازهٔ بدن؛ مرجع سر = بینی، وگرنه گوش‌ها (نمای پشت بینی ندارد) | `framing_reasons` |
| نما | ناسازگاری قطعی ⇒ `NEEDS_RETAKE` با پیام «نمای خواسته‌شده» | `estimate_view` |
| هندسه | فقط شاخص‌های همان نما؛ مسدودها با دلیل، نه صفر | `compute_*_measurements` |

**تشخیص نما یک حدس مستند است، نه اندازه‌گیری.** قاعده: نسبت پهنای شانه به ارتفاع
تنه در تصویر؛ کمتر از ۰.۳۵ ⇒ نمای جانبی. پهن‌تر از آن، به «روشنایی صورت» نگاه می‌شود:
اگر بهترین نقطهٔ جلوی صورت (بینی، چشم‌ها، دهان) با اطمینان ≥ ۰.۸۵ دیده شود ⇒ نمای جلو؛
اگر همه زیر آستانهٔ دیده‌شدن (۰.۶) باشند ⇒ نمای پشت؛ هر چیزی بین این دو ⇒ `unknown`.
`unknown` هیچ‌وقت تصویر را رد نمی‌کند و فقط یک یادداشت فارسی به گزارش اضافه می‌کند.

دلیل این‌که بین دو آستانه فاصله گذاشته شده است: مدل‌های حالت بدن اغلب روی پشت سر یک
«بینی» با اطمینان متوسط می‌سازند. پیش از این، همان یک نقطه کافی بود تا عکس درستِ نمای
پشت «نمای جلو» تشخیص داده شود و کنار گذاشته شود. حالا فقط صورتِ روشن دلیل بر نمای
جلو است و حالت مبهم به‌صورت هشدار گزارش می‌شود. شاهدها (`shoulder_span_ratio`, `face_visibility`)
به یک جملهٔ فارسی با اعداد فارسی تبدیل می‌شوند و کد خام هرگز به گزارش نمی‌رسد. آستانه‌های
۰.۳۵ / ۰.۶ / ۰.۸۵ نقطهٔ شروع مهندسی‌اند، نه حد اعتبارسنجی‌شده.

**وضعیت اتصال:** Aggregator در فاز ۳ و رابط شش‌صفحه‌ای در فاز ۴ ساخته شد؛ جزئیات در
§۷.۱. هیچ شاخصی هنوز اعتبارسنجی بالینی نشده است.

## ۵. Aggregator (فاز ۳)

```python
def aggregate(views: dict[ViewName, ViewReport], catalog) -> MultiViewReport
```

قواعد اجرایی:

1. **اتصال شاخص به نما**: از کاتالوگ؛ شاخصی که نمای لازمش موجود نیست ⇒ `UNSUPPORTED_VIEW`.
2. **ممنوعیت میانگین**: اگر بیش از یک نماهمان شاخص را داده باشد (مثلاً جلو و پشت برای
   B01)، هر دو مقدار جدا ثبت می‌شوند و اگر اختلاف از آستانهٔ اعلام‌شده بگذرد،
   `Conflict(metric, views, values, delta)` ساخته می‌شود. عدد میانگین تولید نمی‌شود.
3. **خرابی یک نما**: شاخص‌های آن نما `NOT_EVALUABLE`/`PROCESSING_FAILED`؛ بقیه دست‌نخورده.
4. **حفظ اعتبار**: هیچ شاخص معتبری با خرابی نماهای دیگر حذف نمی‌شود (تست الزامی).
5. **عدم اعتباربخشی مصنوعی**: سه تصویر نمی‌توانند K01–K06 را از `NOT_EVALUABLE` بیرون بیاورند.
6. **منشأ و محدودیت**: هر `AggregatedMetric` فیلدهای `source_views`, `status`, `reason`,
   `limitations` را حفظ می‌کند.

## ۵.۱. آنچه در فاز ۳ ساخته شد

| قاعدهٔ مأموریت | اجرا در کد | تست |
| --- | --- | --- |
| اتصال هر شاخص به نمای خودش | `aggregate()` فقط از `report.metrics_by_id` همان نما می‌خواند | `test_each_metric_names_the_view_it_came_from` |
| نمای غایب ⇒ ارزیابی‌نشده | `UNSUPPORTED_VIEW` با دلیل `view_not_provided` (هیچ‌وقت از نمای دیگر قرض گرفته نمی‌شود) | `test_missing_view_is_unsupported_not_borrowed` |
| تصویر فرستاده‌شده اما ردشده با «نمای موجود نیست» اشتباه نشود | وضعیت نما `NEEDS_RETAKE`/`PROCESSING_FAILED` ⇒ `NOT_EVALUABLE`/`PROCESSING_FAILED` با دلیل `view_state_*`؛ `UNSUPPORTED_VIEW` فقط برای نمای ارسال‌نشده | `test_refused_view_is_not_reported_as_a_missing_view` |
| ممنوعیت میانگین‌گیری | `F01↔B01` و `F02↔B02` فقط ثبت تعارض می‌کنند؛ مقدار میانگین هیچ‌جا ساخته نمی‌شود | `test_disagreeing_views_record_a_conflict_and_keep_both_values` |
| حفظ نتایج نماهای سالم | خرابی/رد یک نما فقط شاخص‌های خودش را مسدود می‌کند | `test_broken_side_view_keeps_front_and_back_results` |
| عدم اعتباربخشی مصنوعی | K01–K06 همیشه `NOT_EVALUABLE`، مستقل از تعداد تصاویر | `test_three_good_views_leave_spinal_metrics_not_evaluable` |
| حفظ منشأ و محدودیت | هر `AggregatedMetric` فیلد `source_views`/`reason`/`limitations` دارد | `test_every_metric_keeps_its_limitations` |

**تعارض چگونه سنجیده می‌شود:** قدر مطلق مقایسه می‌شود (نمای پشت علامت را عمداً برمی‌گرداند)، و
اختلاف بیش از **۵ درجه** به‌عنوان تعارض ثبت می‌شود. این آستانه یک نقطهٔ شروع مهندسی است،
نه حد اعتبارسنجی‌شده، و در `AGGREGATE_CONFLICT_THRESHOLD_DEG` تغییرپذیر است.

**ذخیره‌سازی:** `LabRepository.save_multiview_report()` سه جدول v5 را پر می‌کند (نشست، وضعیت هر نما،
همهٔ شاخص‌ها با منشأ و دلیل) و رویداد `multiview_saved` را در `audit_events` ثبت می‌کند؛
`load_multiview_report()` همان را برای بازبینی برمی‌گرداند. تصویر هیچ‌گاه ذخیره نمی‌شود.

**ابزار اجرا (پیش از UI):** `tools/run_multiview.py --front f.jpg [--side s.jpg] [--back b.jpg] [--json]
[--out ~/...] [--save --db ~/lab.sqlite]`. خروجی داخل مخزن با کد ۳ رد می‌شود.

## ۶. کارت خلاصه و متن انسانی (فاز ۳)

`summary_fa` **از داده ساخته می‌شود** (قالب + وضعیت واقعی نماها)، نه یک متن ثابت:

> «تصاویر نمای جلو و پشت از نظر فنی قابل پردازش بودند. نمای پهلو به دلیل پوشیدگی نقاط
> اصلی برای شاخص‌های این نما مناسب نبود. ۳ شاخص ارزیابی شد و ۶ شاخص از توان تصویر
> دوبعدی خارج است.»

اگر هر سه نما رد شوند: «هیچ نمایی شرایط لازم را نداشت؛ گزارشی از وضعیت بدن تولید نشد.»
همراه با شمارش واقعی شاخص‌های ارزیابی‌شده/نشده و فهرست دلایل.

## ۷. رابط کاربری (فاز ۴)

| صفحه | محتوا | نکته |
| --- | --- | --- |
| ۱ | راهنمای تصویربرداری با سه کارت (جلو/جانبی/پشت) | متن همان `docs/IMAGE_QUALITY_GUIDE_FA.md` |
| ۲ | نمای روبه‌رو: راهنمای همان نما + آپلود + بررسی + وضعیت | جایگزینی همین تصویر، بدون تکرار بقیه |
| ۳ | نمای جانبی، همان الگو | «نگه‌داشتن و ادامه» یا «جایگزینی با عکس دیگر» |
| ۴ | نمای پشت، همان الگو | پس از این صفحه، بازبینی کیفیت |
| ۵ | بازبینی کیفیت سه تصویر | «مناسب / نیازمند اصلاح» + اولین دلیل فارسی + دکمهٔ اصلاح همان نما |
| ۶ | نتیجه | کارت خلاصه، شمارش ارزیابی‌شده/نشده، جدول شاخص‌ها، تعارض‌ها، محدودیت‌ها، چاپ/دانلود |

صفحه‌های ۲ تا ۴ یک قالب مشترک دارند که با نمای جاری پر می‌شود (`data-steps="2 3 4"`)؛ هر
نما وضعیت مستقل خودش را دارد، بنابراین یک عکس بد بقیه را از بین نمی‌برد.

**API واقعی (همان بدنهٔ JSON، بدون پارامتر در مسیر):**

```
POST /api/multiview/session   {}                                   → {session_id}
POST /api/multiview/view      {session_id, view, image_base64}     → ViewReport سبک + وضعیت نشست
POST /api/multiview/report    {session_id}                         → report + summary_fa + html
POST /api/multiview/save      {session_id, db_path?}               → ذخیرهٔ صریح گزارش
```

خطاها با کد ۴۰۰ و پیام فارسی برمی‌گردند (`missing_session`, `unknown_view`, `session_not_found`,
`save_unavailable`). تصویر ناخوانا خطا نمی‌دهد؛ یک `ViewReport` با وضعیت `PROCESSING_FAILED`
می‌سازد تا بقیهٔ نماها ادامه پیدا کنند.

## ۷.۱. آنچه در فاز ۴ ساخته شد

| نیاز مأموریت | اجرا در کد | تست |
| --- | --- | --- |
| راهنمای عکس‌برداری پیش از آپلود، برای هر نما | `PAGE` (`MV_GUIDE`) + `docs/IMAGE_QUALITY_GUIDE_FA.md` | `test_page_offers_six_page_wizard_in_persian` |
| جریان سه‌مرحله‌ای با نگه‌داشتن/جایگزینی/ادامه | `mvNext`, `mvRetake`, `session.replace_view` | `test_replacing_one_capture_keeps_the_other_two` |
| یک عکس بد، بقیه را خراب نمی‌کند | نشست هر نما را جدا نگه می‌دارد؛ Aggregator فقط خرابی همان نما را منعکس می‌کند | `test_unsuitable_side_capture_keeps_front_and_back_results` |
| هر خطای فنی یک پیام فارسی دارد | `MESSAGE_FA` + `_IMAGE_ERRORS_FA` | `test_view_endpoint_rejects_missing_session_and_unknown_view` |
| گزارش با کارت خلاصه و وضعیت سه تصویر | `multiview/report.py` (بخش‌های ۱ تا ۷) | `test_three_good_captures_produce_summary_and_report` |
| تاریخ/ساعت خوانا و راست‌به‌چپ | `format_datetime_fa` داخل گزارش | `test_report_renderer_is_pure_and_accepts_a_timestamp` |
| چاپ با سه تصویر و نقاط معتبر | `mvPrintableHtml` سه جایگاه `data-mv-figure` را پر می‌کند | `test_low_confidence_overlay_is_not_injected_into_the_printout` |
| ذخیره فقط با درخواست صریح | `multiview_save_payload` بدون `db_path`/متغیر محیطی رد می‌شود | `test_save_is_refused_without_a_configured_database` |
| تصویر خام ذخیره نمی‌شود | `MultiViewSession` فقط `views` دارد | `test_session_never_keeps_image_bytes` |

**PDF:** همچنان چاپ مرورگر است (iframe + `srcdoc`)، نه تولید PDF سمت سرور. تصاویر پیش از چاپ
از حافظهٔ صفحه به گزارش تزریق می‌شوند؛ تصویری که وضعیتش «نیازمند اصلاح» است بدون اسکلت چاپ
می‌شود تا نقطهٔ کم‌اطمینان رسم نشود.

## ۸. پایگاه داده (فاز ۱–۳)

مهاجرت **v5، فقط-افزایشی**:

```sql
ALTER TABLE analysis_runs ADD COLUMN view TEXT;           -- NULL برای ردیف‌های قدیمی
CREATE TABLE IF NOT EXISTS multiview_sessions (
    session_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
    lab_version TEXT NOT NULL, summary_json TEXT, coverage_json TEXT);
CREATE TABLE IF NOT EXISTS multiview_views (
    session_id TEXT NOT NULL REFERENCES multiview_sessions(session_id) ON DELETE CASCADE,
    view TEXT NOT NULL, state TEXT NOT NULL, quality_status TEXT,
    run_id TEXT REFERENCES analysis_runs(run_id), messages_json TEXT,
    PRIMARY KEY (session_id, view));
CREATE TABLE IF NOT EXISTS multiview_metrics (
    session_id TEXT NOT NULL, metric_id TEXT NOT NULL, status TEXT NOT NULL,
    value REAL, unit TEXT, source_views_json TEXT, reason TEXT,
    PRIMARY KEY (session_id, metric_id));
```

قواعد: هیچ ستونی حذف نمی‌شود؛ ردیف‌های v4 با `view = NULL` معتبر می‌مانند؛ تصویر
ذخیره نمی‌شود (همان قاعدهٔ فعلی)؛ مهاجرت با تست رفت‌وبرگشت v4→v5.

## ۹. PDF (فاز ۴)

مسیر اصلی: قالب چاپ مرورگر (که امروز هم استفاده می‌شود) با:
1 خلاصه، 2 وضعیت سه تصویر، 3 تصاویر و نقاط معتبر، 4 شاخص‌های ارزیابی‌شده،
5 ارزیابی‌نشده‌ها، 6 محدودیت علمی، 7 پیشنهاد اصلاح تصاویر، 8 تاریخ/ساعت خوانا،
9 RTL درست.

نقاط کم‌اعتماد/تخمینی در اسکلت چاپ **رسم نمی‌شوند** (فقط نقاط مشاهده‌شده سبز).
مشکل تاریخ/ساعت در RTL (به‌هم‌ریختگی ارقام و ترتیب) در همان فاز با قالب صریح
`YYYY-MM-DD HH:MM` در یک `<bdi dir="ltr">` حل می‌شود و با اسکرین‌شات بررسی می‌شود.
تولید PDF سمت سرور فقط اگر خروجی فارسی‌اش قابل دفاع بود اضافه می‌شود؛ در غیر این صورت
همان چاپ مرورگر مسیر رسمی می‌ماند و این محدودیت مکتوب می‌شود.

## ۱۰. تست‌های هر فاز

| فاز | تست‌های الزامی |
| --- | --- |
| ۱ | مدل داده و کاتالوگ؛ عدم تغییر خروجی تک‌تصویری (snapshot)؛ مهاجرت v4→v5 |
| ۲ | سه نمای سالم · فقط جلو · پهلو نامناسب · پشت ناقص · بدن کوچک · پا بیرون کادر · نور کم · نقاط کم‌اعتماد · جایگزینی یک تصویر · عدم محاسبه بدون نقاط لازم |
| ۳ | حفظ دو نمای سالم هنگام خرابی سوم · عدم میانگین‌گیری · ثبت تعارض · K01–K06 همیشه `NOT_EVALUABLE` |
| ۴ | Ollama خاموش · مدل ناموجود · تولید PDF فارسی · نبود شناسهٔ فنی در HTML · Summary Card از داده |
| ۵ | مرور کامل مستندات و گزارش تست نهایی |

## ۱۱. خارج از محدوده (تأیید مجدد بند ۱۴ مأموریت)

Video Engine، تحلیل فریم‌به‌فریم، تشخیص تکرار حرکت، سرعت/شتاب، آموزش مدل، Qwen بزرگ‌تر،
مدل پزشکی، برنامهٔ تمرینی خودکار، Sports Agent — هیچ‌کدام در این طرح جای ندارند و
هیچ ماژول P0/P1 به Lab وابسته نمی‌شود (گیت جداسازی دست‌نخورده).
