"""Why this program exists, in plain Persian, from one place.

Every delivery carries an explanation sheet: which goal and strategy were used,
what the strategy looked at, what the shared rules did (safety, equipment tiers,
time budget, effort ceilings), what validation found, how it relates to the
previous program, and what the other five strategies would have done instead.

The sheet is generated from the same objects the plan was built from, so it can
never describe a program that was not delivered. It contains no clinical
claim, no treatment promise and no numbers the engine did not compute.
"""
from __future__ import annotations

import html
from dataclasses import dataclass, field
from typing import Any, Optional

from posture_ai.lab.coach import identity
from posture_ai.lab.coach.feedback import feedback_advice_fa
from posture_ai.lab.program.policy import GOAL_LABEL_FA
from posture_ai.lab.program.strategies import STRATEGY_ORDER, strategy_for

__all__ = ["Explanation", "build_explanation"]


@dataclass(frozen=True)
class Explanation:
    goal: str
    goal_label_fa: str
    strategy: str
    strategy_summary_fa: str
    identity_fa: str
    assessment: dict = field(default_factory=dict)
    safety: dict = field(default_factory=dict)
    validation: dict = field(default_factory=dict)
    continuity: dict = field(default_factory=dict)
    inputs_fa: tuple[str, ...] = ()
    rules_fa: tuple[str, ...] = ()
    alternatives_fa: tuple[str, ...] = ()
    limits_fa: tuple[str, ...] = ()
    cycle_fa: tuple[str, ...] = ()
    feedback_fa: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal,
            "goal_label_fa": self.goal_label_fa,
            "strategy": self.strategy,
            "strategy_summary_fa": self.strategy_summary_fa,
            "identity_fa": self.identity_fa,
            "assessment": self.assessment,
            "safety": self.safety,
            "validation": self.validation,
            "continuity": self.continuity,
            "inputs_fa": list(self.inputs_fa),
            "rules_fa": list(self.rules_fa),
            "alternatives_fa": list(self.alternatives_fa),
            "limits_fa": list(self.limits_fa),
            "cycle_fa": list(self.cycle_fa),
            "feedback_fa": list(self.feedback_fa),
        }

    def attach_markdown(self, program_markdown: str) -> str:
        """The program's markdown, followed by the sheet. Downloads carry both."""
        return program_markdown.rstrip() + "\n\n---\n\n" + self.markdown_fa()

    def attach_html(self, program_html: str) -> str:
        """The program's HTML plus the sheet as escaped pre-formatted text.

        The sheet is markdown; escaping it keeps the guarantee that no text from a
        strategy can become markup in the delivered document.
        """
        body = self.markdown_fa()
        if body.startswith("# "):
            body = body.split("\n", 1)[1].lstrip("\n") if "\n" in body else body
        return (
            program_html.rstrip()
            + '\n<section class="why-sheet" dir="rtl">\n<h2>چرا این برنامه؟</h2>\n<pre>'
            + html.escape(body)
            + "</pre>\n</section>\n"
        )

    def markdown_fa(self) -> str:
        lines = [
            f"# چرا این برنامه؟ — {identity.COACH_NAME_FA}",
            "",
            f"**هدف:** {self.goal_label_fa}  ",
            f"**مسیر تخصصی:** {self.strategy}  ",
            f"**هویت مربی:** {self.identity_fa}",
            "",
            "## ارزیابی همین مسیر",
            self.assessment.get("focus_fa", ""),
            "",
        ]
        for item in self.assessment.get("evidence_fa", ()):
            lines.append(f"- {item}")
        if self.inputs_fa:
            lines += ["", "## داده‌هایی که خوانده شد"]
            lines += [f"- {item}" for item in self.inputs_fa]
        if self.rules_fa:
            lines += ["", "## قواعد مشترکی که اعمال شد"]
            lines += [f"- {item}" for item in self.rules_fa]
        lines += ["", "## ایمنی"]
        lines += [f"- {item}" for item in self.safety.get("reasons_fa", ())] or ["- هیچ پرچم قرمزی ثبت نشده است."]
        if self.validation.get("warnings"):
            lines += ["", "## نکته‌های اعتبارسنجی"]
            lines += [f"- {item}" for item in self.validation["warnings"]]
        if self.feedback_fa:
            lines += ["", "## بازخورد جلسهٔ قبل"]
            lines += [f"- {item}" for item in self.feedback_fa]
        if self.cycle_fa:
            lines += ["", "## چرخهٔ هفتگی"]
            lines += [f"- {item}" for item in self.cycle_fa]
        if self.continuity.get("notes_fa"):
            lines += ["", "## ارتباط با برنامهٔ قبلی"]
            lines += [f"- {item}" for item in self.continuity["notes_fa"]]
        if self.alternatives_fa:
            lines += ["", "## اگر هدف عوض می‌شد چه چیزی تغییر می‌کرد؟"]
            lines += [f"- {item}" for item in self.alternatives_fa]
        if self.limits_fa:
            lines += ["", "## آنچه این برنامه ادعا نمی‌کند"]
            lines += [f"- {item}" for item in self.limits_fa]
        return "\n".join(lines) + "\n"


def _alternatives(brief) -> tuple[str, ...]:  # noqa: ANN001
    """One line per other goal: what would change, without running it."""
    lines: list[str] = []
    for key in STRATEGY_ORDER:
        if key == brief.goal:
            continue
        strategy = strategy_for(key)
        prescription = strategy.prescribe("compound", brief.strategy_input)
        assessment = strategy.assess(brief.strategy_input)
        lines.append(
            f"{GOAL_LABEL_FA[key]}: حرکت اصلی {prescription.sets} ست × {prescription.reps_fa} "
            f"با RPE {prescription.rpe} و استراحت {prescription.rest_seconds} ثانیه"
            + ("؛ حرکات اصلاحی هم اضافه می‌شد" if assessment.uses_corrective_mapping else "")
            + "."
        )
    return tuple(lines)


def build_explanation(
    *,
    brief,  # noqa: ANN001 - CoachingBrief
    assessment,  # noqa: ANN001 - StrategyAssessment
    validation,  # noqa: ANN001 - ValidationReport
    continuity,  # noqa: ANN001 - ContinuityReport
    program,  # noqa: ANN001 - Program
    extra_inputs_fa: Optional[tuple[str, ...]] = None,
    cycle=None,  # noqa: ANN001 - Cycle | None
    feedback=None,  # noqa: ANN001 - SessionFeedback | None
) -> Explanation:
    """Assemble the sheet from the artefacts of one plan."""
    rules = [
        "قاعدهٔ ایمنی پیش از هر استراتژی اجرا شد و حق وتو دارد؛ هیچ هدفی آن را دور نمی‌زند.",
        f"تجهیزات از سطح «{brief.profile.equipment}» بالاتر نمی‌رود؛ انتخاب حرکت داخل همین سطح است.",
        f"سقف شدت این برنامه RPE {brief.intensity_cap} است و هیچ حرکتی از آن بالاتر نمی‌رود.",
        f"بودجهٔ زمانی هر جلسه {brief.profile.session_minutes} دقیقه است؛ حرکات اضافی کنار گذاشته می‌شوند.",
        "برنامه پیش از تحویل اعتبارسنجی شد (تجهیزات، سقف شدت، زمان، تکرار حرکات، صداقت پاسچر).",
    ]
    inputs = list(extra_inputs_fa or ())
    if brief.dossier is not None:
        metrics = list((brief.dossier.posture or {}).get("metrics") or ())
        used = [row for row in metrics if row.get("status") == "valid"]
        inputs.append(
            f"پروندهٔ شخص با {len(used)} شاخص معتبر از {len(metrics)} شاخص کاتالوگ خوانده شد؛ "
            "شاخص ارزیابی‌نشده هیچ حرکتی تولید نکرد."
        )
        captures = list(getattr(brief.dossier, "captures", ()) or ())
        if captures:
            views = sorted({item.view for item in captures if getattr(item, "view", "")})
            inputs.append(f"{len(captures)} عکس پذیرفته‌شده از نماهای {', '.join(views) or '—'}.")
    if brief.history.records:
        inputs.append(
            f"{len(brief.history.records)} برنامهٔ قبلی در سابقهٔ همین شخص ثبت است."
        )
    limits = [
        getattr(assessment, "limits_fa", "")
        or assessment.as_dict().get("limits_fa", ""),
        identity.COACH_NOTICE_FA,
    ]
    return Explanation(
        goal=brief.goal,
        goal_label_fa=GOAL_LABEL_FA[brief.goal],
        strategy=brief.strategy.goal,
        strategy_summary_fa=brief.strategy.summary_fa,
        identity_fa=identity.COACH_TAGLINE_FA,
        assessment=assessment.as_dict(),
        safety=brief.safety.as_dict(),
        validation=validation.as_dict(),
        continuity=continuity.as_dict(),
        inputs_fa=tuple(inputs),
        rules_fa=tuple(rules),
        alternatives_fa=_alternatives(brief),
        limits_fa=tuple(limits),
        cycle_fa=tuple(getattr(cycle, "notes_fa", ()) if cycle is not None else ()),
        feedback_fa=feedback_advice_fa(feedback),
    )
