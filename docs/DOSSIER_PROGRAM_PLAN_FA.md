# نقشهٔ اجرایی: یک مسیر واحد از عکس تا برنامهٔ ورزشی

- **تاریخ:** ۲۰۲۶-۱۲-۱۹ · **شاخه:** `arena/641e9882-posture-ai-research` · **پایه:** `main = 4410d2d`
- **درخواست:** «مسیر بادی پاسچر یکی بشه: عکس رو بگیره، محدود به تعداد نباشه — با هر تعداد عکس، ولی بهتر — و بعد مستقیم اطلاعات پرونده بشه و ذخیره بشه در حافظه، قسمت برنامهٔ ورزشی دادن.»
- **نسخه:** v2 — **تأییدشده** در ۲۰۲۶-۱۲-۱۹ (چهار تصمیم باز قفل شد؛ بخش ۱۵).
- **این سند:** پلن کامل اجراست، نه پیاده‌سازی. هر فاز معیار پذیرش و تست مشخص دارد.

---

## ۱. هدف در یک جمله

**یک دکمه، یک مسیر:** عکس‌ها → تحلیل خودکار هر عکس → پروندهٔ واحد شخص → ذخیرهٔ دائمی در حافظه → برنامهٔ ورزشی ساخته‌شده از همان پرونده؛ بدون پرش بین صفحه‌ها، بدون ورود دوبارهٔ داده، و بدون عدد جعلی.

### معیار موفقیت (قابل سنجش)

| # | معیار | سنجش |
|---|---|---|
| ۱ | هر تعداد عکس، حتی ۱ عکس | یک جلسه با ۱ تا ۱۲ عکس کار کند؛ هر نما صفر تا ۴ عکس داشته باشد |
| ۲ | هیچ عکسی گم نشود و هیچ عکسی دوبار تحلیل نشود | sha256 هر تصویر یکتا؛ آپلود تکراری هشدار می‌دهد، نه ردیف تازه |
| ۳ | پرونده کامل و قابل بازیابی | بستن و بازکردن اپ ⇒ همان پرونده با همان اعداد و همان تاریخ‌ها |
| ۴ | برنامه از پرونده، نه از فرم تازه | تغییر یک فیلد پرونده ⇒ برنامهٔ بازتولیدشده تغییر کند؛ بدون فرم جدید |
| ۵ | تکرارپذیری | همان پرونده ⇒ همان `program_id` و همان برنامه (seed قطعی) |
| ۶ | ایمنی و حریم | هیچ بایت تصویری در دیتابیس؛ حذف پرونده ⇒ حذف همهٔ ردیف‌های وابسته؛ پرچم قرمز ⇒ برنامه صادر نمی‌شود و ارجاع می‌آید |
| ۷ | گیت‌ها سبز | `pytest` + سه گیت `terminology`/`p0`/`lab_isolation` |

---

## ۲. وضعیت امروز (نقطهٔ شروع واقعی)

| جزء | امروز | برای این پلن چه می‌شود |
|---|---|---|
| تحلیل تک‌عکس | `lab/assessment_engine.py` + `lab/web_ui.py` | دست‌نخورده می‌ماند؛ موتور مشترک هر عکس |
| تحلیل چندنما | `lab/multiview/` با **دقیقاً ۳ نما** (`front`/`side`/`back`) و `MultiViewSessionStore` | جای خود را به «جلسهٔ N عکسی» می‌دهد؛ موتور `analyze_view` همان می‌ماند |
| تخصیص نما | اجباری توسط کاربر (`--front/--side/--back`) | **خودکار + اصلاح دستی** |
| ذخیره‌سازی | `lab/database` با `SCHEMA_VERSION = "6"`؛ جدول‌های `analysis_runs`, `multiview_sessions/views/metrics` | نسخهٔ ۷: `people`, `dossiers`, `dossier_captures`, `program_runs` |
| پرونده | **وجود ندارد** (نسخهٔ قبلی `coach/dossier.py` در تاریخچه) | `lab/dossier.py` با قرارداد نسخه‌دار |
| برنامهٔ ورزشی | **از شاخه حذف شد** (بازگردانی‌پذیر از `4e8956c`) | `lab/program/` بازگردانده و به پرونده وصل می‌شود |
| رابط وب | دو تب جدا: «ارزیابی سه‌نمایی» و «تحلیل تک‌عکس» | یک جادوگر خطی با چهار گام |
| گیت ایزولاسیون | فقط `lab` زیر `src/posture_ai` مجاز است | حفظ می‌شود؛ کد برنامه هم داخل `lab` می‌آید |

### چه چیزی از تاریخچهٔ گیت بازگردانده می‌شود (نه از صفر)

در کامیت `4e8956c` این ماژول‌ها هستند و مستقیم قابل استفاده‌اند:

```text
src/posture_ai/coach/generator.py     → build_program(profile, posture) قطعی با seed
src/posture_ai/coach/policy.py        → باندهای پاسچر، پرچم‌های قرمز، سقف شدت
src/posture_ai/coach/contracts.py     → AthleteProfile, PostureSnapshot, Program, ProgramDay
src/posture_ai/coach/lab_bridge.py    → snapshot_from_lab_report(report)
src/posture_ai/coach/dossier.py       → Anthropometrics, LabSummary, NutritionNotes, ChildScreening, TalentProfile
src/posture_ai/coach/library.py       → کتابخانهٔ حرکات + تجهیزات
src/posture_ai/coach/safety.py        → نگه‌داشتن برنامه وقتی ایمنی اجازه نمی‌دهد
src/posture_ai/coach/report.py        → رندر Markdown فارسی برنامه
src/posture_ai/coach/llm/             → روایت اختیاری با گاردریل (بدون عدد)

بازگردانی: git show 4e8956c:src/posture_ai/coach/generator.py > ...
```

بازگردانی **انتخابی** است: فقط موتور برنامه و کتابخانه و ایمنی؛ نه `coach/api.py`، نه `coach/badane.py`، نه `coach/models_api.py` (آن‌ها برای اپ حذف‌شده بودند).

---

## ۳. جریان محصول (خطی، چهار گام)

```text
┌─────────────┐   ┌──────────────┐   ┌───────────────┐   ┌────────────────┐
│ ۱. عکس‌ها   │ → │ ۲. تحلیل هر  │ → │ ۳. پرونده     │ → │ ۴. برنامهٔ     │
│ هر تعداد    │   │    عکس مستقل │   │ + ذخیره حافظه │   │   ورزشی        │
└─────────────┘   └──────────────┘   └───────────────┘   └────────────────┘
   drag & drop      MediaPipe/هندسه      بازبینی و ویرایش      قاعده‌محور + اختیاری LLM
   + برچسب نما      + کیفیت + سیلوئت     + کد شخص (ناشناس)      + ایمنی/ارجاع/PDF
```

- **گام ۱:** کاربر هر تعداد عکس می‌اندازد. نما خودکار حدس زده می‌شود، رنگ برچسب می‌دهد و با یک کلیک اصلاح می‌شود. عکس تکراری و عکس بی‌کیفیت همان‌جا علامت می‌خورد.
- **گام ۲:** هر عکس جدا تحلیل می‌شود؛ نوار پیشرفت هر عکس با وضعیت (`ok`/`degraded`/`blocked`). هیچ تصویری در دیتابیس نوشته نمی‌شود.
- **گام ۳:** پرونده ساخته می‌شود: بخش بدن/سابقه، بخش پاسچر (شاخص‌های هر نما با وضعیت)، بخش ایمنی، هدف و امکانات. با «ذخیره» یک ردیف در حافظه ساخته می‌شود و `dossier_id` برمی‌گردد.
- **گام ۴:** برنامه از همان پرونده ساخته و ذخیره می‌شود؛ با پرچم قرمز، برنامه صادر نمی‌شود و پیام ارجاع می‌آید.

---

## ۴. تصمیم‌های معماری (پیشنهاد + دلیل)

| # | موضوع | تصمیم پیشنهادی | دلیل |
|---|---|---|---|
| ۱ | محل کد | `lab/dossier.py`، `lab/capture_set.py`، `lab/program/` (داخل بستهٔ `lab`) | گیت ایزولاسیون «تنها یک بسته» را تضمین می‌کند؛ بازگرداندن `posture_ai.coach` یعنی شلوغی دوباره |
| ۲ | سقف تعداد عکس | **بدون سقف سخت**؛ سقف نرم **۱۲ عکس در جلسه** و **۴ عکس در هر نما** (تأییدشده) با هشدار «زمان تحلیل» | «محدود نباشه» خواستهٔ صریح است؛ سقف نرم جلوی انتظار بی‌پایان را می‌گیرد و روی لپ‌تاپ معمولی زیر ۳۰ ثانیه می‌ماند |
| ۳ | تخصیص نما | خودکار با `view_likelihood` موجود در `geometry_engine.py` (`front_like` / `possibly_side_or_rotated` / `partially_rotated` / `not_determinable`) + قاعدهٔ تازهٔ `back_like` در فاز ۱ + اصلاح دستی همیشه | کاربر نباید برای هر عکس منو باز کند؛ ولی حدس اشتباه باید قابل اصلاح باشد. امروز پشت به‌طور خودکار تشخیص داده نمی‌شود و این قاعده باید اضافه و تست شود |
| ۴ | چند عکس در یک نما | همه نگه داشته می‌شوند؛ **یک نماینده** با بالاترین `stage_quality` وارد شاخص‌ها می‌شود، بقیه به‌عنوان «تکرار» با پراکندگی گزارش می‌شوند | قاعدهٔ «میانگین بین نماها ممنوع» دست‌نخورده می‌ماند؛ تکرار دیدنی می‌شود |
| ۵ | پرونده | `Dossier` نسخه‌دار (v1) با شش بخش؛ JSON کامل + sha256 محتوا | ذخیره، مقایسه و مهاجرت نسخه‌ها بدون شکستن دادهٔ قبلی |
| ۶ | حافظه | همان SQLite فعلی + `SCHEMA_VERSION = "7"`؛ مسیر پیش‌فرض `data/lab/lab.sqlite` | زیرساخت و مهاجرت‌ها از قبل وجود دارد؛ بدون سرویس تازه |
| ۷ | هویت شخص | `person_key` همیشه هست (کلید اتصال دو جلسهٔ یک نفر)؛ **نام نمایشی اختیاری مجاز است** (تأییدشده) و فقط در حافظهٔ محلی می‌ماند؛ در گزارش/PDF به‌صورت پیش‌فرض مخفی و با کد جایگزین می‌شود | کاربر خواسته بتواند نام بگذارد؛ حریم خصوصی با «محلی‌بودن + پیش‌فرض مخفی در خروجی» حفظ می‌شود |
| ۸ | موتور برنامه | **بازگردانی قطعی** `generator.py` با seed از sha256 پرونده | خروجی تکرارپذیر، تست‌شده، بدون بازنویسی پرخطر |
| ۹ | مدل زبانی | اختیاری، فقط روایت؛ هیچ عددی از LLM وارد برنامه نمی‌شود | همان گاردریل نسخهٔ قبلی؛ پیش‌فرض خاموش |
| ۱۰ | سازگاری | endpointهای فعلی (`/api/analyze`, `/api/multiview/*`) می‌مانند | تست‌ها و مصرف‌کننده‌های موجود نشکنند |

---

## ۵. مدل داده

### ۵.۱ جلسهٔ عکس (`CaptureSet`) — «هر تعداد»

```text
CaptureSet
  set_id            str        # cs_xxxx
  created_at        ISO-8601
  captures[]        CaptureEntry
  policy            {soft_cap: 24, per_view_cap: 8}

CaptureEntry
  capture_id        str
  sha256            str        # یکتایی و حذف تکراری
  view              front | side | back | unknown
  view_source       auto | manual
  view_confidence   float | None
  state             queued | analyzing | accepted | needs_retake | failed
  quality_status    pass | warn | fail
  run_id            str | None   # ردیف analysis_runs وقتی تحلیل شد
  stage_quality     {stage: score}
  is_representative bool         # فقط یکی در هر نما
  messages_fa[]     str
```

قاعده‌ها:
- `sha256` تکراری ⇒ `duplicate_of` ثبت می‌شود و تحلیل دوباره اجرا نمی‌شود.
- هر نما: همه ذخیره می‌شوند، یک نماینده انتخاب می‌شود.
- نمای «نامعلوم» وارد شاخص‌ها نمی‌شود ولی عکس و کیفیتش در پرونده می‌ماند.

### ۵.۲ پرونده (`Dossier` v1) — شش بخش

```text
Dossier
  dossier_id, schema_version="1", created_at, updated_at
  person        { person_key, name?, age_band, height_cm?, weight_kg?, sex_reported? }
  captures      CaptureSet (خلاصه: شمار عکس، نماها، کیفیت، نمایندگان)
  posture       { source: single|multiview|mixed, metrics[]: {id, name_fa, status, value?, unit?, view, reason_fa}, quality, coverage, dispersion_fa[] }
  safety        { red_flags[], medical_clearance, notes_fa[] }
  goals         { goal, experience, days_per_week, session_minutes, equipment, include_posture_emphasis }
  context       { sports[], talent_interests[], nutrition{brief}, lab_reported[] , child_screening[] }
```

قاعده‌های سخت (از قرارداد علمی موجود):
1. `status ≠ valid` ⇒ `value` خالی می‌ماند؛ هرگز صفر.
2. هیچ شاخصی از یک نما به نمای دیگر کپی نمی‌شود.
3. «یافتهٔ پزشکی» فقط `reported` (خودِ کاربر/پزشک) است، نه استنباط اپ.
4. `sha256` پرونده = هش JSON متعارف ⇒ برای seed برنامه و تشخیص تغییر.

### ۵.۳ حافظه (SQLite v7، افزایشی)

```sql
CREATE TABLE people (
  person_key TEXT PRIMARY KEY, name TEXT, created_at TEXT NOT NULL, notes TEXT
);
CREATE TABLE dossiers (
  dossier_id TEXT PRIMARY KEY, person_key TEXT REFERENCES people(person_key),
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  schema_version TEXT NOT NULL, content_json TEXT NOT NULL, content_sha256 TEXT NOT NULL
);
CREATE TABLE dossier_captures (
  dossier_id TEXT NOT NULL REFERENCES dossiers(dossier_id) ON DELETE CASCADE,
  capture_id TEXT NOT NULL, view TEXT NOT NULL, view_source TEXT,
  run_id TEXT REFERENCES analysis_runs(run_id),
  state TEXT, quality_status TEXT, is_representative INTEGER NOT NULL DEFAULT 0,
  sha256 TEXT NOT NULL, PRIMARY KEY (dossier_id, capture_id)
);
CREATE TABLE program_runs (
  program_id TEXT PRIMARY KEY, dossier_id TEXT NOT NULL REFERENCES dossiers(dossier_id) ON DELETE CASCADE,
  created_at TEXT NOT NULL, seed INTEGER NOT NULL, status TEXT NOT NULL,
  inputs_sha256 TEXT NOT NULL, program_json TEXT NOT NULL,
  narrative_json TEXT, llm_model TEXT
);
-- v5/v6 دست‌نخورده؛ فقط یک ستون اختیاری:
ALTER TABLE multiview_sessions ADD COLUMN dossier_id TEXT;
```

- مهاجرت: `migrate()` نسخهٔ ۶ را به ۷ می‌برد؛ دیتابیس‌های قدیمی بدون از دست رفتن داده باز می‌شوند.
- حذف پرونده: `DELETE` آبشاری روی `dossier_captures`/`program_runs`؛ **تصویر هیچ‌جا نبوده** که حذف شود.
- نگهداشت: پرونده تا حذف دستی می‌ماند؛ `analysis_runs` طبق سیاست فعلی.

---

## ۶. تغییر فایل‌ها (نگاشت دقیق)

### فایل تازه

| مسیر | کار |
|---|---|
| `src/posture_ai/lab/capture_set.py` | جلسهٔ N عکسی، تخصیص نما، حذف تکراری، انتخاب نماینده |
| `src/posture_ai/lab/dossier.py` | قرارداد `Dossier` v1 + ساخت از `CaptureSet` و گزارش چندنما + اعتبارسنجی |
| `src/posture_ai/lab/program/__init__.py` | `build_program_from_dossier(dossier)` |
| `src/posture_ai/lab/program/contracts.py` | بازگردانی `AthleteProfile`/`PostureSnapshot`/`Program` (بدون بخش‌های اپ) |
| `src/posture_ai/lab/program/generator.py` | بازگردانی `generator.py`، ورودی از پرونده |
| `src/posture_ai/lab/program/policy.py` | باندها، پرچم قرمز، سقف‌ها |
| `src/posture_ai/lab/program/library.py` | کتابخانهٔ حرکات |
| `src/posture_ai/lab/program/safety.py` | نگه‌داشتن/ارجاع |
| `src/posture_ai/lab/program/report.py` | Markdown/HTML فارسی برنامه |
| `configs/lab_capture_policy.json` | سقف نرم (۱۲/۴)، آستانهٔ نمای خودکار، سیاست نماینده |
| `src/posture_ai/lab/program/narrative.py` | روایت LLM — **به نسخهٔ بعد موکول شد** (تصمیم ۳) |
| `tests/test_capture_set_n_photos.py` | ۱..۱۲ عکس، تکرار، نمای نامعلوم، سقف نرم |
| `tests/test_view_assignment.py` | نگاشت `view_likelihood` + قاعدهٔ `back_like` + مقدم بودن اصلاح دستی |
| `tests/test_dossier_contract.py` | ساخت/سریالایز/هش/اعتبارسنجی/نسخه |
| `tests/test_program_from_dossier.py` | قطعیت، پرچم قرمز، ارجاع، عدم ورود عدد LLM |
| `tests/test_dossier_storage.py` | v6→v7، ذخیره/بازخوانی، آبشار حذف، بدون بایت تصویر |
| `tests/test_one_path_pipeline.py` | مسیر کامل UI→API: عکس‌ها → پرونده → ذخیره → برنامه |
| `docs/DOSSIER_AND_PROGRAM_FA.md` | مستند کاربر: چهار گام، محدودیت‌ها، حریم |

### فایل تغییرکرده

| مسیر | تغییر |
|---|---|
| `src/posture_ai/lab/multiview/session.py` | `replace_view` می‌ماند؛ `CaptureSet` روی آن سوار می‌شود (بدون شکستن تست‌ها) |
| `src/posture_ai/lab/multiview/aggregator.py` | خروجی `aggregate()` همان می‌ماند؛ فقط ورودی «نماینده‌های هر نما» می‌شود |
| `src/posture_ai/lab/database/schema.sql` + `migrations.py` | v7 + مهاجرت افزایشی |
| `src/posture_ai/lab/database/repository.py` | `save_dossier`, `get_dossier`, `list_dossiers`, `delete_dossier`, `save_program`, `get_program` |
| `src/posture_ai/lab/api.py` | چهار endpoint تازه (پایین)، بدون تغییر مسیرهای فعلی |
| `src/posture_ai/lab/web_ui.py` | جادوگر چهارگامی جای دو تب؛ تب‌های فعلی در حالت «پیشرفته» می‌مانند |
| `tools/run_pipeline.py` | CLI تازه: `--photos a.jpg b.jpg … --goal … --out DIR` |
| `tools/check_lab_isolation.py` | فهرست ماژول/تست الزامی به‌روزرسانی (کد برنامه داخل `lab`) |
| `README.md`, `docs/INDEX_FA.md`, `CHANGELOG.md` | مسیر واحد، دستورها، تغییرات |

---

## ۷. API (افزایشی)

| متد | مسیر | ورودی | خروجی |
|---|---|---|---|
| POST | `/api/capture/set` | `{policy?}` | `{set_id}` |
| POST | `/api/capture/add` | `{set_id, image_base64, view?}` | `{capture_id, view, view_confidence, quality_status, duplicate_of?}` |
| POST | `/api/capture/analyze` | `{set_id}` | `{results[], representative{view: capture_id}, progress}` |
| GET | `/api/dossier/{dossier_id}` | — | پرونده کامل |
| POST | `/api/dossier` | بدنهٔ پرونده (بدون عکس) | `{dossier_id, content_sha256}` |
| POST | `/api/dossier/{dossier_id}/program` | `{use_model?: false}` | `{program_id, program, markdown, status}` |
| DELETE | `/api/dossier/{dossier_id}` | — | `{deleted: true}` |

قاعده‌های خطا مثل امروز: `400` ورودی نامعتبر، `413` حجم، `404` یافت‌نشد؛ هیچ استک‌تریسی در پاسخ.

---

## ۸. رابط کاربری (جادوگر خطی، RTL)

| گام | محتوا | دکمه |
|---|---|---|
| ۱ | کادر کشیدن فایل + «افزودن عکس» بدون محدودیت؛ برچسب نما با رنگ؛ اصلاح با کلیک؛ هشدار تکرار؛ شمارنده | «تحلیل کن» |
| ۲ | کارت هر عکس: بندانگشتی، کیفیت، وضعیت مرحله، دلیل فارسی؛ نماینده با نشان ✦ | «ساخت پرونده» |
| ۳ | فرم پرونده: کد شخص، سن (بازه)، قد/وزن اختیاری، هدف، سابقه، روز/دقیقه، تجهیزات، پرچم‌های ایمنی، یادداشت‌ها؛ جدول شاخص‌های هر نما | «ذخیرهٔ پرونده» |
| ۴ | برنامه: روزها، حجم، پیشرفت، ایمنی، بخش پاسچر (از پرونده)، ارجاع در صورت پرچم؛ چاپ/PDF | «ذخیرهٔ برنامه» + «پروندهٔ جدید» |

دسترس‌پذیری: هیچ عددی بدون واحد و منبع؛ هر شاخص ارزیابی‌نشده با دلیل فارسی؛ دکمهٔ «حذف پرونده» در گام ۳ و ۴ با تأیید دو مرحله‌ای.

---

## ۹. الگوریتم‌ها (قواعد صریح)

**۹.۱ تخصیص نما**
```
guess = view_likelihood(landmarks)   # front_like | possibly_side_or_rotated | partially_rotated | not_determinable
map:  front_like                → front
      possibly_side_or_rotated  → side
      partially_rotated         → unknown (اصلاح دستی)
      not_determinable          → unknown
back_like (قاعدهٔ تازهٔ فاز ۱): گوش‌ها و بینی دیده نمی‌شوند، ولی شانه/لگن هر دو طرف
      با تقارن افقی دیده می‌شوند → back   (تست جدا: tests/test_view_assignment.py)
```
اصلاح دستی همیشه بر حدس خودکار مقدم است و `view_source = manual`.

**۹.۲ حذف تکراری و سقف**
```
key = sha256(bytes)  → اگر در جلسه هست: duplicate_of (بدون تحلیل)
اگر شمار عکس همان نما == 8: هشدار «نمای X پر شد؛ عکس بیشتری تحلیل نمی‌شود»
اگر کل عکس‌ها == 24: هشدار سقف نرم (قابل تنظیم در policy)
```

**۹.۳ انتخاب نماینده**
```
rank(عکس) = ( quality.status == pass،  ترتیب confidence (high>medium>low) از stages،
              میانگین scoreهای موجود در stages،  sharpness )
representative(view) = بالاترین rank بین عکس‌های accepted همان نما
اگر هیچ accepted نبود: representative = None  ⇒ آن نما در پرونده «ارزیابی‌نشدنی» ثبت می‌شود
dispersion_fa = اختلاف شاخص‌های تکرارها اگر ≥۲ عکس accepted بود (فقط گزارش، نه میانگین)
```

**۹.۴ ساخت پرونده**
```
posture = aggregate(representative reports)      # بدون میانگین بین نماها
content_sha256 = sha256(canonical_json(dossier بدون timestamps)
```

**۹.۵ ساخت برنامه**
```
seed = int(content_sha256[:8], 16)
program = build_program(profile_from(dossier.goals), snapshot_from(dossier.posture), seed=seed)
if dossier.safety.red_flags: status = WITHHELD_FOR_SAFETY  (فهرست تمرین خالی + ارجاع)
```
سقف شدت، انتخاب حرکات، حجم هفتگی و پیشرفت از `policy.py` بازگردانی‌شده می‌آید؛ هیچ عدد تازه‌ای اختراع نمی‌شود.

---

## ۱۰. حریم، ایمنی و صداقت داده

1. **هیچ بایت تصویری** در دیتابیس یا گزارش نوشته نمی‌شود؛ فقط `sha256`.
2. نام نمایشی اختیاری است و فقط در SQLite محلی می‌ماند؛ در هر خروجی گزارش/PDF به‌صورت پیش‌فرض با `person_key` جایگزین می‌شود (گزینهٔ «نمایش نام» باید صریح باشد).
3. «تشخیص» در هیچ فیلد، برچسب یا متن LLM مجاز نیست (گیت `check_terminology` + تست).
4. پرچم قرمز ⇒ برنامه صادر نمی‌شود؛ ارجاع به متخصص.
5. شاخص ارزیابی‌نشده با دلیل می‌ماند؛ پر کردن با صفر یا نقطهٔ ساختگی ممنوع (تست موجود حفظ می‌شود).
6. حذف پرونده، همهٔ ردیف‌های وابسته را می‌برد؛ گزارش حذف در `audit_events`.

---

## ۱۱. فازبندی (هر فاز مستقل قابل تحویل و تست)

### فاز ۰ — بازگردانی موتور برنامه به `lab/program/`
- کد: بازگردانی `contracts.py`، `policy.py`، `library.py`، `safety.py`، `generator.py`، `report.py` از `4e8956c`؛ حذف ارجاع به اپ/بادانه؛ ورودی از پرونده.
- تست: `tests/test_program_from_dossier.py` (قطیت، پرچم قرمز، ارجاع)، تست‌های منتقل‌شدهٔ قبلی generator/policy/safety.
- **پذیرش:** با یک پروندهٔ نمونه، دو بار اجرا ⇒ `program_id` یکسان؛ بدون پرچم قرمز برنامه ساخته می‌شود؛ با پرچم قرمز خالی + ارجاع.

### فاز ۱ — جلسهٔ N عکسی (`CaptureSet`)
- کد: `capture_set.py` + اتصال به `MultiViewSessionStore`/`analyze_view`؛ سقف نرم؛ sha256؛ تخصیص نما.
- تست: `tests/test_capture_set_n_photos.py` (۱، ۳، ۸، ۱۲ عکس؛ تکرار؛ نامعلوم؛ هر نما خالی؛ رد شدن بالای سقف نرم).
- **پذیرش:** ۱۲ عکس در یک جلسه تحلیل و خلاصه می‌شود؛ عکس تکراری تحلیل نمی‌شود؛ اصلاح دستی نما رعایت می‌شود؛ سقف نرم در `policy` قابل تغییر است.

### فاز ۲ — پرونده v1
- کد: `dossier.py` (ساخت/اعتبارسنجی/هش/نسخه) + `program` مصرف‌کنندهٔ آن.
- تست: `tests/test_dossier_contract.py` + تست یکپارچهٔ «پرونده → برنامه».
- **پذیرش:** پرونده از جلسهٔ نامتقارن (مثلاً فقط جلو و پشت) ساخته می‌شود و شاخص نمای غایب `not_assessable` است.

### فاز ۳ — حافظه (SQLite v7)
- کد: `schema.sql`، `migrations.py`، `repository.py` (CRUD پرونده و برنامه).
- تست: `tests/test_dossier_storage.py` (مهاجرت از v6، بازخوانی، آبشار، عدم وجود BLOB).
- **پذیرش:** دیتابیس v6 ساختگی باز می‌شود و به v7 می‌رود؛ پرونده ذخیره/بازخوانی/حذف می‌شود.

### فاز ۴ — API و رابط یک‌مسیره
- کد: چهار endpoint تازه + جادوگر چهارگامی؛ تب‌های فعلی در «حالت پیشرفته» باقی می‌مانند.
- تست: `tests/test_one_path_pipeline.py` + تست‌های UI موجود که نباید بشکنند.
- **پذیرش:** از صفحهٔ اصلی تا PDF برنامه بدون ترک صفحه؛ ۱ عکس هم مسیر کامل را می‌دهد.

### فاز ۵ — مستندات، گیت، انتشار
- کد: `docs/DOSSIER_AND_PROGRAM_FA.md`، به‌روزرسانی README/INDEX/CHANGELOG/ROADMAP، گیت ایزولاسیون، `tools/run_pipeline.py`.
- **پذیرش:** `pytest` + سه گیت سبز؛ CI روی ۳.۱۰–۳.۱۲؛ PR مرج.

---

## ۱۲. تست‌ها و گیت‌هایی که باید سبز بمانند

```bash
python -m pytest -q
python tools/check_terminology.py       # هیچ واژهٔ تشخیصی در کد/کانفیگ
python tools/check_p0_gate.py           # اسناد ایمنی + Feature غیرفعال
python tools/check_lab_isolation.py     # یک بسته، خودبسنده، فهرست ماژول‌های الزامی تازه
```

تست‌های ضدرگرسیون که نباید حذف شوند: `test_multiview_*`, `test_synthetic_geometry`, `test_lab_security`, `test_multiview_storage_alignment`.

---

## ۱۳. ریسک‌ها و راه‌های کاهش

| ریسک | اثر | کاهش |
|---|---|---|
| حدس نما اشتباه | شاخص از نمای غلط | آستانهٔ ۰.۶۰ + شکاف ۰.۱۵؛ حالت «نامعلوم»؛ اصلاح دستی همیشه مقدم |
| عکس‌های زیاد با MediaPipe کند شود (هر عکس حدود ۱–۲ ثانیه) | با سقف ۱۲ عکس: حدود ۱۵–۲۵ ثانیه | تحلیل ترتیبی با پیشرفت + هشدار زمان تخمینی؛ سقف نرم در `policy` قابل تنظیم |
| بازگردانی generator با وابستگی‌های پنهان به اپ | شکستن | فقط ماژول‌های فهرست‌شده؛ تست‌های خودشان بازگردانده و اجرا می‌شوند |
| پرونده بزرگ و تکراری در حافظه | دو نسخه از یک شخص | `content_sha256` یکتا برای هر پرونده؛ ذخیرهٔ دوباره = به‌روزرسانی همان `dossier_id` |
| افتادن به دام «تشخیص» در متن LLM | ادعای پزشکی | گاردریل فعلی + گیت واژگان + تست فیلد به فیلد |
| رشد دوبارهٔ بسته‌های جانبی | شلوغی | گیت ایزولاسیون: تنها `lab` مجاز است؛ هر بستهٔ تازه PR جدا و تصمیم صریح می‌خواهد |

---

## ۱۴. چیزهایی که عمداً ساخته نمی‌شوند

- ویدئو، تحلیل حرکت یا سری زمانی ویدئویی.
- میانگین‌گیری بین نماها یا «نمرهٔ کلی پاسچر».
- تشخیص، درجه‌بندی پزشکی، زاویهٔ رادیولوژیک، توصیهٔ درمان.
- ذخیرهٔ تصویر در دیتابیس یا آپلود به فضای ابری.
- استعدادیابی/رتبه‌بندی کودک؛ بخش علاقه و سابقه فقط «پیشنهاد مسیر» است.

---

## ۱۵. تصمیم‌های تأییدشده (۲۰۲۶-۱۲-۱۹)

| # | موضوع | تصمیم نهایی |
|---|---|---|
| ۱ | تخصیص نما | **خودکار + اصلاح دستی**؛ نمای نامعلوم با انتخاب کاربر |
| ۲ | هویت شخص | **کد + نام اختیاری**؛ نام فقط در حافظهٔ محلی، در خروجی‌ها پیش‌فرض مخفی |
| ۳ | دامنهٔ برنامه | **فقط قاعده‌محور**؛ روایت LLM به نسخهٔ بعد موکول شد (`program/narrative.py` در فاز ۰ ساخته نمی‌شود) |
| ۴ | سقف نرم عکس | **۱۲ در جلسه، ۴ در هر نما** (قابل تغییر در `configs/lab_capture_policy.json`) |

پیامدها در سند اعمال شده است: اعداد بخش‌های ۱، ۴، ۵، ۹، ۱۱ و ۱۳ و طرح جدول `people` (ستون `name`) و قاعدهٔ حریم بخش ۱۰.

## ۱۶. تعریف «تمام شد»

- [ ] جادوگر یک‌مسیره در UI: ۱ تا ۱۲ عکس → پرونده → ذخیره → برنامه، بدون ترک صفحه
- [ ] پرونده و برنامه در SQLite v7 ذخیره و بازخوانی می‌شوند؛ حذف پرونده آبشاری
- [ ] بازتولیدپذیری: همان پرونده ⇒ همان `program_id`
- [ ] پرچم قرمز ⇒ برنامه صادر نمی‌شود + ارجاع
- [ ] هیچ تصویری در دیتابیس/گزارش نیست؛ گیت‌ها و تست‌ها سبز
- [ ] مستندات و CHANGELOG به‌روز؛ PR مرج‌شده
