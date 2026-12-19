"""نگاشت ناهنجاری نمایشی پاسچر به حرکت اصلاحی — بدون ادعای درمان.

قاعده‌ها:

1. فقط همان پنج متریکِ دارای باند (``F01``، ``F02``، ``F03``، ``L01``، ``L02``)
   ورودی این نگاشت‌اند؛ هیچ متریک دیگری حدس زده نمی‌شود.
2. هر باند «قابل‌توجه» یا «کوچک» فقط می‌گوید کدام الگوی حرکتی برای **کار
   متعادل‌کننده** اضافه شود؛ متن‌ها هرگز نمی‌گویند وضعیت اصلاح یا درمان می‌شود.
3. انتخاب حرکت از همان کتابخانهٔ ۱۱۶ حرکتی و با همان سقف تجهیزات/سختی است.
4. خروجی قطعی است: با همان سیگنال‌ها همیشه همان حرکات و همان متن‌ها برمی‌گردد.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from posture_ai.lab.program.library import EXERCISES, Exercise
from posture_ai.lab.program.policy import (
    EQUIPMENT_CAPABILITIES,
    POSTURE_METRIC_NAME_FA,
)
from posture_ai.lab.program.text import fa_digits

__all__ = [
    "CORRECTIVE_MAP",
    "CORRECTIVE_NOTICE_FA",
    "CorrectiveItem",
    "prescribe_corrective",
]

CORRECTIVE_NOTICE_FA = (
    "این حرکات برای کار متعادل‌کننده انتخاب شده‌اند؛ ادعای اصلاح وضعیت یا درمان ندارند "
    "و جای ارزیابی فیزیوتراپیست را نمی‌گیرند."
)

#: ترتیب الگوهای حرکتی پیشنهادی برای هر متریک پاسچر.
CORRECTIVE_MAP: dict[str, tuple[str, ...]] = {
    "F01": ("rear_delt", "horizontal_pull"),  # شیب خط شانه
    "F02": ("lunge", "core"),  # شیب خط لگن
    "F03": ("core", "horizontal_pull"),  # جابه‌جایی افقی شانه نسبت به لگن
    "L01": ("rear_delt", "vertical_pull"),  # انحراف جانبی سر
    "L02": ("core", "lunge"),  # شیب جانبی تنه
}

#: توضیح کوتاه هر متریک برای متن خروجی.
_REASON_FA = {
    "F01": "خط شانه نامتقارن دیده شد",
    "F02": "خط لگن نامتقارن دیده شد",
    "F03": "مرکز شانه نسبت به لگن جابه‌جا دیده شد",
    "L01": "سر نسبت به شانه انحراف جانبی داشت",
    "L02": "تنه شیب جانبی داشت",
}

_EXPERIENCE_MAX_DIFFICULTY = {"beginner": 1, "intermediate": 2, "advanced": 3}

_CORRECTIVE_SETS = 2
_CORRECTIVE_REPS_FA = "۱۰–۱۵"
_CORRECTIVE_RPE = 4
_CORRECTIVE_REST = 60


@dataclass(frozen=True)
class CorrectiveItem:
    """یک حرکت اصلاحی پیشنهادی برای یک سیگنال پاسچر."""

    metric_id: str
    metric_name_fa: str
    exercise_id: str
    name_fa: str
    pattern: str
    muscle: str
    equipment: str
    sets: int
    reps_fa: str
    rpe: int
    rest_seconds: int
    note_fa: str

    def line_fa(self) -> str:
        return (
            f"{self.metric_name_fa} ({_REASON_FA[self.metric_id]}): "
            f"{self.name_fa} — {fa_digits(str(self.sets))} ست × {self.reps_fa}، "
            f"RPE حدود {fa_digits(str(self.rpe))}"
        )


def _allowed_equipment(equipment: str) -> set[str]:
    return set(EQUIPMENT_CAPABILITIES.get(equipment, {"bodyweight"}))


def _pick(pattern: str, equipment: str, experience: str) -> Exercise | None:
    allowed = _allowed_equipment(equipment)
    max_difficulty = _EXPERIENCE_MAX_DIFFICULTY.get(experience, 1)
    pool = [
        item
        for item in EXERCISES
        if item.pattern == pattern
        and item.equipment in allowed
        and item.difficulty <= max_difficulty
    ]
    if not pool:
        return None
    # پایدارترین انتخاب: سبک‌ترین سختی، بعد شناسه.
    pool.sort(key=lambda item: (item.difficulty, item.id))
    return pool[0]


def prescribe_corrective(
    active_metrics: Iterable[str],
    *,
    equipment: str,
    experience: str,
    limit: int = 2,
) -> tuple[CorrectiveItem, ...]:
    """برای هر متریک فعال (به ترتیب ثابت) یک حرکت اصلاحی برمی‌گرداند."""
    items: list[CorrectiveItem] = []
    used: set[str] = set()
    for metric_id in ("F01", "F02", "F03", "L01", "L02"):
        if metric_id not in set(active_metrics):
            continue
        for pattern in CORRECTIVE_MAP[metric_id]:
            exercise = _pick(pattern, equipment, experience)
            if exercise is None or exercise.id in used:
                continue
            used.add(exercise.id)
            items.append(
                CorrectiveItem(
                    metric_id=metric_id,
                    metric_name_fa=POSTURE_METRIC_NAME_FA[metric_id],
                    exercise_id=exercise.id,
                    name_fa=exercise.name_fa,
                    pattern=exercise.pattern,
                    muscle=exercise.muscle,
                    equipment=exercise.equipment,
                    sets=_CORRECTIVE_SETS,
                    reps_fa=_CORRECTIVE_REPS_FA,
                    rpe=_CORRECTIVE_RPE,
                    rest_seconds=_CORRECTIVE_REST,
                    note_fa=(
                        exercise.cues[0]
                        if exercise.cues
                        else "حرکت را آهسته و کنترل‌شده انجام بده."
                    ),
                )
            )
            break
        if len(items) >= limit:
            break
    return tuple(items)


def corrective_lines_fa(items: Sequence[CorrectiveItem]) -> tuple[str, ...]:
    if not items:
        return ()
    return tuple(item.line_fa() for item in items) + (CORRECTIVE_NOTICE_FA,)
