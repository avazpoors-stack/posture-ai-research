# اتصال مربی به اپ «بدنه» — بستهٔ نصب

- **تاریخ:** ۲۰۲۶-۱۲-۱۳
- **وضعیت:** سرور آماده و تست‌شده در این ریپو؛ فایل‌های فلاتر مرجع‌اند و باید در چک‌اوت اپ با `flutter analyze` تأیید شوند.
- **تصمیم‌های ثبت‌شده:** اجرا داخل کد خودِ نرم‌افزار (سرور FastAPI خود بدنه، نه سرویس جدا)؛ پاسچر با سه عکس و پاسخ تقریبی با یک عکس؛ ورود از کارت خانه + تب برنامه.

---

## ۱. چه چیزی در این پوشه است

```
integrations/badane/
├── README_FA.md                      ← همین راهنما
└── flutter/lib/
    ├── core/services/coach_service.dart
    └── features/ai/ai_screen.dart
```

موتور و روتر در `src/posture_ai/coach/` هستند: `badane.py` (تبدیل خروجی) و `api.py` (روتر FastAPI).
اسکریپت کپی: `tools/vendor_coach_for_badane.py` در ریشهٔ ریپو.

---

## ۲. نصب سمت سرور (۲ دقیقه)

```bash
python tools/vendor_coach_for_badane.py --app /path/to/Badane-app
```

این کار:

1. `server/posture_ai/` را می‌سازد (۱۳ فایل، فقط stdlib + پکیج مربی)؛
2. `server/app/coach_routes.py` را با وابستگی احراز هویت خود اپ می‌سازد؛
3. یک برنامهٔ آزمایشی می‌سازد تا مطمئن شود موتور سالم است.

سپس در `server/app/main.py` دو خط اضافه کن:

```python
from . import coach_routes
...
app.include_router(coach_routes.router, prefix="/api/v1")
```

`coach_routes.py` از `get_current_user` خود اپ استفاده می‌کند؛ برنامه فقط برای کاربر واردشده ساخته می‌شود (کاربر مهمان برنامه‌های ثابت را دارد).

### مسیرها

| متد | مسیر | توضیح |
|---|---|---|
| GET | `/api/v1/coach/options` | برچسب‌های فارسی فرم؛ عمومی و قابل کش |
| POST | `/api/v1/coach/program` | ساخت برنامه؛ `format`: `badane` (پیش‌فرض) یا `raw` |

نمونه:

```bash
curl -s -X POST http://127.0.0.1:8000/api/v1/coach/program \
  -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"profile":{"goal":"hypertrophy","experience":"beginner","days_per_week":3,
       "session_minutes":60,"equipment":"dumbbells","age_band":"adult_18_39",
       "red_flags":[],"medical_clearance":false,"include_posture_emphasis":true}}'
```

پاسخ ۲۰۰ با `status: "ready"` و `program` در شمای `WorkoutProgram`، یا `status: "withheld_for_safety"` و `sessions: []` به‌همراه دلیل فارسی. خطای ورودی: `422` با `detail.message_fa`.

> نکته: `detail` یک آبجکت است (`{"code","message_fa"}`). برای اینکه پیام فارسی در اپ دیده شود، patch کوچک بخش ۵ را اعمال کن.

---

## ۳. فلاتر — سرویس

فایل `flutter/lib/core/services/coach_service.dart` را به همان مسیر در اپ کپی کن.

در `app/lib/core/services/app_services.dart`:

```dart
// ۱) ایمپورت
import 'coach_service.dart';

// ۲) فیلد سازنده و کلاس
required this.coach,
...
final CoachService coach;

// ۳) در _build
final services = AppServices(
  ...
  coach: CoachService(api: remote, store: store),
);

// ۴) در ensureLoaded — برنامهٔ ذخیره‌شده بعد از بارگذاری محتوا
await content.load();
final cached = await coach.loadCached();
if (cached?.program != null) {
  content.attachUserPrograms([cached!.program!]);
}
```

در `app/lib/core/services/content_repository.dart`:

```dart
/// برنامهٔ تولیدشدهٔ کاربر را کنار برنامه‌های ثابت نشان می‌دهد.
void attachUserPrograms(List<WorkoutProgram> extra) {
  for (final program in extra) {
    programs.removeWhere((item) => item.id == program.id);
    programs.add(program);
  }
}
```

---

## ۴. فلاتر — مدل (نمایش بازهٔ تکرار و واحد)

در `app/lib/core/models/models.dart`، `SessionExercise` را کامل با این نسخه جایگزین کن:

```dart
class SessionExercise {
  const SessionExercise({
    required this.exerciseId,
    required this.sets,
    required this.reps,
    required this.restSec,
    this.repsLabel = '',
    this.unitFa = '',
    this.nameFa = '',
    this.noteFa = '',
  });

  factory SessionExercise.fromJson(Map<String, dynamic> json) =>
      SessionExercise(
        exerciseId: json['exerciseId'] as String,
        sets: json['sets'] as int,
        reps: json['reps'] as int,
        restSec: json['restSec'] as int? ?? 60,
        repsLabel: json['repsLabel'] as String? ?? '',
        unitFa: json['unitFa'] as String? ?? '',
        nameFa: json['nameFa'] as String? ?? '',
        noteFa: json['noteFa'] as String? ?? '',
      );

  final String exerciseId;
  final int sets;
  final int reps;
  final int restSec;

  /// بازهٔ اصلی مربی، مثل «۸–۱۲»؛ خالی یعنی فقط [reps] را نشان بده.
  final String repsLabel;

  /// «ثانیه» یا «متر» برای حرکات زمان‌دار/مسافتی؛ خالی برای تکرار.
  final String unitFa;

  /// نام حرکت داخل خود برنامه؛ اگر کاتالوگ اپ هنوز آن شناسه را ندارد.
  final String nameFa;
  final String noteFa;
}
```

سپس در `today_workout_screen.dart` هرجا `se.reps` نمایش داده می‌شود:

```dart
final repsText = se.repsLabel.isEmpty ? '${se.reps}' : se.repsLabel;
Text('$repsText${se.unitFa.isEmpty ? '' : ' ${se.unitFa}'}');
```

---

## ۵. فلاتر — خطای فارسی

در `remote_api.dart`، داخل `_extractDetail` و **قبل از** بررسی لیست اضافه کن:

```dart
if (detail is Map && detail['message_fa'] is String) {
  final msg = (detail['message_fa'] as String).trim();
  if (msg.isNotEmpty) return msg;
}
```

---

## ۶. فلاتر — صفحه

فایل `flutter/lib/features/ai/ai_screen.dart` را روی همان مسیر در اپ کپی کن. صفحه شامل:

- فرم: هدف، سطح، تجهیزات، بازهٔ سنی، روز در هفته، مدت جلسه؛
- چک‌لیست ایمنی (۷ پرچم) + رضایت‌نامهٔ «ابزار پزشکی نیست»؛
- حالت withheld: فقط دلیل و راهنمای اقدام؛
- حالت آماده: جلسات، نام حرکت، `sets × repsLabel`، استراحت، «فعال کن».

ورودی در `home_screen.dart` (کارت خانه) — جای مناسب بالای «برنامهٔ امروز»:

```dart
Card(
  child: ListTile(
    leading: const Icon(Icons.auto_awesome_outlined),
    title: const Text('مربی هوشمند'),
    subtitle: const Text('برنامهٔ تمرینی بر اساس هدف، تجهیزات و زمانت'),
    trailing: const Icon(Icons.chevron_left),
    onTap: () => Navigator.of(context).push(
      MaterialPageRoute(builder: (_) => const AiScreen()),
    ),
  ),
)
```

و لینک «ساخت برنامهٔ هوشمند» در `program_screen.dart` بالای لیست برنامه‌ها.

---

## ۷. کاتالوگ حرکات (اختیاری ولی توصیه‌شده)

برنامهٔ تولیدی از ۱۱۶ حرکت مربی استفاده می‌کند؛ اپ الان ۲۸ حرکت دارد. کاتالوگ ادغام‌شده را بگیر و در اپ بگذار:

```bash
python tools/export_badane_content.py \
  --profile examples/coach_profile.example.json \
  --out ~/badane-export \
  --merge-exercises /path/to/Badane-app/app/assets/content/exercises.json

cp ~/badane-export/exercises.json /path/to/Badane-app/app/assets/content/exercises.json
```

نتیجه: ۱۴۰ حرکت؛ ۲۸ حرکت قدیمی و برنامه‌های ثابت دست‌نخورده می‌مانند. تا زمانی که این کار انجام نشده، صفحهٔ مربی نام حرکت را از خودِ پاسخ سرور (`nameFa`) نشان می‌دهد و به کاتالوگ نیاز ندارد.

---

## ۸. تست

```bash
# سرور
pytest tests/test_coach_api.py tests/test_coach_badane.py -q

# اپ (بعد از کپی فایل‌ها)
cd /path/to/Badane-app/app
flutter analyze
flutter test
```

حداقل سه تست فلاتر پیشنهاد می‌شود:

1. `CoachService._parse` برای پاسخ `ready` و `withheld` (بدون شبکه، با `OfflineRemoteApi` یا fake)؛
2. ذخیره و بازخوانی `loadCached` و پاک‌شدن کش پس از withheld؛
3. ویجت: دکمهٔ «ساخت برنامه» تا وقتی رضایت تیک نخورده غیرفعال است.

---

## ۹. پاسچر (فاز بعد — سه عکس، یک عکس تقریبی)

قرارداد پیشنهادی:

```
POST /api/v1/posture/reports   (multipart: front, back, side — هر کدام اختیاری)
→ { report_id, views: [...], measurements: [{id, status, value?, unit, reason?}], limitations_fa }
```

- با سه عکس: هر شاخص از نمای خودش؛ تعارض بین نماها → `conflicting_evidence`؛
- با یک عکس: فقط شاخص‌های همان نما؛ بقیه `not_assessable` با دلیل — همان «پاسخ تقریبی»؛
- کیفیت پایین/نبود نقطهٔ بدن → `not_assessable`، نه صفر؛
- عکس ذخیره نمی‌شود؛ پردازش در حافظه و حذف فوری؛ رضایت صریح در اپ.

گزارش به `POST /coach/program` به‌صورت `posture` پاس داده می‌شود (همان شکل بالا).

---

## ۱۰. چه چیزی این‌جا کامپایل نشده

این محیط Flutter/Dart SDK ندارد؛ فایل‌های `flutter/` مرجع‌اند. پیش از merge:

```bash
flutter analyze && flutter test
```

اگر خطای API داشت، نسخهٔ SDK اپ را بگو تا تطبیق بدهم. سرور اما در همین ریپو با ۱۱ تست HTTP و ۸ تست تبدیل اجرا شده است.
