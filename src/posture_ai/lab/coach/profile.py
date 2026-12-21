"""The one canonical coaching profile.

There is exactly one profile per person, and it is the only thing that survives a
goal change. It holds identity (the anonymous key and an optional local display
name), the body and training facts, the limitations the person reported, and the
goal history with every program ever delivered.

The profile is a *coach* object, not a strategy object: no goal-specific field
lives here. A strategy receives what it needs through ``StrategyInput`` and can
never mutate the profile.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, replace
from typing import Any, Optional

from posture_ai.lab.program.contracts import (
    AgeBand,
    AthleteProfile,
    CoachInputError,
    Equipment,
    Experience,
    Goal,
)

__all__ = ["PROFILE_VERSION", "CoachProfile", "GoalRecord"]

#: Bumping this is a deliberate data migration, not a free change.
PROFILE_VERSION = "1"


def _enum(enum_type, value, field_name: str):  # noqa: ANN001, ANN202
    try:
        return enum_type(value)
    except ValueError as exc:
        raise CoachInputError(f"unknown {field_name}: {value}") from exc


@dataclass(frozen=True)
class GoalRecord:
    """One delivered program, as the profile remembers it."""

    goal: str
    program_id: str
    delivered_at: str
    strategy: str = ""

    def as_dict(self) -> dict:
        return {
            "goal": self.goal,
            "program_id": self.program_id,
            "delivered_at": self.delivered_at,
            "strategy": self.strategy,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "GoalRecord":
        return cls(
            goal=str(data.get("goal") or ""),
            program_id=str(data.get("program_id") or ""),
            delivered_at=str(data.get("delivered_at") or ""),
            strategy=str(data.get("strategy") or ""),
        )


@dataclass(frozen=True)
class CoachProfile:
    """Identity + body + training facts + the goal history. Never goal-specific data."""

    person_key: str
    display_name: str = ""
    age_band: str = AgeBand.ADULT_18_39.value
    experience: str = Experience.BEGINNER.value
    equipment: str = Equipment.BODYWEIGHT.value
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    days_per_week: int = 3
    session_minutes: int = 45
    limitations: tuple[str, ...] = ()
    #: A documented medical clearance is a *fact about the person*, not a goal
    #: setting: dropping it here would silently revoke a clearance the dossier has.
    medical_clearance: bool = False
    include_posture_emphasis: bool = True
    goals: tuple[GoalRecord, ...] = ()
    created_at: str = ""
    updated_at: str = ""
    schema_version: str = PROFILE_VERSION

    # -- construction ------------------------------------------------------
    def __post_init__(self) -> None:
        if not str(self.person_key or "").strip():
            raise CoachInputError("person_key is required")
        _enum(AgeBand, self.age_band, "age_band")
        _enum(Experience, self.experience, "experience")
        _enum(Equipment, self.equipment, "equipment")
        if not 2 <= int(self.days_per_week) <= 6:
            raise CoachInputError("days_per_week must be between 2 and 6")
        if int(self.session_minutes) not in (30, 45, 60, 75, 90):
            raise CoachInputError("session_minutes must be one of 30, 45, 60, 75, 90")
        if self.height_cm is not None and not 120 <= float(self.height_cm) <= 220:
            raise CoachInputError("height_cm is outside the supported range")
        if self.weight_kg is not None and not 35 <= float(self.weight_kg) <= 200:
            raise CoachInputError("weight_kg is outside the supported range")

    @classmethod
    def from_dossier(cls, dossier, *, now: str = "") -> "CoachProfile":  # noqa: ANN001
        """Read the profile out of one dossier — the only entry point in the pipeline."""
        person = dossier.person
        goals = dossier.goals
        safety = dossier.safety
        return cls(
            person_key=person.person_key,
            display_name=person.name or "",
            age_band=person.age_band,
            experience=getattr(goals, "experience", Experience.BEGINNER.value),
            equipment=getattr(goals, "equipment", Equipment.BODYWEIGHT.value),
            height_cm=person.height_cm,
            weight_kg=person.weight_kg,
            days_per_week=int(getattr(goals, "days_per_week", 3) or 3),
            session_minutes=int(getattr(goals, "session_minutes", 45) or 45),
            limitations=tuple(sorted(set(safety.red_flags or ()))),
            medical_clearance=bool(getattr(safety, "medical_clearance", False)),
            include_posture_emphasis=bool(getattr(goals, "include_posture_emphasis", True)),
            created_at=now,
            updated_at=now,
        )

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CoachProfile":
        if not isinstance(data, dict):
            raise CoachInputError("profile must be a JSON object")
        version = str(data.get("schema_version") or PROFILE_VERSION)
        if version != PROFILE_VERSION:
            raise CoachInputError(f"unsupported profile schema: {version}")
        return cls(
            person_key=str(data.get("person_key") or ""),
            display_name=str(data.get("display_name") or ""),
            age_band=str(data.get("age_band") or AgeBand.ADULT_18_39.value),
            experience=str(data.get("experience") or Experience.BEGINNER.value),
            equipment=str(data.get("equipment") or Equipment.BODYWEIGHT.value),
            height_cm=data.get("height_cm"),
            weight_kg=data.get("weight_kg"),
            days_per_week=int(data.get("days_per_week") or 3),
            session_minutes=int(data.get("session_minutes") or 45),
            limitations=tuple(str(item) for item in (data.get("limitations") or ())),
            medical_clearance=bool(data.get("medical_clearance", False)),
            include_posture_emphasis=bool(data.get("include_posture_emphasis", True)),
            goals=tuple(GoalRecord.from_dict(item) for item in (data.get("goals") or ())),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            schema_version=version,
        )

    # -- serialisation -----------------------------------------------------
    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "person_key": self.person_key,
            "display_name": self.display_name,
            "age_band": self.age_band,
            "experience": self.experience,
            "equipment": self.equipment,
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "days_per_week": self.days_per_week,
            "session_minutes": self.session_minutes,
            "limitations": list(self.limitations),
            "medical_clearance": self.medical_clearance,
            "include_posture_emphasis": self.include_posture_emphasis,
            "goals": [record.as_dict() for record in self.goals],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "fingerprint": self.fingerprint(),
        }

    def canonical_json(self) -> str:
        return json.dumps(self.as_dict(), ensure_ascii=False, sort_keys=True, separators=(",", ":"))

    def fingerprint(self) -> str:
        """Stable identity of the *person*, independent of goals and timestamps."""
        payload = {
            "person_key": self.person_key,
            "age_band": self.age_band,
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "limitations": list(self.limitations),
        }
        return hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest()

    # -- derived views -----------------------------------------------------
    @property
    def current_goal(self) -> Optional[str]:
        return self.goals[-1].goal if self.goals else None

    @property
    def goal_history(self) -> tuple[str, ...]:
        return tuple(record.goal for record in self.goals)

    def athlete_profile(self, goal: Goal | str) -> AthleteProfile:
        """The engine's input for one goal — built from the profile, never edited."""
        return AthleteProfile(
            goal=_enum(Goal, getattr(goal, "value", goal), "goal"),
            experience=_enum(Experience, self.experience, "experience"),
            days_per_week=self.days_per_week,
            session_minutes=self.session_minutes,
            equipment=_enum(Equipment, self.equipment, "equipment"),
            age_band=_enum(AgeBand, self.age_band, "age_band"),
            red_flags=self.limitations,
            medical_clearance=self.medical_clearance,
            include_posture_emphasis=self.include_posture_emphasis,
        )

    # -- transitions -------------------------------------------------------
    def with_goal(self, goal: Goal | str, *, program_id: str, strategy: str, now: str) -> "CoachProfile":
        """Record a delivered program; identity and history are preserved."""
        key = str(getattr(goal, "value", goal))
        record = GoalRecord(goal=key, program_id=program_id, delivered_at=now, strategy=strategy)
        return replace(self, goals=self.goals + (record,), updated_at=now)

    def merged_with(self, dossier, *, now: str = "") -> "CoachProfile":  # noqa: ANN001
        """Take the newest body/goal facts from a dossier, keep the whole history."""
        fresh = CoachProfile.from_dossier(dossier, now=now or self.updated_at)
        return replace(
            self,
            display_name=fresh.display_name or self.display_name,
            age_band=fresh.age_band,
            experience=fresh.experience,
            equipment=fresh.equipment,
            height_cm=fresh.height_cm,
            weight_kg=fresh.weight_kg,
            days_per_week=fresh.days_per_week,
            session_minutes=fresh.session_minutes,
            limitations=fresh.limitations,
            medical_clearance=fresh.medical_clearance,
            include_posture_emphasis=fresh.include_posture_emphasis,
            updated_at=now or self.updated_at,
        )

    def export(self, *, show_name: bool = False) -> dict[str, Any]:
        payload = self.as_dict()
        if not show_name:
            payload["display_name"] = ""
        return payload


def profile_field_names() -> tuple[str, ...]:
    """Names that belong to the person, not to a goal (used by the tests)."""
    return tuple(CoachProfile.__dataclass_fields__)
