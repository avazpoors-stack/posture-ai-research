"""Health, vision backends, artifacts, history and the single-image pipeline.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


import base64
import binascii
import io
import json
import uuid
import os
from pathlib import Path
from typing import Optional

from PIL import Image

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.image_service import (
    ImageRejected,
    load_image,
    sanitize_image,
)
from posture_ai.lab.overlay import render_overlay_svg
from posture_ai.lab.pose_engine import export_landmarks
from posture_ai.lab.multiview.messages import (
    message_for,
)
from posture_ai.lab.silhouette_engine import (
    SEGMENTATION_BACKENDS,
    binarize,
    save_artifacts,
    silhouette_image,
)
from posture_ai.lab.report_generator import render_html_fa, render_markdown_fa, report_to_dict

from .errors import MAX_UPLOAD_BYTES
from . import deps


VISION_BACKENDS = ("auto", "ollama", "llama_server", "transformers")


VISION_BACKEND_LABEL_FA = {
    "auto": "خودکار (هر مدلی که در دسترس باشد)",
    "ollama": "Ollama (سرویس محلی)",
    "llama_server": "پوشهٔ مدل محلی (llama.cpp)",
    "transformers": "درون‌برنامه‌ای (transformers)",
}


VISION_REASON_FA = {
    "ollama_unreachable": "سرویس Ollama پاسخ نمی‌دهد.",
    "ollama_has_no_models": "هیچ مدلی در Ollama نصب نشده است.",
    "model_not_pulled": "مدل خواسته‌شده در Ollama دریافت نشده است.",
    "model_dir_not_configured": "پوشهٔ مدل محلی تنظیم نشده است.",
    "model_dir_missing": "پوشهٔ مدل محلی پیدا نشد.",
    "manifest_missing": "فایل شناسنامهٔ مدل در پوشه نیست؛ ابزار آماده‌سازی را اجرا کنید.",
    "manifest_unreadable": "فایل شناسنامهٔ مدل خوانده نشد.",
    "manifest_has_no_files": "شناسنامهٔ مدل هیچ فایلی فهرست نکرده است.",
    "file_missing": "یکی از فایل‌های مدل در پوشه نیست.",
    "file_hash_mismatch": "فایل مدل با نسخهٔ ثبت‌شده نمی‌خواند.",
    "llama_server_unreachable": "سرور محلی llama.cpp پاسخ نمی‌دهد.",
    "transformers_missing": "کتابخانهٔ transformers روی این دستگاه نصب نیست.",
    "capture_unusable": "کیفیت عکس برای مدل بینایی کافی نبود.",
    "retake_required_before_vision": "پیش از توصیف تصویری باید عکس تکرار شود.",
}


def vision_reason_fa(reason) -> str:  # noqa: ANN001 - str | None
    if not reason:
        return "—"
    key = str(reason).split(":", 1)[0]
    return VISION_REASON_FA.get(key, "دلیل فنی در گزارش پشتیبانی ثبت شد.")


def vision_backends_payload() -> dict:
    """Availability of every way to reach the vision model, in Persian."""
    rows = []
    for name in VISION_BACKENDS:
        try:
            client = deps.create_vision_client(backend=name)
            available, reason = client.available()
        except Exception as exc:  # a broken runtime must not break the page
            client, available, reason = None, False, f"backend_error:{type(exc).__name__}"
        row = {
            "name": name,
            "label_fa": VISION_BACKEND_LABEL_FA[name],
            "model": getattr(client, "model", None),
            "available": bool(available),
            "reason": reason,
            "reason_fa": vision_reason_fa(reason),
        }
        if client is not None and hasattr(client, "describe_backend"):
            row["details"] = client.describe_backend()
        rows.append(row)
    return {"backends": rows, "default": os.environ.get("POSTURE_AI_LAB_VISION_BACKEND", "auto")}


def _health() -> dict:
    engine = deps.create_pose_engine()
    pose_ok, pose_reason = engine.available()
    client = deps.create_vision_client()
    vision_ok, vision_reason = client.available()
    health = {
        "version": LAB_VERSION,
        "pose_backend": engine.name,
        "pose_available": pose_ok,
        "pose_reason": pose_reason,
        # Reader-facing: a missing engine is a system fact, and the raw reason
        # code belongs in the payload for developers, not on the screen.
        "pose_reason_fa": message_for(str(pose_reason)) if pose_reason else None,
        "pose_label_fa": "فعال" if pose_ok else "غیرفعال",
        "vision_model": client.model,
        "vision_available": vision_ok,
        "vision_reason": vision_reason,
        "vision_reason_fa": vision_reason_fa(vision_reason),
        "vision_backend": getattr(client, "backend", "ollama"),
        "vision_backend_label_fa": VISION_BACKEND_LABEL_FA.get(
            getattr(client, "backend", "ollama"), VISION_BACKEND_LABEL_FA["ollama"]
        ),
        "notice_fa": LAB_NOTICE_FA,
    }
    if hasattr(client, "describe_backend"):
        health["vision_local"] = client.describe_backend()
    return health


def _mask_to_data_uri(image, max_size: int = 720) -> Optional[str]:  # noqa: ANN001 - PIL image
    """Render the silhouette as a compact data URI (in-memory only)."""
    if image is None:
        return None
    working = image
    if max(working.size) > max_size:
        ratio = max_size / max(working.size)
        working = working.resize(
            (max(1, int(working.width * ratio)), max(1, int(working.height * ratio))),
            Image.Resampling.LANCZOS,
        )
    buffer = io.BytesIO()
    working.convert("RGB").save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


ARTIFACT_ERRORS_FA = {
    "unknown_segmentation_backend": "روش جداسازی انتخاب‌شده شناخته نمی‌شود.",
}


def store_artifacts(payload: dict, *, pose_backend=None, root: Optional[Path] = None) -> dict:  # noqa: ANN001
    """Write the four research artefacts for one explicit operator request.

    Nothing is written during a normal analysis; this runs only when the operator
    presses the save button or calls the endpoint directly.
    """
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    data_url = payload.get("image_base64")
    if not isinstance(data_url, str) or not data_url:
        raise ImageRejected("missing_image")
    encoded = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageRejected("invalid_base64") from exc
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageRejected("image_too_large")

    backend = payload.get("segmentation_backend")
    if backend is not None and backend not in SEGMENTATION_BACKENDS:
        raise ImageRejected("unknown_segmentation_backend")

    report = analyze_image(
        raw, pose_backend=pose_backend, use_vision=False, segmentation_backend=backend
    )
    run_id = f"run_{uuid.uuid4().hex[:16]}"
    backend_name = report.silhouette.backend if report.silhouette else "none"
    base = root or Path(os.environ.get("POSTURE_AI_LAB_ARTIFACTS", "lab_artifacts"))
    folder = base / f"{run_id}__{backend_name}"
    written = save_artifacts(
        folder,
        original_clean=sanitize_image(load_image(raw).image),
        mask=report.silhouette_mask,
        landmarks_json=(
            json.dumps(export_landmarks(report.pose.landmarks), ensure_ascii=False, indent=2)
            if report.pose is not None and report.pose.landmarks
            else None
        ),
        backend=backend_name,
        run_id=run_id,
        extra_metadata={
            "lab_version": LAB_VERSION,
            "status": report.status.value,
            "quality_status": report.quality.status.value,
            "pose_backend": report.pose.backend if report.pose is not None else "none",
            "silhouette_status": report.silhouette.status if report.silhouette else "disabled",
        },
    )
    return {
        "run_id": run_id,
        "segmentation_backend": backend_name if report.silhouette else None,
        "folder": str(folder),
        "files": written,
        "silhouette_status": report.silhouette.status if report.silhouette else "disabled",
    }


def history(limit: int = 10) -> dict:
    """Recent runs from the local database, when persistence is configured."""
    if not os.environ.get("POSTURE_AI_LAB_DB"):
        return {"enabled": False, "runs": []}
    from posture_ai.lab.database import LabRepository

    try:
        with LabRepository(os.environ["POSTURE_AI_LAB_DB"]) as repository:
            runs = repository.list_runs(limit=limit)
            return {
                "enabled": True,
                "runs": [
                    {
                        "run_id": item.run_id,
                        "created_at": item.created_at,
                        "status": item.status,
                        "quality": item.quality_status,
                        "pose_backend": item.pose_backend,
                        "vision_model": item.vision_model,
                        "silhouette_backend": item.silhouette_backend,
                        "silhouette_status": item.silhouette_status,
                    }
                    for item in runs
                ],
            }
    except Exception as exc:  # history must never break the UI
        return {"enabled": True, "runs": [], "error": type(exc).__name__}


def analyze_payload(payload: dict, *, pose_backend=None, vision_client=None) -> dict:  # noqa: ANN001
    """Validate a JSON request body, run the pipeline and shape the response.

    The backend arguments exist so tests and tools can replay fixtures; the HTTP
    handler always uses the default MediaPipe backend.
    """
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    data_url = payload.get("image_base64")
    if not isinstance(data_url, str) or not data_url:
        raise ImageRejected("missing_image")
    encoded = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageRejected("invalid_base64") from exc
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageRejected("image_too_large")

    use_vision = bool(payload.get("use_vision", True))
    requested_backend = payload.get("segmentation_backend")
    if requested_backend is not None and requested_backend not in SEGMENTATION_BACKENDS:
        raise ImageRejected("unknown_segmentation_backend")

    # The vision control: an explicit choice beats the environment, and an unknown
    # name is refused instead of silently falling back to another model path.
    requested_vision = payload.get("vision_backend")
    if requested_vision in (None, ""):
        requested_vision = None
    elif requested_vision not in VISION_BACKENDS:
        raise ImageRejected("unknown_vision_backend")
    if use_vision and requested_vision is not None and vision_client is None:
        vision_client = deps.create_vision_client(backend=requested_vision)

    report = analyze_image(
        raw,
        pose_backend=pose_backend,
        vision_client=vision_client,
        use_vision=use_vision,
        segmentation_backend=requested_backend,
    )
    landmarks = report.pose.landmarks if report.pose is not None else None
    overlay = render_overlay_svg(landmarks)
    silhouette_png = _mask_to_data_uri(
        silhouette_image(binarize(report.silhouette_mask))
        if report.silhouette_mask is not None
        else None
    )
    response = {
        "report": report_to_dict(report),
        "silhouette_png": silhouette_png,
        "segmentation_backend": report.silhouette.backend if report.silhouette is not None else None,
        "markdown": render_markdown_fa(report),
        "html": render_html_fa(report, render_overlay_svg(landmarks, transparent=False)),
        "overlay_svg": overlay,
        "landmarks": export_landmarks(landmarks) if landmarks is not None else None,
        "run_id": None,
    }

    # Persistence is opt-in: the DB is used only when the operator configured it.
    if os.environ.get("POSTURE_AI_LAB_DB"):
        from posture_ai.lab.database import LabRepository

        with LabRepository(os.environ["POSTURE_AI_LAB_DB"]) as repository:
            response["run_id"] = repository.save_report(report)
    return response


def _policy_backend() -> str:
    """The fallback used when a request names no backend; not a decision."""
    from posture_ai.lab.image_service import load_policy

    try:
        segmentation = load_policy().get("segmentation", {})
        return str(
            segmentation.get("fallback_backend")
            or segmentation.get("backend")
            or "mediapipe_selfie_segmentation"
        )
    except Exception:  # a broken policy must not break the selector
        return "mediapipe_selfie_segmentation"
