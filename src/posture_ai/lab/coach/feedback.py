"""Session feedback: the person's report, and the small, safe use the coach makes of it.

The loop has three parts and each is deliberately narrow:

1. **Four words, no free-text feel.** ``easy``, ``right``, ``hard``, ``pain``.
   The person may add a sentence; it is stored as text and never parsed into a
   number the engine would treat as a measurement.
2. **One adjustment.** If the last report was ``hard`` or ``pain``, the next
   cycle does not ramp its volume — the peak is held, the deload stays. If it was
   ``easy`` or ``right``, the normal wave runs. Nothing here can raise the effort
   cap, skip a red flag or delete a safety line: feedback is an input, not a
   permission.
3. **Words, not a verdict.** Pain is answered with "hold the volume, get a
   fresh assessment if it persists" — never with a label, a cause or a cure.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

__all__ = [
    "FEELINGS",
    "FEELING_LABEL_FA",
    "SessionFeedback",
    "feedback_advice_fa",
    "hold_ramp",
    "normalize_felt",
]

#: The whole vocabulary. Order is the order the UI shows.
FEELINGS = ("easy", "right", "hard", "pain")

FEELING_LABEL_FA = {
    "easy": "سبک بود",
    "right": "درست بود",
    "hard": "سنگین بود",
    "pain": "درد داشتم",
}

_ALIASES = {
    "light": "easy",
    "ok": "right",
    "fine": "right",
    "good": "right",
    "heavy": "hard",
    "too_hard": "hard",
    "painful": "pain",
    "hurts": "pain",
}


def normalize_felt(value: Any) -> str:
    """Accept only the fixed vocabulary (with a few English aliases)."""
    text = str(value or "").strip().lower().replace(" ", "_")
    return _ALIASES.get(text, text)


@dataclass(frozen=True)
class SessionFeedback:
    """One stored report, in the shape the coach reads it."""

    feedback_id: str
    person_key: str
    felt: str
    program_id: str = ""
    week_index: int = 1
    occurred_at: str = ""
    note_fa: str = ""

    @property
    def label_fa(self) -> str:
        return FEELING_LABEL_FA.get(self.felt, self.felt)

    @property
    def is_strain(self) -> bool:
        return self.felt in {"hard", "pain"}

    @classmethod
    def from_row(cls, row: dict[str, Any]) -> "SessionFeedback":
        felt = normalize_felt(row.get("felt"))
        if felt not in FEELINGS:
            raise ValueError("unknown feedback value: " + str(row.get("felt")))
        return cls(
            feedback_id=str(row.get("feedback_id") or ""),
            person_key=str(row.get("person_key") or ""),
            felt=felt,
            program_id=str(row.get("program_id") or ""),
            week_index=int(row.get("week_index") or 1),
            occurred_at=str(row.get("occurred_at") or ""),
            note_fa=str(row.get("note_fa") or ""),
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "feedback_id": self.feedback_id,
            "person_key": self.person_key,
            "felt": self.felt,
            "label_fa": self.label_fa,
            "program_id": self.program_id,
            "week_index": self.week_index,
            "occurred_at": self.occurred_at,
            "note_fa": self.note_fa,
        }


def hold_ramp(feedback: Optional[SessionFeedback]) -> bool:
    """Should the next cycle hold its volume instead of ramping?"""
    return bool(feedback is not None and feedback.is_strain)


def feedback_advice_fa(feedback: Optional[SessionFeedback]) -> tuple[str, ...]:
    """What the coach says about the last report — and what it will do next."""
    if feedback is None:
        return ()
    lines = [f"آخرین بازخورد جلسه: {feedback.label_fa}."]
    if feedback.note_fa:
        lines.append(f"یادداشت خودت: «{feedback.note_fa}»")
    if feedback.felt == "easy":
        lines.append("چون سبک بود، چرخهٔ بعد طبق موج معمول پیشرفت می‌کند؛ یک ست بیشتر روی حرکت اصلی.")
    elif feedback.felt == "right":
        lines.append("چون درست بود، موج برنامه همان می‌ماند و بی‌دلیل سنگین‌تر نمی‌شود.")
    elif feedback.felt == "hard":
        lines.append(
            "چون سنگین بود، این هفته حجم بالا نمی‌رود: اوج همان هفتهٔ قبل می‌ماند تا اجرا تمیز شود."
        )
    else:  # pain
        lines.append(
            "چون درد داشتی، حجم بالا نمی‌رود و حرکت‌های دردناک عوض می‌شوند؛ این برنامه جایگزین معاینهٔ متخصص نیست."
        )
        lines.append(
            "اگر درد ادامه داشت یا با بی‌حسی، ضعف یا تورم همراه بود، تمرین را متوقف کن و ارزیابی تازه بگیر."
        )
    return tuple(lines)
