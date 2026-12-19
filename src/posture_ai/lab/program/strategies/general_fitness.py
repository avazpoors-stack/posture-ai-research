"""تناسب اندام عمومی — ترکیب متعادل قدرت، استقامت و تحرک."""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
    prescribe_from_tables,
)

GOAL = "general_fitness"


class GeneralFitnessStrategy(GoalStrategy):
    goal = GOAL
    label_fa = "تناسب اندام عمومی"
    summary_fa = "برنامهٔ متعادل برای کل بدن: بدون تمرکز روی یک ویژگی، با پوشش همهٔ الگوهای اصلی حرکت."

    def assess(self, data: StrategyInput) -> StrategyAssessment:
        return StrategyAssessment(
            goal=self.goal,
            label_fa=self.label_fa,
            focus_fa="پوشش متعادل الگوهای حرکت (اسکوات، لگن، فشار، کشش، مرکز بدن) در هر هفته.",
            uses_posture=True,
            uses_corrective_mapping=False,
            priority_muscles=("quads", "back", "chest", "core"),
            evidence_fa=(
                "هیچ ویژگی (قدرت، حجم یا چربی) بیش از بقیه وزن نمی‌گیرد.",
                "سیگنال پاسچر فقط تکیه‌گاه و ترتیب را عوض می‌کند؛ برنامه را یک‌طرفه نمی‌کند.",
                "شدت از سقف عمومی (RPE ۷) بالاتر نمی‌رود.",
            ),
            limits_fa="این برنامه برای بهبود عملکرد ورزشی خاص طراحی نشده است.",
        )

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription:
        return prescribe_from_tables(self.goal, kind, data.experience)

    def bias(self, pool, pattern, data: StrategyInput):
        return list(pool)

    def progression(self, data: StrategyInput) -> tuple[str, ...]:
        return (
            "وقتی همهٔ ست‌ها راحت و با فرم پایدار انجام شد، ابتدا تکرار و بعد بار را کمی بالا ببر.",
            "هر جلسه فقط یک چیز را عوض کن تا پیشرفت قابل پیگیری بماند.",
            "هر ۴ تا ۶ هفته یک هفتهٔ سبک‌تر: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
            "اگر دو جلسهٔ پیاپی افت فرم یا خستگی غیرعادی داشتی، یک هفته بار را کم کن.",
        )

    def wants_corrective(self, data: StrategyInput) -> bool:
        return False

    def wants_posture(self, data: StrategyInput) -> bool:
        return data.include_posture_emphasis


STRATEGY = GeneralFitnessStrategy()
