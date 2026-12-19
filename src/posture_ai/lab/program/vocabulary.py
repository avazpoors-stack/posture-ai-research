"""Controlled vocabularies shared by the dossier and the program engine.

Every list here is an allowlist: a value the person typed that is not on the list
is refused instead of being guessed at. Keys are stable English identifiers; the
labels are Persian and are the only strings that reach an output.
"""
from __future__ import annotations

__all__ = [
    "BLOOD_GROUPS",
    "CHILD_SCREENING_ITEMS",
    "CONSERVATIVE_CONDITIONS",
    "INTEREST_HINTS_FA",
    "REFERRED_CONDITIONS",
    "REPORTED_CONDITIONS",
    "SPORTS",
    "TALENT_INTERESTS",
]

BLOOD_GROUPS = ("A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-", "نامعلوم")

#: یافته‌هایی که **پزشک/آزمایشگاه** گزارش کرده است — نه استنباط اپ.
REPORTED_CONDITIONS = {
    "anemia": "کم‌خونی گزارش‌شده",
    "vitamin_d_low": "ویتامین D پایین گزارش‌شده",
    "iron_low": "فریتین/آهن پایین گزارش‌شده",
    "thyroid": "اختلال تیروئید گزارش‌شده",
    "diabetes": "قند خون بالا/دیابت گزارش‌شده",
    "kidney": "مشکل کلیوی گزارش‌شده",
    "hypertension": "فشار خون بالای تحت کنترل گزارش‌شده",
    "osteoporosis": "پوکی استخوان گزارش‌شده",
    "none": "هیچ‌کدام",
}

#: پرسشنامهٔ رشد حرکتی کودک — «بله» یعنی نیاز به ارزیابی حرفه‌ای بررسی شود.
CHILD_SCREENING_ITEMS = {
    "delayed_walking": "راه‌افتادن دیرتر از هم‌سن‌ها",
    "poor_balance": "تعادل ضعیف در بازی‌های معمول",
    "cannot_hop": "ناتوانی در لی‌لی کردن/جهیدن یک‌پا",
    "frequent_falling": "زمین‌خوردن مکرر بی‌دلیل",
    "asymmetry": "نامتقارنی واضح در حرکت یک طرف بدن",
    "fine_motor": "مشکل در مهارت‌های ظریف (قاشق، مداد)",
}

#: سابقهٔ ورزشی — کلید انگلیسی، برچسب فارسی. «هیچ‌کدام» هم یک پاسخ معتبر است.
SPORTS = {
    "swimming": "شنا",
    "running": "دویدن",
    "cycling": "دوچرخه‌سواری",
    "football": "فوتبال",
    "basketball": "بسکتبال",
    "volleyball": "والیبال",
    "wrestling": "کشتی",
    "gymnastics": "ژیمناستیک",
    "martial_arts": "هنرهای رزمی",
    "weightlifting": "وزنه‌برداری",
    "racket": "ورزش‌های راکتی",
    "none": "هیچ‌کدام",
}

#: علاقه‌ها — مبنای پیشنهاد مسیر، نه معیار استعداد.
TALENT_INTERESTS = {
    "endurance": "استقامت",
    "strength": "قدرت",
    "power": "سرعت و انفجار",
    "skill": "مهارتی",
    "team": "کار تیمی",
    "flexibility": "انعطاف",
}

INTEREST_HINTS_FA = {
    "endurance": "مسیرهای استقامتی (دویدن آرام، شنا، دوچرخه) با پیشرفت تدریجی",
    "strength": "مسیر قدرتی با وزنهٔ سبک و تکیه بر فرم، بدون بیشینه‌زنی زودهنگام",
    "power": "حرکت‌های انفجاری سبک (جهش، پرش) فقط بعد از گرم‌کردن کامل و روی سطح امن",
    "skill": "ورزش‌های مهارتی (راکت، توپ، ژیمناستیک پایه) با تمرکز بر هماهنگی",
    "team": "ورزش‌های تیمی برای انگیزه و تداوم، با حجم کنترل‌شده",
    "flexibility": "جلسه‌های انعطاف و تحرک مفاصل، جدا از روزهای قدرتی سنگین",
}

REFERRED_CONDITIONS = {"anemia", "thyroid", "diabetes", "kidney"}
CONSERVATIVE_CONDITIONS = {"anemia", "vitamin_d_low", "iron_low", "thyroid", "diabetes", "kidney"}
