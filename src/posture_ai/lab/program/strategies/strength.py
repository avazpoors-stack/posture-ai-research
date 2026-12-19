"""افزایش قدرت — تکرار کم، RPE بالاتر، حرکات اصلی و استراحت بلند."""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
    prescribe_from_tables,
)

GOAL = "strength"

_COMPOUND = {"squat", "hinge", "lunge", "horizontal_push", "vertical_push", "horizontal_pull", "vertical_pull"}


class StrengthStrategy(GoalStrategy):
    goal = GOAL
    label_fa = "افزایش قدرت"
    summary_fa = "حرکات اصلی با تکرار کم و استراحت بلند؛ کیفیت هر تکرار بر تعداد جلسات مقدم است."

    def assess(self, data: StrategyInput) -> StrategyAssessment:
        return StrategyAssessment(
            goal=self.goal,
            label_fa=self.label_fa,
            focus_fa="حرکات اصلی چندمفصلی با بار سنگین‌تر و تکرار کم؛ ایزوله‌ها نقش کمکی دارند.",
            uses_posture=True,
            uses_corrective_mapping=False,
            priority_muscles=("quads", "glutes", "back", "chest"),
            evidence_fa=(
                "برای هر الگو سخت‌ترین نسخهٔ در دسترس با تجهیزات همین فرد انتخاب می‌شود.",
                "شدت هرگز از سقف این هدف (RPE ۸) و سقف سنی/تجربه بالاتر نمی‌رود.",
                "استراحت بلندتر است تا کیفیت تکرار حفظ شود؛ همین در برآورد زمان جلسه حساب می‌شود.",
            ),
            limits_fa="این برنامه رکورد شخصی یا مسابقهٔ قدرت را هدف نمی‌گیرد.",
        )

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription:
        return prescribe_from_tables(self.goal, kind, data.experience)

    def bias(self, pool, pattern, data: StrategyInput):
        items = list(pool)
        if pattern == "hinge":
            hamstrings = [item for item in items if item.muscle == "hamstrings"]
            if hamstrings:
                items = hamstrings
        if pattern in _COMPOUND:
            best = max(item.difficulty for item in items)
            strongest = [item for item in items if item.difficulty == best]
            if strongest:
                items = strongest
        return items

    def progression(self, data: StrategyInput) -> tuple[str, ...]:
        return (
            "پیشرفت دوگانه: وقتی در همهٔ ست‌های حرکت اصلی سقف تکرارها با فرم پایدار و RPE هدف انجام شد، "
            "بار را ۲٫۵ تا ۵ کیلوگرم (یا یک پله) افزایش بده و به کف محدودهٔ تکرار برگرد.",
            "هر جلسه فقط یک چیز را عوض کن تا پیشرفت قابل پیگیری بماند.",
            "هر ۴ تا ۶ هفته یک هفتهٔ سبک‌تر: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
            "اگر دو جلسهٔ پیاپی افت فرم یا خستگی غیرعادی داشتی، یک هفته بار را کم کن.",
        )

    def wants_corrective(self, data: StrategyInput) -> bool:
        return False

    def wants_posture(self, data: StrategyInput) -> bool:
        return data.include_posture_emphasis


STRATEGY = StrengthStrategy()
