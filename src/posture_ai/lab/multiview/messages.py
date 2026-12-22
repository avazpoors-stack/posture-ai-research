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

__all__ = [
    "GUESS_LABEL_FA",
    "MESSAGE_FA",
    "LANDMARK_LABEL_FA",
    "STAGE_LABEL_FA",
    "STAGE_STATUS_LABEL_FA",
    "fa_number",
    "guess_note_fa",
    "landmark_label_fa",
    "message_for",
    "messages_for",
    "stage_label_fa",
    "stage_status_label_fa",
]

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
    "pose_model_path_not_configured": "موتور تشخیص نقاط بدن روی این سیستم آماده نیست؛ تحلیل هندسی انجام نمی‌شود.",
    "pose_backend_unavailable": "موتور تشخیص نقاط بدن روی این سیستم آماده نیست؛ تحلیل هندسی انجام نمی‌شود.",
    # A missing engine is not the user's fault: the sentence must not tell them
    # to retake a photo that was fine.
    "mediapipe_not_installed": "موتور تشخیص نقاط بدن روی این سیستم نصب نیست؛ این مشکل از عکس شما نیست و هیچ شاخصی برای این نما ساخته نمی‌شود.",
    "mediapipe_solutions_not_available": "موتور تشخیص نقاط بدن روی این سیستم در دسترس نیست؛ این مشکل از عکس شما نیست و هیچ شاخصی برای این نما ساخته نمی‌شود.",
    "pose_backend_error": "خطای غیرمنتظره در موتور تشخیص نقاط بدن رخ داد؛ این نما پردازش نشد و هیچ عددی برای آن ساخته نمی‌شود.",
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
    # vision (never a failure of the capture: only a state of the model)
    "not_requested": "توصیف تصویری درخواست نشد؛ فقط تحلیل هندسی اجرا شد.",
    "vision_not_run": "توصیف تصویری اجرا نشد، چون این تصویر پیش از رسیدن به آن مرحله متوقف شد.",
    "vision_unavailable": "هیچ مدل بینایی محلی در دسترس نبود؛ گزارش با تحلیل هندسی ساخته شد.",
    "ollama_unreachable": "سرویس Ollama پاسخ نداد؛ اگر آن را اجرا کنید، توصیف تصویری خودکار اضافه می‌شود.",
    "ollama_has_no_models": "روی Ollama هیچ مدلی نصب نیست؛ با یک دستور مدل بینایی را اضافه کنید و دوباره عکس بگیرید.",
    "model_not_pulled": "مدل بینایی خواسته‌شده روی این سیستم نصب نیست؛ Ollama با مدل دیگری هم پذیرفته می‌شود.",
    "model_dir_not_configured": "پوشهٔ مدل محلی تنظیم نشده است؛ مسیر مدل را در تنظیمات مشخص کنید.",
    "no_vision_backend": "هیچ مسیر اجرای مدل بینایی آماده نبود؛ تحلیل هندسی مستقل اجرا شد.",
    "response_not_json": "پاسخ مدل بینایی قالب JSON نداشت؛ متن آن پذیرفته نشد و هیچ عددی از آن ساخته نشد.",
    "response_not_object": "پاسخ مدل بینایی یک شیء JSON نبود؛ متن آن پذیرفته نشد.",
    "response_has_no_observations": "مدل بینایی هیچ مشاهده‌ای برنگرداند؛ توصیفی به گزارش اضافه نشد.",
    "capture_unusable": "عکس برای توصیف تصویری مناسب نبود؛ عکس روشن‌تر و کامل‌تری بگیرید.",
    "retake_required_before_vision": "پیش از توصیف تصویری باید عکس تکرار شود.",
    # image decoding
    "image_unreadable": "فایل تصویر خوانده نشد. لطفاً عکس را دوباره و در قالب JPG یا PNG بارگذاری کنید.",
    "unreadable_image": "فایل تصویر خوانده نشد. لطفاً عکس را دوباره و در قالب JPG یا PNG بارگذاری کنید.",
    "unsupported_format": "قالب این فایل پشتیبانی نمی‌شود؛ JPG، PNG، WEBP، HEIC/HEIF، AVIF، TIFF، BMP یا GIF بفرستید.",
    "image_too_large": "حجم عکس بیش از سقف ۳۲ مگابایت است؛ همان عکس را با کیفیت دوربین اصلی و بدون تغییر حجم بفرستید یا آن را کمی کوچک‌تر ذخیره کنید.",
    "image_too_many_pixels": "ابعاد عکس بیش از سقف مجاز است؛ نسخهٔ کوچک‌تر همان عکس را بفرستید.",
    "heic_plugin_missing": "این عکس HEIC/HEIF است و بستهٔ خواندن آن نصب نیست؛ یا pillow-heif را نصب کنید یا عکس را به JPG تبدیل کنید.",
}

#: What each BlazePose point is called in Persian. A reader is told «لگن چپ»,
#: never ``left_hip``: the code belongs in the developer appendix.
LANDMARK_LABEL_FA: dict[str, str] = {
    "nose": "بینی",
    "left_ear": "گوش چپ",
    "right_ear": "گوش راست",
    "left_shoulder": "شانهٔ چپ",
    "right_shoulder": "شانهٔ راست",
    "left_hip": "لگن چپ",
    "right_hip": "لگن راست",
    "left_knee": "زانوی چپ",
    "right_knee": "زانوی راست",
    "left_ankle": "مچ پای چپ",
    "right_ankle": "مچ پای راست",
}

#: The stages every capture goes through, named for a person.
STAGE_LABEL_FA: dict[str, str] = {
    "quality": "کیفیت تصویر",
    "pose": "استخراج نقاط بدن",
    "framing": "کادر و کامل‌بودن بدن",
    "view": "تطبیق نما",
    "geometry": "محاسبهٔ هندسی",
    "vision": "توصیف تصویری (مدل بینایی)",
}

#: Stage outcome in plain Persian. «اجرا نشد» is not a failure and not a success.
STAGE_STATUS_LABEL_FA: dict[str, str] = {
    "ok": "انجام شد",
    "degraded": "با محدودیت انجام شد",
    "blocked": "متوقف شد",
    "skipped": "اجرا نشد",
}


def landmark_label_fa(name: str) -> str:
    """Persian name of one landmark, falling back to the point name itself."""
    return LANDMARK_LABEL_FA.get(str(name), str(name))


def stage_label_fa(stage: str) -> str:
    return STAGE_LABEL_FA.get(str(stage), str(stage))


def stage_status_label_fa(status: str) -> str:
    return STAGE_STATUS_LABEL_FA.get(str(status), str(status))


#: Reason prefixes produced by ``geometry_engine._require`` carry landmark names.
_PREFIX_MESSAGES = (
    ("landmark_estimated_not_observed", "landmark_estimated_not_observed"),
    ("landmark_missing", "pose_landmarks_unavailable"),
    ("landmark_visibility_below_threshold", "pose_landmarks_unavailable"),
    ("landmark_out_of_frame", "capture_framing_failed"),
    ("pose_backend_error", "pose_backend_error"),
)

_DEFAULT = "این تصویر برای تحلیل مناسب نیست. لطفاً شرایط عکس‌برداری را بررسی کنید و دوباره تلاش کنید."


#: How the automatic view guess is described to the reader.
GUESS_LABEL_FA = {
    "front": "نمای روبه‌رو",
    "side": "نمای جانبی",
    "back": "نمای پشت",
    "unknown": "نامشخص",
}

_PERSIAN_DIGITS = str.maketrans("0123456789.", "۰۱۲۳۴۵۶۷۸۹٫")


def fa_number(value, decimals: int = 2) -> str:
    """A number written the way the report writes it: Persian digits, «٫» point."""
    return f"{value:.{decimals}f}".translate(_PERSIAN_DIGITS)


def guess_note_fa(guess: str, evidence=()) -> str:
    """One Persian sentence explaining what the view check saw.

    Codes such as ``shoulder_span_ratio:0.62`` never reach the reader; the ratio is
    turned into a sentence a person can act on.
    """
    ratio = None
    points = None
    for item in evidence or ():
        key, _, value = str(item).partition(":")
        if key == "shoulder_span_ratio":
            ratio = value
        elif key == "face_points_visible":
            points = value
    bits: list[str] = []
    if ratio is not None:
        try:
            bits.append(f"نسبت پهنای شانه به تنه: {fa_number(float(ratio))}")
        except ValueError:
            ratio = None
    if points is not None:
        try:
            bits.append(f"نقاط صورتِ دیده‌شده: {str(int(points)).translate(_PERSIAN_DIGITS)}")
        except ValueError:
            points = None
    detail = f" ({'؛ '.join(bits)})" if bits else ""

    if guess == "unknown":
        return (
            "تشخیص خودکار نما قطعی نبود" + detail +
            "؛ تصویر پذیرفته شد، اما اگر وضعیت بدن غیرعادی گزارش شد، عکس را با فاصله و "
            "زاویهٔ درست تکرار کنید."
        )
    label = GUESS_LABEL_FA.get(guess, "نامشخص")
    return (
        f"تشخیص خودکار نما: این تصویر بیشتر شبیه {label} دیده شد" + detail +
        "؛ همین تصویر برای محاسبهٔ نمای خواسته‌شده استفاده نشد."
    )


def message_for(code: str) -> str:
    """One Persian sentence for a reason code, including ``code:suffix`` forms."""
    if code in MESSAGE_FA:
        return MESSAGE_FA[code]
    for prefix, key in _PREFIX_MESSAGES:
        if code.startswith(prefix):
            return MESSAGE_FA[key]
    if code.startswith("unsupported_format"):
        return MESSAGE_FA["unsupported_format"]
    if code.startswith("image_too_large"):
        return MESSAGE_FA["image_too_large"]
    return _DEFAULT


def messages_for(codes: Iterable[str]) -> tuple[str, ...]:
    """Unique messages in the order the problems appeared."""
    seen: list[str] = []
    for code in codes:
        text = message_for(code)
        if text not in seen:
            seen.append(text)
    return tuple(seen)
