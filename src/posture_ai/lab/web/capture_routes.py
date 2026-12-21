"""A capture set: start, add a photo, analyze one view, remove one.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


from typing import Optional


from posture_ai.lab.image_service import (
    ImageRejected,
)
from posture_ai.lab.multiview import (
    ViewName,
)
from posture_ai.lab.multiview.vision import vision_stage
from posture_ai.lab.capture_set import (
    CaptureLimitReached,
    CaptureSet,
)

from . import state
from .multiview_routes import _decode_image
from . import deps


def capture_start_payload(payload: Optional[dict] = None) -> dict:
    """A new capture session; the soft caps come from the policy file."""
    policy = deps.load_capture_policy()
    capture_set = state.CAPTURE_SETS.create(policy=policy)
    return {
        "set_id": capture_set.set_id,
        "created_at": capture_set.created_at,
        "caps": {
            "soft_cap_total": capture_set.soft_cap_total,
            "soft_cap_per_view": capture_set.soft_cap_per_view,
            "on_cap": policy.get("on_cap", "reject"),
        },
        "steps_fa": ["عکس‌ها", "تحلیل هر عکس", "پرونده و ذخیره", "برنامهٔ تمرینی"],
    }


def _require_set(payload: dict) -> CaptureSet:
    set_id = payload.get("set_id")
    if not isinstance(set_id, str) or not set_id:
        raise ImageRejected("missing_set")
    capture_set = state.CAPTURE_SETS.get(set_id)
    if capture_set is None:
        raise ImageRejected("set_not_found")
    return capture_set


def capture_add_payload(payload: dict) -> dict:
    """Add one photo to a session. The image is decoded, then dropped from disk."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    capture_set = _require_set(payload)
    raw = _decode_image(payload)
    view = payload.get("view")
    if view in ("", None):
        view = None
    elif view not in {item.value for item in ViewName}:
        raise ImageRejected("unknown_view")
    try:
        entry, warnings = capture_set.add(raw, view=view)
    except CaptureLimitReached as exc:
        raise ImageRejected(str(exc).split(":", 1)[0]) from exc
    return {
        "set_id": capture_set.set_id,
        "capture": entry.as_dict(),
        "warnings_fa": list(warnings),
        "summary": capture_set.summary(),
    }


def capture_analyze_payload(payload: dict, *, pose_backend=None) -> dict:  # noqa: ANN001
    """Analyse every queued photo of the session, then name the representatives."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    capture_set = _require_set(payload)
    use_vision = payload.get("use_vision")
    use_vision = True if use_vision is None else bool(use_vision)
    vision_factory = None
    if use_vision:
        try:
            client = deps.create_vision_client(backend=payload.get("vision_backend") or None)
        except Exception:  # a broken runtime must not stop the geometry
            client = None
        if client is not None:
            vision_factory = lambda view: vision_stage(client, view)  # noqa: E731
    summary = capture_set.analyze(
        pose_backend=pose_backend or deps.create_pose_engine(),
        vision_factory=vision_factory,
    )
    return {"set_id": capture_set.set_id, "summary": summary}


def capture_view_payload(payload: dict) -> dict:
    """Manual view override; the photo is re-analysed on the next analyze call."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    capture_set = _require_set(payload)
    capture_id = payload.get("capture_id")
    view = payload.get("view")
    if not isinstance(capture_id, str) or not capture_id:
        raise ImageRejected("missing_capture")
    if view not in {item.value for item in ViewName}:
        raise ImageRejected("unknown_view")
    try:
        entry = capture_set.set_view(capture_id, view)
    except KeyError as exc:
        raise ImageRejected("capture_not_found") from exc
    except CaptureLimitReached as exc:
        raise ImageRejected(str(exc).split(":", 1)[0]) from exc
    return {"set_id": capture_set.set_id, "capture": entry.as_dict(), "summary": capture_set.summary()}


def capture_remove_payload(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    capture_set = _require_set(payload)
    capture_id = payload.get("capture_id")
    if not isinstance(capture_id, str) or not capture_id:
        raise ImageRejected("missing_capture")
    removed = capture_set.remove(capture_id)
    return {"set_id": capture_set.set_id, "removed": removed, "summary": capture_set.summary()}


def capture_median_payload(payload: dict) -> dict:
    """One view, several photos: median landmarks and the spread that produced them.

    Only photos that reached the point of a usable report take part. The median is
    taken over *landmark positions*, not over finished metric values, because an
    outlying nose position must not be able to move a shoulder line through the
    average of two numbers.
    """
    from posture_ai.lab.multiview.robustness import camera_tilt, median_landmarks, visible_side

    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    capture_set = _require_set(payload)
    view = str(payload.get("view") or "").strip()
    if view not in {item.value for item in ViewName}:
        raise ImageRejected("invalid_view")

    sets = []
    skipped: list[dict] = []
    for entry in capture_set.entries:
        if entry.view != view or entry.state != "accepted" or entry.report is None:
            continue
        pose = getattr(entry.report, "pose", None)
        landmarks = getattr(pose, "landmarks", None) if pose is not None else None
        if landmarks is None:
            skipped.append({"capture_id": entry.capture_id, "reason": "no_landmarks"})
            continue
        sets.append(landmarks)

    if not sets:
        return {
            "set_id": capture_set.set_id,
            "view": view,
            "n": 0,
            "status": "no_usable_captures",
            "status_fa": "برای این نما هنوز عکسی با نقاط بدن نداریم.",
            "skipped": skipped,
            "median": None,
            "camera_tilt": None,
            "visible_side": None,
        }

    merged = median_landmarks(sets)
    quality_flags = [
        entry.quality_status for entry in capture_set.entries if entry.view == view
    ]
    return {
        "set_id": capture_set.set_id,
        "view": view,
        "n": merged.n,
        "status": "ok" if merged.n >= 2 else "single_capture",
        "status_fa": (
            "میانهٔ نقطه‌های بدن از چند عکس ساخته شد؛ پراکندگی هر نقطه ثبت شده است."
            if merged.n >= 2
            else "فقط یک عکس قابل‌استفاده بود؛ میانه با یک عکس همان خودش است."
        ),
        "skipped": skipped,
        "median": merged.as_dict(),
        "camera_tilt": camera_tilt(merged.landmarks).as_dict(),
        "visible_side": visible_side(merged.landmarks).as_dict(),
        "quality": {
            "flags": quality_flags,
            "usable_for_median": "pass" in quality_flags,
            "min_quality_fa": "تنها عکس‌های پذیرفته‌شده (q2 و بالاتر) در میانه شرکت می‌کنند.",
        },
    }
