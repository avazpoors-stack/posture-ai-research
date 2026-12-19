"""The safety screen that runs before any exercise is selected.

The screen is deliberately conservative. If a self-reported flag cannot be
resolved inside this version, the correct output is *no program*, not a lighter
program: a withheld program is a real product outcome, not an error.
"""
from __future__ import annotations

from dataclasses import dataclass

from posture_ai.lab.program.contracts import AgeBand, AthleteProfile
from posture_ai.lab.program.policy import (
    AGE_RPE_CAP,
    CLEARANCE_RPE_CAP,
    GOAL_RPE_CAP,
    RED_FLAGS,
    UNDER_18_ACTION_FA,
    UNDER_18_REASON_FA,
    WITHHELD_ACTION_FA,
)


@dataclass(frozen=True)
class SafetyDecision:
    allowed: bool
    mode: str  # standard | conservative | withheld
    reasons_fa: tuple[str, ...] = ()
    actions_fa: tuple[str, ...] = ()
    flagged: tuple[str, ...] = ()

    @property
    def conservative(self) -> bool:
        return self.mode == "conservative"


def screen(profile: AthleteProfile) -> SafetyDecision:
    """Decide whether this request may receive an exercise program."""
    absolute = [code for code in profile.red_flags if RED_FLAGS[code]["severity"] == "absolute"]
    conditional = [code for code in profile.red_flags if RED_FLAGS[code]["severity"] == "conditional"]

    reasons: list[str] = []
    actions: list[str] = []

    for code in absolute:
        reasons.append(f"{RED_FLAGS[code]['label_fa']}: {RED_FLAGS[code]['guidance_fa']}")

    if absolute:
        actions.extend(WITHHELD_ACTION_FA)
        return SafetyDecision(
            allowed=False,
            mode="withheld",
            reasons_fa=tuple(reasons),
            actions_fa=tuple(actions),
            flagged=tuple(absolute + conditional),
        )

    if profile.age_band is AgeBand.UNDER_18:
        return SafetyDecision(
            allowed=False,
            mode="withheld",
            reasons_fa=(UNDER_18_REASON_FA,),
            actions_fa=UNDER_18_ACTION_FA,
            flagged=tuple(conditional),
        )

    if conditional and not profile.medical_clearance:
        for code in conditional:
            reasons.append(f"{RED_FLAGS[code]['label_fa']}: {RED_FLAGS[code]['guidance_fa']}")
        reasons.append("برای این شرایط، تأییدیهٔ پزشک ثبت نشده است.")
        actions.extend(WITHHELD_ACTION_FA)
        return SafetyDecision(
            allowed=False,
            mode="withheld",
            reasons_fa=tuple(reasons),
            actions_fa=tuple(actions),
            flagged=tuple(conditional),
        )

    if conditional and profile.medical_clearance:
        reasons.append("تأییدیهٔ پزشک ثبت شده است؛ برنامه با محدودیت شدت و فقط زیر نظارت اجرا شود.")
    if profile.age_band is AgeBand.ADULT_60_PLUS:
        reasons.append("برای ۶۰ سال و بیشتر، شدت، ستها و استراحت‌ها محافظه‌کارانه تنظیم شده‌اند.")

    conservative = bool(conditional) or profile.age_band is AgeBand.ADULT_60_PLUS
    return SafetyDecision(
        allowed=True,
        mode="conservative" if conservative else "standard",
        reasons_fa=tuple(reasons),
        actions_fa=(),
        flagged=tuple(conditional),
    )


def rpe_cap(profile: AthleteProfile, decision: SafetyDecision) -> int:
    """Lowest applicable ceiling of perceived exertion."""
    cap = min(GOAL_RPE_CAP[profile.goal.value], AGE_RPE_CAP[profile.age_band.value])
    if profile.medical_clearance:
        cap = min(cap, CLEARANCE_RPE_CAP)
    return max(5, cap)
