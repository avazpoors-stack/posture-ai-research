"""Output guardrails for the optional language-model narration.

A small model can drift. The guardrails are deliberately strict and cheap:
if any rule fails, the caller falls back to the deterministic template instead
of showing the text to a user.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_SUMMARY_CHARS = 400
MAX_NOTE_CHARS = 220
MAX_NOTES = 4

#: Substrings that turn a coaching sentence into a medical or corrective claim.
BANNED_TERMS = (
    "تشخیص",
    "درمان",
    "تجویز",
    "اصلاح وضعیت",
    "اسکولیوز",
    "کیفوز",
    "لوردوز",
    "ناهنجاری",
    "آسیب‌شناسی",
    "scoliosis",
    "kyphosis",
    "lordosis",
    "treatment",
    "cure",
)

_DIGIT_RE = re.compile(r"[0-9۰-۹]")
_LINK_RE = re.compile(r"(https?://|www\.|t\.me/)", re.IGNORECASE)
_PERSIAN_RE = re.compile(r"[\u0600-\u06ff]")


def _normalise(text: str) -> str:
    return (
        text.replace("ي", "ی")
        .replace("ك", "ک")
        .replace("\u200c", " ")
        .strip()
        .lower()
    )


@dataclass(frozen=True)
class Validation:
    ok: bool
    rejected: tuple[str, ...] = ()

    @property
    def reason_fa(self) -> str:
        return "، ".join(self.rejected)


def _check_text(text: str, *, label_fa: str, max_chars: int) -> list[str]:
    problems: list[str] = []
    if not text:
        problems.append(f"{label_fa} خالی است")
        return problems
    if len(text) > max_chars:
        problems.append(f"{label_fa} بیش از حد بلند است")
    if _DIGIT_RE.search(text):
        problems.append(f"{label_fa} شامل عدد است")
    normalised = _normalise(text)
    for term in BANNED_TERMS:
        if term in normalised:
            problems.append(f"{label_fa} شامل ادعای ممنوع است")
            break
    if _LINK_RE.search(text):
        problems.append(f"{label_fa} شامل لینک است")
    if not _PERSIAN_RE.search(text):
        problems.append(f"{label_fa} فارسی نیست")
    return problems


def validate_narrative(summary_fa: str, notes_fa: object) -> Validation:
    """Validate the model's JSON payload without trusting any field."""
    problems: list[str] = []
    if not isinstance(summary_fa, str):
        return Validation(False, ("خلاصه رشتهٔ متنی نیست",))
    problems.extend(_check_text(summary_fa, label_fa="خلاصه", max_chars=MAX_SUMMARY_CHARS))

    if not isinstance(notes_fa, (list, tuple)):
        problems.append("یادداشت‌ها فهرست نیستند")
        notes: list[object] = []
    else:
        notes = list(notes_fa)
    if not notes:
        problems.append("یادداشت‌ها خالی است")
    if len(notes) > MAX_NOTES:
        problems.append("تعداد یادداشت‌ها زیاد است")
    for index, note in enumerate(notes[:MAX_NOTES], start=1):
        if not isinstance(note, str):
            problems.append(f"یادداشت {index} رشتهٔ متنی نیست")
            continue
        problems.extend(_check_text(note, label_fa=f"یادداشت {index}", max_chars=MAX_NOTE_CHARS))

    # Keep the first occurrence of each problem, in a stable order.
    unique: list[str] = []
    for item in problems:
        if item not in unique:
            unique.append(item)
    return Validation(not unique, tuple(unique))
