"""The dossier: one person, one posture picture, one input to the program engine.

A dossier is the single object the pipeline builds and stores (plan phase 2). It
has six sections — person, captures, posture, safety, goals, context — and it is
versioned so stored dossiers keep working when the contract grows.

Three rules are enforced here, not in the callers:

1. a metric that is not ``valid`` carries no number — never a zero, never a guess;
2. a medical finding is only ever ``reported`` (by the person or their clinician),
   never inferred from a photograph;
3. the display name stays local: serialisation keeps it, but ``for_export()``
   replaces it with the anonymous ``person_key`` unless the caller explicitly
   asks to show it.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from typing import Any, Iterable, Optional

from posture_ai.lab.program.policy import (
    RED_FLAGS,
    RED_FLAG_CODES,
    normalize_red_flags,
)
from posture_ai.lab.program.text import fa_digits
from posture_ai.lab.program.vocabulary import (
    CHILD_SCREENING_ITEMS,
    CONSERVATIVE_CONDITIONS,
    INTEREST_HINTS_FA,
    REFERRED_CONDITIONS,
    REPORTED_CONDITIONS,
    SPORTS,
    TALENT_INTERESTS,
)

__all__ = [
    "DOSSIER_SCHEMA_VERSION",
    "DOSSIER_NOTICE_FA",
    "PERSON_KEYS_FA",
    "CaptureRef",
    "Dossier",
    "DossierError",
    "GoalSection",
    "PersonSection",
    "SafetySection",
    "metric_row",
]

DOSSIER_SCHEMA_VERSION = "1"

DOSSIER_NOTICE_FA = (
    "این پرونده گزارش خودِ فرد است، نه تشخیص. هر یافتهٔ پزشکی فقط اگر خودِ فرد یا "
    "پزشکش آن را گزارش کرده باشد اینجا می‌آید و اپ هیچ بیماری‌ای را تشخیص نمی‌دهد."
)

PERSON_KEYS_FA = (
    "کد شخص فقط برای وصل‌کردن جلسه‌های همان فرد است؛ نام واقعی لازم نیست و در "
    "گزارش‌ها به‌صورت پیش‌فرض نمایش داده نمی‌شود."
)

#: Metric ids the program engine has display bands for. Anything else is stored
#: in the dossier but never reinterpreted by the program.
PROGRAM_METRIC_IDS = ("F01", "F02", "F03", "L01", "L02")

AGE_BANDS = ("under_18", "adult_18_39", "adult_40_59", "adult_60_plus")
GOALS = ("health", "corrective", "general_fitness", "fat_loss", "hypertrophy", "strength")
EXPERIENCE_LEVELS = ("beginner", "intermediate", "advanced")
EQUIPMENT = ("bodyweight", "dumbbells", "barbell", "machines", "full_gym")
METRIC_STATES = ("valid", "not_assessable")
SESSION_MINUTES = (30, 45, 60, 75, 90)


class DossierError(ValueError):
    """Invalid dossier content; the message is safe to show to the person."""


def _clean_tuple(values: Any, allowed: Optional[Iterable[str]] = None) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        return ()
    allowed_set = None if allowed is None else set(allowed)
    cleaned: list[str] = []
    for item in values:
        key = str(item).strip()
        if not key or key in cleaned:
            continue
        if allowed_set is not None and key not in allowed_set:
            raise DossierError(f"مقدار «{key}» در این بخش مجاز نیست.")
        cleaned.append(key)
    return tuple(cleaned)


def _clean_text(value: Any, limit: int = 400) -> str:
    text = str(value or "").strip()
    return text[:limit]


def _number(value: Any) -> Optional[float]:
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise DossierError("مقدار عددی معتبر نیست.")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise DossierError("مقدار عددی معتبر نیست.") from exc


def metric_row(
    metric_id: str,
    *,
    status: str,
    view: str = "",
    name_fa: str = "",
    value: Optional[float] = None,
    unit: str = "",
    reason_fa: str = "",
    source: str = "geometry",
) -> dict:
    """One posture row, with the "no number unless valid" rule applied."""
    if status not in METRIC_STATES:
        raise DossierError(f"وضعیت شاخص «{status}» مجاز نیست.")
    if status == "valid":
        if value is None:
            raise DossierError(f"شاخص {metric_id} «معتبر» است ولی مقدار ندارد.")
        row_value: Optional[float] = float(value)
    else:
        if value is not None:
            raise DossierError(f"شاخص {metric_id} ارزیابی نشده است و نباید عدد داشته باشد.")
        row_value = None
    return {
        "id": str(metric_id).strip().upper(),
        "name_fa": _clean_text(name_fa, 120),
        "status": status,
        "value": row_value,
        "unit": _clean_text(unit, 32),
        "view": _clean_text(view, 16),
        "reason_fa": _clean_text(reason_fa, 300),
        "source": _clean_text(source, 32) or "geometry",
    }


@dataclass(frozen=True)
class PersonSection:
    person_key: str
    name: str = ""
    age_band: str = "adult_18_39"
    height_cm: Optional[float] = None
    weight_kg: Optional[float] = None
    sex_reported: str = ""

    def __post_init__(self) -> None:
        key = _clean_text(self.person_key, 64)
        if not key:
            raise DossierError("کد شخص لازم است.")
        if self.age_band not in AGE_BANDS:
            raise DossierError("بازهٔ سنی مجاز نیست.")
        if self.sex_reported not in ("", "female", "male", "other", "undisclosed"):
            raise DossierError("مقدار جنسیت گزارش‌شده مجاز نیست.")

    def as_dict(self, *, show_name: bool = True) -> dict:
        return {
            "person_key": self.person_key,
            "name": _clean_text(self.name, 80) if show_name else "",
            "age_band": self.age_band,
            "height_cm": self.height_cm,
            "weight_kg": self.weight_kg,
            "sex_reported": self.sex_reported,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "PersonSection":
        if not isinstance(data, dict):
            raise DossierError("بخش شخص در پرونده نیست.")
        return cls(
            person_key=str(data.get("person_key") or "").strip(),
            name=str(data.get("name") or ""),
            age_band=str(data.get("age_band") or "adult_18_39"),
            height_cm=_number(data.get("height_cm")),
            weight_kg=_number(data.get("weight_kg")),
            sex_reported=str(data.get("sex_reported") or ""),
        )


@dataclass(frozen=True)
class CaptureRef:
    """A photograph the dossier refers to — by hash only, never by bytes."""

    capture_id: str
    sha256: str
    view: str
    view_source: str = "auto"
    state: str = "accepted"
    quality_status: str = ""
    run_id: Optional[str] = None
    is_representative: bool = False
    messages_fa: tuple[str, ...] = ()

    def as_dict(self) -> dict:
        return {
            "capture_id": self.capture_id,
            "sha256": self.sha256,
            "view": self.view,
            "view_source": self.view_source,
            "state": self.state,
            "quality_status": self.quality_status,
            "run_id": self.run_id,
            "is_representative": self.is_representative,
            "messages_fa": list(self.messages_fa),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "CaptureRef":
        if not isinstance(data, dict):
            raise DossierError("ردیف عکس در پرونده معتبر نیست.")
        digest = str(data.get("sha256") or "").strip().lower()
        if len(digest) != 64:
            raise DossierError("هش عکس در پرونده معتبر نیست.")
        return cls(
            capture_id=str(data.get("capture_id") or "").strip(),
            sha256=digest,
            view=str(data.get("view") or "unknown"),
            view_source=str(data.get("view_source") or "auto"),
            state=str(data.get("state") or "accepted"),
            quality_status=str(data.get("quality_status") or ""),
            run_id=data.get("run_id"),
            is_representative=bool(data.get("is_representative", False)),
            messages_fa=_clean_tuple(data.get("messages_fa")),
        )


@dataclass(frozen=True)
class SafetySection:
    red_flags: tuple[str, ...] = ()
    medical_clearance: bool = False
    notes_fa: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        flags = normalize_red_flags(self.red_flags)
        unknown = [code for code in flags if code not in RED_FLAG_CODES]
        if unknown:
            raise DossierError("پرچم ناشناخته در بخش ایمنی: " + "، ".join(unknown))
        object.__setattr__(self, "red_flags", flags)

    def as_dict(self) -> dict:
        return {
            "red_flags": list(self.red_flags),
            "medical_clearance": self.medical_clearance,
            "notes_fa": list(self.notes_fa),
        }

    @classmethod
    def from_dict(cls, data: Any) -> "SafetySection":
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise DossierError("بخش ایمنی معتبر نیست.")
        flags = normalize_red_flags(data.get("red_flags") or ())
        unknown = [code for code in flags if code not in RED_FLAG_CODES]
        if unknown:
            labels = "، ".join(RED_FLAGS[code]["label_fa"] for code in unknown if code in RED_FLAGS)
            raise DossierError(
                "این مورد در فهرست پرچم‌های ایمنی نیست: "
                + (labels or "، ".join(unknown))
                + ". از فهرست پرچم‌های فرم یکی را انتخاب کن."
            )
        return cls(
            red_flags=flags,
            medical_clearance=bool(data.get("medical_clearance", False)),
            notes_fa=_clean_tuple(data.get("notes_fa")),
        )


@dataclass(frozen=True)
class GoalSection:
    goal: str = "general_fitness"
    experience: str = "beginner"
    days_per_week: int = 3
    session_minutes: int = 60
    equipment: str = "bodyweight"
    include_posture_emphasis: bool = True

    def __post_init__(self) -> None:
        if self.goal not in GOALS:
            raise DossierError("هدف تمرین مجاز نیست.")
        if self.experience not in EXPERIENCE_LEVELS:
            raise DossierError("سابقهٔ تمرین مجاز نیست.")
        if self.equipment not in EQUIPMENT:
            raise DossierError("تجهیزات مجاز نیست.")
        if not isinstance(self.days_per_week, int) or isinstance(self.days_per_week, bool):
            raise DossierError("تعداد روز تمرین باید عدد صحیح باشد.")
        if not 2 <= self.days_per_week <= 6:
            raise DossierError("تعداد روز تمرین باید بین ۲ و ۶ باشد.")
        if self.session_minutes not in SESSION_MINUTES:
            raise DossierError("مدت جلسه باید یکی از ۳۰، ۴۵، ۶۰، ۷۵ یا ۹۰ دقیقه باشد.")

    def as_dict(self) -> dict:
        return {
            "goal": self.goal,
            "experience": self.experience,
            "days_per_week": self.days_per_week,
            "session_minutes": self.session_minutes,
            "equipment": self.equipment,
            "include_posture_emphasis": self.include_posture_emphasis,
        }

    @classmethod
    def from_dict(cls, data: Any) -> "GoalSection":
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise DossierError("بخش هدف معتبر نیست.")
        days = data.get("days_per_week", 3)
        minutes = data.get("session_minutes", 60)
        try:
            days_int = int(days)
            minutes_int = int(minutes)
        except (TypeError, ValueError) as exc:
            raise DossierError("تعداد روز یا مدت جلسه معتبر نیست.") from exc
        return cls(
            goal=str(data.get("goal") or "general_fitness"),
            experience=str(data.get("experience") or "beginner"),
            days_per_week=days_int,
            session_minutes=minutes_int,
            equipment=str(data.get("equipment") or "bodyweight"),
            include_posture_emphasis=bool(data.get("include_posture_emphasis", True)),
        )


@dataclass(frozen=True)
class Dossier:
    """A person's posture dossier. Immutable; every edit returns a new object."""

    person: PersonSection
    goals: GoalSection = field(default_factory=GoalSection)
    posture: dict = field(default_factory=dict)
    captures: tuple[CaptureRef, ...] = ()
    safety: SafetySection = field(default_factory=SafetySection)
    context: dict = field(default_factory=dict)
    dossier_id: str = ""
    created_at: str = ""
    updated_at: str = ""
    schema_version: str = DOSSIER_SCHEMA_VERSION

    def __post_init__(self) -> None:
        # The two preference answers are validated here, not only in from_dict, so
        # a dossier built in code cannot carry a muscle or a joint the engine does
        # not know. The values are stored in the vocabulary's own order.
        from posture_ai.lab.program.preferences import TrainingPreferences

        try:
            preferences = TrainingPreferences.from_context(self.context, strict=True)
        except ValueError as exc:
            raise DossierError(str(exc)) from exc
        if preferences.active:
            context = dict(self.context)
            context["priority_muscles"] = list(preferences.priority_muscles)
            context["pain_areas"] = list(preferences.pain_areas)
            object.__setattr__(self, "context", context)

        # Reported loads and chosen weekdays are validated at the same boundary, for
        # the same reason: a typo (0 kg, 700 kg, "eight reps") must be a readable
        # refusal now, not a quietly ignored field later.
        from posture_ai.lab.program.load import LoadError, validate_loads
        from posture_ai.lab.program.library import PATTERNS
        from posture_ai.lab.program.readiness import (
            AdjustmentError,
            ReadinessError,
            validate_adjustment,
            validate_readiness,
        )
        from posture_ai.lab.program.schedule import ScheduleError, validate_days

        try:
            readiness = validate_readiness(self.context.get("readiness"))
        except ReadinessError as exc:
            raise DossierError(str(exc)) from exc
        try:
            adjustment = validate_adjustment(self.context.get("cycle_adjustment"))
        except AdjustmentError as exc:
            raise DossierError(str(exc)) from exc

        try:
            loads = validate_loads(self.context.get("loads"), PATTERNS)
        except LoadError as exc:
            raise DossierError(str(exc)) from exc
        try:
            days = validate_days(
                self.context.get("training_days"), days_per_week=self.goals.days_per_week
            )
        except ScheduleError as exc:
            raise DossierError(str(exc)) from exc
        if loads or days or readiness.active or adjustment:
            context = dict(self.context)
            if adjustment:
                context["cycle_adjustment"] = {"verdict": adjustment}
            context["readiness"] = {
                "sleep": readiness.sleep,
                "stress": readiness.stress,
            }
            context["loads"] = [
                {"pattern": item.pattern, "weight_kg": item.weight_kg, "reps": item.reps}
                for item in loads
            ]
            context["training_days"] = list(days)
            object.__setattr__(self, "context", context)

    # ---------- construction ----------
    @classmethod
    def from_dict(cls, data: Any) -> "Dossier":
        if not isinstance(data, dict):
            raise DossierError("پرونده باید یک شیء JSON باشد.")
        version = str(data.get("schema_version") or DOSSIER_SCHEMA_VERSION)
        if version != DOSSIER_SCHEMA_VERSION:
            raise DossierError("نسخهٔ این پرونده پشتیبانی نمی‌شود.")
        posture = data.get("posture") or {}
        if not isinstance(posture, dict):
            raise DossierError("بخش پاسچر معتبر نیست.")
        metrics = posture.get("metrics") or []
        if not isinstance(metrics, (list, tuple)):
            raise DossierError("فهرست شاخص‌های پاسچر معتبر نیست.")
        cleaned_metrics = []
        for raw in metrics:
            if not isinstance(raw, dict):
                raise DossierError("ردیف شاخص پاسچر معتبر نیست.")
            cleaned_metrics.append(
                metric_row(
                    str(raw.get("id") or raw.get("measurement_id") or ""),
                    status=str(raw.get("status") or ""),
                    view=str(raw.get("view") or ""),
                    name_fa=str(raw.get("name_fa") or ""),
                    value=raw.get("value"),
                    unit=str(raw.get("unit") or ""),
                    reason_fa=str(raw.get("reason_fa") or raw.get("reason") or ""),
                    source=str(raw.get("source") or "geometry"),
                )
            )
        captures = data.get("captures") or []
        if isinstance(captures, dict):  # accept the compact CaptureSet summary too
            captures = captures.get("captures") or []
        if not isinstance(captures, (list, tuple)):
            raise DossierError("فهرست عکس‌های پرونده معتبر نیست.")
        context = data.get("context") or {}
        if not isinstance(context, dict):
            raise DossierError("بخش زمینه معتبر نیست.")
        return cls(
            person=PersonSection.from_dict(data.get("person")),
            goals=GoalSection.from_dict(data.get("goals")),
            posture={**posture, "metrics": cleaned_metrics},
            captures=tuple(CaptureRef.from_dict(item) for item in captures),
            safety=SafetySection.from_dict(data.get("safety")),
            context=_clean_context(context),
            dossier_id=str(data.get("dossier_id") or ""),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            schema_version=version,
        )

    # ---------- serialisation ----------
    def as_dict(self, *, show_name: bool = True) -> dict:
        return {
            "dossier_id": self.dossier_id,
            "schema_version": self.schema_version,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "person": self.person.as_dict(show_name=show_name),
            "captures": [item.as_dict() for item in self.captures],
            "posture": dict(self.posture),
            "safety": self.safety.as_dict(),
            "goals": self.goals.as_dict(),
            "context": dict(self.context),
        }

    def for_export(self, *, show_name: bool = False) -> dict:
        """Reader-facing copy: the display name is replaced by ``person_key``."""
        payload = self.as_dict(show_name=show_name)
        if not show_name:
            payload["person"]["name"] = ""
        return payload

    def canonical_json(self) -> str:
        """Content hash input: everything except ids and timestamps."""
        payload = self.as_dict()
        for key in ("dossier_id", "created_at", "updated_at"):
            payload.pop(key, None)
        return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))

    def content_sha256(self) -> str:
        return hashlib.sha256(self.canonical_json().encode("utf-8")).hexdigest()

    def with_id(self, dossier_id: str) -> "Dossier":
        return replace(self, dossier_id=dossier_id)

    def with_timestamps(self, *, created_at: str, updated_at: str) -> "Dossier":
        return replace(self, created_at=created_at, updated_at=updated_at)

    # ---------- helpers used by the program engine ----------
    @property
    def preferences(self):  # noqa: ANN201 - TrainingPreferences, imported lazily
        """The emphasis and pain answers, typed. Never raises: the dossier validated them."""
        from posture_ai.lab.program.preferences import TrainingPreferences

        try:
            return TrainingPreferences.from_context(self.context)
        except ValueError:
            return TrainingPreferences()

    @property
    def is_empty(self) -> bool:
        """True when nothing beyond the person/goals exists (engine drops it)."""
        return not (
            self.captures
            or self.posture.get("metrics")
            or self.safety.red_flags
            or self.safety.notes_fa
            or self.context.get("priority_muscles")
            or self.context.get("pain_areas")
            or self.context.get("loads")
            or self.context.get("training_days")
            or any((self.context.get("readiness") or {}).values())
            or bool(self.context.get("cycle_adjustment"))
            or self.context.get("lab_reported")
            or self.context.get("child_screening")
            or self.context.get("nutrition_brief")
            or self.context.get("talent_interests")
            or self.person.height_cm
            or self.person.weight_kg
        )

    def rpe_cap_delta(self) -> int:
        """Only ever tightens the intensity ceiling, never loosens it."""
        reported = set(self.context.get("lab_reported") or ())
        if reported & REFERRED_CONDITIONS:
            return -2
        if reported & CONSERVATIVE_CONDITIONS:
            return -1
        if self.context.get("child_screening"):
            return -1
        return 0

    def referral_fa(self) -> tuple[str, ...]:
        lines: list[str] = []
        reported = set(self.context.get("lab_reported") or ())
        if reported & REFERRED_CONDITIONS:
            lines.append(
                "پروندهٔ تو یافتهٔ گزارش‌شدهٔ پزشکی دارد؛ پیش از شروع برنامهٔ سنگین "
                "با پزشک خودت هماهنگ کن. اپ تشخیص نمی‌دهد و فقط همان گزارش را منتقل می‌کند."
            )
        if self.context.get("child_screening"):
            lines.append(
                "در پرسشنامهٔ رشد حرکتی کودک، موردی علامت خورده است. مسیر درست، "
                "ارزیابی توسط کاردرمانگر/فیزیوتراپیست کودک است؛ این برنامه جای آن را نمی‌گیرد."
            )
        if self.safety.red_flags:
            lines.append(
                "پرچم قرمز ایمنی در پرونده ثبت شده است؛ تا تأیید پزشک، برنامه صادر نمی‌شود."
            )
        return tuple(lines)

    def notes_fa(self) -> tuple[str, ...]:
        lines: list[str] = []
        anthropometry = []
        if self.person.height_cm:
            anthropometry.append(f"قد {fa_digits(f'{self.person.height_cm:.0f}')} سانتی‌متر")
        if self.person.weight_kg:
            anthropometry.append(f"وزن {fa_digits(f'{self.person.weight_kg:.1f}')} کیلوگرم")
        if self.person.height_cm and self.person.weight_kg:
            bmi = self.person.weight_kg / ((self.person.height_cm / 100) ** 2)
            anthropometry.append(f"شاخص تودهٔ بدنی {fa_digits(f'{bmi:.1f}')}")
        if anthropometry:
            lines.append("آنتروپومتری (خودگزارش): " + "، ".join(anthropometry))
        reported = [
            REPORTED_CONDITIONS[key]
            for key in self.context.get("lab_reported") or ()
            if key in REPORTED_CONDITIONS and key != "none"
        ]
        if reported:
            lines.append("یافتهٔ گزارش‌شده (خودگزارش): " + "، ".join(reported))
        screening = [
            CHILD_SCREENING_ITEMS[key]
            for key in self.context.get("child_screening") or ()
            if key in CHILD_SCREENING_ITEMS
        ]
        if screening:
            lines.append("پرسشنامهٔ رشد حرکتی کودک: " + "، ".join(screening))
        nutrition = _clean_text(self.context.get("nutrition_brief"), 300)
        if nutrition:
            lines.append("تغذیه (خودگزارش): " + nutrition)
        interests = [
            TALENT_INTERESTS[key] for key in self.context.get("talent_interests") or () if key in TALENT_INTERESTS
        ]
        if interests:
            lines.append("علاقه‌های ورزشی (خودگزارش): " + "، ".join(interests))
        sports = [SPORTS[key] for key in self.context.get("sports") or () if key in SPORTS and key != "none"]
        if sports:
            lines.append("سابقهٔ ورزشی (خودگزارش): " + "، ".join(sports))
        return tuple(lines)

    def talent_fa(self) -> tuple[str, ...]:
        """Path suggestions only — never a ranking and never a prediction."""
        return tuple(
            INTEREST_HINTS_FA[key] for key in self.context.get("talent_interests") or () if key in INTEREST_HINTS_FA
        )

    # ---------- posture helpers ----------
    def metric(self, metric_id: str) -> Optional[dict]:
        for row in self.posture.get("metrics", ()):
            if row.get("id") == metric_id:
                return row
        return None

    def valid_metric_ids(self) -> tuple[str, ...]:
        return tuple(
            row["id"]
            for row in self.posture.get("metrics", ())
            if row.get("status") == "valid" and row["id"] in PROGRAM_METRIC_IDS
        )


def _clean_context(data: dict) -> dict:
    from posture_ai.lab.program.preferences import TrainingPreferences

    # Fail closed: an unknown muscle or joint is a mistake, not something to drop
    # silently — the same rule the red flags follow.
    try:
        preferences = TrainingPreferences.from_context(data, strict=True)
    except ValueError as exc:
        raise DossierError(str(exc)) from exc
    return {
        "priority_muscles": list(preferences.priority_muscles),
        "pain_areas": list(preferences.pain_areas),
        # Carried through raw: __post_init__ validates them strictly, so a typo is a
        # readable refusal instead of a key that quietly disappears here.
        "loads": list(data.get("loads") or ())
        if isinstance(data.get("loads") or (), (list, tuple))
        else data.get("loads"),
        "training_days": list(data.get("training_days") or ())
        if isinstance(data.get("training_days") or (), (list, tuple))
        else data.get("training_days"),
        "readiness": dict(data.get("readiness") or {})
        if isinstance(data.get("readiness") or {}, dict)
        else {},
        "cycle_adjustment": data.get("cycle_adjustment"),
        "sports": list(_clean_tuple(data.get("sports"), SPORTS)),
        "talent_interests": list(_clean_tuple(data.get("talent_interests"), TALENT_INTERESTS)),
        "nutrition_brief": _clean_text(data.get("nutrition_brief"), 300),
        "lab_reported": list(_clean_tuple(data.get("lab_reported"), REPORTED_CONDITIONS)),
        "child_screening": list(_clean_tuple(data.get("child_screening"), CHILD_SCREENING_ITEMS)),
        "notes_fa": list(_clean_tuple(data.get("notes_fa"))),
    }


# --------------------------------------------------------------------------- #
# Building a dossier from a capture session
# --------------------------------------------------------------------------- #
POSTURE_SOURCE_FA = {
    "multiview": "چند نمای مستقل",
    "single": "یک عکس",
    "mixed": "ترکیب یک عکس و چند نما",
    "none": "بدون دادهٔ پاسچر",
}


def _metric_status(row_status: str) -> str:
    return "valid" if str(row_status).upper() == "EVALUATED" else "not_assessable"


def dispersion_fa(repeats: dict) -> tuple[str, ...]:
    """Spread between repeated photos of the same view — reported, never averaged.

    ``repeats`` maps a view name to its non-representative accepted entries. Two
    photos of the same person taken seconds apart should agree; when they do not,
    the person deserves to see it instead of a silently averaged number.
    """
    lines: list[str] = []
    for view, entries in repeats.items():
        if not entries:
            continue
        per_metric: dict[str, list[float]] = {}
        for entry in entries:
            report = entry.report
            if report is None:
                continue
            for item in report.measurements:
                if item.is_valid and item.value is not None:
                    per_metric.setdefault(item.measurement_id, []).append(float(item.value))
        for metric_id, values in per_metric.items():
            if len(values) < 2:
                continue
            spread = max(values) - min(values)
            lines.append(
                f"نمای {view}: اختلاف تکرارها در شاخص {metric_id} حدود "
                f"{fa_digits(f'{spread:.2f}')} است؛ هیچ میانگینی ساخته نشد."
            )
    return tuple(lines)


def build_posture_section(capture_set, aggregate_fn=None) -> dict:  # noqa: ANN001 - CaptureSet
    """Turn the representatives into the dossier's posture section."""
    reports = capture_set.reports_by_view() if capture_set is not None else {}
    repeats = {view: list(items) for view, items in (capture_set.repeats().items() if capture_set else [])}
    if not reports:
        return {
            "source": "none",
            "source_fa": POSTURE_SOURCE_FA["none"],
            "metrics": [],
            "coverage": {"evaluated": 0, "not_evaluated": 0, "total": 0},
            "dispersion_fa": list(dispersion_fa(repeats)),
            "notes_fa": ["هیچ عکسی برای تحلیل پاسچر در این پرونده نبود."],
        }
    if aggregate_fn is None:
        from posture_ai.lab.multiview.aggregator import aggregate as aggregate_fn  # type: ignore[assignment]

    report = aggregate_fn(reports)
    metrics = []
    for item in report.metrics:
        metrics.append(
            metric_row(
                item.metric_id,
                status=_metric_status(item.status.value),
                view=item.required_view.value if item.required_view is not None else "",
                name_fa=item.name_fa,
                value=item.value if item.status.value == "EVALUATED" else None,
                unit=item.unit,
                reason_fa=(
                    _reason_sentence(item)
                    if _metric_status(item.status.value) != "valid"
                    else None
                ),
            )
        )
    views = sorted(reports)
    source = "multiview" if len(views) > 1 else "single"
    return {
        "source": source,
        "source_fa": POSTURE_SOURCE_FA[source],
        "metrics": metrics,
        "coverage": dict(report.coverage),
        "dispersion_fa": list(dispersion_fa(repeats)),
        "views": views,
        "notes_fa": list(report.limitations[:4]),
    }


def _is_persian(text: str) -> bool:
    return any("\u0600" <= char <= "\u06ff" for char in text)


def _reason_sentence(item) -> str:  # noqa: ANN001 - AggregatedMetric
    """Reader-facing reason for a metric that has no number.

    Three kinds of ``reason`` reach this point and each must stay itself: a lab
    message code (``pose_backend_error:RuntimeError``), a catalog sentence that is
    already Persian (the K0x entries), and ``view_not_provided`` — which used to
    fall through to the framing message «این تصویر برای تحلیل مناسب نیست» and
    blame the photo for a view that was simply never taken.
    """
    from posture_ai.lab.multiview.messages import GUESS_LABEL_FA, MESSAGE_FA, message_for

    reason = str(item.reason or "").strip()
    required = getattr(item, "required_view", None)
    view_fa = GUESS_LABEL_FA.get(getattr(required, "value", required) or "", "لازم")
    if reason == "view_not_provided":
        return f"{view_fa} در این جلسه عکس نداشت؛ برای این شاخص عددی ساخته نشد."
    if reason in MESSAGE_FA:
        return MESSAGE_FA[reason]
    if reason and _is_persian(reason):
        return reason
    if reason:
        return message_for(reason)
    if item.status.value == "UNSUPPORTED_VIEW":
        return f"{view_fa} در این جلسه عکس نداشت؛ برای این شاخص عددی ساخته نشد."
    return "این شاخص در این جلسه ارزیابی نشد."


def dossier_from_capture_set(
    capture_set,  # noqa: ANN001 - CaptureSet
    *,
    person: dict,
    goals: Optional[dict] = None,
    safety: Optional[dict] = None,
    context: Optional[dict] = None,
    dossier_id: str = "",
    now: Optional[str] = None,
) -> "Dossier":
    """One call from a session of photos to a complete, hashable dossier."""
    import uuid

    stamp = now or __import__("datetime").datetime.now(__import__("datetime").timezone.utc).replace(
        microsecond=0
    ).isoformat()
    posture = build_posture_section(capture_set)
    dossier = Dossier(
        person=PersonSection.from_dict(person),
        goals=GoalSection.from_dict(goals or {}),
        posture=posture,
        captures=tuple(
            CaptureRef.from_dict(row) for row in (capture_set.dossier_captures() if capture_set else ())
        ),
        safety=SafetySection.from_dict(safety or {}),
        context=_clean_context(context or {}),
        dossier_id=dossier_id or f"dos_{uuid.uuid4().hex[:10]}",
        created_at=stamp,
        updated_at=stamp,
    )
    return dossier
