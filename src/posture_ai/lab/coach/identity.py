"""One coaching identity: the words the system uses about itself, in one place.

Every goal strategy speaks through this module. A strength program and a health
program are different *plans*, never different coaches: the notice, the tagline,
the referral wording and the "not a medical tool" sentence are shared, so the
person sees one consistent voice across goal changes.
"""
from __future__ import annotations

from posture_ai.lab.program.constants import PROGRAM_NOTICE_FA, PROGRAM_VERSION

__all__ = [
    "COACH_NAME_FA",
    "COACH_NOTICE_FA",
    "COACH_TAGLINE_FA",
    "COACH_VERSION",
    "goal_line_fa",
    "identity_payload",
    "referral_lead_fa",
    "safety_refusal_fa",
]

COACH_NAME_FA = "مربی همراه"
COACH_TAGLINE_FA = (
    "یک مربی، شش مسیر تخصصی: هدف را تو انتخاب می‌کنی، پرونده و ایمنی ثابت می‌ماند."
)
COACH_VERSION = f"coach-core/1+{PROGRAM_VERSION}"
COACH_NOTICE_FA = PROGRAM_NOTICE_FA


def goal_line_fa(goal_label_fa: str) -> str:
    return f"{COACH_NAME_FA} این نسخه را برای هدف «{goal_label_fa}» ساخته است."


def referral_lead_fa() -> str:
    return (
        f"{COACH_NAME_FA} در این شرایط برنامه صادر نمی‌کند؛ اول باید علائم با پزشک یا "
        "فیزیوتراپیست بررسی شود."
    )


def safety_refusal_fa() -> str:
    return "قاعدهٔ ایمنی حق وتو دارد: هیچ تنظیمی در این نسخه آن را دور نمی‌زند."


def identity_payload() -> dict:
    return {
        "name_fa": COACH_NAME_FA,
        "tagline_fa": COACH_TAGLINE_FA,
        "version": COACH_VERSION,
        "notice_fa": COACH_NOTICE_FA,
        "safety_refusal_fa": safety_refusal_fa(),
    }
