"""Deterministic program construction.

The order is fixed and safety-first:

1. screen the request (a withheld program is a valid outcome);
2. classify the posture snapshot into display bands (optional input);
3. choose a weekly split from days-per-week and experience;
4. fill movement slots from the exercise library under equipment, difficulty
   and repetition rules;
5. fit the session into the requested time;
6. add progression, warm-up, stop rules, posture context and limitations.

Nothing here is random: the same request produces byte-identical output.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, Optional, Sequence

from posture_ai.lab.program.constants import PROGRAM_NOTICE_FA, PROGRAM_VERSION
from posture_ai.lab.program.contracts import (
    AthleteProfile,
    WeekPlan,
    Experience,
    MuscleVolume,
    PostureSnapshot,
    Program,
    ProgramDay,
    ProgramExercise,
    ProgramStatus,
)
from posture_ai.lab.program.corrective import (
    CorrectiveItem,
    corrective_lines_fa,
    prescribe_corrective,
)
from posture_ai.lab.program.dedicated import dedicated_notes_fa
if TYPE_CHECKING:  # pragma: no cover - the dossier is duck-typed at runtime
    from posture_ai.lab.dossier import Dossier
from posture_ai.lab.program.library import EXERCISES, Exercise
from posture_ai.lab.program.strategies import GoalStrategy, StrategyInput, strategy_for
from posture_ai.lab.program.preferences import (
    TrainingPreferences,
    preferences_lines_fa,
)
from posture_ai.lab.program.policy import (
    CONSERVATIVE_REST_BONUS_SECONDS,
    DEFAULT_CUE_FA,
    EQUIPMENT_CAPABILITIES,
    EXPERIENCE_MAX_EXERCISES,
    MUSCLE_LABEL_FA,
    MUSCLE_ORDER,
    SESSION_EXERCISES,
)
from posture_ai.lab.program.posture import (
    Emphasis,
    emphasise_only_gently,
    emphasis_from_signals,
    signal_confidence,
    posture_notes_fa,
    signals_from_snapshot,
)
from posture_ai.lab.program.readiness import adjustment_lines_fa
from posture_ai.lab.program.safety import rpe_cap, screen
from posture_ai.lab.program.text import fa_digits

#: One exercise never carries more than this many sets in this product.
MAX_SETS_PER_EXERCISE = 6

FOCUS_LABEL_FA = {
    "full_body": "تمام بدن",
    "upper": "بالاتنه",
    "lower": "پایین‌تنه",
    "push": "فشار (سینه، سرشانه، پشت‌بازو)",
    "pull": "کشش (پشت، جلوبازو)",
    "legs": "پا",
}

#: Slots are ordered by priority: compounds first, then core, then accessories.
FOCUS_SLOTS = {
    "full_body": (
        "squat",
        "horizontal_push",
        "horizontal_pull",
        "hinge",
        "core",
        "lateral_raise",
        "vertical_pull",
        "calf",
    ),
    "upper": (
        "horizontal_push",
        "horizontal_pull",
        "vertical_push",
        "vertical_pull",
        "core",
        "lateral_raise",
        "rear_delt",
        "biceps",
        "triceps",
    ),
    "lower": ("squat", "hinge", "lunge", "core", "leg_curl", "leg_extension", "calf"),
    "push": ("horizontal_push", "vertical_push", "lateral_raise", "triceps", "core"),
    "pull": ("vertical_pull", "horizontal_pull", "rear_delt", "biceps", "core"),
    "legs": ("squat", "hinge", "lunge", "leg_curl", "leg_extension", "calf", "core"),
}

_SPLIT_2 = (("تمام بدن الف", "full_body"), ("تمام بدن ب", "full_body"))
_SPLIT_3_FULL = (
    ("تمام بدن الف", "full_body"),
    ("تمام بدن ب", "full_body"),
    ("تمام بدن ج", "full_body"),
)
_SPLIT_3_PPL = (("پوش", "push"), ("کشش", "pull"), ("پا", "legs"))
_SPLIT_4 = (
    ("بالاتنه الف", "upper"),
    ("پایین‌تنه الف", "lower"),
    ("بالاتنه ب", "upper"),
    ("پایین‌تنه ب", "lower"),
)
_SPLIT_5 = (
    ("پوش", "push"),
    ("کشش", "pull"),
    ("پا", "legs"),
    ("بالاتنه", "upper"),
    ("پایین‌تنه", "lower"),
)
_SPLIT_6 = (
    ("پوش الف", "push"),
    ("کشش الف", "pull"),
    ("پای الف", "legs"),
    ("پوش ب", "push"),
    ("کشش ب", "pull"),
    ("پای ب", "legs"),
)

#: Movement patterns whose slot should carry a compound movement when possible.
COMPOUND_PATTERNS = {
    "squat",
    "hinge",
    "lunge",
    "horizontal_push",
    "vertical_push",
    "horizontal_pull",
    "vertical_pull",
}

SPLIT_NAMES_FA = {
    2: "تمام بدن، دو روز در هفته",
    3: "تمام بدن یا پوش/کشش/پا، سه روز در هفته",
    4: "بالاتنه/پایین‌تنه، چهار روز در هفته",
    5: "پوش/کشش/پا به‌همراه بالاتنه/پایین‌تنه، پنج روز در هفته",
    6: "پوش/کشش/پا، شش روز در هفته",
}

#: What the sheet calls the split when the *week* forced it, not the day count.
FORCED_SPLIT_NAMES_FA = {
    3: "چرخشی فشاری/کششی/پا، سه روز پشت‌سرهم",
    4: "بالاتنه/پایین‌تنه به‌صورت چرخشی، چهار روز",
    5: "چرخشی فشاری/کششی/پا با بالاتنه/پایین‌تنه، پنج روز پشت‌سرهم",
    6: "چرخشی فشاری/کششی/پا، شش روز پشت‌سرهم",  # noqa: E501 - the 5 above is the packed case
}

SAFETY_LINES_FA = (
    "اگر درد قفسهٔ سینه، تنگی نفس غیرعادی، سرگیجه، غش یا درد تیز دیدی، تمرین را متوقف کن و کمک پزشکی بگیر.",
    "با درد مفصلی یا کمری ادامه نده؛ بار را کم کن یا حرکت را عوض کن و با متخصص مشورت کن.",
    "نفس را حبس نکن؛ در فاز تلاش بازدم کن.",
    "فرم درست بر بار سنگین اولویت دارد؛ در دو هفتهٔ اول بار را محافظه‌کارانه انتخاب کن.",
    "آب کافی بنوش و استراحت تعیین‌شده بین ست‌ها را رعایت کن.",
    "اگر باردار هستی، بیماری زمینه‌ای داری یا تازه جراحی کرده‌ای، این برنامه را بدون تأیید پزشک اجرا نکن.",
)

WARMUP_LINES_FA = (
    "۸ تا ۱۰ دقیقه گرم کردن: ۵ دقیقه هوازی سبک (پیاده‌روی سریع، دوچرخهٔ ثابت یا طناب سبک) و چند حرکت دینامیک مفاصل مرتبط با همان روز.",
    "برای هر حرکت اصلی، ۱ تا ۲ ست رمپ با ۴۰ تا ۶۰ درصد بار کاری و ۸ تکرار.",
    "۵ دقیقه سرد کردن و تنفس آرام در پایان جلسه.",
)

LIMITATIONS_FA = (
    "این برنامه با قواعد ثابت و ورودی‌های خودت ساخته شده و جایگزین مربی حاضر و اصلاح زندهٔ حرکت نیست.",
    "برنامه ادعای اصلاح وضعیت بدنی، درمان درد یا پیشگیری از آسیب ندارد.",
    "اعداد پاسچر، پراکسی هندسی از یک عکس دوبعدی‌اند؛ آستانهٔ بالینی نیستند و مبنای شدت تمرین قرار نمی‌گیرند.",
    "اگر عکس قابل ارزیابی نبود، برنامه بدون دادهٔ پاسچر و فقط بر پایهٔ هدف و سطح ساخته شده است.",
    "بار و تکرار باید با فرم واقعی تنظیم شود؛ در صورت درد متوقف شو.",
    "این ابزار پزشکی نیست و خروجی آن توصیهٔ درمانی نیست.",
)


@dataclass(frozen=True)
class _Context:
    profile: AthleteProfile
    seed: int
    max_difficulty: int
    caps: tuple[str, ...]
    emphasis: Emphasis
    conservative: bool
    cap: int
    #: The one goal strategy this program is built with (shared orchestration).
    strategy: GoalStrategy = None  # type: ignore[assignment]
    #: The facts a strategy is allowed to reason about.
    data: StrategyInput = None  # type: ignore[assignment]
    #: Which week of the cycle this program is (``None`` for a single week).
    week: Optional[WeekPlan] = None
    #: Exercises each day of the cycle's first week already trains. A later week
    #: may drop one of them, never introduce a movement the base week lacks.
    lock: Optional[dict[int, frozenset[str]]] = None
    corrective: tuple[CorrectiveItem, ...] = ()
    dossier: Optional[Dossier] = None
    #: The person's own two answers: emphasis and the joint that hurts.
    preferences: TrainingPreferences = TrainingPreferences()
    #: A small counter for the sheet (the context itself is frozen):
    #: ``trimmed_days`` counts days that lost a slot to a reported pain area.
    stats: dict[str, int] = field(default_factory=dict)


def _canonical(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _program_id(
    profile: AthleteProfile,
    posture: Optional[PostureSnapshot],
    dossier: Optional[Dossier] = None,
    *,
    week: Optional[WeekPlan] = None,
) -> str:
    payload = {
        "engine": PROGRAM_VERSION,
        "profile": profile.as_dict(),
        "posture": posture.as_dict() if posture is not None else None,
        # پرونده بخشی از هویت برنامه است: پروندهٔ متفاوت = برنامهٔ متفاوت.
        "dossier": dossier.as_dict() if dossier is not None else None,
        # هفتهٔ ۱ همان برنامهٔ تک‌هفته‌ای است؛ فقط هفته‌های بعدی شناسهٔ تازه می‌گیرند.
        "week": week.as_dict() if week is not None and week.index > 1 else None,
    }
    return "prog_" + hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()[:16]


def _seed(profile: AthleteProfile, posture: Optional[PostureSnapshot]) -> int:
    measurements = (
        []
        if posture is None
        else [[item.measurement_id, item.status.value, item.value] for item in posture.measurements]
    )
    payload = {"profile": profile.as_dict(), "posture": measurements}
    digest = hashlib.sha256(_canonical(payload).encode("utf-8")).hexdigest()
    return int(digest[:8], 16) % 1_000_003



def _schedule_from_context(dossier: Any, profile: AthleteProfile) -> Any:
    """Read the chosen days tolerantly: a stored week that no longer validates is dropped."""
    from posture_ai.lab.program.schedule import ScheduleError, analyse_week

    if dossier is None:
        return None
    raw = (getattr(dossier, "context", None) or {}).get("training_days")
    if not raw:
        return None
    try:
        return analyse_week(raw, days_per_week=profile.days_per_week)
    except ScheduleError:
        return None


def _readiness_from_context(dossier: Any) -> Any:
    """Read the two readiness answers tolerantly; the dossier already validated them."""
    from posture_ai.lab.program.readiness import ReadinessError, validate_readiness

    if dossier is None:
        return None
    try:
        readiness = validate_readiness((getattr(dossier, "context", None) or {}).get("readiness"))
    except ReadinessError:
        return None
    return readiness if readiness.active else None


def _apply_volume_factor(days: Sequence[Any], factor: float) -> tuple[Any, ...]:
    """Scale every exercise's sets down by ``factor`` and keep the day shape."""
    from dataclasses import replace

    from posture_ai.lab.program.readiness import scale_sets

    scaled_days = []
    for day in days:
        exercises = tuple(
            replace(item, sets=scale_sets(item.sets, factor)) for item in day.exercises
        )
        # The clock is recomputed with the same function the validator uses, never
        # scaled by hand: a day that claims one number and holds another is exactly
        # the kind of dishonesty this project refuses.
        scaled_days.append(
            replace(
                day,
                exercises=exercises,
                estimated_minutes=estimate_session_minutes(list(exercises)),
            )
        )
    return tuple(scaled_days)


def _adjustment_from_context(dossier: Any) -> str:
    """The verdict carried in from the last cycle, or an empty string."""
    from posture_ai.lab.program.readiness import AdjustmentError, validate_adjustment

    if dossier is None:
        return ""
    try:
        return validate_adjustment((getattr(dossier, "context", None) or {}).get("cycle_adjustment"))
    except AdjustmentError:
        return ""


def _loads_from_context(dossier: Any) -> tuple[Any, ...]:
    """Read reported loads tolerantly; the dossier validated them on the way in."""
    from posture_ai.lab.program.load import LoadError, validate_loads
    from posture_ai.lab.program.library import PATTERNS

    if dossier is None:
        return ()
    try:
        return validate_loads((getattr(dossier, "context", None) or {}).get("loads"), PATTERNS)
    except LoadError:
        return ()


def _target_reps_by_pattern(days: Sequence[Any]) -> dict[str, int]:
    """The first prescribed rep count for each pattern, read from the built days."""
    import re

    from posture_ai.lab.program.load import MAX_REPS

    targets: dict[str, int] = {}
    for day in days:
        for item in day.exercises:
            if item.pattern in targets:
                continue
            # A prescription reads like «۸ تا ۱۲»; the *first* number is the floor of
            # the range, and that is the count a starting load must leave reserve at.
            numbers = re.findall(r"\d+", item.reps_fa.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")))
            value = int(numbers[0]) if numbers else 8
            targets[item.pattern] = min(max(1, value), MAX_REPS)
    return targets


def choose_split(
    profile: AthleteProfile, *, schedule: Any = None  # WeekSchedule | None
) -> tuple[tuple[str, str], ...]:
    """The split, narrowed by the chosen weekdays when the person sent them.

    Three sessions Monday–Wednesday–Friday and three sessions Monday–Tuesday–Wednesday
    are different programs: the second cannot train the whole body each time without
    loading the same muscle on consecutive days, so it becomes a rotation. A week with
    no chosen days keeps the old behaviour exactly.
    """
    days = profile.days_per_week
    if schedule is not None and getattr(schedule, "days", None):
        if schedule.consecutive:
            if days in (3, 6):
                return _SPLIT_3_PPL if days == 3 else _SPLIT_6
            if days == 4:
                return _SPLIT_4
        elif days == 3 and profile.experience is Experience.BEGINNER:
            return _SPLIT_3_FULL
    if days == 2:
        return _SPLIT_2
    if days == 3:
        return _SPLIT_3_FULL if profile.experience is Experience.BEGINNER else _SPLIT_3_PPL
    if days == 4:
        return _SPLIT_4
    if days == 5:
        return _SPLIT_5
    return _SPLIT_6


def _select_exercise(
    pattern: str,
    ctx: _Context,
    used: set[str],
    day_idx: int,
    slot_idx: int,
) -> Optional[Exercise]:
    attempts = (
        (ctx.max_difficulty, ctx.caps, True),
        (min(3, ctx.max_difficulty + 1), ctx.caps, True),
        (min(3, ctx.max_difficulty + 1), ctx.caps, False),
        (2, ("bodyweight",), True),
        (3, ("bodyweight",), False),
    )
    for max_difficulty, caps, respect_used in attempts:
        pool = [
            item
            for item in EXERCISES
            if item.pattern == pattern
            and item.equipment in caps
            and item.difficulty <= max_difficulty
            and (not respect_used or item.id not in used)
        ]
        if not pool:
            continue
        equipped = [item for item in pool if item.equipment != "bodyweight"]
        if equipped:
            pool = equipped
        if pattern in COMPOUND_PATTERNS:
            compounds = [item for item in pool if item.kind == "compound"]
            if compounds:
                pool = compounds
        # Everything goal-specific about *which* exercise is chosen lives in the
        # strategy; the shared filters above (equipment, difficulty, compounds,
        # already-used) have already run and cannot be overridden by a strategy.
        pool = [item for item in ctx.strategy.bias(pool, pattern, ctx.data) if item in pool]
        if not pool:
            continue
        if ctx.emphasis.prefer_supported:
            pool.sort(key=lambda item: (not item.supported, item.id))
        else:
            pool.sort(key=lambda item: item.id)
        index = (ctx.seed + day_idx * 11 + slot_idx * 5) % len(pool)
        return pool[index]
    return None


def _prescribe(
    exercise: Exercise, ctx: _Context
) -> tuple[int, str, int, int]:
    """The strategy proposes; the shared policy caps what it proposed.

    A strategy can never raise effort above ``ctx.cap`` (goal, age, clearance and
    dossier ceilings already applied) and can never shorten a session below the
    shared rules.
    """
    prescription = ctx.strategy.prescribe(exercise.kind, ctx.data)
    sets, reps_fa, rest = prescription.sets, prescription.reps_fa, prescription.rest_seconds
    rpe = min(ctx.cap, prescription.rpe)

    if exercise.measure == "time":
        reps_fa = "۳۰–۴۵ ثانیه"
    elif exercise.measure == "distance":
        reps_fa = "۲۰–۳۰ متر"

    if ctx.profile.session_minutes <= 30:
        sets = min(sets, 2)
    elif ctx.profile.session_minutes <= 45:
        sets = min(sets, 3)
    if ctx.conservative:
        sets = max(2, sets - 1)
        rpe = min(rpe, ctx.cap)
        rest += CONSERVATIVE_REST_BONUS_SECONDS
    if ctx.week is not None and ctx.week.rpe_delta:
        # Effort can only come down (a deload); no week may lift it over the cap.
        rpe = max(4, min(ctx.cap, rpe + ctx.week.rpe_delta))
    return sets, reps_fa, rpe, rest


def _apply_priority(
    exercises: list[ProgramExercise], ctx: _Context
) -> list[ProgramExercise]:
    """One extra set on the first exercise of a muscle the person asked to emphasise.

    The same discipline as the weekly ramp: a single set, on one exercise, capped
    by ``MAX_SETS_PER_EXERCISE`` and dropped entirely if the day would then exceed
    its session budget. The engine never adds an exercise for a preference.
    """
    priorities = ctx.preferences.priority_muscles
    if not priorities or not exercises:
        return exercises
    budget = ctx.profile.session_minutes
    for index, item in enumerate(exercises):
        if item.muscle not in priorities:
            continue
        bigger = min(MAX_SETS_PER_EXERCISE, item.sets + 1)
        if bigger == item.sets:
            return exercises
        candidate = list(exercises)
        candidate[index] = replace(item, sets=bigger)
        if estimate_session_minutes(candidate) <= budget:
            return candidate
        # No slack: the set is not added. Dropping an accessory to make room would
        # change a movement the person did not ask to change — a preference is not
        # a permission to rewrite the rest of the day.
        return exercises
    return exercises


def _apply_week_volume(
    exercises: list[ProgramExercise],
    week: Optional[WeekPlan],
    session_minutes: Optional[int] = None,
) -> list[ProgramExercise]:
    """The volume half of a week's wave, applied to one day.

    A deload takes one set off **every** exercise (always fits the clock). A ramp
    adds one set to the **primary** slot only, because the session budget is a hard
    constraint: raising every exercise would push the day over its minutes and the
    fitter would delete an accessory, making the week look *lighter* than week one.

    A ramp that would not fit the budget is not applied at all. The alternative —
    adding the set and letting the fitter delete a movement — would turn a harder
    week into a shorter one, which is exactly the bug this function exists to avoid.
    """
    if week is None or not week.sets_delta or not exercises:
        return exercises
    if week.sets_delta < 0:
        return [
            replace(
                item,
                sets=max(1, min(MAX_SETS_PER_EXERCISE, item.sets + week.sets_delta)),
            )
            for item in exercises
        ]
    primary = next((item for item in exercises if item.muscle != "core"), exercises[0])
    ramped = max(1, min(MAX_SETS_PER_EXERCISE, primary.sets + week.sets_delta))
    if ramped == primary.sets:
        return exercises
    candidate = [
        replace(item, sets=ramped) if item is primary else item for item in exercises
    ]
    if session_minutes is not None and estimate_session_minutes(candidate) > session_minutes:
        return exercises
    return candidate


def estimate_session_minutes(exercises: list[ProgramExercise]) -> int:
    """Wall-clock estimate of one session, shared by the fitter and the validator."""
    seconds = 8 * 60 + 5 * 60
    for item in exercises:
        seconds += item.sets * (item.rest_seconds + 45)
    return max(20, round(seconds / 60))


def _fit_to_time(
    exercises: list[ProgramExercise], session_minutes: int
) -> list[ProgramExercise]:
    """Drop accessories, never the core slot, until the session fits."""
    while len(exercises) > 2 and estimate_session_minutes(exercises) > session_minutes:
        for index in range(len(exercises) - 1, -1, -1):
            if exercises[index].muscle != "core":
                exercises.pop(index)
                break
        else:
            exercises.pop()
    return exercises


def _weekly_volume(days: tuple[ProgramDay, ...]) -> tuple[MuscleVolume, ...]:
    totals: dict[str, int] = {}
    for day in days:
        for exercise in day.exercises:
            totals[exercise.muscle] = totals.get(exercise.muscle, 0) + exercise.sets
    return tuple(
        MuscleVolume(muscle=muscle, label_fa=MUSCLE_LABEL_FA[muscle], sets=float(totals[muscle]))
        for muscle in MUSCLE_ORDER
        if muscle in totals
    )


def _progression_fa(ctx: _Context) -> tuple[str, ...]:
    """Progression wording comes from the strategy; the tail rules are shared."""
    return ctx.strategy.progression(ctx.data)


def _notes_fa(ctx: _Context) -> tuple[str, ...]:
    notes = [
        "در دو هفتهٔ اول بار را سبک نگه دار و روی یادگیری الگوی حرکت تمرکز کن.",
        "اگر یک روز تمرین را از دست دادی، آن را در هفتهٔ بعد جبران نکن؛ از همان برنامه ادامه بده.",
    ]
    if ctx.emphasis.prefer_supported:
        notes.append("نسخه‌های تکیه‌گاه‌دار عمداً اولویت گرفته‌اند تا نیاز به تعادل کمتر شود.")
    if ctx.emphasis.add_rear_delt:
        notes.append("حرکت اضافی پشت شانه برای کار متعادل بالاتنه اضافه شده است، نه برای اصلاح وضعیت.")
    if ctx.emphasis.add_lunge:
        notes.append("حرکت تک‌پا برای کار متعادل دو طرف اضافه شده است، نه برای درمان.")
    if ctx.emphasis.mobility_break:
        notes.append("در طول روز یک استراحت ۲ دقیقه‌ای برای گردن و بالاتنه در نظر بگیر؛ این توصیهٔ درمانی نیست.")
    if ctx.dossier is not None:
        notes.extend(ctx.dossier.notes_fa())
        notes.append(
            "پروندهٔ هوش مصنوعی فقط از گزارش‌های خودت ساخته شده است؛ اپ تشخیص "
            "نمی‌دهد و جای ارزیابی پزشک را نمی‌گیرد."
        )
    if ctx.corrective:
        notes.append(
            "حرکت‌های «(اصلاحی)» از نگاشت سیگنال پاسچر به حرکت ساخته شده‌اند؛ "
            "کار متعادل‌کننده‌اند و ادعای اصلاح وضعیت یا درمان ندارند."
        )
    return tuple(notes)


def _build_days(
    profile: AthleteProfile,
    split: tuple[tuple[str, str], ...],
    ctx: _Context,
) -> tuple[ProgramDay, ...]:
    days: list[ProgramDay] = []
    used: set[str] = set()
    base_count = min(
        SESSION_EXERCISES[profile.session_minutes],
        EXPERIENCE_MAX_EXERCISES[profile.experience.value],
    )
    for day_idx, (day_name, focus) in enumerate(split):
        slots = list(FOCUS_SLOTS[focus])
        # The deload selects with the *same* slots as the base week and drops
        # one exercise afterwards. Shortening the slot list instead would change
        # which exercise each later slot picks (the rotation depends on what has
        # already been used), and a lighter week must not train other movements.
        count = min(base_count, len(slots))
        selected = slots[:count]
        avoided = ctx.preferences.avoided_patterns()
        if avoided:
            kept = [pattern for pattern in selected if pattern not in avoided]
            if len(kept) < len(selected):
                ctx.stats["trimmed_days"] = ctx.stats.get("trimmed_days", 0) + 1
            selected = kept

        # The core slot is kept whenever the session allows four exercises.
        if "core" in slots and "core" not in selected and count >= 5:
            selected[-1] = "core"

        # At most one posture-driven extra slot, and only when time permits.
        if ctx.emphasis.active and profile.session_minutes >= 45 and count < 8:
            extra: Optional[str] = None
            if (
                ctx.emphasis.add_rear_delt
                and focus in {"upper", "full_body", "push", "pull"}
                and "rear_delt" not in selected
            ):
                extra = "rear_delt"
            elif (
                ctx.emphasis.add_lunge
                and focus in {"lower", "legs", "full_body"}
                and "lunge" not in selected
            ):
                extra = "lunge"
            if extra is not None:
                selected.append(extra)

        exercises: list[ProgramExercise] = []
        for slot_idx, pattern in enumerate(selected):
            chosen = _select_exercise(pattern, ctx, used, day_idx, slot_idx)
            if chosen is None:
                continue
            used.add(chosen.id)
            sets, reps_fa, rpe, rest = _prescribe(chosen, ctx)
            cues = " ".join(chosen.cues) if chosen.cues else DEFAULT_CUE_FA[chosen.pattern]
            exercises.append(
                ProgramExercise(
                    exercise_id=chosen.id,
                    name_fa=chosen.name_fa,
                    pattern=chosen.pattern,
                    muscle=chosen.muscle,
                    sets=sets,
                    reps_fa=reps_fa,
                    rpe=rpe,
                    rest_seconds=rest,
                    note_fa=cues,
                    equipment=chosen.equipment,
                )
            )

        if ctx.lock is not None and day_idx in ctx.lock:
            # A later week of the same cycle repeats the base week's movements.
            # The rotation may have picked a sibling for the same slot, and a
            # wave must not quietly become a different plan.
            allowed = ctx.lock[day_idx]
            exercises = [item for item in exercises if item.exercise_id in allowed]
        exercises = _apply_week_volume(exercises, ctx.week, ctx.profile.session_minutes)
        if ctx.week is not None and ctx.week.is_deload and len(exercises) >= 3:
            # One movement fewer, and never the only one left on the day.
            exercises = exercises[:-1]

        # کار اصلاحی: برای اهداف سلامت/اصلاحی، روزانه یک حرکت از نگاشت
        # ناهنجاری→حرکت (به‌ترتیب چرخشی) اضافه می‌شود؛ هرگز جای حرکات اصلی
        # را نمی‌گیرد و با سقف شدت همان برنامه محدود می‌ماند.
        if ctx.corrective and len(exercises) < 8:
            present_ids = {item.exercise_id for item in exercises}
            present_patterns = {item.pattern for item in exercises}
            for offset in range(len(ctx.corrective)):
                item = ctx.corrective[(day_idx + offset) % len(ctx.corrective)]
                if item.exercise_id in present_ids or item.pattern in present_patterns:
                    continue
                exercises.append(
                    ProgramExercise(
                        exercise_id=item.exercise_id,
                        name_fa=item.name_fa + ' (اصلاحی)',
                        pattern=item.pattern,
                        muscle=item.muscle,
                        sets=item.sets,
                        reps_fa=item.reps_fa,
                        rpe=min(item.rpe, ctx.cap),
                        rest_seconds=item.rest_seconds,
                        note_fa=item.note_fa + ' کار متعادل‌کننده، نه درمان.',
                        equipment=item.equipment,
                    )
                )
                break

        exercises = _fit_to_time(exercises, profile.session_minutes)
        if not exercises:
            continue
        # The person's emphasis is applied *after* the clock has done its work:
        # a set that only fits because the fitter has not run yet is not a set
        # that fits. From here the only way to add it is to trade an accessory.
        exercises = _apply_priority(exercises, ctx)
        days.append(
            ProgramDay(
                name_fa=day_name,
                focus=focus,
                focus_label_fa=FOCUS_LABEL_FA[focus],
                exercises=tuple(exercises),
                estimated_minutes=estimate_session_minutes(exercises),
            )
        )
    return tuple(days)


def build_program(
    profile: AthleteProfile,
    posture: Optional[PostureSnapshot] = None,
    dossier: Optional[Dossier] = None,
    *,
    strategy: Optional[GoalStrategy] = None,
    week: Optional[WeekPlan] = None,
    lock_days: Optional[dict[int, tuple[str, ...]]] = None,
) -> Program:
    """Build one program (or a safety-withheld outcome) from explicit inputs.

    ``dossier`` پروندهٔ هوش مصنوعی است (آنتروپومتری، آزمایش گزارش‌شده، تغذیه و
    پرسشنامهٔ کودک). اثرش فقط سخت‌ترکردن سقف شدت و افزودن یادداشت/ارجاع است؛
    هیچ‌وقت برنامهٔ پرخطرتری نمی‌سازد.
    """
    decision = screen(profile)
    if dossier is not None and dossier.is_empty:
        dossier = None
    preferences = TrainingPreferences.from_context(
        getattr(dossier, "context", None) if dossier is not None else None
    )
    chosen = strategy if strategy is not None else strategy_for(profile.goal)
    signals = signals_from_snapshot(posture)
    if not profile.include_posture_emphasis:
        signals = tuple(replace(signal, used_in_program=False) for signal in signals)
    emphasis = (
        emphasise_only_gently(
            emphasis_from_signals(signals), signal_confidence(posture, signals)
        )
        if profile.include_posture_emphasis
        else Emphasis()
    )
    seed = _seed(profile, posture)
    # All weeks of one cycle keep the same seed: the exercises stay the same and the
    # wave is visible in sets and effort, not hidden in a different selection.
    program_id = _program_id(profile, posture, dossier, week=week)

    if not decision.allowed:
        withheld_signals = tuple(replace(signal, used_in_program=False) for signal in signals)
        posture_lines = posture_notes_fa(posture, withheld_signals, Emphasis()) + (
            "چون برنامه صادر نشد، هیچ دادهٔ پاسچری در انتخاب تمرین استفاده نشد.",
        )
        return Program(
            program_id=program_id,
            version=PROGRAM_VERSION,
            status=ProgramStatus.WITHHELD_FOR_SAFETY,
            goal=profile.goal.value,
            experience=profile.experience.value,
            equipment=profile.equipment.value,
            age_band=profile.age_band.value,
            days_per_week=profile.days_per_week,
            session_minutes=profile.session_minutes,
            split_name_fa="برنامه صادر نشد",
            posture_used=False,
            posture_signals=withheld_signals,
            posture_fa=posture_lines,
            withheld_reason_fa=decision.reasons_fa,
            withheld_actions_fa=decision.actions_fa,
            safety_fa=SAFETY_LINES_FA,
            limitations_fa=LIMITATIONS_FA,
            preferences_fa=(
                ("اولویت/درد گزارش‌شده اعمال نشد: برای این درخواست برنامه‌ای صادر نشد.",)
                if preferences.active
                else ()
            ),
            notes_fa=("هیچ تمرینی برای این درخواست انتخاب نشد.",),
            notice_fa=PROGRAM_NOTICE_FA,
            seed=seed,
            week_index=week.index if week is not None else 1,
            week_label_fa=week.label_fa if week is not None else "",
            week_note_fa=week.note_fa if week is not None else "",
            cycle_weeks=week.total_weeks if week is not None else 1,
        )

    cap = rpe_cap(profile, decision)
    if dossier is not None:
        # سقف شدت فقط سخت‌تر می‌شود؛ هیچ ورودی‌ای سقف را بالا نمی‌برد.
        cap = max(4, cap + dossier.rpe_cap_delta())
    data = StrategyInput(
        goal=profile.goal.value,
        experience=profile.experience.value,
        session_minutes=profile.session_minutes,
        days_per_week=profile.days_per_week,
        equipment=profile.equipment.value,
        age_band=profile.age_band.value,
        conservative=decision.conservative,
        include_posture_emphasis=profile.include_posture_emphasis,
        posture_available=any(signal.used_in_program for signal in signals),
        intensity_cap=cap,
        reported_findings=(
            tuple((getattr(dossier, "context", None) or {}).get("lab_reported", ()))
            if dossier is not None
            else ()
        ),
    )
    active_metrics = {signal.measurement_id for signal in signals if signal.used_in_program}
    # A corrective block is a program change, so it obeys the same confidence gate as
    # the emphasis: low confidence keeps the suggestion line and adds no exercise.
    posture_confidence = signal_confidence(posture, signals)
    corrective_items = (
        prescribe_corrective(
            active_metrics,
            equipment=profile.equipment.value,
            experience=profile.experience.value,
        )
        if chosen.wants_corrective(data) and posture_confidence != "low"
        else ()
    )
    if not chosen.wants_posture(data):
        signals = tuple(replace(signal, used_in_program=False) for signal in signals)
        emphasis = Emphasis()
    ctx = _Context(
        profile=profile,
        seed=seed,
        max_difficulty={"beginner": 1, "intermediate": 2, "advanced": 3}[profile.experience.value],
        caps=EQUIPMENT_CAPABILITIES[profile.equipment.value],
        emphasis=emphasis,
        conservative=decision.conservative,
        cap=cap,
        strategy=chosen,
        data=data,
        week=week,
        lock=(
            {index: frozenset(ids) for index, ids in lock_days.items()}
            if lock_days
            else None
        ),
        corrective=corrective_items,
        dossier=dossier,
        preferences=preferences,
    )
    schedule = _schedule_from_context(dossier, profile)
    split = choose_split(profile, schedule=schedule)
    days = _build_days(profile, split, ctx)

    readiness = _readiness_from_context(dossier)
    from posture_ai.lab.program.readiness import VERDICT_FACTOR

    adjustment = _adjustment_from_context(dossier)
    # Two answers may lower volume today: how the person slept, and what the last
    # cycle's verdict said. They do not compound — the stricter one applies.
    factor = min(
        readiness.factor if readiness is not None else 1.0,
        VERDICT_FACTOR.get(adjustment, 1.0),
    )
    sets_before = sum(item.sets for day in days for item in day.exercises)
    if factor < 1.0 and any(d.exercises for d in days):
        days = _apply_volume_factor(days, factor)
    sets_after = sum(item.sets for day in days for item in day.exercises)
    posture_used = emphasis.active and any(signal.used_in_program for signal in signals)

    # What the person's two answers actually did to this plan — computed from the
    # built days, never asserted. A priority that no day trains is reported as such.
    applied = tuple(
        muscle
        for muscle in preferences.priority_muscles
        if any(item.muscle == muscle for day in days for item in day.exercises)
    )
    preferences_lines = preferences_lines_fa(
        preferences,
        applied=applied,
        days_trimmed=ctx.stats.get("trimmed_days", 0),
    )

    # Loads: only from the person's own report, and never at all while a joint hurts.
    from posture_ai.lab.program.load import build_load_lines
    from posture_ai.lab.program.preferences import PATTERN_LABEL_FA

    reported_loads = _loads_from_context(dossier)
    blocked_reason = (
        "چون درد مفصلی گزارش شده، عدد بار حذف" if preferences.pain_areas else None
    )
    loads_lines = build_load_lines(
        reported_loads,
        target_reps_by_pattern=_target_reps_by_pattern(days),
        label_by_pattern=PATTERN_LABEL_FA,
        blocked_reason=blocked_reason,
    ) if (reported_loads or blocked_reason) else ()
    schedule_lines = (
        tuple(schedule.lines_fa) + tuple(schedule.conflicts_fa) if schedule is not None else ()
    )

    safety_lines = list(SAFETY_LINES_FA)
    dossier_referrals = dossier.referral_fa() if dossier is not None else ()
    if decision.conservative:
        safety_lines.append(
            f"به دلیل شرایط ثبت‌شده، سقف شدت در این برنامه RPE {fa_digits(str(cap))} است و اجرا فقط زیر نظارت توصیه می‌شود."
        )
    for reason in decision.reasons_fa:
        safety_lines.append(reason)

    posture_lines = posture_notes_fa(posture, signals, emphasis)
    # تحلیل اختصاصی کیفوز/زانوی ضربدری/افتادگی شانه — با پاسخ صادقانه، نه عدد ساختگی.
    if posture is not None:
        posture_lines = posture_lines + dedicated_notes_fa(posture)
    if not posture_used and posture is not None:
        posture_lines = posture_lines + ("دادهٔ پاسچر بررسی شد ولی در انتخاب تمرین اثری نداشت.",)

    return Program(
        program_id=program_id,
        version=PROGRAM_VERSION,
        status=ProgramStatus.READY,
        goal=profile.goal.value,
        experience=profile.experience.value,
        equipment=profile.equipment.value,
        age_band=profile.age_band.value,
        days_per_week=profile.days_per_week,
        session_minutes=profile.session_minutes,
        split_name_fa=(
            FORCED_SPLIT_NAMES_FA.get(profile.days_per_week)
            or SPLIT_NAMES_FA[profile.days_per_week]
            if schedule is not None and getattr(schedule, "consecutive", False)
            else SPLIT_NAMES_FA[profile.days_per_week]
        ),
        days=days,
        weekly_volume=_weekly_volume(days),
        progression_fa=_progression_fa(ctx),
        warmup_fa=WARMUP_LINES_FA,
        safety_fa=tuple(safety_lines),
        posture_fa=posture_lines,
        posture_used=posture_used,
        posture_signals=signals,
        corrective_fa=corrective_lines_fa(corrective_items),
        dossier_fa=dossier.notes_fa() if dossier is not None else (),
        dossier_referral_fa=dossier_referrals,
        talent_fa=dossier.talent_fa() if dossier is not None else (),
        limitations_fa=LIMITATIONS_FA,
        preferences_fa=preferences_lines,
        loads_fa=loads_lines,
        schedule_fa=schedule_lines,
        readiness_fa=(
            tuple(readiness.lines_fa(sets_before=sets_before, sets_after=sets_after))
            if readiness is not None
            else ()
        ),
        adjustment_fa=adjustment_lines_fa(adjustment, factor=factor) if adjustment else (),
        notes_fa=_notes_fa(ctx) + ((week.note_fa,) if week is not None and week.note_fa else ()),
        notice_fa=PROGRAM_NOTICE_FA,
        seed=seed,
        week_index=week.index if week is not None else 1,
        week_label_fa=week.label_fa if week is not None else "",
        week_note_fa=week.note_fa if week is not None else "",
        cycle_weeks=week.total_weeks if week is not None else 1,
    )
