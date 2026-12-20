"""Status codes, error vocabularies and the small request parsers.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


from typing import Optional
from urllib.parse import unquote


from posture_ai.lab.image_service import (
    SUPPORTED_FORMATS_FA,
    ImageRejected,
)


MAX_UPLOAD_BYTES = 64 * 1024 * 1024


_NOT_FOUND_CODES = {"dossier_not_found", "set_not_found", "capture_not_found", "person_not_found"}


def _status_for(code: str) -> int:
    """A missing object is 404 everywhere; everything else keeps answering 400."""
    return 404 if str(code).split(":", 1)[0] in _NOT_FOUND_CODES else 400


_IMAGE_ERRORS_FA = {
    "empty_file": "فایل خالی است.",
    "unreadable_image": "فایل قابل خواندن به‌عنوان تصویر نیست.",
    "missing_image": "تصویری ارسال نشده است.",
    "invalid_base64": "دادهٔ تصویر معتبر نیست.",
    "image_too_large": "حجم تصویر بیش از حد مجاز است (سقف پیش‌فرض ۳۲ مگابایت).",
    "image_too_many_pixels": "ابعاد تصویر بیش از حد مجاز است؛ عکس را در ابعاد کوچک‌تر ذخیره کن.",
    "heic_plugin_missing": "این عکس HEIC/HEIF است؛ بستهٔ pillow-heif نصب نیست و بدون آن خوانده نمی‌شود.",
    "missing_session": "جلسهٔ ارزیابی پیدا نشد؛ صفحه را دوباره باز کنید.",
    "unknown_view": "نمای انتخاب‌شده معتبر نیست.",
    "session_not_found": "جلسهٔ ارزیابی منقضی شده است؛ لطفاً از ابتدا شروع کنید.",
    "save_unavailable": "ذخیره‌سازی در این نسخه فعال نیست؛ گزارش را دانلود کنید.",
    "unknown_vision_backend": "روش انتخاب‌شده برای مدل بینایی معتبر نیست.",
    "missing_set": "جلسهٔ عکس مشخص نشده است؛ صفحه را دوباره باز کنید.",
    "set_not_found": "جلسهٔ عکس پیدا نشد؛ از گام ۱ دوباره شروع کنید.",
    "soft_cap_total": "این جلسه به سقف نرم عکس رسیده است؛ سقف در فایل سیاست عکس قابل تغییر است.",
    "soft_cap_view": "این نما به سقف نرم عکس رسیده است؛ سقف در فایل سیاست عکس قابل تغییر است.",
    "missing_capture": "عکس انتخاب نشده است.",
    "capture_not_found": "این عکس در جلسه نیست.",
    "missing_dossier": "پرونده مشخص نشده است.",
    "dossier_not_found": "پروندهٔ ذخیره‌شده پیدا نشد.",
}


_COACH_ERRORS_FA = {
    "invalid_weeks": "طول چرخه باید بین ۱ و ۸ هفته باشد.",
    "invalid_feedback": "بازخورد باید یکی از چهار حالت «سبک، درست، سنگین، درد» باشد.",
    "unknown_goal": "این هدف در نسخهٔ فعلی مسیر تخصصی ندارد؛ یکی از شش هدف فهرست را انتخاب کن.",
    "missing_person": "شناسهٔ شخص برای خواندن پرونده لازم است.",
    "person_not_found": "برای این شخص هنوز پروندهٔ مربی ثبت نشده است.",
    "missing_dossier": "شناسهٔ پرونده لازم است.",
    "dossier_not_found": "این پرونده پیدا نشد.",
    "invalid_cycle": "پاسخ‌های چرخه کامل نیست: ست انجام‌شده، ست برنامه و RPE بین ۱ تا ۱۰.",
}


def _image_error_fa(code: str) -> str:
    if code.startswith("unsupported_format:"):
        return "قالب تصویر پشتیبانی نمی‌شود؛ " + SUPPORTED_FORMATS_FA + " پذیرفته می‌شود."
    if code in _COACH_ERRORS_FA:
        return _COACH_ERRORS_FA[code]
    return _IMAGE_ERRORS_FA.get(code, "تصویر پذیرفته نشد.")


def _weeks_param(value) -> Optional[int]:  # noqa: ANN001
    """A cycle length, or ``None`` to let the coach use its default."""
    if value in (None, "", 0):
        return None
    try:
        weeks = int(str(value).strip())
    except (TypeError, ValueError):
        raise ImageRejected("invalid_weeks") from None
    if not 1 <= weeks <= 8:
        raise ImageRejected("invalid_weeks")
    return weeks


def _query_value(url: str, key: str) -> Optional[str]:
    """Read one query parameter without a framework."""
    if "?" not in url:
        return None
    for part in url.split("?", 1)[1].split("&"):
        if part.startswith(key + "="):
            return unquote(part.split("=", 1)[1]) or None
    return None
