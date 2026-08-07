# مغز پروژه — Posture AI

> این فایل حافظهٔ پایدار پروژه است. پیش از هر research، طراحی، تغییر کد، Pull Request یا تصمیم فنی باید خوانده و پس از هر مرحله به‌روزرسانی شود.

## 1. مأموریت پروژه

ساخت یک **ابزار پژوهشی** برای:

```text
کنترل کیفیت عکس استانداردشده
↓
استخراج proxyهای هندسی قابل‌ردگیری
↓
ثبت روند پژوهشی پاسچر
↓
بازبینی و annotation متخصص
↓
ارزیابی reliability پیش از هر ML
```

## 2. چیزی که پروژه نیست

این پروژه در وضعیت فعلی:

```text
ابزار تشخیص پزشکی نیست
جایگزین معاینه، تصویربرداری یا رادیولوژی نیست
زاویه رادیولوژیک تولید نمی‌کند
توصیهٔ درمان یا ارجاع خودکار نمی‌دهد
مدل ML فعال ندارد
```

## 3. اصول غیرقابل مذاکره

1. ابتدا research، سپس design، سپس implementation، سپس test، سپس roadmap update و commit/push.
2. دادهٔ گم‌شده هرگز به `0.0` تبدیل نمی‌شود؛ نتیجه باید `not_assessable` باشد.
3. view باید صریح باشد: `front`, `back`, `side_left`, `side_right`.
4. همهٔ proxyها باید در Feature Registry، همراه با limitation و reference ثبت شوند.
5. Expert annotation append-only است؛ هیچ build یا dataset مشتق‌شده نباید آن را overwrite کند.
6. تصویر واقعی، metadata واقعی، database، log، model و credential وارد Git نمی‌شوند.
7. feature، threshold، ML یا ادعای بالینی بدون Gate مربوط فعال نمی‌شود.
8. Roadmap وضعیت واقعی را نشان می‌دهد؛ فاز ناقص هرگز Complete نامیده نمی‌شود.
9. قواعد پوشش برای همه یکسان است؛ دادهٔ جنسیت/هویت یا مشخصات بدنی در P1 جمع‌آوری نمی‌شود مگر در فاز و تحقیق جداگانه با دلیل، رضایت و privacy review.

## 4. زبان مجاز محصول

### استفاده کن

```text
research tool
geometric proxy
screening / measurement research
not_assessable
retake_required
requires professional review
```

### استفاده نکن

```text
diagnosis / diagnose
Cobb angle
clinical CVA claim
medical-grade
درمان خودکار
```

جزئیات: `docs/terminology.md`

## 5. وضعیت فعلی

| مورد | وضعیت |
|---|---|
| P0 — ایمنی و داده | ✅ کامل و در `main` |
| P1 — protocol / registry / pilot toolkit | 🟡 آمادهٔ Pilot واقعی |
| P1 Pilot واقعی | ⏳ نیازمند 12 تا 20 فرد رضایت‌داده و review انسانی |
| P2 — SQLite و AI Lab | ⛔ تا پایان P1 شروع نمی‌شود |
| P3 — Quality Gate | ⛔ بعد از P2 |
| P4 — Reliability / Evaluation | ⛔ بعد از P3 |
| P5 — ML / API | ⛔ فقط بعد از شواهد P4 |
| P6 — Privacy / Risk / Usability | ⛔ بعد از P5 |

## 6. دارایی‌های مهم فعلی

| موضوع | محل |
|---|---|
| وضعیت و Gateها | `docs/ROADMAP.md` |
| نقشه راه گرافیکی فارسی | `docs/ROADMAP_FA.md` |
| کاربرد مجاز | `docs/intended_use.md` |
| پروتکل عکس | `docs/capture_protocol.md` |
| Pilot plan | `docs/feasibility_pilot_plan.md` |
| راهنمای operator | `docs/pilot_operator_runbook.md` |
| شروع Pilot | `docs/pilot_start_here.md` |
| registry proxyها | `configs/feature_registry.yaml` |
| context تحقیق | `docs/research/` |
| قراردادهای داده | `src/posture_ai/domain/` |
| persistence اولیه | `src/posture_ai/storage/` |

## 7. گیت فعلی برای حرکت رو به جلو

تنها کار لازم برای پایان P1:

```text
Pilot واقعی
+ metadata معتبر برای همهٔ attemptها
+ ثبت retake و دلیل آن
+ aggregate summary بدون شناسهٔ فرد
+ review پژوهشگر / فیزیوتراپیست
```

پس از دریافت summary، دستیار باید:

1. کیفیت و completeness metadata را بررسی کند؛
2. retake reasonها را تحلیل کند؛
3. protocol change proposal تهیه کند؛
4. P1 Exit Review بنویسد؛
5. فقط در صورت تأیید، branch P2 را آغاز کند.

## 8. روال دستیار پروژه

پیش از هر کار:

```text
PROJECT_BRAIN_FA.md
→ ROADMAP.md
→ researchهای مرتبط
→ بررسی branch و CI
→ اقدام محدود به Gate فعلی
```

پس از هر کار:

```text
test
→ policy checks
→ roadmap update
→ project brain update اگر تصمیم/وضعیت تغییر کرده
→ commit
→ push
→ گزارش شفاف به صاحب پروژه
```
