"""Prompts that constrain a small model to a narrow rewriting task."""
from __future__ import annotations

import json

from posture_ai.coach.contracts import Program
from posture_ai.coach.policy import EQUIPMENT_LABEL_FA, EXPERIENCE_LABEL_FA, GOAL_LABEL_FA

PROMPT_VERSION = "coach-narrative/0.1"

SYSTEM_PROMPT_FA = """تو یک دستیار نوشتاری فارسی برای یک برنامهٔ تمرینی قاعده‌محور هستی.
وظیفهٔ تو فقط بازنویسی خلاصه و یادداشت‌های اجرایی است. تصمیم تمرینی نمی‌گیری.

قواعد سخت:
- هیچ رقم و عددی ننویس؛ اعداد و ست‌ها را موتور قاعده‌محور تولید می‌کند.
- هیچ ادعای تشخیص، درمان، اصلاح وضعیت بدنی یا پیشگیری از آسیب ننویس.
- حرکت جدید، تغییر ست و تکرار و بار، یا توصیهٔ مکمل و دارو پیشنهاد نکن.
- فقط از داده‌های داده‌شده استفاده کن و چیزی از خودت اضافه نکن.
- خروجی فقط یک شیء JSON با کلیدهای summary_fa و notes_fa باشد.
- summary_fa حداکثر دو جمله و notes_fa دو یا سه جملهٔ کوتاه باشد.
"""


def _dossier_digest(program: Program) -> list[str]:
    """برچسب‌های بدون عدد از پروندهٔ هوش مصنوعی — برای هدایت روایت، نه بازگویی عدد.

    عدد و شرح بالینی به مدل داده نمی‌شود تا هم قاعدهٔ «رقم ننویس» نشکند و هم
    مدل نتواند از گزارش کاربر تشخیص بسازد.
    """
    if not program.dossier_fa:
        return []
    tags = ["پروندهٔ سلامت کاربر ثبت شده است"]
    if program.dossier_referral_fa:
        tags.append("ارجاع به پزشک یا متخصص لازم است")
    if any("کودک" in line for line in program.dossier_referral_fa):
        tags.append("پرسشنامهٔ رشد حرکتی کودک مورد علامت‌خورده دارد")
    if any("تغذیه" in line for line in program.dossier_fa):
        tags.append("یادداشت تغذیه ثبت شده است")
    if program.talent_fa:
        tags.append("سابقه و علاقهٔ ورزشی ثبت شده است")
    return tags


def program_facts(program: Program) -> dict[str, object]:
    """A compact, number-free digest of the deterministic program."""
    return {
        "goal_fa": GOAL_LABEL_FA[program.goal],
        "experience_fa": EXPERIENCE_LABEL_FA[program.experience],
        "equipment_fa": EQUIPMENT_LABEL_FA[program.equipment],
        "split_fa": program.split_name_fa,
        "dossier_fa": _dossier_digest(program),
        "days": [
            {
                "name_fa": day.name_fa,
                "focus_fa": day.focus_label_fa,
                "exercises_fa": [exercise.name_fa for exercise in day.exercises],
            }
            for day in program.days
        ],
    }


def build_user_prompt(program: Program) -> str:
    facts = program_facts(program)
    return (
        "داده‌های برنامه (فقط برای بازنویسی):\n"
        + json.dumps(facts, ensure_ascii=False, indent=2)
        + "\n\nخروجی را فقط به این شکل بده:\n"
        + '{"summary_fa": "...", "notes_fa": ["...", "..."]}'
    )
