"""Fixed policy tables for Coach v1: labels, safety, bands and volume rules.

Every threshold used to build a program is declared here so the generator, the
report, the UI and the tests read one source.

Posture bands are **display bands** chosen for this product. They are not
clinical cut-offs, they are not validated, and they must never be presented as
a screening result or used to justify a treatment claim.
"""
from __future__ import annotations

# --------------------------------------------------------------------------- #
# User-facing labels (keys are enum values from ``contracts``)
# --------------------------------------------------------------------------- #
GOAL_LABEL_FA = {
    "health": "سلامت عمومی و پیشگیری از آسیب",
    "corrective": "اصلاح ناهنجاری وضعیتی (حرکات اصلاحی)",
    "general_fitness": "تناسب اندام عمومی",
    "fat_loss": "کاهش چربی همراه با حفظ عضله",
    "hypertrophy": "افزایش حجم عضلانی",
    "strength": "افزایش قدرت",
}

EXPERIENCE_LABEL_FA = {
    "beginner": "مبتدی (کمتر از شش ماه تمرین منظم)",
    "intermediate": "متوسط (شش ماه تا دو سال)",
    "advanced": "پیشرفته (بیش از دو سال)",
}

EQUIPMENT_LABEL_FA = {
    "bodyweight": "وزن بدن و کش",
    "dumbbells": "دمبل (و وزن بدن)",
    "barbell": "هالتر (و وزن بدن)",
    "machines": "دستگاه و کابل",
    "full_gym": "باشگاه کامل",
}

AGE_LABEL_FA = {
    "under_18": "کمتر از ۱۸ سال",
    "adult_18_39": "۱۸ تا ۳۹ سال",
    "adult_40_59": "۴۰ تا ۵۹ سال",
    "adult_60_plus": "۶۰ سال و بیشتر",
}

MUSCLE_LABEL_FA = {
    "chest": "سینه",
    "back": "پشت",
    "shoulders": "سرشانه",
    "biceps": "جلوبازو",
    "triceps": "پشتبازو",
    "quads": "چهارسر ران",
    "hamstrings": "همسترینگ",
    "glutes": "باسن",
    "calves": "ساق پا",
    "core": "مرکز بدن",
}

MUSCLE_ORDER = (
    "chest",
    "back",
    "shoulders",
    "biceps",
    "triceps",
    "quads",
    "hamstrings",
    "glutes",
    "calves",
    "core",
)

# --------------------------------------------------------------------------- #
# Equipment tiers
# --------------------------------------------------------------------------- #
#: Which equipment tags are available at each user-facing tier.
EQUIPMENT_CAPABILITIES = {
    "bodyweight": ("bodyweight",),
    "dumbbells": ("bodyweight", "dumbbells"),
    "barbell": ("bodyweight", "barbell"),
    "machines": ("bodyweight", "machines"),
    "full_gym": ("bodyweight", "dumbbells", "barbell", "machines"),
}

# --------------------------------------------------------------------------- #
# Safety screen
# --------------------------------------------------------------------------- #
#: ``absolute`` flags always withhold the program; ``conditional`` flags need a
#: documented medical clearance. Codes are stable API values.
RED_FLAGS = {
    "chest_pain": {
        "label_fa": "درد یا فشار قفسهٔ سینه در فعالیت",
        "severity": "absolute",
        "guidance_fa": "پیش از هر تمرینی، علائم قلبی باید توسط پزشک بررسی شود.",
    },
    "fainting_or_dizziness": {
        "label_fa": "سرگیجه، سیاهی رفتن چشم یا غش در فعالیت",
        "severity": "absolute",
        "guidance_fa": "علت این علامت باید توسط پزشک بررسی شود؛ تمرین با بار توصیه نمی‌شود.",
    },
    "acute_injury_or_sharp_pain": {
        "label_fa": "آسیب حاد یا درد تیز و ناگهانی",
        "severity": "absolute",
        "guidance_fa": "تا ارزیابی فیزیوتراپیست یا پزشک، برنامهٔ تمرینی تجویز نمی‌شود.",
    },
    "eating_disorder_history": {
        "label_fa": "سابقهٔ اختلال خوردن یا رابطهٔ ناسالم با وزن و بدن",
        "severity": "absolute",
        "guidance_fa": "برنامهٔ تمرین و تغذیه باید با تیم درمان هماهنگ شود.",
    },
    "known_cardio_metabolic_disease": {
        "label_fa": "بیماری قلبی‌عروقی، فشار خون کنترل‌نشده یا دیابت با عوارض",
        "severity": "conditional",
        "guidance_fa": "تأییدیهٔ پزشک و نظارت مربی یا فیزیوتراپیست لازم است.",
    },
    "recent_surgery_or_fracture": {
        "label_fa": "جراحی یا شکستگی در ۶ ماه گذشته",
        "severity": "conditional",
        "guidance_fa": "پیش از بارگذاری، تأیید پزشک یا فیزیوتراپیست لازم است.",
    },
    "pregnancy_or_postpartum": {
        "label_fa": "بارداری یا دورهٔ پس از زایمان",
        "severity": "conditional",
        "guidance_fa": "برنامه باید با تأیید و زیر نظر متخصص مراقبت بارداری تنظیم شود.",
    },
    "active_infection_or_fever": {
        "label_fa": "تب یا عفونت فعال",
        "severity": "conditional",
        "guidance_fa": "در تب یا عفونت فعال تمرین با بار انجام نشود؛ اول بهبود و تأیید پزشک.",
    },
    "unexplained_neurological_or_systemic_signs": {
        "label_fa": "درد شبانهٔ مداوم، بی‌حسی یا ضعف پیش‌رونده، یا کاهش وزن بی‌دلیل",
        "severity": "absolute",
        "guidance_fa": "این نشانه‌ها پیش از هر تمرینی باید توسط پزشک بررسی شوند.",
    },
}

RED_FLAG_CODES = tuple(RED_FLAGS)

#: Severity wording the form uses, so the user knows what a tick does.
RED_FLAG_SEVERITY_FA = {
    "absolute": "با این مورد برنامه صادر نمی‌شود و ارجاع پزشکی داده می‌شود.",
    "conditional": "بدون تأییدیهٔ پزشک برنامه صادر نمی‌شود.",
}

#: Older names of the same conditions. They are accepted so a saved form or an
#: old client cannot send a code the engine does not know, and they are stored
#: under the canonical name.
LEGACY_RED_FLAG_ALIASES = {
    "pregnancy": "pregnancy_or_postpartum",
    "dizziness": "fainting_or_dizziness",
    "recent_surgery": "recent_surgery_or_fracture",
    "fever": "active_infection_or_fever",
    "night_pain": "unexplained_neurological_or_systemic_signs",
    "numbness": "unexplained_neurological_or_systemic_signs",
    "unexplained_weight_loss": "unexplained_neurological_or_systemic_signs",
}

#: Older names of reported findings.
LEGACY_REPORTED_ALIASES = {
    "hypertension": "hypertension",
    "osteoporosis": "osteoporosis",
    "iron_low": "iron_low",
}


def canonical_red_flag(code: str) -> str:
    """Map one reported code to its canonical name, or return it unchanged."""
    key = str(code or "").strip()
    return LEGACY_RED_FLAG_ALIASES.get(key, key)


def normalize_red_flags(codes) -> tuple[str, ...]:  # noqa: ANN001
    """Canonical, de-duplicated, order-stable red flags (unknown codes kept so
    the caller can reject them with one readable message)."""
    seen: list[str] = []
    for code in codes or ():
        key = canonical_red_flag(code)
        if key and key not in seen:
            seen.append(key)
    return tuple(seen)

#: Why a program is withheld, in the words a user sees.
WITHHELD_ACTION_FA = (
    "این نسخه در این شرایط هیچ تمرینی تجویز نمی‌کند.",
    "با پزشک یا فیزیوتراپیست دربارهٔ علائم صحبت کن و در صورت تأیید، برنامه را با مربی حاضر شروع کن.",
)

UNDER_18_REASON_FA = (
    "برای افراد کمتر از ۱۸ سال، برنامهٔ بارگذاری‌شده بدون نظارت مربی و تأیید سرپرست ساخته نمی‌شود."
)
UNDER_18_ACTION_FA = (
    "با یک مربی دارای مجوز و با حضور سرپرست برنامه‌ریزی کن.",
    "در صورت وجود درد یا محدودیت حرکتی، ابتدا با فیزیوتراپیست مشورت کن.",
)

# --------------------------------------------------------------------------- #
# Session size and intensity ceilings
# --------------------------------------------------------------------------- #
#: Number of exercises requested for each session length (before fitting).
SESSION_EXERCISES = {30: 4, 45: 5, 60: 6, 75: 7, 90: 8}

EXPERIENCE_MAX_EXERCISES = {"beginner": 6, "intermediate": 8, "advanced": 8}

#: Hard ceiling of perceived exertion in this version.
GOAL_RPE_CAP = {
    "health": 6,
    "corrective": 6,
    "general_fitness": 7,
    "fat_loss": 8,
    "hypertrophy": 9,
    "strength": 8,
}
AGE_RPE_CAP = {
    "adult_18_39": 9,
    "adult_40_59": 8,
    "adult_60_plus": 7,
    "under_18": 6,
}
CLEARANCE_RPE_CAP = 6

#: Conservative mode is used for ages 60+ and for cleared conditional flags.
CONSERVATIVE_REST_BONUS_SECONDS = 30

# --------------------------------------------------------------------------- #
# Posture display bands
# --------------------------------------------------------------------------- #
#: Upper bound (exclusive) of each band per metric. The final entry is open.
#: These are NOT clinical cut-offs; see ``IS_BAND_NOTICE_FA``.
POSTURE_BANDS = {
    "F01": ((1.5, "within_capture_noise"), (3.0, "minor_proxy_difference"), (None, "noticeable_proxy_difference")),
    "F02": ((1.5, "within_capture_noise"), (3.0, "minor_proxy_difference"), (None, "noticeable_proxy_difference")),
    "F03": ((0.02, "within_capture_noise"), (0.05, "minor_proxy_difference"), (None, "noticeable_proxy_difference")),
    "L01": ((0.02, "within_capture_noise"), (0.05, "minor_proxy_difference"), (None, "noticeable_proxy_difference")),
    "L02": ((1.5, "within_capture_noise"), (3.0, "minor_proxy_difference"), (None, "noticeable_proxy_difference")),
}

POSTURE_METRIC_IDS = tuple(POSTURE_BANDS)

BAND_LABEL_FA = {
    "no_valid_measurement": "اندازه‌گیری معتبر ندارد",
    "within_capture_noise": "در محدودهٔ نوسان اندازه‌گیری",
    "minor_proxy_difference": "اختلاف کوچک پراکسی",
    "noticeable_proxy_difference": "اختلاف قابل‌توجه پراکسی",
}

#: Regions that a metric can inform (never a treatment target).
POSTURE_METRIC_REGION = {
    "F01": "shoulder",
    "F02": "hip",
    "F03": "trunk",
    "L01": "head",
    "L02": "trunk",
}

POSTURE_METRIC_NAME_FA = {
    "F01": "شیب خط شانه",
    "F02": "شیب خط لگن",
    "F03": "انحراف افقی مرکز شانه نسبت به لگن",
    "L01": "انحراف جانبی سر نسبت به شانه",
    "L02": "شیب جانبی تنه",
}

POSTURE_METRIC_UNIT = {
    "F01": "degrees",
    "F02": "degrees",
    "F03": "ratio",
    "L01": "ratio",
    "L02": "degrees",
}

IS_BAND_NOTICE_FA = (
    "باندهای پاسچر برای نمایش انتخاب شده‌اند، آستانهٔ بالینی نیستند و "
    "مبنای شدت تمرین یا ادعای اصلاح وضعیت قرار نمی‌گیرند."
)

# --------------------------------------------------------------------------- #
# Prescription tables
# --------------------------------------------------------------------------- #
COMPOUND_SETS = {
    "health": {"beginner": 2, "intermediate": 2, "advanced": 3},
    "corrective": {"beginner": 2, "intermediate": 2, "advanced": 2},
    "strength": {"beginner": 3, "intermediate": 4, "advanced": 5},
    "hypertrophy": {"beginner": 3, "intermediate": 4, "advanced": 4},
    "fat_loss": {"beginner": 3, "intermediate": 3, "advanced": 3},
    "general_fitness": {"beginner": 2, "intermediate": 3, "advanced": 3},
}

COMPOUND_REPS_FA = {
    "health": {"beginner": "۸–۱۲", "intermediate": "۸–۱۲", "advanced": "۸–۱۲"},
    "corrective": {"beginner": "۱۰–۱۵", "intermediate": "۱۰–۱۵", "advanced": "۱۰–۱۵"},
    "strength": {"beginner": "۵–۸", "intermediate": "۴–۶", "advanced": "۳–۵"},
    "hypertrophy": {"beginner": "۸–۱۲", "intermediate": "۸–۱۲", "advanced": "۶–۱۰"},
    "fat_loss": {"beginner": "۱۰–۱۵", "intermediate": "۱۲–۱۵", "advanced": "۱۲–۱۵"},
    "general_fitness": {"beginner": "۸–۱۲", "intermediate": "۱۰–۱۲", "advanced": "۱۰–۱۲"},
}

COMPOUND_RPE = {
    "health": {"beginner": 5, "intermediate": 6, "advanced": 6},
    "corrective": {"beginner": 4, "intermediate": 5, "advanced": 5},
    "strength": {"beginner": 7, "intermediate": 8, "advanced": 8},
    "hypertrophy": {"beginner": 7, "intermediate": 8, "advanced": 8},
    "fat_loss": {"beginner": 7, "intermediate": 7, "advanced": 8},
    "general_fitness": {"beginner": 6, "intermediate": 7, "advanced": 7},
}

ISOLATION_SETS = {"beginner": 2, "intermediate": 3, "advanced": 3}

ISOLATION_REPS_FA = {
    "health": "۱۲–۱۵",
    "corrective": "۱۲–۲۰",
    "strength": "۸–۱۲",
    "hypertrophy": "۱۰–۱۵",
    "fat_loss": "۱۲–۲۰",
    "general_fitness": "۱۰–۱۵",
}

CORE_SETS = {"beginner": 2, "intermediate": 3, "advanced": 3}

#: Rest seconds by goal and exercise role.
REST_SECONDS = {
    "health": {"compound": 90, "isolation": 60, "core": 45},
    "corrective": {"compound": 90, "isolation": 60, "core": 45},
    "strength": {"compound": 180, "isolation": 90, "core": 60},
    "hypertrophy": {"compound": 120, "isolation": 75, "core": 60},
    "fat_loss": {"compound": 75, "isolation": 60, "core": 45},
    "general_fitness": {"compound": 90, "isolation": 60, "core": 45},
}

#: Fallback technique cue per movement pattern.
DEFAULT_CUE_FA = {
    "squat": "زانو هم‌جهت پنجه، وزن روی تمام کف پا و تنهٔ پایدار.",
    "hinge": "لگن را عقب ببر، کمر را در وضعیت طبیعی نگه دار و از باسن برخیز.",
    "lunge": "زانوی جلو از پنجه عبور نکند و تنه عمود بماند.",
    "horizontal_push": "کتف‌ها را جمع و پایین نگه دار و آرنج را با تنه حدود ۴۵ درجه بگیر.",
    "vertical_push": "دنده‌ها را پایین نگه دار، از قوس کمری زیاد جلوگیری کن و در مسیر مستقیم پرس کن.",
    "horizontal_pull": "اول کتف را به عقب ببر، بعد آرنج را بکش و از تاب دادن تنه پرهیز کن.",
    "vertical_pull": "شانه را پایین نگه دار و حرکت را با کشیدن آرنج به سمت پهلو هدایت کن.",
    "lateral_raise": "آرنج کمی خم، شانه پایین و بدون تاب دادن بدن بالا ببر.",
    "rear_delt": "حرکت را آهسته با کتف انجام بده و از کشیدن گردن پرهیز کن.",
    "biceps": "آرنج ثابت بماند و پایین آمدن آهسته باشد.",
    "triceps": "آرنج‌ها ثابت، دامنهٔ کامل و بدون قفل کردن ناگهانی زانو/آرنج.",
    "calf": "دامنهٔ کامل، مکث کوتاه در بالا و پایین آمدن کنترل‌شده.",
    "core": "شکم را جمع کن، کمر را از قوس زیاد حفظ کن و نفس بکش.",
    "leg_curl": "حرکت از زانو و بدون تاب دادن لگن انجام شود.",
    "leg_extension": "زانو را کنترل‌شده باز و بسته کن و لگن را روی صندلی نگه دار.",
}
