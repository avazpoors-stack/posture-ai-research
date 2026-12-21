"""Small Persian text helpers shared by the coach report and the UI payload."""
from __future__ import annotations

_FA_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def fa_digits(text: str | int) -> str:
    """Render ASCII digits in Persian digits (keeps the text copy-pasteable)."""
    return str(text).translate(_FA_DIGITS)


def fa_number(value: float, *, digits: int = 1) -> str:
    """A compact Persian number without trailing zeros."""
    text = f"{float(value):.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return fa_digits(text)


def fa_unit(value: float, unit_label_fa: str, *, digits: int = 1) -> str:
    return f"{fa_number(value, digits=digits)} {unit_label_fa}".strip()
