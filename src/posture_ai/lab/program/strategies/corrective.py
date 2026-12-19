"""اصلاح ناهنجاری وضعیتی — کم‌ترین شدت، بیشترین توجه به کنترل حرکت."""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
    prescribe_from_tables,
)

GOAL = "corrective"


class CorrectiveStrategy(GoalStrategy):
    goal = GOAL
    label_fa = "اصلاح ناهنجاری وضعیتی (حرکات اصلاحی)"
    summary_fa = "کار متعادل‌کننده بر پایهٔ سیگنال پاسچر؛ پیشرفت با کیفیت حرکت سنجیده می‌شود، نه با وزنه."

    def assess(self, data: StrategyInput) -> StrategyAssessment:
        return StrategyAssessment(
            goal=self.goal,
            label_fa=self.label_fa,
            focus_fa="حرکات متعادل‌کننده برای نواحی‌ای که سیگنال پاسچر دارند، در کنار کار پایهٔ کل بدن.",
            uses_posture=True,
            uses_corrective_mapping=True,
            priority_muscles=("core", "back", "glutes"),
            evidence_fa=(
                "نگاشت ناهنجاری→حرکت فقط از شاخص‌های معتبر همان جلسه ساخته می‌شود.",
                "شدت از سقف اصلاحی (RPE ۶) بالاتر نمی‌رود و پیشرفت با تکرار/کیفیت است، نه بار.",
                "شاخص ارزیابی‌نشده هیچ حرکتی تولید نمی‌کند؛ برای آن عدد ساخته نمی‌شود.",
            ),
            limits_fa="حرکات این برنامه کار متعادل‌کننده‌اند و ادعای اصلاح وضعیت یا درمان ندارند.",
        )

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription:
        return prescribe_from_tables(self.goal, kind, data.experience)

    def bias(self, pool, pattern, data: StrategyInput):
        return list(pool)

    def progression(self, data: StrategyInput) -> tuple[str, ...]:
        return (
            "حرکات اصلاحی را آهسته و کنترل‌شده انجام بده؛ پیشرفت با تکرار و کیفیت حرکت سنجیده "
            "می‌شود نه با وزنه.",
            "اگر درد یا بی‌حسی حس شد، همان جلسه را قطع کن.",
            "هر ۴ تا ۶ هفته یک هفتهٔ سبک‌تر: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
            "اگر دو جلسهٔ پیاپی افت کنترل حرکت داشتی، یک هفته بار را کم کن.",
        )

    def wants_corrective(self, data: StrategyInput) -> bool:
        return True

    def wants_posture(self, data: StrategyInput) -> bool:
        return data.include_posture_emphasis


STRATEGY = CorrectiveStrategy()
