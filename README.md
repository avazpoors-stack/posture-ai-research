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
| وضعیت AI / ML | شروع نشده؛ فقط پس از ارزیابی مستقل P4 بررسی می‌شود |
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

## وضعیت فعلی و گام بعدی

پروژه اکنون برای اجرای **Feasibility Pilot P1** آماده است:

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
