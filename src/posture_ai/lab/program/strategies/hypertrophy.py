"""افزایش حجم عضلانی — حجم بیشتر، RPE بالاتر، حرکات چندمفصلی اول."""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
    prescribe_from_tables,
)

GOAL = "hypertrophy"

_COMPOUND = {"squat", "hinge", "lunge", "horizontal_push", "vertical_push", "horizontal_pull", "vertical_pull"}


class HypertrophyStrategy(GoalStrategy):
    goal = GOAL
    label_fa = "افزایش حجم عضلانی"
    summary_fa = "حجم کاری بالا با حرکات چندمفصلی و ایزوله؛ سقف شدت بالاتر از اهداف سلامتی است."

    def assess(self, data: StrategyInput) -> StrategyAssessment:
        return StrategyAssessment(
            goal=self.goal,
            label_fa=self.label_fa,
            focus_fa="حجم کاری هر گروه عضلانی در طول هفته، با اولویت حرکات چندمفصلی.",
            uses_posture=True,
            uses_corrective_mapping=False,
            priority_muscles=("chest", "back", "quads", "shoulders", "hamstrings"),
            evidence_fa=(
                "تعداد ست‌های هر گروه عضلانی از جدول حجم همین هدف می‌آید و در خلاصهٔ هفتگی نشان داده می‌شود.",
                "شدت از سقف این هدف (RPE ۹) بالاتر نمی‌رود و با سن و تجربه پایین‌تر می‌آید.",
                "حرکات ایزوله مکمل‌اند؛ جای حرکات چندمفصلی را نمی‌گیرند.",
            ),
            limits_fa="افزایش حجم با تمرین تنها و بدون تغذیهٔ کافی انتظار نمی‌رود.",
        )

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription:
        return prescribe_from_tables(self.goal, kind, data.experience)

    def bias(self, pool, pattern, data: StrategyInput):
        items = list(pool)
        if pattern in _COMPOUND:
            # Compounds first, then the heavier variants of the same pattern.
            items.sort(key=lambda item: (item.kind != "compound", -item.difficulty, item.id))
        return items

    def progression(self, data: StrategyInput) -> tuple[str, ...]:
        return (
            "پیشرفت دوگانه: ابتدا یک تکرار به هر ست اضافه کن؛ وقتی سقف محدودهٔ تکرار با فرم پایدار "
            "رسید، بار را حدود ۲٫۵ تا ۵ درصد بالا ببر و به کف محدوده برگرد.",
            "هر جلسه فقط یک چیز را عوض کن تا پیشرفت قابل پیگیری بماند.",
            "هر ۴ تا ۶ هفته یک هفتهٔ سبک‌تر: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
            "اگر دو جلسهٔ پیاپی افت فرم یا خستگی غیرعادی داشتی، یک هفته بار را کم کن.",
        )

    def wants_corrective(self, data: StrategyInput) -> bool:
        return False

    def wants_posture(self, data: StrategyInput) -> bool:
        return data.include_posture_emphasis


STRATEGY = HypertrophyStrategy()
