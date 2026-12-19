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
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Optional

from posture_ai.lab.program.constants import PROGRAM_NOTICE_FA, PROGRAM_VERSION
from posture_ai.lab.program.contracts import (
    AthleteProfile,
    Experience,
    Goal,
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
from posture_ai.lab.program.policy import (
    COMPOUND_REPS_FA,
    COMPOUND_RPE,
    COMPOUND_SETS,
    CONSERVATIVE_REST_BONUS_SECONDS,
    CORE_SETS,
    DEFAULT_CUE_FA,
    EQUIPMENT_CAPABILITIES,
    EXPERIENCE_MAX_EXERCISES,
    ISOLATION_REPS_FA,
    ISOLATION_SETS,
    MUSCLE_LABEL_FA,
    MUSCLE_ORDER,
    REST_SECONDS,
    SESSION_EXERCISES,
)
from posture_ai.lab.program.posture import (
    Emphasis,
    emphasis_from_signals,
    posture_notes_fa,
    signals_from_snapshot,
)
from posture_ai.lab.program.safety import rpe_cap, screen
from posture_ai.lab.program.text import fa_digits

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
    corrective: tuple[CorrectiveItem, ...] = ()
    dossier: Optional[Dossier] = None


def _canonical(payload: object) -> str:
    return json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _program_id(
    profile: AthleteProfile,
    posture: Optional[PostureSnapshot],
    dossier: Optional[Dossier] = None,
) -> str:
    payload = {
        "engine": PROGRAM_VERSION,
        "profile": profile.as_dict(),
        "posture": posture.as_dict() if posture is not None else None,
        # پرونده بخشی از هویت برنامه است: پروندهٔ متفاوت = برنامهٔ متفاوت.
        "dossier": dossier.as_dict() if dossier is not None else None,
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


def choose_split(profile: AthleteProfile) -> tuple[tuple[str, str], ...]:
    days = profile.days_per_week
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
        if ctx.profile.goal.value == "strength" and pattern == "hinge":
            hamstrings = [item for item in pool if item.muscle == "hamstrings"]
            if hamstrings:
                pool = hamstrings
        if ctx.profile.goal.value == "strength" and pattern in COMPOUND_PATTERNS:
            best = max(item.difficulty for item in pool)
            strongest = [item for item in pool if item.difficulty == best]
            if strongest:
                pool = strongest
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
    goal = ctx.profile.goal.value
    experience = ctx.profile.experience.value
    if exercise.kind == "core":
        sets = CORE_SETS[experience]
        reps_fa = {"time": "۳۰–۴۵ ثانیه", "distance": "۲۰–۳۰ متر"}.get(exercise.measure, "۱۰–۱۵")
        rpe = min(ctx.cap, 6)
        rest = REST_SECONDS[goal]["core"]
    elif exercise.kind == "isolation":
        sets = ISOLATION_SETS[experience]
        reps_fa = ISOLATION_REPS_FA[goal]
        rpe = min(ctx.cap, 8)
        rest = REST_SECONDS[goal]["isolation"]
    else:
        sets = COMPOUND_SETS[goal][experience]
        reps_fa = COMPOUND_REPS_FA[goal][experience]
        rpe = min(ctx.cap, COMPOUND_RPE[goal][experience])
        rest = REST_SECONDS[goal]["compound"]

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
    return sets, reps_fa, rpe, rest


def _estimate_minutes(exercises: list[ProgramExercise]) -> int:
    seconds = 8 * 60 + 5 * 60
    for item in exercises:
        seconds += item.sets * (item.rest_seconds + 45)
    return max(20, round(seconds / 60))


def _fit_to_time(
    exercises: list[ProgramExercise], session_minutes: int
) -> list[ProgramExercise]:
    """Drop accessories, never the core slot, until the session fits."""
    while len(exercises) > 2 and _estimate_minutes(exercises) > session_minutes:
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


def _progression_fa(profile: AthleteProfile) -> tuple[str, ...]:
    goal = profile.goal.value
    if goal == "strength":
        first = (
            "پیشرفت دوگانه: وقتی در همهٔ ست‌های حرکت اصلی سقف تکرارها با فرم پایدار و RPE هدف انجام شد، "
            "بار را ۲٫۵ تا ۵ کیلوگرم (یا یک پله) افزایش بده و به کف محدودهٔ تکرار برگرد."
        )
    elif goal == "hypertrophy":
        first = (
            "پیشرفت دوگانه: ابتدا یک تکرار به هر ست اضافه کن؛ وقتی سقف محدودهٔ تکرار با فرم پایدار رسید، "
            "بار را حدود ۲٫۵ تا ۵ درصد بالا ببر و به کف محدوده برگرد."
        )
    elif goal == "fat_loss":
        first = (
            "بار را ثابت نگه دار و ابتدا تکرار یا تعداد ست را کم‌کم بالا ببر؛ "
            "در صورت افت فرم، استراحت را کوتاه‌تر نکن و بار را کم کن."
        )
    elif goal == "health":
        first = (
            "هدف سلامت است، نه رکورد: وقتی همهٔ ست‌ها با فرم پایدار و بدون درد تمام شد، "
            "اول تکرار را کمی بالا ببر و بار را فقط اگر لازم بود."
        )
    elif goal == "corrective":
        first = (
            "حرکات اصلاحی را آهسته و کنترل‌شده انجام بده؛ پیشرفت با تکرار و کیفیت حرکت "
            "سنجیده می‌شود نه با وزنه. اگر درد یا بی‌حسی حس شد، همان جلسه را قطع کن."
        )
    else:
        first = (
            "وقتی همهٔ ست‌ها راحت و با فرم پایدار انجام شد، ابتدا تکرار و بعد بار را کمی بالا ببر."
        )
    return (
        first,
        "هر جلسه بار یا تکرار را فقط در یکی از حرکت‌ها افزایش بده تا پیشرفت قابل پیگیری بماند.",
        "هر ۴ تا ۶ هفته یک هفتهٔ دلود: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
        "اگر دو جلسهٔ پیاپی افت فرم یا خستگی غیرعادی داشتی، یک هفته بار را کم کن.",
    )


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
        count = min(base_count, len(slots))
        selected = slots[:count]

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
        days.append(
            ProgramDay(
                name_fa=day_name,
                focus=focus,
                focus_label_fa=FOCUS_LABEL_FA[focus],
                exercises=tuple(exercises),
                estimated_minutes=_estimate_minutes(exercises),
            )
        )
    return tuple(days)


def build_program(
    profile: AthleteProfile,
    posture: Optional[PostureSnapshot] = None,
    dossier: Optional[Dossier] = None,
) -> Program:
    """Build one program (or a safety-withheld outcome) from explicit inputs.

    ``dossier`` پروندهٔ هوش مصنوعی است (آنتروپومتری، آزمایش گزارش‌شده، تغذیه و
    پرسشنامهٔ کودک). اثرش فقط سخت‌ترکردن سقف شدت و افزودن یادداشت/ارجاع است؛
    هیچ‌وقت برنامهٔ پرخطرتری نمی‌سازد.
    """
    decision = screen(profile)
    if dossier is not None and dossier.is_empty:
        dossier = None
    signals = signals_from_snapshot(posture)
    if not profile.include_posture_emphasis:
        signals = tuple(replace(signal, used_in_program=False) for signal in signals)
    emphasis = (
        emphasis_from_signals(signals)
        if profile.include_posture_emphasis
        else Emphasis()
    )
    seed = _seed(profile, posture)
    program_id = _program_id(profile, posture, dossier)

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
            notes_fa=("هیچ تمرینی برای این درخواست انتخاب نشد.",),
            notice_fa=PROGRAM_NOTICE_FA,
            seed=seed,
        )

    cap = rpe_cap(profile, decision)
    if dossier is not None:
        # سقف شدت فقط سخت‌تر می‌شود؛ هیچ ورودی‌ای سقف را بالا نمی‌برد.
        cap = max(4, cap + dossier.rpe_cap_delta())
    active_metrics = {signal.measurement_id for signal in signals if signal.used_in_program}
    corrective_items = (
        prescribe_corrective(
            active_metrics,
            equipment=profile.equipment.value,
            experience=profile.experience.value,
        )
        if profile.goal in {Goal.HEALTH, Goal.CORRECTIVE}
        else ()
    )
    ctx = _Context(
        profile=profile,
        seed=seed,
        max_difficulty={"beginner": 1, "intermediate": 2, "advanced": 3}[profile.experience.value],
        caps=EQUIPMENT_CAPABILITIES[profile.equipment.value],
        emphasis=emphasis,
        conservative=decision.conservative,
        cap=cap,
        corrective=corrective_items,
        dossier=dossier,
    )
    split = choose_split(profile)
    days = _build_days(profile, split, ctx)
    posture_used = emphasis.active and any(signal.used_in_program for signal in signals)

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
        split_name_fa=SPLIT_NAMES_FA[profile.days_per_week],
        days=days,
        weekly_volume=_weekly_volume(days),
        progression_fa=_progression_fa(profile),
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
        notes_fa=_notes_fa(ctx),
        notice_fa=PROGRAM_NOTICE_FA,
        seed=seed,
    )
