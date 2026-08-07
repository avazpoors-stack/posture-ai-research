# شروع اجرای Pilot P1

## 1. ساخت workspace محلی

این دستور فقط پوشه‌های خالی محلی می‌سازد و هیچ دادهٔ فردی یا نمونهٔ ساختگی تولید نمی‌کند:

```bash
python tools/init_pilot_workspace.py --root data/pilot_workspace
```

خروجی:

```text
data/pilot_workspace/
├── README.md
├── capture_metadata/
└── outputs/
```

این مسیرها در `.gitignore` قرار دارند و نباید commit شوند.

## 2. مطالعهٔ الزامی پیش از capture

1. [Capture Protocol v0.1](capture_protocol.md)
2. [Pilot Operator Runbook](pilot_operator_runbook.md)
3. [Metadata example](../examples/capture_metadata.example.json)

## 3. ثبت هر capture attempt

برای هر attempt، یک فایل JSON در مسیر زیر قرار دهید:

```text
data/pilot_workspace/capture_metadata/
```

اگر تصویر retake شد، metadata attempt ناموفق را حذف نکنید؛ `retake_required` و `retake_reasons` را ثبت کنید.

## 4. تولید summary aggregate

```bash
python tools/summarize_pilot_captures.py \
  --input-dir data/pilot_workspace/capture_metadata \
  --output data/pilot_workspace/outputs/pilot_001_summary.json \
  --pilot-id pilot_001
```

## 5. بازبینی P1

فقط aggregate summary، protocol deviationها و operator noteها را برای بازبینی پژوهشگر/فیزیوتراپیست ارائه کنید. تا زمانی که review ثبت نشده، P1 کامل نیست و P2 شروع نمی‌شود.

## روش ساده‌تر: استفاده از اپ Capture Intake

اگر نمی‌خواهی با پوشه و JSON کار کنی، بعد از نصب پروژه اجرا کن:

```bash
python -m posture_ai.ui.capture_intake
```

در اپ، شناسهٔ ناشناس فرد و session را وارد کن، view را انتخاب کن و عکس‌ها را انتخاب کن. برنامه عکس و metadata را در پوشهٔ محلی کاربر ذخیره می‌کند، نه داخل repository و نه GitHub.
