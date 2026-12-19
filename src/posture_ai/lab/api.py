"""Optional FastAPI adapter for the posture lab.

One endpoint — ``POST /posture/reports`` — accepts **one to three** base64
images (front / back / side) and returns the aggregated, per-view report:

* each capture is analysed only for the view it claims (a side photo in the
  front slot is refused, not silently used);
* a missing view leaves its metrics ``unsupported_view`` — never borrowed from
  another photo;
* a failed capture blocks only its own metrics;
* no number is produced for a metric the capture cannot support.

Base64 JSON is used instead of multipart because the callers of this router
already speak JSON and have no multi-file upload helper. Images are processed in
memory and never written to disk.

Downstream consumers only act on the front-view metrics (F01–F03, L01–L02); the
response says so explicitly with ``coach_supported`` and ``coach_note_fa``
(field names kept for wire compatibility).
"""
from __future__ import annotations

import base64
import binascii
from datetime import date
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from posture_ai.lab import LAB_NOTICE_FA
# NOTE (multi-view v2, phase I): this adapter is the last surface that still
# returns the aggregate document. External callers parse that shape
# (``metrics[].status``, ``coach_posture``), so moving it to the fused five-status
# vocabulary is its own change with its own consumers to update.
# tests/test_multiview_storage_alignment.py pins this as the only exception, so a
# new caller of ``aggregate`` cannot appear without someone noticing.
from posture_ai.lab.multiview.aggregator import MultiViewReport, aggregate
from posture_ai.lab.multiview.engine import analyze_view
from posture_ai.lab.multiview.views import MetricStatus, ViewName

__all__ = ["create_posture_router", "COACH_METRIC_IDS"]

#: Metrics external clients use for posture emphasis; everything else is display.
COACH_METRIC_IDS = ("F01", "F02", "F03", "L01", "L02")

VIEW_KEYS = {"front": ViewName.FRONT, "back": ViewName.BACK, "side": ViewName.SIDE}

NO_IMAGE_FA = "هیچ عکسی ارسال نشده است؛ دست‌کم یک عکس از روبه‌رو، پشت یا نیم‌رخ لازم است."
BAD_VIEW_FA = "نام نما باید front، back یا side باشد."
BAD_IMAGE_FA = "فایل عکس قابل خواندن نیست؛ یک تصویر JPG یا PNG تازه بگیر."
TOO_LARGE_FA = "حجم عکس بیش از حد مجاز است؛ عکس کوچک‌تری بفرست."
PROCESSING_FA = "پردازش عکس ناموفق بود؛ دوباره تلاش کن."
RATE_LIMIT_FA = "سقف ارسال عکس در امروز پر شده است؛ فردا دوباره تلاش کن."
AUTH_REQUIRED_FA = "برای ارسال عکس باید وارد حساب شوی."
BACK_ONLY_NOTE_FA = (
    "نماهای پشت و نیم‌رخ اندازه‌گیری می‌شوند، اما برنامهٔ تمرینی فقط از "
    "شاخص‌های نمای جلو (F01–F03 و L01–L02) استفاده می‌کند؛ با عکس پشت یا "
    "نیم‌رخ تنها، برنامه تغییر نمی‌کند."
)


class PostureReportIn(BaseModel):
    """Base64 images keyed by view name."""

    model_config = ConfigDict(extra="forbid")

    images: dict[str, str] = Field(default_factory=dict)


def _clean_base64(raw: str) -> str:
    text = raw.strip()
    if text.startswith("data:"):
        _, _, text = text.partition(",")
    return "".join(text.split())


def _response(
    report: MultiViewReport,
    provided: tuple[ViewName, ...],
) -> dict[str, Any]:
    document = report.as_dict()
    evaluated = [item for item in report.metrics if item.evaluated]
    failed = [view for view, item in report.views.items() if not item.accepted]
    if evaluated and not failed:
        status = "ok"
    elif evaluated:
        status = "partial"
    else:
        status = "unusable"

    coach_supported = any(
        item.metric_id in COACH_METRIC_IDS
        and item.status is not MetricStatus.UNSUPPORTED_VIEW
        for item in report.metrics
    )

    # Shallow copy: the coach bridge reads this object as a lab report, and a
    # self-reference would make the response unserialisable.
    coach_posture = dict(document) if coach_supported else None

    document.update(
        {
            "status": status,
            "views_requested": [view.value for view in provided],
            "notice_fa": LAB_NOTICE_FA,
            "coach_supported": coach_supported,
            "coach_note_fa": None if coach_supported else BACK_ONLY_NOTE_FA,
            "coach_posture": coach_posture,
        }
    )
    return document


def create_posture_router(
    *,
    current_user: Optional[Callable[..., Any]] = None,
    require_auth: bool = False,
    max_reports_per_day: int = 20,
    # A 32 MB ceiling covers 108 MP phone JPEGs and HEIC uploads; the intake
    # itself enforces the same default, so the router and the engine agree.
    max_image_bytes: int = 32 * 1024 * 1024,
    pose_backend_factory: Optional[Callable[[ViewName], Any]] = None,
    today: Callable[[], date] = date.today,
) -> APIRouter:
    """Build the posture router.

    ``pose_backend_factory`` lets a host (or a test) supply a pose backend per
    view; the default ``None`` uses the lab's own MediaPipe engine.
    """
    if current_user is None:

        async def _anonymous() -> None:
            return None

        user_dependency: Callable[..., Any] = _anonymous
    else:
        user_dependency = current_user

    usage: dict[tuple[str, date], int] = {}
    router = APIRouter(tags=["posture"])

    def _user_id(user: Any) -> str:
        if user is None:
            return "anonymous"
        if isinstance(user, str):
            return user or "user"
        for attribute in ("public_id", "id", "username"):
            value = getattr(user, attribute, None)
            if value:
                return str(value)
        return "user"

    def _guard(user: Any) -> None:
        if require_auth and user is None:
            raise HTTPException(
                status_code=401,
                detail={"code": "auth_required", "message_fa": AUTH_REQUIRED_FA},
            )
        key = (_user_id(user), today())
        if usage.get(key, 0) >= max_reports_per_day:
            raise HTTPException(
                status_code=429,
                detail={"code": "posture_rate_limited", "message_fa": RATE_LIMIT_FA},
            )
        usage[key] = usage.get(key, 0) + 1

    @router.post("/posture/reports")
    def posture_report(
        payload: PostureReportIn,
        user: Any = Depends(user_dependency),
    ) -> dict[str, Any]:
        _guard(user)

        if not payload.images:
            raise HTTPException(
                status_code=422,
                detail={"code": "posture_no_images", "message_fa": NO_IMAGE_FA},
            )
        if len(payload.images) > len(VIEW_KEYS):
            raise HTTPException(
                status_code=422,
                detail={"code": "posture_too_many_images", "message_fa": BAD_VIEW_FA},
            )

        decoded: dict[ViewName, bytes] = {}
        for key, raw in payload.images.items():
            view = VIEW_KEYS.get(key)
            if view is None:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "posture_view_invalid", "message_fa": BAD_VIEW_FA},
                )
            text = _clean_base64(raw)
            if not text:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "posture_image_empty", "message_fa": NO_IMAGE_FA},
                )
            if len(text) > (max_image_bytes // 3 + 1) * 4:
                raise HTTPException(
                    status_code=413,
                    detail={"code": "posture_image_too_large", "message_fa": TOO_LARGE_FA},
                )
            try:
                data = base64.b64decode(text, validate=True)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "posture_image_invalid", "message_fa": BAD_IMAGE_FA},
                ) from exc
            if len(data) > max_image_bytes:
                raise HTTPException(
                    status_code=413,
                    detail={"code": "posture_image_too_large", "message_fa": TOO_LARGE_FA},
                )
            decoded[view] = data

        reports = {}
        for view, image in decoded.items():
            backend = pose_backend_factory(view) if pose_backend_factory else None
            try:
                reports[view] = analyze_view(image, view, pose_backend=backend)
            except Exception as exc:  # a backend bug must not leak internals
                raise HTTPException(
                    status_code=500,
                    detail={"code": "posture_processing_failed", "message_fa": PROCESSING_FA},
                ) from exc

        return _response(aggregate(reports), tuple(decoded))

    return router
