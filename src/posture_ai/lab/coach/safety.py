"""The safety engine, with veto authority the coach cannot route around.

``posture_ai.lab.program.safety.screen`` already decides which requests may not
receive a program. This module wraps that decision in a value object the central
coach must consult *before* any strategy runs, and it refuses to let the coach
continue past a veto:

* ``SafetyVerdict.veto`` is ``True`` for absolute flags, for conditional flags
  without a documented clearance, and for anyone under 18;
* ``require_delivery_allowed(verdict)`` raises ``SafetyVeto`` — the coach calls it
  and has no argument, flag or environment variable that skips it;
* the withholding text is produced here, from shared policy, so a strategy cannot
  reword a refusal into a program.

Neither the central coach nor a goal strategy nor a language model can flip a
veto: strategies never receive the verdict, and the only place a program status
is decided is this module plus the engine's own screen call.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from posture_ai.lab.coach.identity import referral_lead_fa, safety_refusal_fa
from posture_ai.lab.program.policy import RED_FLAGS, WITHHELD_ACTION_FA
from posture_ai.lab.program.safety import SafetyDecision, screen

__all__ = [
    "SafetyVeto",
    "SafetyVerdict",
    "VETO_SEVERITIES",
    "evaluate",
    "require_delivery_allowed",
]

#: Severities that always stop a program.
VETO_SEVERITIES = ("absolute", "conditional", "age")


class SafetyVeto(RuntimeError):
    """Raised when something tries to deliver a program past a veto."""


@dataclass(frozen=True)
class SafetyVerdict:
    """The immutable result of screening one profile."""

    allowed: bool
    reasons_fa: tuple[str, ...] = ()
    actions_fa: tuple[str, ...] = ()
    codes: tuple[str, ...] = ()
    conservative: bool = False
    clearance_required: bool = False

    @property
    def veto(self) -> bool:
        return not self.allowed

    @property
    def label_fa(self) -> str:
        return "برنامه صادر نشد" if self.veto else "برنامه مجاز است"

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "veto": self.veto,
            "label_fa": self.label_fa,
            "codes": list(self.codes),
            "reasons_fa": list(self.reasons_fa),
            "actions_fa": list(self.actions_fa),
            "conservative": self.conservative,
            "clearance_required": self.clearance_required,
            "rule_fa": safety_refusal_fa(),
        }


def _from_decision(decision: SafetyDecision, profile) -> SafetyVerdict:  # noqa: ANN001
    codes = tuple(profile.red_flags)
    reasons = tuple(decision.reasons_fa)
    actions = tuple(decision.actions_fa) or WITHHELD_ACTION_FA
    clearance = any(RED_FLAGS[code]["severity"] == "conditional" for code in codes if code in RED_FLAGS)
    if decision.allowed:
        return SafetyVerdict(
            allowed=True,
            reasons_fa=(),
            actions_fa=(),
            codes=codes,
            conservative=decision.conservative,
            clearance_required=clearance,
        )
    return SafetyVerdict(
        allowed=False,
        reasons_fa=(referral_lead_fa(),) + reasons,
        actions_fa=actions,
        codes=codes,
        conservative=decision.conservative,
        clearance_required=clearance,
    )


def evaluate(profile) -> SafetyVerdict:  # noqa: ANN001 - AthleteProfile
    """Screen one athlete profile. This is the only way to obtain a verdict."""
    return _from_decision(screen(profile), profile)


def require_delivery_allowed(verdict: SafetyVerdict) -> None:
    """Fail closed: a veto must stop the pipeline, whoever is calling."""
    if verdict.veto:
        raise SafetyVeto(
            "safety veto: " + "; ".join(verdict.reasons_fa or ("بدون دلیل ثبت‌شده",))
        )
