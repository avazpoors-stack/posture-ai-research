"""Immutable data contracts for the Coach v1 program builder.

Two integrity rules shape these types:

1. a ``valid`` measurement must carry a finite number;
2. a ``not_assessable`` measurement must carry ``None`` — never a zero and never
   a guessed number.

The program builder refuses requests that break either rule.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isfinite
from typing import Any, Optional, TypeVar

from posture_ai.lab.program.policy import (
    AGE_LABEL_FA,
    EQUIPMENT_LABEL_FA,
    EXPERIENCE_LABEL_FA,
    GOAL_LABEL_FA,
    POSTURE_METRIC_NAME_FA,
    POSTURE_METRIC_UNIT,
    RED_FLAG_CODES,
)


class CoachInputError(ValueError):
    """Invalid program request; the message is safe to show to the user."""


class Goal(str, Enum):
    """اهداف تمرین — سلامت‌محور، از سلامتی تا عملکرد.

    ترتیب همین enum ترتیب نمایش در رابط کاربری است: ابزارهای سلامت اول
    (سلامت عمومی، اصلاح ناهنجاری)، بعد آمادگی، و در آخر اهداف عملکردی
    (عضله‌سازی/قدرت). نرم‌افزار سلامت‌محور است، نه ورزش‌محور.
    """

    HEALTH = "health"
    CORRECTIVE = "corrective"
    GENERAL_FITNESS = "general_fitness"
    FAT_LOSS = "fat_loss"
    HYPERTROPHY = "hypertrophy"
    STRENGTH = "strength"


class Experience(str, Enum):
    BEGINNER = "beginner"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class Equipment(str, Enum):
    BODYWEIGHT = "bodyweight"
    DUMBBELLS = "dumbbells"
    BARBELL = "barbell"
    MACHINES = "machines"
    FULL_GYM = "full_gym"


class AgeBand(str, Enum):
    UNDER_18 = "under_18"
    ADULT_18_39 = "adult_18_39"
    ADULT_40_59 = "adult_40_59"
    ADULT_60_PLUS = "adult_60_plus"


class ProgramStatus(str, Enum):
    READY = "ready"
    WITHHELD_FOR_SAFETY = "withheld_for_safety"


class MeasurementStatus(str, Enum):
    VALID = "valid"
    NOT_ASSESSABLE = "not_assessable"


PROGRAM_STATUS_LABEL_FA = {
    ProgramStatus.READY: "برنامه آمادهٔ اجراست",
    ProgramStatus.WITHHELD_FOR_SAFETY: "به دلیل ایمنی، برنامه صادر نشد",
}

_ENUM_FIELDS = (
    ("goal", Goal),
    ("experience", Experience),
    ("equipment", Equipment),
    ("age_band", AgeBand),
)


_EnumT = TypeVar("_EnumT", bound=Enum)


def _enum_from_value(enum_type: type[_EnumT], value: Any, field_name: str) -> _EnumT:
    if isinstance(value, enum_type):
        return value
    if isinstance(value, str):
        try:
            return enum_type(value)
        except ValueError as exc:
            allowed = ", ".join(item.value for item in enum_type)
            raise CoachInputError(f"{field_name} must be one of: {allowed}") from exc
    raise CoachInputError(f"{field_name} must be a string value")


def _number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CoachInputError("measurement value must be a number")
    number = float(value)
    if not isfinite(number):
        raise CoachInputError("measurement value must be finite")
    return number


@dataclass(frozen=True)
class AthleteProfile:
    """What the user asks for. No personal identifiers are accepted or stored."""

    goal: Goal = Goal.GENERAL_FITNESS
    experience: Experience = Experience.BEGINNER
    days_per_week: int = 3
    session_minutes: int = 60
    equipment: Equipment = Equipment.FULL_GYM
    age_band: AgeBand = AgeBand.ADULT_18_39
    red_flags: tuple[str, ...] = ()
    medical_clearance: bool = False
    include_posture_emphasis: bool = True

    def __post_init__(self) -> None:
        for field_name, enum_type in _ENUM_FIELDS:
            value = getattr(self, field_name)
            if not isinstance(value, enum_type):
                raise CoachInputError(f"{field_name} must be a {enum_type.__name__}")
        if isinstance(self.days_per_week, bool) or not isinstance(self.days_per_week, int):
            raise CoachInputError("days_per_week must be an integer")
        if not 2 <= self.days_per_week <= 6:
            raise CoachInputError("days_per_week must be between 2 and 6")
        if isinstance(self.session_minutes, bool) or not isinstance(self.session_minutes, int):
            raise CoachInputError("session_minutes must be an integer")
        if self.session_minutes not in (30, 45, 60, 75, 90):
            raise CoachInputError("session_minutes must be one of 30, 45, 60, 75, 90")
        if isinstance(self.medical_clearance, bool) is False:
            raise CoachInputError("medical_clearance must be a boolean")

        flags = self.red_flags
        if isinstance(flags, str) or not isinstance(flags, (tuple, list)):
            raise CoachInputError("red_flags must be a list of flag codes")
        cleaned = tuple(flags)
        unknown = [flag for flag in cleaned if flag not in RED_FLAG_CODES]
        if unknown:
            raise CoachInputError("unknown red flag: " + ", ".join(sorted(unknown)))
        if len(set(cleaned)) != len(cleaned):
            raise CoachInputError("red_flags must not contain duplicates")
        object.__setattr__(self, "red_flags", cleaned)

    @property
    def goal_label_fa(self) -> str:
        return GOAL_LABEL_FA[self.goal.value]

    @property
    def experience_label_fa(self) -> str:
        return EXPERIENCE_LABEL_FA[self.experience.value]

    @property
    def equipment_label_fa(self) -> str:
        return EQUIPMENT_LABEL_FA[self.equipment.value]

    @property
    def age_label_fa(self) -> str:
        return AGE_LABEL_FA[self.age_band.value]

    def as_dict(self) -> dict[str, Any]:
        return {
            "goal": self.goal.value,
            "experience": self.experience.value,
            "days_per_week": self.days_per_week,
            "session_minutes": self.session_minutes,
            "equipment": self.equipment.value,
            "age_band": self.age_band.value,
            "red_flags": list(self.red_flags),
            "medical_clearance": self.medical_clearance,
            "include_posture_emphasis": self.include_posture_emphasis,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "AthleteProfile":
        if not isinstance(data, dict):
            raise CoachInputError("profile must be a JSON object")
        unknown = set(data) - {
            "goal",
            "experience",
            "days_per_week",
            "session_minutes",
            "equipment",
            "age_band",
            "red_flags",
            "medical_clearance",
            "include_posture_emphasis",
        }
        if unknown:
            raise CoachInputError("unknown profile field: " + ", ".join(sorted(unknown)))
        defaults = cls()
        return cls(
            goal=_enum_from_value(Goal, data.get("goal", defaults.goal.value), "goal"),
            experience=_enum_from_value(
                Experience, data.get("experience", defaults.experience.value), "experience"
            ),
            days_per_week=data.get("days_per_week", defaults.days_per_week),
            session_minutes=data.get("session_minutes", defaults.session_minutes),
            equipment=_enum_from_value(
                Equipment, data.get("equipment", defaults.equipment.value), "equipment"
            ),
            age_band=_enum_from_value(AgeBand, data.get("age_band", defaults.age_band.value), "age_band"),
            red_flags=tuple(data.get("red_flags", ()) or ()),
            medical_clearance=bool(data.get("medical_clearance", False)),
            include_posture_emphasis=bool(data.get("include_posture_emphasis", True)),
        )


@dataclass(frozen=True)
class PostureMeasurement:
    """One posture number from an upstream measurement system.

    ``not_assessable`` is a first-class outcome: it carries a machine-readable
    reason and no number.
    """

    measurement_id: str
    status: MeasurementStatus
    value: Optional[float] = None
    unit: str = ""
    name_fa: str = ""
    reason: Optional[str] = None

    def __post_init__(self) -> None:
        if not isinstance(self.status, MeasurementStatus):
            raise CoachInputError("measurement status must be a MeasurementStatus")
        if not self.measurement_id:
            raise CoachInputError("measurement_id must not be empty")
        if self.status is MeasurementStatus.VALID:
            if self.value is None:
                raise CoachInputError("a valid measurement must carry a number")
            object.__setattr__(self, "value", _number(self.value))
        else:
            if self.value is not None:
                raise CoachInputError("a not_assessable measurement must not carry a number")
            if not self.reason:
                raise CoachInputError("a not_assessable measurement must carry a reason")

    @property
    def is_valid(self) -> bool:
        return self.status is MeasurementStatus.VALID and self.value is not None

    def label_fa(self) -> str:
        return self.name_fa or POSTURE_METRIC_NAME_FA.get(self.measurement_id, self.measurement_id)

    def unit_label_fa(self) -> str:
        unit = self.unit or POSTURE_METRIC_UNIT.get(self.measurement_id, "")
        return {"degrees": "درجه", "ratio": "نسبت"}.get(unit, unit)

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.measurement_id,
            "name_fa": self.label_fa(),
            "unit": self.unit or POSTURE_METRIC_UNIT.get(self.measurement_id, ""),
            "status": self.status.value,
            "value": self.value,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class PostureSnapshot:
    """The posture context handed to the coach. It is optional by design."""

    measurements: tuple[PostureMeasurement, ...] = ()
    source: str = "coach_input"
    view: str = "front"
    quality_status: str = "unknown"
    captured_at: str = ""

    def __post_init__(self) -> None:
        ids = [item.measurement_id for item in self.measurements]
        if len(set(ids)) != len(ids):
            raise CoachInputError("duplicate posture measurement ids")

    def get(self, measurement_id: str) -> Optional[PostureMeasurement]:
        for item in self.measurements:
            if item.measurement_id == measurement_id:
                return item
        return None

    @property
    def has_valid_measurement(self) -> bool:
        return any(item.is_valid for item in self.measurements)

    def as_dict(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "view": self.view,
            "quality_status": self.quality_status,
            "captured_at": self.captured_at,
            "measurements": [item.as_dict() for item in self.measurements],
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "PostureSnapshot":
        if not isinstance(data, dict):
            raise CoachInputError("posture must be a JSON object")
        raw_measurements = data.get("measurements", ())
        if not isinstance(raw_measurements, (list, tuple)):
            raise CoachInputError("posture.measurements must be a list")
        measurements = []
        for raw in raw_measurements:
            if not isinstance(raw, dict):
                raise CoachInputError("each posture measurement must be an object")
            status_value = raw.get("status")
            try:
                status = MeasurementStatus(status_value)
            except ValueError as exc:
                raise CoachInputError("measurement status must be valid or not_assessable") from exc
            measurements.append(
                PostureMeasurement(
                    measurement_id=str(raw.get("id") or raw.get("measurement_id") or ""),
                    status=status,
                    value=raw.get("value"),
                    unit=str(raw.get("unit") or ""),
                    name_fa=str(raw.get("name_fa") or ""),
                    reason=raw.get("reason"),
                )
            )
        if not measurements:
            raise CoachInputError("posture.measurements must not be empty")
        return cls(
            measurements=tuple(measurements),
            source=str(data.get("source") or "coach_input"),
            view=str(data.get("view") or "front"),
            quality_status=str(data.get("quality_status") or "unknown"),
            captured_at=str(data.get("captured_at") or ""),
        )


@dataclass(frozen=True)
class PostureSignal:
    """A single measurement classified into a display band."""

    measurement_id: str
    name_fa: str
    band: str
    band_label_fa: str
    value: Optional[float] = None
    unit_label_fa: str = ""
    reason: Optional[str] = None
    used_in_program: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.measurement_id,
            "name_fa": self.name_fa,
            "band": self.band,
            "band_label_fa": self.band_label_fa,
            "value": self.value,
            "unit_label_fa": self.unit_label_fa,
            "reason": self.reason,
            "used_in_program": self.used_in_program,
        }


@dataclass(frozen=True)
class ProgramExercise:
    exercise_id: str
    name_fa: str
    pattern: str
    muscle: str
    sets: int
    reps_fa: str
    rpe: int
    rest_seconds: int
    note_fa: str
    equipment: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.exercise_id,
            "name_fa": self.name_fa,
            "pattern": self.pattern,
            "muscle": self.muscle,
            "sets": self.sets,
            "reps_fa": self.reps_fa,
            "rpe": self.rpe,
            "rest_seconds": self.rest_seconds,
            "note_fa": self.note_fa,
            "equipment": self.equipment,
        }


@dataclass(frozen=True)
class ProgramDay:
    name_fa: str
    focus: str
    focus_label_fa: str
    exercises: tuple[ProgramExercise, ...] = ()
    estimated_minutes: int = 0

    @property
    def total_sets(self) -> int:
        return sum(item.sets for item in self.exercises)

    def as_dict(self) -> dict[str, Any]:
        return {
            "name_fa": self.name_fa,
            "focus": self.focus,
            "focus_label_fa": self.focus_label_fa,
            "estimated_minutes": self.estimated_minutes,
            "total_sets": self.total_sets,
            "exercises": [item.as_dict() for item in self.exercises],
        }


@dataclass(frozen=True)
class MuscleVolume:
    muscle: str
    label_fa: str
    sets: float

    def as_dict(self) -> dict[str, Any]:
        return {"muscle": self.muscle, "label_fa": self.label_fa, "sets": self.sets}


@dataclass(frozen=True)
class WeekPlan:
    """One week inside a cycle. A planner adds sets; it can never add intensity.

    ``rpe_delta`` is capped at zero by the generator: a wave can make a week easier
    (deload) but no week may climb over the safety ceiling. ``sets_delta`` is a
    small, shared modifier applied to every exercise and then re-fitted to the
    session clock, so the strategy logic stays untouched.
    """

    index: int
    label_fa: str
    sets_delta: int = 0
    rpe_delta: int = 0
    note_fa: str = ""
    is_deload: bool = False
    total_weeks: int = 1

    def __post_init__(self) -> None:
        if self.index < 1:
            raise CoachInputError("week index starts at 1")
        if self.total_weeks < self.index:
            raise CoachInputError("total_weeks cannot be smaller than the week index")
        if self.sets_delta < -2 or self.sets_delta > 2:
            raise CoachInputError("sets_delta must stay within ±2")
        if self.rpe_delta < -3 or self.rpe_delta > 0:
            raise CoachInputError("rpe_delta may only lower effort")

    @property
    def is_base(self) -> bool:
        return self.sets_delta == 0 and self.rpe_delta == 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "label_fa": self.label_fa,
            "sets_delta": self.sets_delta,
            "rpe_delta": self.rpe_delta,
            "note_fa": self.note_fa,
            "is_deload": self.is_deload,
            "total_weeks": self.total_weeks,
        }


@dataclass(frozen=True)
class Program:
    program_id: str
    version: str
    status: ProgramStatus
    goal: str
    experience: str
    equipment: str
    age_band: str
    days_per_week: int
    session_minutes: int
    split_name_fa: str
    days: tuple[ProgramDay, ...] = ()
    weekly_volume: tuple[MuscleVolume, ...] = ()
    progression_fa: tuple[str, ...] = ()
    warmup_fa: tuple[str, ...] = ()
    safety_fa: tuple[str, ...] = ()
    posture_fa: tuple[str, ...] = ()
    posture_used: bool = False
    posture_signals: tuple[PostureSignal, ...] = ()
    corrective_fa: tuple[str, ...] = ()
    dossier_fa: tuple[str, ...] = ()
    dossier_referral_fa: tuple[str, ...] = ()
    talent_fa: tuple[str, ...] = ()
    withheld_reason_fa: tuple[str, ...] = ()
    withheld_actions_fa: tuple[str, ...] = ()
    limitations_fa: tuple[str, ...] = ()
    #: What the person's own emphasis / pain answers did to this plan.
    preferences_fa: tuple[str, ...] = ()
    #: Starting loads, built only from numbers the person reported (empty otherwise).
    loads_fa: tuple[str, ...] = ()
    #: The chosen weekdays and what they forced the split to be (empty when unsent).
    schedule_fa: tuple[str, ...] = ()
    #: Today's readiness answer and the volume factor it produced (empty when unsent).
    readiness_fa: tuple[str, ...] = ()
    #: Why this cycle starts where it does, when the last cycle ended with a verdict.
    adjustment_fa: tuple[str, ...] = ()
    notes_fa: tuple[str, ...] = ()
    notice_fa: str = ""
    seed: int = 0
    #: Which week of which cycle this program is (1 and 1 for a single week).
    week_index: int = 1
    week_label_fa: str = ""
    week_note_fa: str = ""
    cycle_weeks: int = 1

    @property
    def status_label_fa(self) -> str:
        return PROGRAM_STATUS_LABEL_FA[self.status]

    @property
    def is_withheld(self) -> bool:
        return self.status is ProgramStatus.WITHHELD_FOR_SAFETY

    @property
    def total_weekly_sets(self) -> int:
        return sum(day.total_sets for day in self.days)

    def as_dict(self) -> dict[str, Any]:
        return {
            "program_id": self.program_id,
            "version": self.version,
            "status": self.status.value,
            "status_label_fa": self.status_label_fa,
            "goal": self.goal,
            "goal_label_fa": GOAL_LABEL_FA[self.goal],
            "experience": self.experience,
            "experience_label_fa": EXPERIENCE_LABEL_FA[self.experience],
            "equipment": self.equipment,
            "equipment_label_fa": EQUIPMENT_LABEL_FA[self.equipment],
            "age_band": self.age_band,
            "days_per_week": self.days_per_week,
            "session_minutes": self.session_minutes,
            "split_name_fa": self.split_name_fa,
            "week_index": self.week_index,
            "week_label_fa": self.week_label_fa,
            "week_note_fa": self.week_note_fa,
            "cycle_weeks": self.cycle_weeks,
            "days": [day.as_dict() for day in self.days],
            "weekly_volume": [item.as_dict() for item in self.weekly_volume],
            "total_weekly_sets": self.total_weekly_sets,
            "progression_fa": list(self.progression_fa),
            "warmup_fa": list(self.warmup_fa),
            "safety_fa": list(self.safety_fa),
            "posture": {
                "used": self.posture_used,
                "signals": [item.as_dict() for item in self.posture_signals],
                "notes_fa": list(self.posture_fa),
            },
            "corrective_fa": list(self.corrective_fa),
            "dossier_fa": list(self.dossier_fa),
            "dossier_referral_fa": list(self.dossier_referral_fa),
            "talent_fa": list(self.talent_fa),
            "withheld": {
                "reason_fa": list(self.withheld_reason_fa),
                "actions_fa": list(self.withheld_actions_fa),
            },
            "limitations_fa": list(self.limitations_fa),
            "preferences_fa": list(self.preferences_fa),
            "loads_fa": list(self.loads_fa),
            "schedule_fa": list(self.schedule_fa),
            "readiness_fa": list(self.readiness_fa),
            "adjustment_fa": list(self.adjustment_fa),
            "notes_fa": list(self.notes_fa),
            "notice_fa": self.notice_fa,
            "seed": self.seed,
        }
