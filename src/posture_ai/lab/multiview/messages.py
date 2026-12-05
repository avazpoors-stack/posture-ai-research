"""Persian messages for capture problems — the only text a user needs to read.

Internal reason codes (``feet_not_visible``, ``landmark_estimated_not_observed``,
``pose_model_file_missing``) never reach the screen: they are mapped here to one
sentence that says *what is wrong* and *what to do next*. The codes stay in the
JSON report for developers.

Every sentence is written for a person standing in front of a phone: no jargon,
no numbers that read like a medical verdict, no blaming the user's body.
"""
from __future__ import annotations

from typing import Iterable

__all__ = ["MESSAGE_FA", "message_for", "messages_for"]

MESSAGE_FA: dict[str, str] = {
    # framing
    "feet_not_visible": "پاها در تصویر کامل نیستند. لطفاً تصویر را طوری بگیرید که تمام بدن از سر تا پا در کادر باشد.",
    "feet_touch_frame_edge": "پاها لبهٔ کادر را لمس می‌کنند. کمی عقب‌تر بروید تا فاصلهٔ کافی زیر پاها بماند.",
    "head_not_visible": "سر در تصویر مشخص نیست. دوربین را کمی بالاتر بگیرید و دوباره عکس بگیرید.",
    "head_outside_frame": "سر کامل در کادر نیست. ارتفاع دوربین را تنظیم کنید و دوباره عکس بگیرید.",
    "body_too_small_in_frame": "بدن نسبت به کادر کوچک است. کمی به دوربین نزدیک‌تر شوید.",
    # pose
    "pose_landmarks_unavailable": "نقاط کلیدی بدن با اطمینان کافی استخراج نشدند. لطفاً تصویر واضح‌تری تهیه کنید.",
    "pose_model_file_missing": "موتور تشخیص نقاط بدن روی این سیستم آماده نیست؛ تحلیل هندسی انجام نمی‌شود.",
    "pose_backend_unavailable": "موتور تشخیص نقاط بدن روی این سیستم آماده نیست؛ تحلیل هندسی انجام نمی‌شود.",
    # image quality
    "resolution_too_low": "وضوح تصویر برای تحلیل کافی نیست. با دوربین اصلی و کیفیت بالاتر عکس بگیرید.",
    "resolution_below_q2_minimum": "وضوح تصویر کمتر از حد لازم است. با دوربین اصلی و کیفیت بالاتر عکس بگیرید.",
    "severe_blur": "تصویر به‌شدت تار است. دوربین را ثابت نگه دارید و دوباره عکس بگیرید.",
    "blur_retake_required": "تصویر تار است. دوربین را ثابت نگه دارید و دوباره عکس بگیرید.",
    "underexposed": "نور تصویر کم است. به سمت نور بایستید یا چراغ را روشن کنید.",
    "overexposed": "تصویر بیش از حد روشن است. از نور مستقیم فاصله بگیرید.",
    "low_contrast": "تضاد تصویر کم است؛ بدن و پس‌زمینه از هم جدا نیستند. پس‌زمینهٔ ساده‌تر انتخاب کنید.",
    # view
    "view_mismatch": "این تصویر شبیه نمای خواسته‌شده نیست. برای هر مرحله تصویر همان نما را بفرستید.",
    # clothing / occlusion
    "landmark_estimated_not_observed": "بخشی از نقاط بدن پوشیده شده است؛ شاخص‌های وابسته به آن ارزیابی نمی‌شوند.",
    "capture_framing_failed": "کادر تصویر کامل نیست؛ برای محاسبهٔ هندسی باید کل بدن در کادر باشد.",
    "capture_quality_below_q2_measurement_blocked": "کیفیت تصویر برای محاسبهٔ هندسی کافی نیست.",
    # image decoding
    "image_unreadable": "فایل تصویر خوانده نشد. لطفاً عکس را دوباره و در قالب JPG یا PNG بارگذاری کنید.",
}

#: Reason prefixes produced by ``geometry_engine._require`` carry landmark names.
_PREFIX_MESSAGES = (
    ("landmark_estimated_not_observed", "landmark_estimated_not_observed"),
    ("landmark_missing", "pose_landmarks_unavailable"),
    ("landmark_visibility_below_threshold", "pose_landmarks_unavailable"),
    ("landmark_out_of_frame", "capture_framing_failed"),
)

_DEFAULT = "این تصویر برای تحلیل مناسب نیست. لطفاً شرایط عکس‌برداری را بررسی کنید و دوباره تلاش کنید."


def message_for(code: str) -> str:
    """One Persian sentence for a reason code, including ``code:suffix`` forms."""
    if code in MESSAGE_FA:
        return MESSAGE_FA[code]
    for prefix, key in _PREFIX_MESSAGES:
        if code.startswith(prefix):
            return MESSAGE_FA[key]
    return _DEFAULT


def messages_for(codes: Iterable[str]) -> tuple[str, ...]:
    """Unique messages in the order the problems appeared."""
    seen: list[str] = []
    for code in codes:
        text = message_for(code)
        if text not in seen:
            seen.append(text)
    return tuple(seen)
