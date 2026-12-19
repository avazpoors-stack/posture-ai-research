"""کاهش چربی همراه با حفظ عضله — استراحت کوتاه‌تر، حجم حفظ‌شده، بدون رژیم."""
from __future__ import annotations

from posture_ai.lab.program.strategies.base import (
    GoalStrategy,
    Prescription,
    StrategyAssessment,
    StrategyInput,
    prescribe_from_tables,
)

GOAL = "fat_loss"


class FatLossStrategy(GoalStrategy):
    goal = GOAL
    label_fa = "کاهش چربی همراه با حفظ عضله"
    summary_fa = "حجم تمرین حفظ می‌شود و استراحت کوتاه‌تر؛ تغییر وزن از تمرین تنها انتظار نمی‌رود."

    def assess(self, data: StrategyInput) -> StrategyAssessment:
        return StrategyAssessment(
            goal=self.goal,
            label_fa=self.label_fa,
            focus_fa="حفظ عضله با بار قابل‌تحمل و استراحت کوتاه‌تر؛ کار قلبی‌عروقی خارج از این برنامه است.",
            uses_posture=True,
            uses_corrective_mapping=False,
            priority_muscles=("quads", "glutes", "back", "core"),
            evidence_fa=(
                "تعداد ست‌ها کاهش نمی‌یابد تا عضله حفظ شود؛ فقط استراحت کوتاه‌تر می‌شود.",
                "برنامه هیچ توصیهٔ تغذیه‌ای یا کالری نمی‌دهد.",
                "شدت از سقف این هدف (RPE ۸) بالاتر نمی‌رود.",
            ),
            limits_fa="کاهش وزن بدون تغییر تغذیه و فعالیت روزانه تضمین نمی‌شود.",
        )

    def prescribe(self, kind: str, data: StrategyInput) -> Prescription:
        return prescribe_from_tables(self.goal, kind, data.experience)

    def bias(self, pool, pattern, data: StrategyInput):
        # Prefer movements that keep the heart rate up with little setup time.
        return sorted(list(pool), key=lambda item: (item.measure == "time", item.id))

    def progression(self, data: StrategyInput) -> tuple[str, ...]:
        return (
            "بار را ثابت نگه دار و ابتدا تکرار یا تعداد ست را کم‌کم بالا ببر؛ "
            "در صورت افت فرم، استراحت را کوتاه‌تر نکن و بار را کم کن.",
            "هر جلسه فقط یک چیز را عوض کن تا پیشرفت قابل پیگیری بماند.",
            "هر ۴ تا ۶ هفته یک هفتهٔ سبک‌تر: همان حرکات با ۶۰ درصد ست‌ها و RPE حدود ۵.",
            "اگر دو جلسهٔ پیاپی افت فرم یا خستگی غیرعادی داشتی، یک هفته بار را کم کن.",
        )

    def wants_corrective(self, data: StrategyInput) -> bool:
        return False

    def wants_posture(self, data: StrategyInput) -> bool:
        return data.include_posture_emphasis


STRATEGY = FatLossStrategy()
