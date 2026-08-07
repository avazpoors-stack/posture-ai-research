# نقشه راه گرافیکی پروژه

![نقشه راه Posture AI](assets/project-roadmap-fa.svg)

## وضعیت لحظه‌ای پروژه

| فاز | وضعیت | خروجی فعلی | گام بعدی |
|---|---|---|---|
| P0 — ایمنی و یکپارچگی داده | ✅ کامل | دادهٔ متخصص append-only، policy و تست‌ها | نگهداری در CI |
| P1.1 — پروتکل عکس | ✅ کامل | Capture Protocol v0.1 | استفاده در Pilot |
| P1.2 — Feature Registry | ✅ کامل | ۴ proxy candidate، همه غیرفعال | فعال‌سازی فقط بعد از Gateهای بعدی |
| P1.3 — Pilot Toolkit | ✅ کامل | metadata، summary و runbook | اجرای Pilot واقعی |
| P1.4 — اپ ورود عکس | ✅ کامل | انتخاب عکس از داخل اپ و ذخیرهٔ محلی | استفادهٔ operator |
| P1.5 — EXE ویندوز | 🟡 در حال بررسی عملی | build Tcl/Tk اصلاح شده + Python fallback | تست روی سیستم کاربر |
| P1 Exit — Pilot واقعی | ⏳ منتظر | هنوز دادهٔ واقعی نداریم | ۱۲ تا ۲۰ فرد رضایت‌داده + review |
| P2 — SQLite و AI Lab | ⛔ مسدود | شروع نشده | پایان رسمی P1 |
| P3 تا P6 | ⛔ مسدود | شروع نشده | Gateهای علمی مرحله‌های قبلی |

## روش اجرای فعلی در ویندوز

### روش پیشنهادی برای تست فوری اپ

داخل پوشهٔ clone شده، ابتدا repository را به‌روز کن:

```cmd
git pull origin main
```

سپس روی این فایل دابل‌کلیک کن:

```text
Run_Posture_AI_Capture_Python.bat
```

این روش همان اپ را بدون EXE اجرا می‌کند و برای بررسی سالم‌بودن محیط مناسب است.

### روش EXE با یک کلیک

اگر روش Python-mode درست باز شد، EXE قبلی را حذف و نسخهٔ جدید بساز:

```cmd
rmdir /s /q local_release
Build_Posture_AI_Capture_Exe.bat
```

پس از پیام `DONE`، این فایل را اجرا کن:

```text
local_release\Posture AI Capture Intake\Posture AI Capture Intake.exe
```

### نتیجهٔ موردنیاز از شما

برای پایان P1.5 فقط یکی از این دو پاسخ لازم است:

```text
Python-mode اپ باز شد / باز نشد
EXE جدید باز شد / خطا داد
```

اگر خطا داد، متن کامل پنجرهٔ CMD را بفرست.

## گام بعدی واقعی پروژه

بعد از تأیید اجرای اپ، Pilot را شروع می‌کنیم:

```text
۱۲ تا ۲۰ فرد رضایت‌داده
↓
front / back / side_left / side_right، هر نما ۲ عکس
↓
ثبت metadata و retakeها در اپ
↓
Pilot summary بدون اطلاعات شخصی
↓
بازبینی پژوهشگر / فیزیوتراپیست
↓
پایان P1 یا اصلاح پروتکل
```

جزئیات فنی مختصر و Gateهای رسمی در [ROADMAP.md](ROADMAP.md) قرار دارد.
