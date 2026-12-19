"""Session feedback and the person card.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


from typing import Optional


from posture_ai.lab.image_service import (
    ImageRejected,
)

from .state import _repository


def coach_feedback_save(person_key: str, payload: dict) -> dict:
    """Record how a session went. Four words, one optional sentence, no numbers."""
    from posture_ai.lab.coach.feedback import FEELINGS, feedback_advice_fa, normalize_felt
    from posture_ai.lab.coach.feedback import SessionFeedback

    person_key = str(person_key or "").strip()
    if not person_key:
        raise ImageRejected("missing_person")
    body = payload or {}
    felt = normalize_felt(body.get("felt"))
    if felt not in FEELINGS:
        raise ImageRejected("invalid_feedback")
    try:
        week_index = int(body.get("week_index") or 1)
    except (TypeError, ValueError):
        raise ImageRejected("invalid_feedback") from None
    with _repository(body) as repository:
        if repository.get_coach_profile(person_key) is None:
            raise ImageRejected("person_not_found")
        row = repository.save_feedback(
            person_key,
            felt,
            program_id=str(body.get("program_id") or ""),
            week_index=max(1, min(8, week_index)),
            note_fa=str(body.get("note_fa") or ""),
            occurred_at=(str(body.get("occurred_at")) if body.get("occurred_at") else None),
        )
        latest = repository.latest_feedback(person_key)
    record = SessionFeedback.from_row(row)
    return {
        "saved": True,
        "feedback": record.as_dict(),
        "advice_fa": list(feedback_advice_fa(SessionFeedback.from_row(latest)) if latest else ()),
    }


def coach_profile_payload(person_key: str, *, payload: Optional[dict] = None) -> dict:
    """One person's canonical profile, goal history and recent decisions."""
    person_key = str(person_key or "").strip()
    if not person_key:
        raise ImageRejected("missing_person")
    with _repository(payload) as repository:
        profile = repository.get_coach_profile(person_key)
        if profile is None:
            raise ImageRejected("person_not_found")
        decisions = repository.decisions_for_person(person_key, limit=10)
        programs = repository.programs_for_person(person_key, limit=10)
        feedback = repository.feedback_for_person(person_key, limit=10)
    return {
        "person_key": person_key,
        "profile": profile,
        "decisions": decisions,
        "feedback": feedback,
        "latest_feedback": feedback[0] if feedback else None,
        "programs": [
            {
                "program_id": row.get("program_id"),
                "goal": row.get("goal"),
                "strategy": row.get("strategy"),
                "status": row.get("status"),
                "created_at": row.get("created_at"),
                "weekly_sets": row.get("weekly_sets"),
            }
            for row in programs
        ],
    }
