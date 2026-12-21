"""The dossier, its program, its cycle and its erasure.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


from typing import Optional


from posture_ai.lab.image_service import (
    ImageRejected,
)
from posture_ai.lab.dossier import Dossier, DossierError, dossier_from_capture_set

from .state import _repository
from .capture_routes import _require_set
from .errors import _weeks_param


def dossier_build_payload(payload: dict, *, save: Optional[bool] = None) -> dict:
    """Build the dossier from a session (or from a posted dossier) and store it.

    Two shapes are accepted, on purpose:

    * ``{"set_id": ..., "person": ..., "goals": ..., "safety": ..., "context": ...}``
      — the normal path, dossier built from the analysed photos;
    * ``{"dossier": {...}}`` — a complete dossier from a client or a tool.
    """
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    if isinstance(payload.get("dossier"), dict):
        try:
            dossier = Dossier.from_dict(payload["dossier"])
        except DossierError as exc:
            raise ImageRejected(f"invalid_dossier:{exc}") from exc
    else:
        capture_set = _require_set(payload)
        try:
            dossier = dossier_from_capture_set(
                capture_set,
                person=payload.get("person") or {"person_key": ""},
                goals=payload.get("goals") or {},
                safety=payload.get("safety") or {},
                context=payload.get("context") or {},
                dossier_id=payload.get("dossier_id") or "",
            )
        except DossierError as exc:
            raise ImageRejected(f"invalid_dossier:{exc}") from exc
    should_save = bool(payload.get("save", True)) if save is None else save
    stored = False
    if should_save:
        with _repository(payload) as repository:
            repository.save_dossier(dossier)
        stored = True
    return {
        "dossier": dossier.as_dict(),
        "dossier_id": dossier.dossier_id,
        "content_sha256": dossier.content_sha256(),
        "posture_source": dossier.posture.get("source"),
        "metrics": dossier.posture.get("metrics", []),
        "dispersion_fa": dossier.posture.get("dispersion_fa", []),
        "notes_fa": list(dossier.notes_fa()),
        "referral_fa": list(dossier.referral_fa()),
        "saved": stored,
    }


def _program_response(
    dossier_id: str,
    program,  # noqa: ANN001
    *,
    stored: bool,
    coach=None,
    explanation=None,  # noqa: ANN001
) -> dict:
    from posture_ai.lab.program import render_program_html_fa, render_program_markdown_fa

    markdown = render_program_markdown_fa(program)
    html_body = render_program_html_fa(program)
    if explanation is not None:
        # The printed or downloaded program answers "why" too, not only the screen.
        markdown = explanation.attach_markdown(markdown)
        html_body = explanation.attach_html(html_body)
    payload = {
        "stored": stored,
        "dossier_id": dossier_id,
        "program_id": program.program_id,
        "status": program.status.value,
        "status_label_fa": program.status_label_fa,
        "program": program.as_dict(),
        "markdown": markdown,
        "html": html_body,
        "withheld_reason_fa": list(program.withheld_reason_fa),
        "withheld_actions_fa": list(program.withheld_actions_fa),
        "safety_fa": list(program.safety_fa),
        "dossier_referral_fa": list(program.dossier_referral_fa),
    }
    if coach is not None:
        payload["coach"] = coach
    return payload


def _coach_response(result) -> dict:  # noqa: ANN001 - CoachingResult
    """The coaching envelope: one identity, one goal, one explanation per delivery."""
    from posture_ai.lab.program.policy import GOAL_LABEL_FA

    return {
        "decision_id": result.decision_id,
        "person_key": result.profile.person_key,
        "profile_fingerprint": result.profile_fingerprint,
        "goal": result.goal,
        "strategy": result.brief.strategy.goal,
        "strategy_label_fa": result.brief.strategy.label_fa,
        "goal_history": list(result.profile.goal_history),
        "goals_available": list(result.switchable_goals),
        "safety": result.brief.safety.as_dict(),
        "validation": result.validation.as_dict(),
        "continuity": result.continuity.as_dict(),
        "explanation": result.explanation.as_dict(),
        "explanation_markdown": result.explanation.markdown_fa(),
        "identity": result.explanation.identity_fa,
        "goal_labels_fa": dict(GOAL_LABEL_FA),
        "cycle": result.cycle.as_dict() if getattr(result, "cycle", None) is not None else None,
    }


def _cycle_response(result) -> dict:  # noqa: ANN001 - CoachingResult
    """Every week as its own document, plus the cycle's own summary."""
    from posture_ai.lab.program import render_program_html_fa, render_program_markdown_fa

    cycle = getattr(result, "cycle", None)
    if cycle is None:
        return {
            "cycle_id": "",
            "weeks": [
                {
                    "index": 1,
                    "label_fa": "هفتهٔ ۱",
                    "program_id": result.program.program_id,
                    "status": result.program.status.value,
                    "total_weekly_sets": result.program.total_weekly_sets,
                    "is_deload": False,
                    "note_fa": "",
                    "markdown": "",
                    "html": "",
                }
            ],
            "notes_fa": [],
        }
    deload_indexes = {plan.index for plan in cycle.plans if plan.is_deload}
    weeks = []
    for week in cycle.weeks:
        markdown = render_program_markdown_fa(week)
        html_body = render_program_html_fa(week)
        if week is result.program:
            # The first week is the delivered plan: its document carries the sheet.
            markdown = result.explanation.attach_markdown(markdown)
            html_body = result.explanation.attach_html(html_body)
        weeks.append(
            {
                "index": week.week_index,
                "label_fa": week.week_label_fa,
                "program_id": week.program_id,
                "status": week.status.value,
                "total_weekly_sets": week.total_weekly_sets,
                "is_deload": week.week_index in deload_indexes,
                "note_fa": week.week_note_fa,
                "markdown": markdown,
                "html": html_body,
            }
        )
    return {"cycle_id": cycle.cycle_id, "weeks": weeks, "notes_fa": list(cycle.notes_fa)}


def dossier_program_payload(payload: dict) -> dict:
    """Build (and store) the program for a saved dossier — no second form."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    return dossier_program_for(
        payload.get("dossier_id"),
        payload=payload,
        save=True,
        goal=payload.get("goal") or None,
        weeks=_weeks_param(payload.get("weeks")),
    )


def dossier_program_for(
    dossier_id,  # noqa: ANN001
    *,
    payload: Optional[dict] = None,
    save: bool = True,
    goal: Optional[str] = None,
    weeks: Optional[int] = None,
) -> dict:
    """The program of one dossier, by id — built by the central coach.

    The coach is deterministic, so a stored program can be re-rendered by simply
    planning again from the dossier: the ``program_id`` comes out the same. The
    optional ``goal`` selects one of the six strategies for the *same* person;
    identity, profile, safety rules and history are untouched by that switch.
    """
    dossier_id = str(dossier_id or "").strip()
    if not dossier_id:
        raise ImageRejected("missing_dossier")
    from posture_ai.lab.coach import plan_program
    from posture_ai.lab.program.strategies import UnknownGoalError

    with _repository(payload) as repository:
        dossier = repository.get_dossier(dossier_id)
        if dossier is None:
            raise ImageRejected("dossier_not_found")
        try:
            result = plan_program(
                dossier,
                goal=goal,
                weeks=weeks,
                repository=repository,
                persist=save,
            )
        except UnknownGoalError as exc:
            raise ImageRejected("unknown_goal") from exc
        stored = any(
            row["program_id"] == result.program.program_id
            for row in repository.list_programs(dossier_id)
        )
    payload = _program_response(
        dossier_id,
        result.program,
        stored=stored,
        coach=_coach_response(result),
        explanation=result.explanation,
    )
    payload["cycle"] = _cycle_response(result)
    return payload


def dossier_list_payload(limit: int = 20, *, payload: Optional[dict] = None) -> dict:
    """Saved dossiers, newest first — ids and counts, never a display name."""
    limit = max(1, min(100, int(limit)))
    with _repository(payload) as repository:
        rows = repository.list_dossiers(limit=limit)
        total = repository.count("dossiers")
    return {
        "dossiers": [
            {
                "dossier_id": row["dossier_id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "captures": row["captures"],
                "programs": row["programs"],
                "content_sha256": row["content_sha256"],
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
    }


def dossier_get_payload(dossier_id: str, *, show_name: bool = False) -> dict:
    if not dossier_id:
        raise ImageRejected("missing_dossier")
    with _repository() as repository:
        dossier = repository.get_dossier(dossier_id)
        if dossier is None:
            raise ImageRejected("dossier_not_found")
        programs = repository.list_programs(dossier_id)
    return {
        "dossier": dossier.for_export(show_name=show_name),
        "dossier_id": dossier.dossier_id,
        "content_sha256": dossier.content_sha256(),
        "programs": programs,
        "notes_fa": list(dossier.notes_fa()),
        "referral_fa": list(dossier.referral_fa()),
    }


def dossier_delete_payload(dossier_id: str) -> dict:
    if not dossier_id:
        raise ImageRejected("missing_dossier")
    with _repository() as repository:
        deleted = repository.delete_dossier(dossier_id)
    return {"dossier_id": dossier_id, "deleted": deleted}


def person_delete_payload(person_key: str, *, payload: Optional[dict] = None) -> dict:
    """Forget one person completely: dossiers, programs, decisions and profile."""
    person_key = str(person_key or "").strip()
    if not person_key:
        raise ImageRejected("missing_person")
    with _repository(payload) as repository:
        if repository.get_person(person_key) is None and repository.get_coach_profile(person_key) is None:
            raise ImageRejected("person_not_found")
        result = repository.delete_person(person_key)
    return {"deleted": True, **result}
