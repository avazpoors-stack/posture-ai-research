"""Optional HTTP adapter for Coach v1 (FastAPI).

The core coach package is framework-free on purpose.  This module is the thin
edge a product server includes when it wants the same behaviour over HTTP:

* ``GET  /coach/options``  — Persian labels for the intake form;
* ``POST /coach/program``  — build a program from a profile and an optional
  posture snapshot.

Design rules kept from the core:

* a withheld program is a **200 response** with ``sessions: []`` — safety is a
  result, not an error;
* invalid input is a 422 with a Persian ``message_fa`` and no internal detail;
* no identifier is logged or stored;
* the response can be the raw coach document or the Badane app shape.

The router is created with :func:`create_router`, so a host application can
plug in its own JWT dependency and its own clock in tests.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from posture_ai.coach import COACH_NOTICE_FA
from posture_ai.coach.badane import to_badane_program
from posture_ai.coach.dossier import Dossier
from posture_ai.coach.contracts import (
    AgeBand,
    AthleteProfile,
    CoachInputError,
    Equipment,
    Experience,
    Goal,
)
from posture_ai.coach.generator import build_program
from posture_ai.coach.lab_bridge import snapshot_from_lab_report
from posture_ai.coach.policy import (
    AGE_LABEL_FA,
    EQUIPMENT_LABEL_FA,
    EXPERIENCE_LABEL_FA,
    GOAL_LABEL_FA,
    RED_FLAGS,
)

INVALID_INPUT_FA = "ورودی برنامه معتبر نیست؛ گزینه‌ها را دوباره انتخاب کن."
INVALID_POSTURE_FA = "گزارش پاسچر معتبر نیست؛ بدون آن هم می‌توانی برنامه بگیری."
RATE_LIMIT_FA = "سقف ساخت برنامه در امروز پر شده است؛ فردا دوباره تلاش کن."
AUTH_REQUIRED_FA = "برای ساخت برنامه باید وارد حساب شوی."


class CoachProfileIn(BaseModel):
    """Client payload; validated again by :class:`AthleteProfile`."""

    model_config = ConfigDict(extra="forbid")

    goal: str = Goal.GENERAL_FITNESS.value
    experience: str = Experience.BEGINNER.value
    days_per_week: int = 3
    session_minutes: int = 60
    equipment: str = Equipment.FULL_GYM.value
    age_band: str = AgeBand.ADULT_18_39.value
    red_flags: list[str] = Field(default_factory=list)
    medical_clearance: bool = False
    include_posture_emphasis: bool = True


class CoachProgramRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    profile: CoachProfileIn
    posture: Optional[dict[str, Any]] = None
    #: پروندهٔ هوش مصنوعی (آنتروپومتری، آزمایش گزارش‌شده، تغذیه، پرسشنامهٔ کودک).
    dossier: Optional[dict[str, Any]] = None
    format: str = "badane"


def _options_payload() -> dict[str, Any]:
    return {
        "goals": [
            {"value": item.value, "label_fa": GOAL_LABEL_FA[item.value]}
            for item in Goal
        ],
        "experience": [
            {"value": item.value, "label_fa": EXPERIENCE_LABEL_FA[item.value]}
            for item in Experience
        ],
        "equipment": [
            {"value": item.value, "label_fa": EQUIPMENT_LABEL_FA[item.value]}
            for item in Equipment
        ],
        "age_bands": [
            {"value": item.value, "label_fa": AGE_LABEL_FA[item.value]}
            for item in AgeBand
        ],
        "red_flags": [
            {
                "code": code,
                "label_fa": meta["label_fa"],
                "severity": meta["severity"],
            }
            for code, meta in RED_FLAGS.items()
        ],
        "days_per_week": {"min": 2, "max": 6, "default": 3},
        "session_minutes": [30, 45, 60, 75, 90],
        "notice_fa": COACH_NOTICE_FA,
    }


def create_router(
    *,
    current_user: Optional[Callable[..., Any]] = None,
    require_auth: bool = False,
    max_programs_per_day: int = 10,
    today: Callable[[], date] = date.today,
) -> APIRouter:
    """Build the coach router.

    Parameters
    ----------
    current_user:
        A FastAPI dependency returning the authenticated user (or ``None``).
        The host passes its own JWT dependency; when omitted, requests are
        anonymous and the router is meant for development only.
    require_auth:
        Reject anonymous callers with 401.
    max_programs_per_day:
        Per-user daily cap.  The counter is in-process on purpose; a
        multi-worker deployment should pass a shared limiter instead.
    today:
        Injectable clock for tests.
    """
    if current_user is None:

        async def _anonymous() -> None:
            return None

        user_dependency: Callable[..., Any] = _anonymous
    else:
        user_dependency = current_user

    usage: dict[tuple[str, date], int] = {}
    router = APIRouter(tags=["coach"])

    def _user_id(user: Any) -> str:
        if user is None:
            return "anonymous"
        if isinstance(user, str):
            return user or "user"
        for attribute in ("public_id", "id", "username"):
            value = getattr(user, attribute, None)
            if value:
                return str(value)
        if isinstance(user, dict):
            for key in ("public_id", "id", "username"):
                if user.get(key):
                    return str(user[key])
        return "user"

    def _guard(user: Any) -> str:
        if require_auth and user is None:
            raise HTTPException(
                status_code=401,
                detail={"code": "auth_required", "message_fa": AUTH_REQUIRED_FA},
            )
        key = (_user_id(user), today())
        used = usage.get(key, 0)
        if used >= max_programs_per_day:
            raise HTTPException(
                status_code=429,
                detail={"code": "coach_rate_limited", "message_fa": RATE_LIMIT_FA},
            )
        usage[key] = used + 1
        return key

    @router.get("/coach/options")
    def coach_options() -> dict[str, Any]:
        """Form labels only; no personal data, safe to cache."""
        return _options_payload()

    @router.post("/coach/program")
    def coach_program(
        payload: CoachProgramRequest,
        user: Any = Depends(user_dependency),
    ) -> dict[str, Any]:
        if payload.format not in ("badane", "raw"):
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "coach_format_invalid",
                    "message_fa": "قالب خروجی پشتیبانی نمی‌شود.",
                },
            )
        _guard(user)

        try:
            profile = AthleteProfile.from_dict(payload.profile.model_dump())
        except CoachInputError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "coach_input_invalid", "message_fa": INVALID_INPUT_FA},
            ) from exc

        snapshot = None
        if payload.posture is not None:
            try:
                snapshot = snapshot_from_lab_report(payload.posture)
            except (CoachInputError, ValueError, KeyError, TypeError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail={
                        "code": "coach_posture_invalid",
                        "message_fa": INVALID_POSTURE_FA,
                    },
                ) from exc

        dossier = None
        if payload.dossier is not None:
            dossier = Dossier.from_dict(payload.dossier)
            if dossier.is_empty:
                dossier = None

        program = build_program(profile, posture=snapshot, dossier=dossier)
        document = (
            to_badane_program(program)
            if payload.format == "badane"
            else program.as_dict()
        )
        return {
            "status": program.status.value,
            "program": document,
            "notice_fa": COACH_NOTICE_FA,
        }

    return router
