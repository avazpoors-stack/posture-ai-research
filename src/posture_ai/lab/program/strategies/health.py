"""سلامت عمومی — کمترین شدت، بیشترین پایداری و پیشگیری."""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
    prescribe_from_tables,
)

GOAL = "health"


class HealthStrategy(GoalStrategy):
    goal = GOAL
    label_fa = "سلامت عمومی و پیشگیری از آسیب"
    summary_fa = "برنامهٔ پایه برای کل بدن با شدت محافظه‌کارانه؛ هدف ساختن عادت و الگوی حرکت است، نه رکورد."

    def assess(self, data: StrategyInput) -> StrategyAssessment:
        return StrategyAssessment(
            goal=self.goal,
            label_fa=self.label_fa,
            focus_fa="کل بدن با شدت پایین؛ هر جلسه الگوهای اصلی حرکت را پوشش می‌دهد.",
            uses_posture=True,
            uses_corrective_mapping=True,
            priority_muscles=("core", "back", "glutes", "quads"),
            evidence_fa=(
                "شدت از سقف سلامت (RPE ۶) بالاتر نمی‌رود.",
                "سیگنال‌های پاسچر فقط ترتیب و تکیه‌گاه حرکت را عوض می‌کنند، نه شدت را بالا نمی‌برند.",
                "تجربهٔ کم یا سن بالا برنامه را محافظه‌کارانه‌تر می‌کند، نه سبک‌تر از حد بی‌اثر.",
            ),
            limits_fa="این برنامه درمان یا پیشگیری تضمین‌شده از آسیب نیست.",
        )

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription:
        return prescribe_from_tables(self.goal, kind, data.experience)

    def bias(self, pool, pattern, data: StrategyInput):
        # Health keeps the supported variants first when posture asks for it; no
        # other re-ordering, so the seed choice stays broad.
        return list(pool)

    def progression(self, data: StrategyInput) -> tuple[str, ...]:
        return (
            "هدف سلامت است، نه رکورد: وقتی همهٔ ست‌ها با فرم پایدار و بدون درد تمام شد، "
            "اول تکرار را کمی بالا ببر و بار را فقط اگر لازم بود.",
            "هر جلسه فقط یک چیز را عوض کن (تکرار یا بار) تا پیشرفت قابل پیگیری بماند.",
            "هر ۴ تا ۶ هفته یک هفتهٔ سبک‌تر: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
            "اگر دو جلسهٔ پیاپی افت فرم یا خستگی غیرعادی داشتی، یک هفته بار را کم کن.",
        )

    def wants_corrective(self, data: StrategyInput) -> bool:
        return True

    def wants_posture(self, data: StrategyInput) -> bool:
        return data.include_posture_emphasis


STRATEGY = HealthStrategy()
