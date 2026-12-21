"""The central coaching intelligence: one orchestrator for all six goals.

Nothing else in the system decides what a person receives. The order is fixed:

1. **identity** — load the canonical profile (or create it from the dossier) and
   merge the newest facts; the person never changes identity when the goal does;
2. **goal & context** — resolve the requested goal and its strategy from the one
   registry, and assemble the brief (profile, dossier, history, safety);
3. **safety** — screen before anything else; a veto stops the strategy pipeline
   and the delivery is the refusal itself, with referral actions;
4. **strategy** — call the specialised assessment and programming rules of that
   one goal through the shared engine;
5. **validation** — prove the program respects equipment tiers, effort ceilings,
   the time budget, uniqueness and honesty about posture; errors stop delivery;
6. **continuity** — relate the plan to the previous one for this person;
7. **explanation** — write why, from the very objects used to build it;
8. **persistence** — profile, program run and decision row, one transaction each.

Switching the goal re-enters this same function with a different strategy; the
profile, the history and the safety rules are untouched (the architecture
acceptance test).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Optional

from posture_ai.lab.coach import identity
from posture_ai.lab.coach.brief import CoachingBrief
from posture_ai.lab.coach.continuity import ContinuityReport, compare
from posture_ai.lab.coach.explanation import Explanation, build_explanation
from posture_ai.lab.coach.history import TrainingHistory
from posture_ai.lab.coach.profile import CoachProfile
from posture_ai.lab.coach.safety import SafetyVerdict, SafetyVeto, evaluate
from posture_ai.lab.coach.validation import (
    ProgramValidationError,
    ValidationReport,
    validate_program,
)
from posture_ai.lab.program.contracts import (
    CoachInputError,
    Goal,
    PostureSnapshot,
    Program,
    ProgramStatus,
)
from posture_ai.lab.coach.feedback import SessionFeedback, hold_ramp
from posture_ai.lab.program.cycle import DEFAULT_WEEKS, Cycle, build_cycle
from posture_ai.lab.program.readiness import AdjustmentError, validate_adjustment
from posture_ai.lab.program.generator import build_program
from posture_ai.lab.program.policy import GOAL_LABEL_FA
from posture_ai.lab.program.text import fa_digits
from posture_ai.lab.program.safety import rpe_cap, screen
from posture_ai.lab.program.strategies import GoalStrategy, StrategyInput, strategy_for

__all__ = ["CentralCoach", "CoachingResult", "plan_program"]

DECISION_VERSION = "coach-decision/1"


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _canonical(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


@dataclass(frozen=True)
class CoachingResult:
    """Everything one delivery produces, in the order the reader needs it."""

    profile: CoachProfile
    program: Program
    brief: CoachingBrief
    assessment: dict
    explanation: Explanation
    validation: ValidationReport
    continuity: ContinuityReport
    decision_id: str
    stored: bool = False
    cycle: Optional[Cycle] = None
    feedback: Optional[SessionFeedback] = None

    @property
    def status(self) -> str:
        return self.program.status.value

    @property
    def profile_fingerprint(self) -> str:
        return self.profile.fingerprint()

    @property
    def goal(self) -> str:
        return self.brief.goal

    @property
    def switchable_goals(self) -> tuple[str, ...]:
        """The goals this person can move to without losing anything."""
        return tuple(
            key for key in ("health", "corrective", "general_fitness", "fat_loss", "hypertrophy", "strength")
            if key != self.goal
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "decision_id": self.decision_id,
            "person_key": self.profile.person_key,
            "goal": self.goal,
            "status": self.status,
            "strategy": self.brief.strategy.goal,
            "profile_fingerprint": self.profile.fingerprint(),
            "goal_history": list(self.profile.goal_history),
            "program": self.program.as_dict(),
            "safety": self.brief.safety.as_dict(),
            "validation": self.validation.as_dict(),
            "continuity": self.continuity.as_dict(),
            "explanation": self.explanation.as_dict(),
            "identity": identity.identity_payload(),
            "cycle": self.cycle.as_dict() if self.cycle is not None else None,
            "feedback": self.feedback.as_dict() if self.feedback is not None else None,
            "stored": self.stored,
        }


class CentralCoach:
    """The one coaching authority for one person (built from one dossier)."""

    def __init__(
        self,
        dossier,  # noqa: ANN001 - Dossier
        *,
        repository: Any = None,
        now: Optional[str] = None,
    ) -> None:
        if dossier is None:
            raise CoachInputError("a dossier is required to coach")
        self.dossier = dossier
        self.repository = repository
        self._now = now or _now()

    # -- identity ---------------------------------------------------------
    def _stored_profile(self) -> Optional[CoachProfile]:
        if self.repository is None:
            return None
        payload = self.repository.get_coach_profile(self.dossier.person.person_key)
        if payload is None:
            return None
        return CoachProfile.from_dict(payload)

    def profile(self) -> CoachProfile:
        """Canonical profile: the stored one, merged with the newest dossier facts."""
        stored = self._stored_profile()
        fresh = CoachProfile.from_dossier(self.dossier, now=self._now)
        if stored is None:
            return fresh
        merged = stored.merged_with(self.dossier, now=self._now)
        if merged.fingerprint() != stored.fingerprint():
            # The body/limitations changed: that is a new identity, not a new goal.
            merged = CoachProfile(
                person_key=merged.person_key,
                display_name=merged.display_name,
                age_band=merged.age_band,
                experience=merged.experience,
                equipment=merged.equipment,
                height_cm=merged.height_cm,
                weight_kg=merged.weight_kg,
                days_per_week=merged.days_per_week,
                session_minutes=merged.session_minutes,
                limitations=merged.limitations,
                medical_clearance=merged.medical_clearance,
                include_posture_emphasis=merged.include_posture_emphasis,
                goals=stored.goals,
                created_at=stored.created_at or self._now,
                updated_at=self._now,
            )
        return merged

    def last_feedback(self) -> Optional[SessionFeedback]:
        """The person's most recent report, or ``None`` when they never gave one.

        Feedback is read from storage only; a caller cannot inject a "feeling" and
        a stored report cannot change any cap — it can only hold the volume wave.
        """
        if self.repository is None:
            return None
        reader = getattr(self.repository, "latest_feedback", None)
        if reader is None:
            return None
        row = reader(self.dossier.person.person_key)
        return SessionFeedback.from_row(row) if row else None

    def history(self) -> TrainingHistory:
        if self.repository is None:
            return TrainingHistory()
        rows = self.repository.programs_for_person(self.dossier.person.person_key)
        return TrainingHistory.from_rows(rows)

    # -- the plan ---------------------------------------------------------
    def plan(
        self,
        goal: Optional[Goal | str] = None,
        *,
        weeks: int = DEFAULT_WEEKS,
        persist: bool = True,
    ) -> CoachingResult:
        profile = self.profile()
        chosen_goal = str(getattr(goal, "value", goal) or self._requested_goal())
        strategy = strategy_for(chosen_goal)  # raises on an unknown goal, never guesses
        athlete = profile.athlete_profile(chosen_goal)

        # 1) safety first: the verdict exists before any strategy is consulted.
        decision = screen(athlete)
        verdict = evaluate(athlete)
        cap = rpe_cap(athlete, decision)
        if self.dossier is not None:
            cap = max(4, cap + self.dossier.rpe_cap_delta())

        history = self.history()
        last_feedback = self.last_feedback()
        posture = self._posture()
        data = StrategyInput(
            goal=chosen_goal,
            experience=profile.experience,
            session_minutes=profile.session_minutes,
            days_per_week=profile.days_per_week,
            equipment=profile.equipment,
            age_band=profile.age_band,
            conservative=decision.conservative,
            include_posture_emphasis=profile.include_posture_emphasis,
            posture_available=bool(
                posture is not None and any(getattr(item, "value", None) is not None for item in posture.measurements)
            ),
            intensity_cap=cap,
            reported_findings=tuple((getattr(self.dossier, "context", None) or {}).get("lab_reported", ())),
        )
        brief = CoachingBrief(
            profile=profile,
            goal=chosen_goal,
            strategy=strategy,
            athlete=athlete,
            safety=verdict,
            history=history,
            intensity_cap=cap,
            strategy_input=data,
            dossier=self.dossier,
            posture=posture,
        )

        # 2) the specialised assessment runs only when safety allows a program.
        assessment = (
            strategy.assess(data)
            if not verdict.veto
            else self._withheld_assessment(strategy, data, verdict)
        )

        # 3) the shared engine builds; the strategy only supplies its rules.
        #    A cycle is N weeks of the same plan: same seed, same exercises, a
        #    shared volume wave, and a deload that can only lower effort.
        # The end-of-cycle answers outrank the ramp: "hold" and "light week" both stop
        # the progress weeks from adding a set, and the program says why.
        try:
            verdict_holds = validate_adjustment(
                (getattr(self.dossier, "context", None) or {}).get("cycle_adjustment")
            ) in {"hold", "light_week"}
        except AdjustmentError:
            verdict_holds = False
        cycle = (
            build_cycle(
                athlete,
                posture,
                self.dossier,
                weeks=weeks,
                strategy=strategy,
                hold=hold_ramp(last_feedback) or verdict_holds,
            )
            if weeks > 1
            else None
        )
        program = cycle.base if cycle is not None else build_program(
            athlete, posture, self.dossier, strategy=strategy
        )
        if verdict.veto:
            # A veto is not advisory: if the engine ever produced days here, the
            # coach refuses to continue instead of delivering them.
            if program.days or program.status is not ProgramStatus.WITHHELD_FOR_SAFETY:
                raise SafetyVeto("a veto produced a program with training days")
        else:
            if program.status is ProgramStatus.WITHHELD_FOR_SAFETY:
                raise SafetyVeto("the engine withheld a program that safety allowed")

        # 4) validation before delivery — every week of the cycle, not just the first.
        week_reports = [validate_program(program, brief)]
        if cycle is not None:
            week_reports += [validate_program(week, brief) for week in cycle.weeks[1:]]
        errors = tuple(error for item in week_reports for error in item.errors)
        if errors:
            raise ProgramValidationError(errors)
        warnings = tuple(
            f"هفتهٔ {fa_digits(str(index + 1))}: {warning}"
            for index, item in enumerate(week_reports)
            for warning in item.warnings
        )
        report = ValidationReport(
            errors=(),
            warnings=warnings,
            checks=week_reports[0].checks,
        )

        # 5) continuity with the previous program of this person. Determinism means a
        # re-delivery can reproduce the same program_id; that is reported as "your
        # previous plan, unchanged", never as "first program" and never as progress.
        previous = history.previous_excluding(program.program_id)
        anchor = previous
        if anchor is None and history.last is not None and history.last.program_id == program.program_id:
            anchor = history.last
        previous_for_goal = history.last_for_goal(chosen_goal)
        if previous_for_goal is not None and previous_for_goal.program_id == program.program_id:
            previous_for_goal = None
        volume_anchor = previous_for_goal or anchor
        continuity = compare(
            program,
            previous_program_id=anchor.program_id if anchor else None,
            previous_goal=anchor.goal if anchor else None,
            previous_weekly_sets=volume_anchor.weekly_sets if volume_anchor else None,
            previous_program_id_of_this=anchor.program_id if anchor else None,
        )

        # 6) explanation from the same objects.
        if hasattr(assessment, "as_dict"):
            assessment_dict = assessment.as_dict()
        else:  # a veto returns a plain dict, already reader-facing
            assessment_dict = dict(assessment)
        explanation = build_explanation(
            brief=brief,
            assessment=assessment if hasattr(assessment, "as_dict") else _DictAssessment(assessment_dict),
            validation=report,
            continuity=continuity,
            program=program,
            cycle=cycle,
            feedback=last_feedback,
        )
        decision_id = self._decision_id(program, chosen_goal)

        stored = False
        delivered_profile = profile
        if persist and self.repository is not None:
            # The dossier is the source of truth for the person and the captures;
            # a program row points at it, so it must exist first.
            self.repository.save_dossier(self.dossier)
            self.repository.save_coach_profile(profile.as_dict())
            for week_program in (cycle.weeks if cycle is not None else (program,)):
                self.repository.save_program(
                    self.dossier.dossier_id,
                    week_program,
                    inputs_sha256=self.dossier.content_sha256(),
                    goal=chosen_goal,
                    strategy=strategy.goal,
                    decision_id=decision_id,
                    cycle_id=cycle.cycle_id if cycle is not None else "",
                    week_index=week_program.week_index,
                )
            self.repository.save_coach_decision(
                {
                    "decision_id": decision_id,
                    "person_key": profile.person_key,
                    "dossier_id": self.dossier.dossier_id,
                    "program_id": program.program_id,
                    "goal": chosen_goal,
                    "strategy": strategy.goal,
                    "created_at": self._now,
                    "previous_program_id": anchor.program_id if anchor else None,
                    "safety_json": _canonical(verdict.as_dict()),
                    "validation_json": _canonical(report.as_dict()),
                    "explanation_json": _canonical(explanation.as_dict()),
                    "version": DECISION_VERSION,
                }
            )
            delivered_profile = profile.with_goal(
                chosen_goal,
                program_id=program.program_id,
                strategy=strategy.goal,
                now=self._now,
            )
            self.repository.save_coach_profile(delivered_profile.as_dict())
            stored = True

        return CoachingResult(
            profile=delivered_profile,
            program=program,
            brief=brief,
            assessment=assessment_dict,
            explanation=explanation,
            validation=report,
            continuity=continuity,
            decision_id=decision_id,
            stored=stored,
            cycle=cycle,
            feedback=last_feedback,
        )

    def switch_goal(self, goal: Goal | str, *, persist: bool = True) -> CoachingResult:
        """Move to another goal without losing identity, profile, history or safety."""
        return self.plan(goal, persist=persist)

    # -- helpers ----------------------------------------------------------
    def _requested_goal(self) -> str:
        requested = str(getattr(self.dossier.goals, "goal", "") or "")
        if requested in GOAL_LABEL_FA:
            return requested
        return Goal.HEALTH.value

    def _posture(self) -> Optional[PostureSnapshot]:
        metrics = list((self.dossier.posture or {}).get("metrics") or ())
        if not metrics:
            return None
        from posture_ai.lab.program.bridge import snapshot_from_lab_report

        try:
            return snapshot_from_lab_report({"metrics": metrics})
        except CoachInputError:
            return None

    def _withheld_assessment(self, strategy: GoalStrategy, data: StrategyInput, verdict: SafetyVerdict) -> dict:
        """A veto skips programming; the sheet still says what would have been built."""
        return {
            "goal": data.goal,
            "label_fa": GOAL_LABEL_FA[data.goal],
            "focus_fa": "به دلیل وتوی ایمنی، هیچ مسیر تمرینی اجرا نشد و هیچ حرکتی انتخاب نشد.",
            "uses_posture": False,
            "uses_corrective_mapping": False,
            "priority_muscles": [],
            "evidence_fa": [identity.safety_refusal_fa()] + list(verdict.reasons_fa[:3]),
            "limits_fa": "بدون تأیید پزشک یا فیزیوتراپیست، برنامه‌ای صادر نمی‌شود.",
        }

    def _decision_id(self, program: Program, goal: str) -> str:
        payload = {
            "person_key": self.dossier.person.person_key,
            "dossier": self.dossier.content_sha256(),
            "program_id": program.program_id,
            "goal": goal,
            "version": DECISION_VERSION,
        }
        return "dec_" + hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class _DictAssessment:
    """Thin wrapper so a pre-rendered assessment dict fits the explanation builder."""

    payload: dict

    def as_dict(self) -> dict:
        return dict(self.payload)

    @property
    def limits_fa(self) -> str:
        return str(self.payload.get("limits_fa") or "")


def plan_program(
    dossier,  # noqa: ANN001
    *,
    goal: Optional[Goal | str] = None,
    weeks: Optional[int] = None,
    repository: Any = None,
    persist: bool = True,
    now: Optional[str] = None,
) -> CoachingResult:
    """One call in, one delivered (or refused) program out."""
    return CentralCoach(dossier, repository=repository, now=now).plan(
        goal, weeks=weeks or DEFAULT_WEEKS, persist=persist
    )
