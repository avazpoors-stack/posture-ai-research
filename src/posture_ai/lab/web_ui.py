"""Dependency-free local web UI for the lab.

Two flows share one page:

- the three-view assessment (guide → front → side → back → quality review → result),
  which keeps only per-view results in memory and prints a summary-card report;
- the original single-image lab, kept unchanged behind its own mode button.

Design constraints:
- standard library only (``http.server``), so the app installs with Pillow;
- binds ``0.0.0.0`` and honours ``PORT`` so it works behind a proxy preview;
- uploads stay in memory: no image, report or landmark file is written to disk;
- the page never calls ``localhost`` from the browser; every request is relative.

Run: ``python -m posture_ai.lab.web_ui``
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import uuid
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional
from urllib.parse import unquote

from PIL import Image

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.assessment_engine import QUALITY_LABEL_FA, UNIT_LABEL_FA, analyze_image
from posture_ai.lab.image_service import (
    SUPPORTED_FORMATS_FA,
    ImageRejected,
    load_image,
    sanitize_image,
)
from posture_ai.lab.overlay import render_overlay_svg
from posture_ai.lab.pose_engine import create_pose_engine, export_landmarks
from posture_ai.lab.multiview import (
    MultiViewSessionStore,
    SessionNotFound,
    ViewName,
)
from posture_ai.lab.contracts import OBSERVED_VISIBILITY_MIN
from posture_ai.lab.geometry_engine import FRONT_VIEW_LANDMARKS
from posture_ai.lab.multiview.messages import (
    landmark_label_fa,
    message_for,
    messages_for,
    stage_label_fa,
    stage_status_label_fa,
)
from posture_ai.lab.multiview.report import render_unified_html_fa
from posture_ai.lab.multiview.vision import VISION_STATUS_FA, vision_stage
from posture_ai.lab.qwen_local import create_vision_client
from posture_ai.lab.silhouette_engine import (
    SEGMENTATION_BACKENDS,
    binarize,
    describe_backends,
    save_artifacts,
    silhouette_image,
)
from posture_ai.lab.report_generator import render_html_fa, render_markdown_fa, report_to_dict
from posture_ai.lab.capture_set import (
    CaptureLimitReached,
    CaptureSet,
    CaptureSetStore,
    load_capture_policy,
)
from posture_ai.lab.dossier import Dossier, DossierError, dossier_from_capture_set

# 64 MB of JSON room: a 32 MB photo becomes ~43 MB once base64-encoded.
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
PAGE = ""  # assigned below: the HTML template with the policy options injected

#: The three ways the vision model can be reached, in the order the UI lists them.
VISION_BACKENDS = ("auto", "ollama", "llama_server", "transformers")
VISION_BACKEND_LABEL_FA = {
    "auto": "خودکار (هر مدلی که در دسترس باشد)",
    "ollama": "Ollama (سرویس محلی)",
    "llama_server": "پوشهٔ مدل محلی (llama.cpp)",
    "transformers": "درون‌برنامه‌ای (transformers)",
}

#: One Persian sentence per technical reason; codes never reach the reader.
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
            client = create_vision_client(backend=name)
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
    engine = create_pose_engine()
    pose_ok, pose_reason = engine.available()
    client = create_vision_client()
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
        vision_client = create_vision_client(backend=requested_vision)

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


MULTIVIEW_SESSIONS = MultiViewSessionStore()


def _decode_image(payload: dict) -> bytes:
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
    return raw


LANDMARK_STATE_FA = {
    "observed": "دیده شد",
    "estimated": "تخمینی — دیده نشد",
    "missing": "در تصویر نبود",
}


def _landmarks_payload(report) -> list[dict]:  # noqa: ANN001 - ViewReport
    """Per-point visibility, so the UI can show what the model actually saw."""
    landmarks = report.pose.landmarks if report.pose is not None else None
    payload = []
    for name in FRONT_VIEW_LANDMARKS:
        point = landmarks.get(name) if landmarks is not None else None
        if point is None:
            state = "missing"
            visibility = None
        else:
            state = "observed" if point.is_observed(OBSERVED_VISIBILITY_MIN) else "estimated"
            visibility = round(float(point.visibility), 3)
        payload.append(
            {
                "name": name,
                "name_fa": landmark_label_fa(name),
                "state": state,
                "state_fa": LANDMARK_STATE_FA[state],
                "visibility": visibility,
            }
        )
    return payload


def _stages_payload(report) -> list[dict]:  # noqa: ANN001 - ViewReport
    """One row per pipeline stage: what ran, what stopped, and why — in Persian."""
    payload = []
    for stage in report.stages:
        payload.append(
            {
                "stage": stage.stage,
                "label_fa": stage_label_fa(stage.stage),
                "status": stage.status,
                "status_fa": stage_status_label_fa(stage.status),
                "codes": list(stage.reasons),
                "reasons_fa": list(messages_for(stage.reasons)) if stage.reasons else [],
            }
        )
    return payload


def _failure_payload(report) -> Optional[dict]:  # noqa: ANN001 - ViewReport
    """Name the stage that stopped this capture instead of a generic failure."""
    stage = report.failed_stage
    if stage is None:
        return None
    reasons = messages_for(stage.reasons) if stage.reasons else ()
    if not reasons:
        reasons = tuple(report.messages_fa[:1]) or ("این مرحله متوقف شد و دلیل آن ثبت نشده است.",)
    return {
        "stage": stage.stage,
        "label_fa": stage_label_fa(stage.stage),
        "reason_fa": reasons[0],
        "reasons_fa": list(reasons),
    }


_UNCERTAINTY_FA = {"LOW": "کم", "MODERATE": "متوسط", "HIGH": "زیاد"}
_SEVERITY_FA = {"NONE": "چشمگیر نیست", "MINOR": "کمی چشمگیر", "MARKED": "واضح دیده می‌شود"}


def _vision_payload(report, requested: bool = False) -> dict:  # noqa: ANN001 - ViewReport
    """What the vision stage did for this view, in Persian and without codes.

    ``requested`` matters: asking for vision and getting nothing is not the same
    as not asking. When the capture was refused before the vision stage, the
    payload says so instead of pretending nobody asked.
    """
    vision = report.vision
    if vision is None:
        status = "skipped" if requested else "not_requested"
        return {
            "requested": bool(requested),
            "status": status,
            "status_fa": VISION_STATUS_FA[status],
            "ran": False,
            "observations": [],
            "rejected_count": 0,
            "warnings_fa": [],
        }
    observations = [
        {
            "text": item.observation,
            "evidence": item.visual_evidence,
            "severity_fa": _SEVERITY_FA.get(item.severity.value, ""),
            "uncertainty_fa": _UNCERTAINTY_FA.get(item.uncertainty.value, ""),
            "occlusion": item.possible_occlusion,
            "limitations_fa": list(item.limitations),
            "metrics": list(item.metric_ids),
        }
        for item in vision.observations
    ]
    return {
        "requested": True,
        "status": vision.status,
        "status_fa": VISION_STATUS_FA.get(vision.status, "وضعیت بینایی نامشخص است"),
        "ran": vision.ran,
        "model": vision.model or None,
        "observations": observations,
        "rejected_count": len(vision.rejected_claims),
        "warnings_fa": list(vision.warnings),
    }


def _view_response(view: ViewName, report, *, vision_requested: bool = False) -> dict:  # noqa: ANN001

    measurements = []
    for item in report.measurements:
        measurements.append(
            {
                "id": item.measurement_id,
                "name_fa": item.name_fa,
                "unit": item.unit,
                "unit_label_fa": UNIT_LABEL_FA.get(item.unit, item.unit),
                "status": item.status.value,
                "value": item.value,
                "reason": item.reason,
                "reason_fa": message_for(item.reason) if item.reason else "ارزیابی نشد.",
            }
        )
    occlusion = dict(report.occlusion or {})
    estimated = list(occlusion.get("estimated") or ())
    missing = list(occlusion.get("missing") or ())
    return {
        "view": view.value,
        "label_fa": view.label_fa,
        "state": report.state.value,
        "state_label_fa": report.state.label_fa,
        "quality_status": report.quality.status.value if report.quality else None,
        "quality_label_fa": QUALITY_LABEL_FA[report.quality.status] if report.quality else None,
        "messages_fa": list(report.messages_fa),
        "measurements": measurements,
        "evaluated": len(report.evaluated_ids),
        "overlay_svg": (
            render_overlay_svg(report.pose.landmarks)
            if report.pose is not None and report.pose.landmarks is not None
            else None
        ),
        # --- what the UI needs to explain a rejection or a partial result ----
        "landmarks": _landmarks_payload(report),
        "framing": {
            "ok": not report.framing,
            "codes": list(report.framing),
            "reasons_fa": list(messages_for(report.framing)) if report.framing else [],
        },
        "occlusion": {
            "observed_fa": [landmark_label_fa(name) for name in occlusion.get("observed") or ()],
            "estimated_fa": [landmark_label_fa(name) for name in estimated],
            "missing_fa": [landmark_label_fa(name) for name in missing],
            "suspected": bool(occlusion.get("clothing_occlusion_suspected", False)),
            "note_fa": occlusion.get("note_fa"),
        },
        "stages": _stages_payload(report),
        "failure": _failure_payload(report),
        "vision": _vision_payload(report, requested=vision_requested),
        "warnings_fa": list(report.warnings),
        "limitations_fa": list(report.limitations),
        "view_guess": report.view_guess,
        # Developer appendix: internal codes, never shown in the reader copy.
        "technical": {
            "state": report.state.value,
            "quality_status": report.quality.status.value if report.quality else None,
            "framing_codes": list(report.framing),
            "stage_codes": {stage.stage: list(stage.reasons) for stage in report.stages},
            "measurement_reasons": {
                item.measurement_id: item.reason for item in report.measurements if item.reason
            },
            "view_guess": report.view_guess,
            "vision": (
                {
                    "status": report.vision.status,
                    "reason": report.vision.reason,
                    "model": report.vision.model,
                    "rejected": list(report.vision.rejected_claims),
                }
                if report.vision is not None
                else None
            ),
        },
    }


def multiview_start_payload() -> dict:
    session = MULTIVIEW_SESSIONS.create()
    return {
        "session_id": session.session_id,
        "created_at": session.created_at,
        "steps_fa": ["راهنمای تصویربرداری", "نمای جلو", "نمای جانبی", "نمای پشت", "بازبینی کیفیت", "نتیجه"],
    }


def multiview_view_payload(payload: dict, *, pose_backend=None) -> dict:  # noqa: ANN001
    """One capture for one view; the session keeps the result, never the image."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        raise ImageRejected("missing_session")
    view_name = payload.get("view")
    if view_name not in {view.value for view in ViewName}:
        raise ImageRejected("unknown_view")
    view = ViewName(view_name)
    raw = _decode_image(payload)
    # Vision runs by itself now: the default is "on", and the backend default is
    # ``auto``, so the app finds whichever local model exists instead of waiting for
    # a checkbox. ``use_vision: false`` still means "geometry only", explicitly.
    use_vision = payload.get("use_vision")
    use_vision = True if use_vision is None else bool(use_vision)
    stage = None
    if use_vision:
        requested_backend = payload.get("vision_backend") or None
        if requested_backend is not None and requested_backend not in VISION_BACKENDS:
            raise ImageRejected("unknown_vision_backend")
        client = create_vision_client(backend=requested_backend)
        stage = vision_stage(client, view)
    try:
        report = MULTIVIEW_SESSIONS.replace_view(session_id, view, raw, pose_backend=pose_backend, vision=stage)
    except SessionNotFound as exc:
        raise ImageRejected("session_not_found") from exc
    return {
        "session_id": session_id,
        "view_result": _view_response(view, report, vision_requested=stage is not None),
        "session_views": {
            name.value: item.state.value
            for name, item in MULTIVIEW_SESSIONS.views(session_id).items()
        },
    }


def multiview_report_payload(payload: dict) -> dict:
    """Aggregate the session and (optionally) render the printable HTML."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        raise ImageRejected("missing_session")
    try:
        views = MULTIVIEW_SESSIONS.views(session_id)
        fusion, unified = MULTIVIEW_SESSIONS.fused(session_id)
    except SessionNotFound as exc:
        raise ImageRejected("session_not_found") from exc

    report_dict = {
        "views": {
            name.value: {"state": item.state.value, "state_label_fa": item.state.label_fa, "label_fa": name.label_fa}
            for name, item in views.items()
        },
        "metrics": [metric.as_dict() for metric in fusion.findings],
        "coverage": {
            "evaluated": len(unified.assessed),
            "not_evaluated": len(unified.not_assessed),
            "total": len(unified.metrics),
            **{key.lower(): value for key, value in fusion.counts.items() if key != "total"},
        },
        "conflicts": [record.as_dict() for record in fusion.conflicts],
        "counts": fusion.counts,
        "summary_fa": unified.summary_fa,
        "fused": True,
    }
    return {
        "session_id": session_id,
        "report": report_dict,
        "summary_fa": unified.summary_fa,
        "html": render_unified_html_fa(unified),
    }


def multiview_save_payload(payload: dict) -> dict:
    """Explicit persistence: no session is written unless the user asks."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id:
        raise ImageRejected("missing_session")
    try:
        views = MULTIVIEW_SESSIONS.views(session_id)
        fusion, document = MULTIVIEW_SESSIONS.fused(session_id)
    except SessionNotFound as exc:
        raise ImageRejected("session_not_found") from exc
    db_path = payload.get("db_path") or os.environ.get("POSTURE_AI_LAB_DB")
    if not isinstance(db_path, str) or not db_path:
        raise ImageRejected("save_unavailable")

    from posture_ai.lab.database import LabRepository

    with LabRepository(db_path) as repository:
        stored = repository.save_unified_report(
            fusion, document, views, session_id=session_id, lab_version=LAB_VERSION
        )
    return {"session_id": session_id, "stored_session_id": stored}


# --------------------------------------------------------------------------- #
# One path: photos -> dossier -> storage -> program (plan phases 1-4)
# --------------------------------------------------------------------------- #
CAPTURE_SETS = CaptureSetStore()

#: Where dossiers live. The operator can point this at any file; the default is
#: outside the repository's tracked files (see .gitignore).
DEFAULT_DOSSIER_DB = "data/lab/posture_lab.sqlite"


def _dossier_db_path(payload: Optional[dict] = None) -> str:
    requested = (payload or {}).get("db_path")
    if isinstance(requested, str) and requested.strip():
        return requested.strip()
    return os.environ.get("POSTURE_AI_LAB_DB") or DEFAULT_DOSSIER_DB


def _repository(payload: Optional[dict] = None):  # noqa: ANN201 - LabRepository
    from posture_ai.lab.database import LabRepository

    return LabRepository(_dossier_db_path(payload))


def capture_start_payload(payload: Optional[dict] = None) -> dict:
    """A new capture session; the soft caps come from the policy file."""
    policy = load_capture_policy()
    capture_set = CAPTURE_SETS.create(policy=policy)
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
    capture_set = CAPTURE_SETS.get(set_id)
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
            client = create_vision_client(backend=payload.get("vision_backend") or None)
        except Exception:  # a broken runtime must not stop the geometry
            client = None
        if client is not None:
            vision_factory = lambda view: vision_stage(client, view)  # noqa: E731
    summary = capture_set.analyze(
        pose_backend=pose_backend or create_pose_engine(),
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


def dossier_build_payload(payload: dict, *, save: Optional[bool] = None) -> dict:
    """Build the dossier from a session (or from a posted dossier) and store it.

    Two shapes are accepted, on purpose:

    * ``{"set_id": ..., "person": ..., "goals": ..., "safety": ..., "context": ...}``
      — the normal path, dossier built from the analysed photos;
    * ``{"dossier": {...}}`` — a complete dossier from a client or a tool.
    """
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    if isinstance(payload.get("dossier"), dict):
        try:
            dossier = Dossier.from_dict(payload["dossier"])
        except DossierError as exc:
            raise ImageRejected(f"invalid_dossier:{exc}") from exc
    else:
        capture_set = _require_set(payload)
        try:
            dossier = dossier_from_capture_set(
                capture_set,
                person=payload.get("person") or {"person_key": ""},
                goals=payload.get("goals") or {},
                safety=payload.get("safety") or {},
                context=payload.get("context") or {},
                dossier_id=payload.get("dossier_id") or "",
            )
        except DossierError as exc:
            raise ImageRejected(f"invalid_dossier:{exc}") from exc
    should_save = bool(payload.get("save", True)) if save is None else save
    stored = False
    if should_save:
        with _repository(payload) as repository:
            repository.save_dossier(dossier)
        stored = True
    return {
        "dossier": dossier.as_dict(),
        "dossier_id": dossier.dossier_id,
        "content_sha256": dossier.content_sha256(),
        "posture_source": dossier.posture.get("source"),
        "metrics": dossier.posture.get("metrics", []),
        "dispersion_fa": dossier.posture.get("dispersion_fa", []),
        "notes_fa": list(dossier.notes_fa()),
        "referral_fa": list(dossier.referral_fa()),
        "saved": stored,
    }


def _program_response(
    dossier_id: str,
    program,  # noqa: ANN001
    *,
    stored: bool,
    coach=None,
    explanation=None,  # noqa: ANN001
) -> dict:
    from posture_ai.lab.program import render_program_html_fa, render_program_markdown_fa

    markdown = render_program_markdown_fa(program)
    html_body = render_program_html_fa(program)
    if explanation is not None:
        # The printed or downloaded program answers "why" too, not only the screen.
        markdown = explanation.attach_markdown(markdown)
        html_body = explanation.attach_html(html_body)
    payload = {
        "stored": stored,
        "dossier_id": dossier_id,
        "program_id": program.program_id,
        "status": program.status.value,
        "status_label_fa": program.status_label_fa,
        "program": program.as_dict(),
        "markdown": markdown,
        "html": html_body,
        "withheld_reason_fa": list(program.withheld_reason_fa),
        "withheld_actions_fa": list(program.withheld_actions_fa),
        "safety_fa": list(program.safety_fa),
        "dossier_referral_fa": list(program.dossier_referral_fa),
    }
    if coach is not None:
        payload["coach"] = coach
    return payload


def _coach_response(result) -> dict:  # noqa: ANN001 - CoachingResult
    """The coaching envelope: one identity, one goal, one explanation per delivery."""
    from posture_ai.lab.program.policy import GOAL_LABEL_FA

    return {
        "decision_id": result.decision_id,
        "person_key": result.profile.person_key,
        "profile_fingerprint": result.profile_fingerprint,
        "goal": result.goal,
        "strategy": result.brief.strategy.goal,
        "strategy_label_fa": result.brief.strategy.label_fa,
        "goal_history": list(result.profile.goal_history),
        "goals_available": list(result.switchable_goals),
        "safety": result.brief.safety.as_dict(),
        "validation": result.validation.as_dict(),
        "continuity": result.continuity.as_dict(),
        "explanation": result.explanation.as_dict(),
        "explanation_markdown": result.explanation.markdown_fa(),
        "identity": result.explanation.identity_fa,
        "goal_labels_fa": dict(GOAL_LABEL_FA),
        "cycle": result.cycle.as_dict() if getattr(result, "cycle", None) is not None else None,
    }


def _cycle_response(result) -> dict:  # noqa: ANN001 - CoachingResult
    """Every week as its own document, plus the cycle's own summary."""
    from posture_ai.lab.program import render_program_html_fa, render_program_markdown_fa

    cycle = getattr(result, "cycle", None)
    if cycle is None:
        return {
            "cycle_id": "",
            "weeks": [
                {
                    "index": 1,
                    "label_fa": "هفتهٔ ۱",
                    "program_id": result.program.program_id,
                    "status": result.program.status.value,
                    "total_weekly_sets": result.program.total_weekly_sets,
                    "is_deload": False,
                    "note_fa": "",
                    "markdown": "",
                    "html": "",
                }
            ],
            "notes_fa": [],
        }
    deload_indexes = {plan.index for plan in cycle.plans if plan.is_deload}
    weeks = []
    for week in cycle.weeks:
        markdown = render_program_markdown_fa(week)
        html_body = render_program_html_fa(week)
        if week is result.program:
            # The first week is the delivered plan: its document carries the sheet.
            markdown = result.explanation.attach_markdown(markdown)
            html_body = result.explanation.attach_html(html_body)
        weeks.append(
            {
                "index": week.week_index,
                "label_fa": week.week_label_fa,
                "program_id": week.program_id,
                "status": week.status.value,
                "total_weekly_sets": week.total_weekly_sets,
                "is_deload": week.week_index in deload_indexes,
                "note_fa": week.week_note_fa,
                "markdown": markdown,
                "html": html_body,
            }
        )
    return {"cycle_id": cycle.cycle_id, "weeks": weeks, "notes_fa": list(cycle.notes_fa)}


def dossier_program_payload(payload: dict) -> dict:
    """Build (and store) the program for a saved dossier — no second form."""
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    return dossier_program_for(
        payload.get("dossier_id"),
        payload=payload,
        save=True,
        goal=payload.get("goal") or None,
        weeks=_weeks_param(payload.get("weeks")),
    )


def dossier_program_for(
    dossier_id,  # noqa: ANN001
    *,
    payload: Optional[dict] = None,
    save: bool = True,
    goal: Optional[str] = None,
    weeks: Optional[int] = None,
) -> dict:
    """The program of one dossier, by id — built by the central coach.

    The coach is deterministic, so a stored program can be re-rendered by simply
    planning again from the dossier: the ``program_id`` comes out the same. The
    optional ``goal`` selects one of the six strategies for the *same* person;
    identity, profile, safety rules and history are untouched by that switch.
    """
    dossier_id = str(dossier_id or "").strip()
    if not dossier_id:
        raise ImageRejected("missing_dossier")
    from posture_ai.lab.coach import plan_program
    from posture_ai.lab.program.strategies import UnknownGoalError

    with _repository(payload) as repository:
        dossier = repository.get_dossier(dossier_id)
        if dossier is None:
            raise ImageRejected("dossier_not_found")
        try:
            result = plan_program(
                dossier,
                goal=goal,
                weeks=weeks,
                repository=repository,
                persist=save,
            )
        except UnknownGoalError as exc:
            raise ImageRejected("unknown_goal") from exc
        stored = any(
            row["program_id"] == result.program.program_id
            for row in repository.list_programs(dossier_id)
        )
    payload = _program_response(
        dossier_id,
        result.program,
        stored=stored,
        coach=_coach_response(result),
        explanation=result.explanation,
    )
    payload["cycle"] = _cycle_response(result)
    return payload


def person_delete_payload(person_key: str, *, payload: Optional[dict] = None) -> dict:
    """Forget one person completely: dossiers, programs, decisions and profile."""
    person_key = str(person_key or "").strip()
    if not person_key:
        raise ImageRejected("missing_person")
    with _repository(payload) as repository:
        if repository.get_person(person_key) is None and repository.get_coach_profile(person_key) is None:
            raise ImageRejected("person_not_found")
        result = repository.delete_person(person_key)
    return {"deleted": True, **result}


def coach_feedback_save(person_key: str, payload: dict) -> dict:
    """Record how a session went. Four words, one optional sentence, no numbers."""
    from posture_ai.lab.coach.feedback import FEELINGS, feedback_advice_fa, normalize_felt
    from posture_ai.lab.coach.feedback import SessionFeedback

    person_key = str(person_key or "").strip()
    if not person_key:
        raise ImageRejected("missing_person")
    body = payload or {}
    felt = normalize_felt(body.get("felt"))
    if felt not in FEELINGS:
        raise ImageRejected("invalid_feedback")
    try:
        week_index = int(body.get("week_index") or 1)
    except (TypeError, ValueError):
        raise ImageRejected("invalid_feedback") from None
    with _repository(body) as repository:
        if repository.get_coach_profile(person_key) is None:
            raise ImageRejected("person_not_found")
        row = repository.save_feedback(
            person_key,
            felt,
            program_id=str(body.get("program_id") or ""),
            week_index=max(1, min(8, week_index)),
            note_fa=str(body.get("note_fa") or ""),
            occurred_at=(str(body.get("occurred_at")) if body.get("occurred_at") else None),
        )
        latest = repository.latest_feedback(person_key)
    record = SessionFeedback.from_row(row)
    return {
        "saved": True,
        "feedback": record.as_dict(),
        "advice_fa": list(feedback_advice_fa(SessionFeedback.from_row(latest)) if latest else ()),
    }


def coach_profile_payload(person_key: str, *, payload: Optional[dict] = None) -> dict:
    """One person's canonical profile, goal history and recent decisions."""
    person_key = str(person_key or "").strip()
    if not person_key:
        raise ImageRejected("missing_person")
    with _repository(payload) as repository:
        profile = repository.get_coach_profile(person_key)
        if profile is None:
            raise ImageRejected("person_not_found")
        decisions = repository.decisions_for_person(person_key, limit=10)
        programs = repository.programs_for_person(person_key, limit=10)
        feedback = repository.feedback_for_person(person_key, limit=10)
    return {
        "person_key": person_key,
        "profile": profile,
        "decisions": decisions,
        "feedback": feedback,
        "latest_feedback": feedback[0] if feedback else None,
        "programs": [
            {
                "program_id": row.get("program_id"),
                "goal": row.get("goal"),
                "strategy": row.get("strategy"),
                "status": row.get("status"),
                "created_at": row.get("created_at"),
                "weekly_sets": row.get("weekly_sets"),
            }
            for row in programs
        ],
    }


def dossier_list_payload(limit: int = 20, *, payload: Optional[dict] = None) -> dict:
    """Saved dossiers, newest first — ids and counts, never a display name."""
    limit = max(1, min(100, int(limit)))
    with _repository(payload) as repository:
        rows = repository.list_dossiers(limit=limit)
        total = repository.count("dossiers")
    return {
        "dossiers": [
            {
                "dossier_id": row["dossier_id"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "captures": row["captures"],
                "programs": row["programs"],
                "content_sha256": row["content_sha256"],
            }
            for row in rows
        ],
        "total": total,
        "limit": limit,
    }


def dossier_get_payload(dossier_id: str, *, show_name: bool = False) -> dict:
    if not dossier_id:
        raise ImageRejected("missing_dossier")
    with _repository() as repository:
        dossier = repository.get_dossier(dossier_id)
        if dossier is None:
            raise ImageRejected("dossier_not_found")
        programs = repository.list_programs(dossier_id)
    return {
        "dossier": dossier.for_export(show_name=show_name),
        "dossier_id": dossier.dossier_id,
        "content_sha256": dossier.content_sha256(),
        "programs": programs,
        "notes_fa": list(dossier.notes_fa()),
        "referral_fa": list(dossier.referral_fa()),
    }


def dossier_delete_payload(dossier_id: str) -> dict:
    if not dossier_id:
        raise ImageRejected("missing_dossier")
    with _repository() as repository:
        deleted = repository.delete_dossier(dossier_id)
    return {"dossier_id": dossier_id, "deleted": deleted}


_NOT_FOUND_CODES = {"dossier_not_found", "set_not_found", "capture_not_found", "person_not_found"}


def _status_for(code: str) -> int:
    """A missing object is 404 everywhere; everything else keeps answering 400."""
    return 404 if str(code).split(":", 1)[0] in _NOT_FOUND_CODES else 400


class LabRequestHandler(BaseHTTPRequestHandler):
    server_version = "PostureAILab/0.1"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html"}:
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/health":
            self._json(200, _health())
        elif path == "/api/vision_backends":
            self._json(200, vision_backends_payload())
        elif path == "/api/segmentation_backends":
            self._json(
                200,
                {
                    "backends": describe_backends(),
                    "fallback_backend": _policy_backend(),
                    "policy_status": "undecided_pending_protocol_comparison",
                },
            )
        elif path == "/api/history":
            limit = 10
            query = self.path.split("?", 1)[1] if "?" in self.path else ""
            for part in query.split("&"):
                if part.startswith("limit="):
                    try:
                        limit = max(1, min(50, int(part.split("=", 1)[1])))
                    except ValueError:
                        limit = 10
            self._json(200, history(limit))
        elif path == "/api/options":
            from posture_ai.lab.options import lab_form_options

            self._json(200, lab_form_options())
        elif path == "/api/notice":
            self._json(200, {"notice_fa": LAB_NOTICE_FA, "version": LAB_VERSION})
        elif path == "/api/dossier":
            limit = 20
            query = self.path.split("?", 1)[1] if "?" in self.path else ""
            for part in query.split("&"):
                if part.startswith("limit="):
                    try:
                        limit = int(part.split("=", 1)[1])
                    except ValueError:
                        limit = 20
            try:
                self._json(200, dossier_list_payload(limit))
            except Exception as exc:
                self._json(500, {"error": "dossier_list_failed", "message_fa": f"خواندن فهرست پرونده‌ها انجام نشد ({type(exc).__name__})."})
        elif path.startswith("/api/coach/") and not path.startswith("/api/coach/program"):
            person_key = path[len("/api/coach/") :].strip("/")
            try:
                self._json(200, coach_profile_payload(person_key))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:
                self._json(500, {"error": "coach_profile_failed", "message_fa": f"خواندن پروندهٔ مربی انجام نشد ({type(exc).__name__})."})
        elif path.startswith("/api/dossier/") and path.rstrip("/").endswith("/program"):
            dossier_id = path[len("/api/dossier/") :].rstrip("/")[: -len("/program")].strip("/")
            goal = _query_value(self.path, "goal")
            weeks = _weeks_param(_query_value(self.path, "weeks"))
            try:
                self._json(200, dossier_program_for(dossier_id, save=False, goal=goal, weeks=weeks))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:
                self._json(500, {"error": "program_failed", "message_fa": f"ساخت برنامه انجام نشد ({type(exc).__name__})."})
        elif path.startswith("/api/dossier/"):
            dossier_id = path[len("/api/dossier/") :].strip("/")
            try:
                self._json(200, dossier_get_payload(dossier_id))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:  # a storage bug must not leak a stack trace
                self._json(500, {"error": "dossier_read_failed", "message_fa": f"خواندن پرونده انجام نشد ({type(exc).__name__})."})
        elif path == "/api/capture/policy":
            policy = load_capture_policy()
            self._json(
                200,
                {
                    "policy": policy,
                    "caps": {
                        "soft_cap_total": policy.get("soft_cap_total"),
                        "soft_cap_per_view": policy.get("soft_cap_per_view"),
                    },
                },
            )
        else:
            self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        templated = (
            path.startswith("/api/dossier/") and path.rstrip("/").endswith("/program")
        ) or (
            path.startswith("/api/coach/") and path.rstrip("/").endswith("/feedback")
        )
        if path not in {
            "/api/analyze",
            "/api/artifacts",
            "/api/multiview/session",
            "/api/multiview/view",
            "/api/multiview/report",
            "/api/multiview/save",
            "/api/capture/set",
            "/api/capture/add",
            "/api/capture/analyze",
            "/api/capture/view",
            "/api/capture/remove",
            "/api/dossier",
            "/api/dossier/program",
            "/api/coach/program",
        } and not templated:
            self._json(404, {"error": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json(400, {"error": "invalid_content_length"})
            return
        if length <= 0 or length > MAX_UPLOAD_BYTES * 2:
            self._json(413, {"error": "payload_too_large", "message_fa": "حجم درخواست بیش از حد مجاز است."})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"error": "invalid_json"})
            return
        try:
            if path == "/api/artifacts":
                self._json(200, store_artifacts(payload))
            elif path == "/api/multiview/session":
                self._json(200, multiview_start_payload())
            elif path == "/api/multiview/view":
                self._json(200, multiview_view_payload(payload))
            elif path == "/api/multiview/report":
                self._json(200, multiview_report_payload(payload))
            elif path == "/api/multiview/save":
                self._json(200, multiview_save_payload(payload))
            elif path == "/api/capture/set":
                self._json(200, capture_start_payload(payload))
            elif path == "/api/capture/add":
                self._json(200, capture_add_payload(payload))
            elif path == "/api/capture/analyze":
                self._json(200, capture_analyze_payload(payload))
            elif path == "/api/capture/view":
                self._json(200, capture_view_payload(payload))
            elif path == "/api/capture/remove":
                self._json(200, capture_remove_payload(payload))
            elif path == "/api/dossier":
                self._json(200, dossier_build_payload(payload))
            elif path == "/api/dossier/program":
                self._json(200, dossier_program_payload(payload))
            elif path == "/api/coach/program":
                self._json(200, dossier_program_payload(payload))
            elif path.startswith("/api/coach/") and path.rstrip("/").endswith("/feedback"):
                person_key = path[len("/api/coach/") :].rstrip("/")[: -len("/feedback")].strip("/")
                try:
                    self._json(200, coach_feedback_save(person_key, payload or {}))
                except (ImageRejected, ValueError) as exc:
                    code = str(exc.args[0]) if exc.args else "invalid_feedback"
                    self._json(
                        _status_for(code),
                        {
                            "error": code,
                            "message_fa": _COACH_ERRORS_FA.get(code)
                            or _image_error_fa(code),
                        },
                    )
            elif path.startswith("/api/dossier/") and path.rstrip("/").endswith("/program"):
                dossier_id = path[len("/api/dossier/") :].rstrip("/")[: -len("/program")].strip("/")
                self._json(
                    200,
                    dossier_program_for(
                        dossier_id,
                        payload=payload,
                        save=True,
                        goal=(payload or {}).get("goal") or None,
                        weeks=_weeks_param((payload or {}).get("weeks")),
                    ),
                )
            else:
                self._json(200, analyze_payload(payload))
        except DossierError as exc:
            # The message is Persian and names only the value the person typed, so it
            # is safe to show as-is. A 500 here would hide an input mistake.
            self._json(400, {"error": "invalid_dossier", "message_fa": str(exc)})
        except ImageRejected as exc:
            self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
        except Exception as exc:  # keep the UI alive; never echo image data
            self._json(500, {"error": "analysis_failed", "message_fa": f"تحلیل انجام نشد ({type(exc).__name__})."})

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        if not path.startswith(("/api/dossier/", "/api/coach/")):
            self._json(404, {"error": "not_found"})
            return
        if path.startswith("/api/coach/"):
            person_key = path[len("/api/coach/") :].strip("/")
            try:
                self._json(200, person_delete_payload(person_key))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:
                self._json(500, {"error": "person_delete_failed", "message_fa": f"حذف پروندهٔ شخص انجام نشد ({type(exc).__name__})."})
            return
        dossier_id = path[len("/api/dossier/") :].strip("/")
        try:
            self._json(200, dossier_delete_payload(dossier_id))
        except ImageRejected as exc:
            self._json(400, {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
        except Exception as exc:
            self._json(500, {"error": "dossier_delete_failed", "message_fa": f"حذف پرونده انجام نشد ({type(exc).__name__})."})

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        # Deliberately minimal: no query strings, no image content, no identifiers.
        print(f"[lab] {self.command} {self.path.split('?', 1)[0]} -> {args[1] if len(args) > 1 else ''}")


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
}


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


def _image_error_fa(code: str) -> str:
    if code.startswith("unsupported_format:"):
        return "قالب تصویر پشتیبانی نمی‌شود؛ " + SUPPORTED_FORMATS_FA + " پذیرفته می‌شود."
    if code in _COACH_ERRORS_FA:
        return _COACH_ERRORS_FA[code]
    return _IMAGE_ERRORS_FA.get(code, "تصویر پذیرفته نشد.")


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


def default_host() -> str:
    """Loopback unless the operator explicitly opts into a network binding."""
    return os.environ.get("POSTURE_AI_LAB_HOST", "127.0.0.1")


def make_server(host: Optional[str] = None, port: Optional[int] = None) -> ThreadingHTTPServer:
    host = host or default_host()
    resolved_port = port if port is not None else int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, resolved_port), LabRequestHandler)
    server.daemon_threads = True
    return server


def main() -> int:
    host = default_host()
    server = make_server(host)
    actual_port = server.server_address[1]
    print(f"Posture AI lab listening on http://{host}:{actual_port}")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        print("warning: bound to a non-loopback address; the analysis endpoint is reachable from the network.")
    print(LAB_NOTICE_FA)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    return 0


PAGE = r"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Posture AI — آزمایشگاه تک‌عکس</title>
<style>
  :root { color-scheme: dark; --bg:#0b1120; --card:#131c31; --line:#24314d; --ink:#e6edf7; --muted:#93a4c3;
          --accent:#38bdf8; --good:#22c55e; --warn:#f59e0b; --bad:#ef4444; }
  * { box-sizing: border-box; }
  body { margin:0; background:radial-gradient(1200px 600px at 80% -10%, #16233d, var(--bg));
         color:var(--ink); font-family:"Vazirmatn","Segoe UI",Tahoma,sans-serif; line-height:1.85; }
  .wrap { max-width:1180px; margin:0 auto; padding:28px 18px 80px; }
  header h1 { font-size:26px; margin:0 0 8px; }
  header p { color:var(--muted); margin:0; max-width:820px; }
  .notice { margin-top:14px; padding:12px 16px; border:1px solid #3b2f10; background:#2a2109;
            color:#f8d17a; border-radius:12px; font-size:14px; }
  .grid { display:grid; grid-template-columns:1fr 1.15fr; gap:18px; margin-top:22px; align-items:start; }
  @media (max-width: 900px) { .grid { grid-template-columns:1fr; } }
  .card { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:18px; }
  .card h2 { font-size:17px; margin:0 0 12px; }
  .drop { border:2px dashed #2f4062; border-radius:14px; padding:26px 16px; text-align:center;
          color:var(--muted); cursor:pointer; transition:.15s; }
  .drop.hot { border-color:var(--accent); color:var(--ink); background:#0f1b31; }
  .drop strong { color:var(--ink); display:block; margin-bottom:6px; }
  input[type=file] { display:none; }
  .row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:14px; }
  button { font:inherit; border-radius:10px; border:1px solid var(--line); background:#1b2740; color:var(--ink);
           padding:10px 18px; cursor:pointer; }
  button.primary { background:linear-gradient(180deg,#38bdf8,#0ea5e9); color:#04121f; border:0; font-weight:700; }
  button:disabled { opacity:.5; cursor:progress; }
  label.switch { display:inline-flex; align-items:center; gap:8px; color:var(--muted); font-size:14px; }
  .preview img { max-width:100%; border-radius:12px; display:block; }
  .composite { position:relative; }
  .composite .skel { position:absolute; inset:0; pointer-events:none; }
  .composite .skel svg { border-radius:12px; }
  .tabs { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px; }
  .tab { padding:6px 12px; font-size:13px; border-radius:999px; background:#16233a; border:1px solid var(--line); color:var(--muted); }
  .tab.active { background:#0c2130; border-color:#1d4b63; color:var(--accent); }
  select { background:#16233a; color:var(--text); border:1px solid var(--line); border-radius:8px; padding:6px 10px; font: inherit; }
  .mv-document { margin-top:12px; }
  .mv-doc-frame { width:100%; height:900px; border:1px solid var(--line); border-radius:12px; background:#fff; }
  .mv-document .hint { margin-top:6px; }
  .stages { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; margin:10px 0 4px; }
  .stage { border:1px solid var(--line); border-radius:12px; padding:8px 10px; background:#0f1a2d; font-size:12.5px; }
  .stage b { display:block; font-size:13px; margin-bottom:2px; }
  .stage .c { color:var(--muted); }
  .hint { color:var(--muted); font-size:13px; }
  .n { direction:ltr; unicode-bidi:isolate; display:inline-block; }
  .badge { display:inline-block; padding:3px 10px; border-radius:999px; font-size:13px; border:1px solid; }
  .b-good { color:var(--good); border-color:#1c6b3a; background:#0e2418; }
  .b-warn { color:var(--warn); border-color:#6b4a10; background:#2a2009; }
  .b-bad  { color:var(--bad);  border-color:#6b1c1c; background:#2a0f0f; }
  .b-info { color:var(--accent); border-color:#1d4b63; background:#0c2130; }
  table { width:100%; border-collapse:collapse; font-size:14px; }
  th, td { text-align:right; padding:8px 6px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { color:var(--muted); font-weight:600; font-size:13px; }
  ul { margin:8px 0; padding-inline-start:20px; }
  li { margin:4px 0; }
  .muted { color:var(--muted); }
  .stack > * + * { margin-top:10px; }
  code { background:#0e1729; padding:1px 6px; border-radius:6px; font-size:13px; }
  details summary { cursor:pointer; color:var(--muted); }
  .empty { color:var(--muted); text-align:center; padding:36px 10px; }
  .spin { width:16px; height:16px; border:2px solid #1e3a5f; border-top-color:var(--accent);
          border-radius:50%; display:inline-block; animation:sp .8s linear infinite; }
  [hidden] { display:none !important; }
  .mv-off { display:none !important; }
  .modes { display:flex; gap:8px; margin-top:18px; flex-wrap:wrap; }
  .mode { padding:8px 18px; border-radius:999px; background:#16233a; border:1px solid var(--line); color:var(--muted); }
  .mode.active { background:#0c2130; border-color:#1d4b63; color:var(--accent); font-weight:700; }
  .stepper { display:flex; gap:6px; flex-wrap:wrap; list-style:none; padding:0; margin:18px 0 6px; }
  .stepper li { flex:1 1 150px; border:1px solid var(--line); border-radius:12px; padding:8px 10px;
                font-size:12.5px; color:var(--muted); background:#101a2e; }
  .stepper li b { margin-left:6px; color:var(--ink); }
  .stepper li.active { border-color:#1d4b63; color:var(--accent); background:#0c2130; }
  .stepper li.done { color:var(--good); border-color:#1c6b3a; }
  .form-grid { display:grid; grid-template-columns:repeat(auto-fit,minmax(210px,1fr)); gap:12px; }
  .form-grid label { display:flex; flex-direction:column; gap:6px; color:var(--muted); font-size:14px; }
  .form-grid input, .form-grid select, .one-view { background:#0d1729; border:1px solid var(--line); color:var(--ink);
            border-radius:10px; padding:8px 10px; font-family:inherit; }
  .checks { display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:6px; }
  .checks label { display:flex; gap:8px; align-items:center; color:var(--ink); font-size:14px; }
  fieldset { border:1px solid var(--line); border-radius:12px; padding:10px 12px; margin:0; }
  .one-photo { display:flex; gap:12px; align-items:center; border:1px solid var(--line); border-radius:12px; padding:8px 10px; }
  .one-photo img { width:64px; height:64px; object-fit:cover; border-radius:8px; border:1px solid var(--line); }
  .one-photo .meta { flex:1; min-width:0; }
  .one-photo .meta strong { display:block; font-size:14px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .one-row { display:grid; grid-template-columns:88px 1fr 150px; gap:10px; align-items:center;
             border-bottom:1px solid var(--line); padding:8px 0; font-size:14px; }
  .one-row:last-child { border-bottom:0; }
  .program-html table { width:100%; border-collapse:collapse; margin:10px 0; font-size:14px; }
  .program-html th, .program-html td { border:1px solid var(--line); padding:6px 8px; text-align:right; }
  .program-html h2, .program-html h3 { margin:14px 0 6px; }
  pre.why { white-space:pre-wrap; font-family:inherit; font-size:13px; line-height:1.9; margin:8px 0; }
  .wizard > section + section { margin-top:14px; }
  .guides { display:grid; grid-template-columns:repeat(auto-fit,minmax(230px,1fr)); gap:10px; }
  .guide { border:1px solid var(--line); border-radius:14px; padding:10px 14px; background:#0f1a2d; }
  .guide h3 { font-size:14px; margin:0 0 4px; }
  .guide ul { font-size:13px; color:var(--muted); }
  .view-card { border:1px solid var(--line); border-radius:14px; padding:12px 14px; background:#0f1a2d; }
  .view-card h3 { font-size:14px; margin:0 0 8px; display:flex; gap:8px; align-items:center; flex-wrap:wrap; }
  .fail { border:1px solid #7d2f34; background:#2a1418; border-radius:12px; padding:9px 12px; margin:8px 0; font-size:13px; }
  .fail b { color:#ffb4b4; }
  .warnbox { border:1px solid #7a5c22; background:#251d0f; border-radius:12px; padding:9px 12px; margin:8px 0; font-size:13px; }
  .chips { display:flex; flex-wrap:wrap; gap:6px; margin:6px 0 2px; }
  .chip { border:1px solid var(--line); border-radius:999px; padding:3px 9px; font-size:12px; color:var(--muted); }
  .chip.bad { border-color:#7d2f34; color:#ffb4b4; }
  .chip.warn { border-color:#7a5c22; color:#ffd28a; }
  .chip.good { border-color:#2f6b46; color:#a7e0bd; }
  .fig-slot { position:relative; margin-top:10px; max-width:300px; }
  .fig-slot img { width:100%; border-radius:10px; display:block; }
  .fig-slot .skel { position:absolute; inset:0; pointer-events:none; }
  .fig-slot .skel svg { width:100%; height:100%; border-radius:10px; }
  @keyframes sp { to { transform:rotate(360deg); } }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Posture AI — ارزیابی وضعیت بدن از عکس (نمونهٔ پژوهشی)</h1>
    <p>ارزیابی سه‌نمایی: راهنمای عکس‌برداری ← نمای روبه‌رو ← نمای جانبی ← نمای پشت ← بازبینی کیفیت ← گزارش.
       تحلیل تک‌عکس هم در دسترس است.</p>
    <div class="notice" id="notice">این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است و تشخیص یا توصیهٔ درمانی نمی‌دهد.</div>
  </header>

  <div class="modes">
    <button class="mode active" data-mode="one">مسیر واحد: عکس‌ها ← پرونده ← برنامه</button>
    <span class="hint" style="align-self:center;margin:0 4px;">پیشرفته:</span>
    <button class="mode" data-mode="multi">ارزیابی سه‌نمایی</button>
    <button class="mode" data-mode="single">تحلیل تک‌عکس</button>
  </div>

  <section class="wizard" id="onePane">
    <ol class="stepper" id="oneStepper">
      <li data-step="1" class="active"><b>۱</b>عکس‌ها</li>
      <li data-step="2"><b>۲</b>تحلیل هر عکس</li>
      <li data-step="3"><b>۳</b>پرونده و ذخیره</li>
      <li data-step="4"><b>۴</b>برنامهٔ تمرینی</li>
    </ol>

    <section class="card stack" data-step="1">
      <h2>۱. عکس‌ها</h2>
      <p class="hint">هر تعداد عکس که داری اضافه کن؛ هر عکس جدا تحلیل می‌شود و همه در یک پروندهٔ یک نفر جمع می‌شوند.
        سقف نرم: <b id="oneCapTotal">۱۲</b> عکس در کل و <b id="oneCapView">۴</b> عکس برای هر نما
        (از <code>configs/lab_capture_policy.json</code>). عکس تکراری خودکار کنار گذاشته می‌شود.</p>
      <div class="drop" id="oneDrop">
        <strong>عکس‌ها را اینجا رها کن یا کلیک کن (چند عکس با هم)</strong>
        <span class="hint">JPG، PNG، WEBP، HEIC/HEIF گوشی (سامسونگ و آیفون)، AVIF، TIFF، BMP، GIF — هر عکس تا ۳۲ مگابایت</span>
        <input type="file" id="oneFile" accept="image/*,.heic,.heif,.avif,.tif,.tiff,.bmp,.gif" multiple>
      </div>
      <details class="stack" id="onePersonBox">
        <summary>پروندهٔ من — همان شخص، همهٔ هدف‌ها و سابقهٔ برنامه‌ها</summary>
        <div class="row">
          <label>کد شخص <input id="oneLookupKey" placeholder="p_01" autocomplete="off"></label>
          <button id="onePersonLoad">نمایش پرونده</button>
          <button id="onePersonForget">حذف کامل این شخص</button>
          <span class="hint" id="onePersonStatus"></span>
        </div>
        <div class="stack" id="onePerson"></div>
      </details>
      <details class="stack" id="oneSavedBox">
        <summary>پرونده‌های ذخیره‌شده در حافظه (SQLite) — ادامه دادن کار قبلی</summary>
        <div class="row">
          <button id="oneSavedRefresh">به‌روزرسانی فهرست</button>
          <span class="hint" id="oneSavedStatus"></span>
        </div>
        <div class="stack" id="oneSaved"><div class="hint">برای دیدن فهرست، «به‌روزرسانی» را بزن.</div></div>
      </details>
      <div class="hint" id="oneListEmpty">هنوز عکسی اضافه نشده است.</div>
      <div class="stack" id="oneList"></div>
      <div class="row">
        <button class="primary" id="oneAnalyze" disabled>تحلیل عکس‌ها</button>
        <button id="oneClear">پاک کردن جلسه</button>
        <span class="hint" id="oneStatus"></span>
      </div>
    </section>

    <section class="card stack" data-step="2" hidden>
      <h2>۲. تحلیل هر عکس</h2>
      <p class="hint">هر عکس وضعیت خودش را دارد: نما، کیفیت و دلیل فارسی. اگر نمای یک عکس خودکار تشخیص داده نشد،
        خودت انتخاب می‌کنی؛ عکس‌های تکراری یک نما میانگین گرفته نمی‌شوند و پراکندگی‌شان در پرونده می‌ماند.</p>
      <div class="stack" id="oneResults"><div class="empty">در حال تحلیل…</div></div>
      <div class="hint" id="oneMissing"></div>
      <div class="row">
        <button class="primary" id="oneToDossier">ادامه به پرونده</button>
        <button id="oneBackTo1">افزودن عکس بیشتر</button>
      </div>
    </section>

    <section class="card stack" data-step="3" hidden>
      <h2>۳. پرونده و ذخیره</h2>
      <p class="hint">این فرم کوتاه، تنها اطلاعات لازم برای برنامه را می‌پرسد. شاخص‌های پاسچر از همان عکس‌ها می‌آیند و
        دستی وارد نمی‌شوند. نام نمایشی فقط محلی می‌ماند و در خروجی بیرونی پنهان است.</p>
      <div class="form-grid">
        <label>کد شخص (بی‌نام) <input id="onePersonKey" value="p_01" autocomplete="off"></label>
        <label>نام نمایشی (اختیاری) <input id="oneName" autocomplete="off"></label>
        <label>گروه سنی
          <select id="oneAgeBand"></select>
        </label>
        <label>قد (سانتی‌متر) <input id="oneHeight" type="number" min="120" max="220" step="1" placeholder="۱۷۵"></label>
        <label>وزن (کیلوگرم) <input id="oneWeight" type="number" min="35" max="200" step="0.5" placeholder="۷۰"></label>
        <label>هدف
          <select id="oneGoal"></select>
        </label>
        <label>سطح
          <select id="oneExperience"></select>
        </label>
        <label>روز در هفته
          <select id="oneDays"></select>
        </label>
        <label>مدت هر جلسه (دقیقه)
          <select id="oneMinutes"></select>
        </label>
        <label>تجهیزات
          <select id="oneEquipment"></select>
        </label>
      </div>
      <fieldset class="stack">
        <legend class="hint">پرچم قرمز (هر موردی که تیک بخورد، برنامه صادر نمی‌شود و ارجاع داده می‌شود)</legend>
        <div class="checks" id="oneRedFlags"></div>
      </fieldset>
      <fieldset class="stack">
        <legend class="hint">یافته‌های آزمایش یا شرح‌حال (اختیاری — فقط سقف شدت را پایین می‌آورد)</legend>
        <div class="checks" id="oneReported"></div>
      </fieldset>
      <fieldset class="stack">
        <legend class="hint">اولویت عضلانی (اختیاری — حداکثر دو مورد؛ یک ست اضافه می‌شود اگر در وقت جلسه جا شود)</legend>
        <div class="checks" id="onePriority"></div>
      </fieldset>
      <fieldset class="stack">
        <legend class="hint">درد گزارش‌شده (اختیاری — فقط حرکت‌های همان مفصل کنار می‌رود، نه کل تمرین)</legend>
        <div class="checks" id="onePain"></div>
      </fieldset>
      <div class="row">
        <button class="primary" id="oneBuild">ساخت و ذخیرهٔ پرونده</button>
        <span class="hint" id="oneBuildStatus"></span>
      </div>
      <div class="stack" id="oneDossier"></div>
    </section>

    <section class="card stack" data-step="4" hidden>
      <h2>۴. برنامهٔ تمرینی</h2>
      <p class="hint">برنامه از همین پرونده ساخته می‌شود، با قاعده و بدون مدل زبانی؛ همان پرونده همیشه همان برنامه را می‌دهد.</p>
      <div class="row">
        <label class="hint">طول چرخه
          <select id="oneWeeks">
            <option value="1">یک هفته</option>
            <option value="2">۲ هفته</option>
            <option value="3">۳ هفته</option>
            <option value="4" selected>۴ هفته</option>
            <option value="6">۶ هفته</option>
            <option value="8">۸ هفته</option>
          </select>
        </label>
        <button class="primary" id="oneProgram">ساخت برنامه از پرونده</button>
        <button id="oneDownloadMd" hidden>دانلود Markdown</button>
        <button id="oneDownloadHtml" hidden>دانلود HTML</button>
        <button id="onePrint" hidden>چاپ / PDF</button>
        <span class="hint" id="oneProgramStatus"></span>
      </div>
      <div class="hint" id="oneLoadedHint"></div>
      <div class="row" id="oneCycleRow" hidden></div>
      <div class="row" id="oneGoalRow" hidden></div>
      <div class="stack" id="oneExplanation"></div>
      <div class="stack" id="oneProgramBox"></div>
      <div class="row"><button id="oneRestart">شروع پروندهٔ تازه</button></div>
    </section>
  </section>

  <section class="wizard" id="multiPane" hidden>
    <ol class="stepper" id="mvStepper">
      <li data-step="1" class="active"><b>۱</b>راهنمای عکس‌برداری</li>
      <li data-step="2"><b>۲</b>نمای روبه‌رو</li>
      <li data-step="3"><b>۳</b>نمای جانبی</li>
      <li data-step="4"><b>۴</b>نمای پشت</li>
      <li data-step="5"><b>۵</b>بازبینی کیفیت</li>
      <li data-step="6"><b>۶</b>نتیجه</li>
    </ol>

    <section class="card stack" data-step="1">
      <h2>۱. راهنمای عکس‌برداری</h2>
      <p class="hint">سه عکس مستقل می‌گیرید و هر عکس جدا ارزیابی می‌شود. عکس بد یک نما، دو نمای دیگر را از بین نمی‌برد؛
        همان نما را دوباره می‌گیرید و بقیه سر جای خود می‌مانند.</p>
      <div class="guides" id="mvGuides"></div>
      <div class="notice">این ابزار تشخیص پزشکی نیست. اگر نقطه‌ای از بدن با لباس پوشیده باشد، ارزیابی می‌شود که آن نقطه دیده نشده
        و شاخص وابسته «ارزیابی نشد» می‌ماند؛ هیچ عددی جای‌گزین نمی‌شود.</div>
      <p class="hint">این مسیر سه‌نمایی نقاط بدن را با MediaPipe و شاخص‌ها را با موتور هندسه می‌سازد.
        اگر یک مدل بینایی محلی در دسترس باشد (Ollama، سرور llama.cpp یا مدل درون‌برنامه‌ای)، هر نما خودکار توصیف
        تصویری هم می‌گیرد؛ اگر نباشد، همان تحلیل هندسی می‌ماند و گزارش دلیل را می‌گوید. توصیف مدل هرگز عدد تولید نمی‌کند.</p>
      <div class="row">
        <button class="primary" id="mvStart">شروع ارزیابی سه‌نمایی</button>
        <span class="hint" id="mvSessionHint">برای شروع، دکمهٔ بالا را بزنید.</span>
      </div>
    </section>

    <!-- یک بخش برای هر سه نما: صفحهٔ ۲ (جلو)، ۳ (جانبی) و ۴ (پشت) با همین قالب نمایش داده می‌شوند -->
    <section class="card stack" data-step="2" data-steps="2 3 4" hidden>
      <h2 id="mvCaptureTitle">۲. نمای روبه‌رو</h2>
      <div id="mvGuideBox" class="hint"></div>
      <div class="drop" id="mvDrop">
        <strong id="mvDropTitle">عکس این نما را اینجا رها کن یا کلیک کن</strong>
        <span class="hint">عکس ثابت تا ۳۲ مگابایت: JPG، PNG، WEBP، HEIC/HEIF گوشی (سامسونگ و آیفون)، AVIF، TIFF، BMP، GIF</span>
        <input type="file" id="mvFile" accept="image/*,.heic,.heif,.avif,.tif,.tiff,.bmp,.gif">
      </div>
      <div class="preview" id="mvPreview"></div>
      <label class="hint stack" style="display:flex;gap:8px;align-items:center;">
        <input type="checkbox" id="mvUseVision" checked>
        <span>توصیف تصویری این نما با هوش مصنوعی محلی (خودکار) — اندازه‌گیری‌ها همیشه با هندسه انجام می‌شود</span>
      </label>
      <div class="hint" id="mvVisionHint"></div>
      <div class="row">
        <button class="primary" id="mvAnalyze" disabled>بررسی این تصویر</button>
        <button id="mvRetake" hidden>جایگزینی با عکس دیگر</button>
        <button id="mvNext" hidden>نگه‌داشتن و ادامه</button>
        <span class="hint" id="mvStatus"></span>
      </div>
      <div id="mvViewResult"></div>
    </section>

    <section class="card stack" data-step="5" hidden>
      <h2>۵. بازبینی کیفیت تصاویر</h2>
      <p class="hint">هر نما جدا ارزیابی شده است. اگر تصویری نیاز به اصلاح دارد، می‌توانید فقط همان نما را دوباره بگیرید.</p>
      <div id="mvReview" class="stack"></div>
      <div class="row">
        <button id="mvBackCapture">بازگشت به تصاویر</button>
        <button class="primary" id="mvBuild">دیدن نتیجه</button>
      </div>
    </section>

    <section class="card stack" data-step="6" hidden>
      <h2>۶. نتیجهٔ ارزیابی</h2>
      <div id="mvResult"></div>
      <div id="mvDocument" class="mv-document"></div>
      <div class="row">
        <button class="primary" id="mvPrint">چاپ / ذخیرهٔ PDF</button>
        <button id="mvDownload">دانلود گزارش</button>
        <button id="mvRestart">ارزیابی جدید</button>
        <span class="hint" id="mvPrintHint">چاپ از مرورگر انجام می‌شود؛ فایل روی سرور ساخته نمی‌شود.</span>
      </div>
    </section>
  </section>

  <div class="grid mv-off" id="singlePane">
    <section class="card stack">
      <h2>۱. بارگذاری عکس</h2>
      <div class="drop" id="drop">
        <strong>عکس را اینجا رها کن یا کلیک کن</strong>
        عکس تمام‌قد، نمای روبه‌رو، پس‌زمینهٔ ساده، بدون فیلتر و بدون برش
        <br><span class="hint">حجم تا ۳۲ مگابایت؛ قالب‌های HEIC/HEIF گوشی (سامسونگ و آیفون)، AVIF، TIFF، BMP و GIF هم پذیرفته می‌شوند.</span>
        <br><span class="hint">لباس معمولی کافی است؛ لباس ورزشی یا چسبان اجباری نیست. اگر لباس گشاد، مانتو یا پالتو نقطه‌ای از بدن را بپوشاند، نقطه‌ای که مدل ندیده است رسم نمی‌شود و شاخص وابسته به آن «ارزیابی نشد» می‌ماند.</span>
        <input type="file" id="file" accept="image/*,.heic,.heif,.avif,.tif,.tiff,.bmp,.gif">
      </div>
      <div class="row">
        <label class="switch"><input type="checkbox" id="useVision" checked> فراخوانی هوش مصنوعی برای توصیف تصویری (Qwen)</label>
        <label class="switch">روش اجرای مدل:
          <select id="visionBackend"></select>
        </label>
      </div>
      <div class="hint" id="visionStatus">در حال بررسی وضعیت مدل بینایی…</div>
      <div class="row">
        <label class="switch" style="gap:8px">روش جداسازی بدن:
          <select id="backend"><option value="">پیش‌فرض تنظیمات</option></select>
        </label>
      </div>
      <div class="row">
        <button class="primary" id="run" disabled>تحلیل عکس</button>
        <button id="saveArtifacts" disabled>ذخیرهٔ فایل‌ها روی سرور</button>
        <span class="hint" id="state"></span>
      </div>
      <div class="hint" id="artifactResult"></div>
      <div class="tabs" id="tabs" hidden>
        <button class="tab active" data-view="photo">عکس + اسکلت</button>
        <button class="tab" data-view="silhouette">سیلوئت</button>
        <button class="tab" data-view="clean">عکس انتخاب‌شده</button>
      </div>
      <div class="preview" id="preview"></div>
      <div class="hint">تحلیل عادی عکس را ذخیره نمی‌کند؛ چاپ PDF، دانلود یا ذخیرهٔ صریح می‌تواند اطلاعات حساس را روی دیسک ثبت کند.</div>
      <details>
        <summary>وضعیت موتورها</summary>
        <div id="health" class="hint stack">در حال بررسی…</div>
      </details>
    </section>


    <section class="card" id="result">
      <h2>۲. گزارش</h2>
      <div class="empty" id="empty">هنوز عکسی تحلیل نشده است.</div>
    </section>
  </div>

  <section class="card mv-off" style="margin-top:18px" id="historyCard" hidden>
    <h2>۳. تاریخچهٔ تحلیل‌ها (SQLite)</h2>
    <div id="history" class="hint">در حال خواندن…</div>
  </section>
</div>

<script>
const state = { file: null, dataUrl: null, view: 'photo', result: null, backends: {}, revision: 0 };
const $ = (id) => document.getElementById(id);

function setState(text, spinning) {
  $('state').textContent = (spinning ? '⏳ ' : '') + text;
}

function renderStage() {
  if (!state.dataUrl) return;
  const view = state.view;
  const result = state.result || {};
  if (view === 'silhouette') {
    if (result.silhouette_png) {
      $('preview').innerHTML = '<img src="' + result.silhouette_png + '" alt="سیلوئت بدن: سیاه روی سفید">' +
        '<div class="hint">بدن سیاه، زمینه سفید؛ نسبت ابعاد و جهت تصویر حفظ شده است.</div>';
    } else {
      $('preview').innerHTML = '<div class="empty">سیلوئت برای این عکس تولید نشد.</div>';
    }
    return;
  }
  const composite = document.createElement('div');
  composite.className = 'composite';
  const img = document.createElement('img');
  img.src = state.dataUrl;
  img.alt = 'عکس تحلیل‌شده';
  composite.appendChild(img);
  if (view === 'photo' && result.overlay_svg) {
    const skel = document.createElement('div');
    skel.className = 'skel';
    skel.innerHTML = result.overlay_svg;
    composite.appendChild(skel);
  }
  $('preview').innerHTML = '';
  $('preview').appendChild(composite);
}

document.querySelectorAll('.tab').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((other) => other.classList.remove('active'));
    button.classList.add('active');
    state.view = button.dataset.view;
    renderStage();
  });
});

$('drop').addEventListener('click', (e) => { if (e.target !== $('file')) $('file').click(); });
$('drop').addEventListener('dragover', (e) => { e.preventDefault(); $('drop').classList.add('hot'); });
$('drop').addEventListener('dragleave', () => $('drop').classList.remove('hot'));
$('drop').addEventListener('drop', (e) => {
  e.preventDefault();
  $('drop').classList.remove('hot');
  if (e.dataTransfer.files && e.dataTransfer.files[0]) readFile(e.dataTransfer.files[0]);
});
$('file').addEventListener('change', (e) => { if (e.target.files[0]) readFile(e.target.files[0]); });

function readFile(file) {
  const revision = ++state.revision;
  state.file = file;
  state.dataUrl = null;
  state.result = null;
  state.view = 'photo';
  $('run').disabled = true;
  $('saveArtifacts').disabled = true;
  $('artifactResult').textContent = '';
  $('preview').innerHTML = '';
  $('tabs').hidden = true;
  $('result').innerHTML = '<h2>۲. گزارش</h2><div class="empty">هنوز عکسی تحلیل نشده است.</div>';
  if (file.size > 32 * 1024 * 1024) { setState('حجم عکس بیش از ۳۲ مگابایت است.'); return; }
  const reader = new FileReader();
  reader.onload = () => {
    if (revision !== state.revision) return;
    state.dataUrl = reader.result;
    $('preview').innerHTML = '<img src="' + state.dataUrl + '" alt="پیش‌نمایش عکس">';
    $('run').disabled = false;
    setState('آمادهٔ تحلیل: ' + file.name);
  };
  reader.onerror = () => { if (revision === state.revision) setState('خواندن عکس انجام نشد.'); };
  reader.readAsDataURL(file);
}

$('run').addEventListener('click', async () => {
  if (!state.dataUrl) return;
  const revision = state.revision;
  state.result = null;
  $('tabs').hidden = true;
  $('result').innerHTML = '<h2>۲. گزارش</h2><div class="empty">در حال تحلیل…</div>';
  $('run').disabled = true;
  $('saveArtifacts').disabled = true;
  setState('در حال تحلیل…', true);
  try {
    const response = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_base64: state.dataUrl,
        use_vision: $('useVision').checked,
        vision_backend: $('visionBackend').value || null,
        segmentation_backend: $('backend').value || null
      })
    });
    const data = await response.json();
    if (revision !== state.revision) return;
    if (!response.ok) { setState(data.message_fa || data.error || 'خطا در تحلیل'); return; }
    render(data);
    loadHistory();
    setState('تحلیل تمام شد.');
  } catch (err) {
    if (revision === state.revision) setState('ارتباط با سرور برقرار نشد.');
  } finally {
    if (revision === state.revision) $('run').disabled = false;
  }
});

function badge(text, kind) { return '<span class="badge b-' + kind + '">' + text + '</span>'; }
function qualityKind(status) {
  if (status === 'q0_unusable') return 'bad';
  if (status === 'q1_retake_required') return 'warn';
  return 'good';
}
function esc(text) {
  return String(text == null ? '' : text).replace(/[&<>"]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function render(data) {
  const r = data.report;
  const q = r.quality;
  let html = '';
  html += '<div class="stack">';
  html += badge(r.status_label_fa, r.status.indexOf('not_assessable') >= 0 ? 'bad' : (r.status.indexOf('retake') >= 0 ? 'warn' : 'good'));
  if (r.stage_quality && r.stage_quality.length) {
    html += '<div class="stages">';
    for (const s of r.stage_quality) {
      const kind = s.status === 'ok' ? 'good' : (s.status === 'degraded' ? 'warn' : 'bad');
      const confidence = s.confidence_label_fa ? ('اطمینان: ' + s.confidence_label_fa) : '—';
      const score = (s.score == null) ? '' : (' · امتیاز ' + s.score);
      html += '<div class="stage"><b>' + esc(s.label_fa) + '</b>' +
              badge(s.status_label_fa, kind) + '<div class="c">' + esc(confidence + score) + '</div></div>';
    }
    html += '</div>';
  }
  html += '<div><b>کیفیت تصویر:</b> ' + badge(q.label_fa, qualityKind(q.status)) + '</div>';
  html += '<div class="hint">وضوح: <span class="n">' + esc(q.sharpness) + '</span>' +
          ' · روشنایی: <span class="n">' + esc(q.brightness) + '</span>' +
          ' · تضاد: <span class="n">' + esc(q.contrast) + '</span>' +
          ' · <span class="n">' + esc(q.width) + '×' + esc(q.height) + '</span>' +
          ' · نما: ' + esc(q.view_label_fa || 'قابل تعیین نیست') + '</div>';
  if (r.silhouette) {
    const backendInfo = state.backends[r.silhouette.backend] || {};
    html += '<div class="hint">روش جداسازی این اجرا: <b>' +
            esc(backendInfo.label_fa || r.silhouette.backend_label_fa || 'روش نامشخص') + '</b>' +
            ' · وضعیت: ' + esc(r.silhouette.status_label_fa || 'نامشخص') + '</div>';
  }
  if (q.reasons.length) {
    html += '<div class="hint">دلایل کیفیت: ' + q.reasons.map((x) => esc(x.label_fa)).join(' · ') + '</div>';
  }

  html += '<div style="margin-top:6px">';
  html += '<table><thead><tr><th>شاخص</th><th>مقدار</th><th>وضعیت</th></tr></thead><tbody>';
  for (const m of r.measurements) {
    const unit = m.unit_label_fa || m.unit;
    const value = (m.status === 'valid')
      ? ('<span class="n">' + esc(m.value) + '</span> ' + esc(unit))
      : '—';
    html += '<tr><td>' + esc(m.name_fa) + '<div class="muted" style="font-size:12px">' +
            esc(m.registry_label_fa || 'شاخص نمایشی') + '</div></td><td>' + value + '</td><td>' +
            (m.status === 'valid' ? badge('محاسبه شد — پراکسی غیرتشخیصی', 'good') : badge('ارزیابی نشد', 'warn')) + '</td></tr>';
  }
  html += '</tbody></table></div>';

  html += '<h3 style="font-size:15px;margin:14px 0 4px">مشاهدات</h3><ul>';
  for (const o of r.observations) {
    html += '<li><span class="muted">[' + esc(o.source_label_fa || 'منبع نامشخص') + ']</span> ' + esc(o.text) + '</li>';
  }
  html += '</ul>';

  if (r.vision && r.vision.status !== 'ok') {
    html += '<div class="hint">مدل بینایی: ' + esc(r.vision.status_label_fa || 'در دسترس نیست') +
            ' — شاخص‌های هندسی مستقل از آن اجرا شدند.</div>';
  }
  if (r.vision && r.vision.image_description) {
    html += '<div class="hint">توصیف مدل: ' + esc(r.vision.image_description) + '</div>';
  }
  if (r.vision && r.vision.rejected_claims && r.vision.rejected_claims.length) {
    html += '<div class="hint">موارد ردشده از مدل: ' + r.vision.rejected_claims.map(esc).join(' · ') + '</div>';
  }

  html += '<h3 style="font-size:15px;margin:14px 0 4px">موارد غیرقابل ارزیابی</h3><ul>';
  for (const item of r.not_assessable) html += '<li>' + esc(item) + '</li>';
  html += '</ul>';

  html += '<h3 style="font-size:15px;margin:14px 0 4px">محدودیت‌ها</h3><ul>';
  for (const item of r.limitations) html += '<li>' + esc(item) + '</li>';
  html += '</ul>';

  html += '<details><summary>ردیابی فنی و خروجی خام</summary><ul>';
  for (const [k, v] of Object.entries(r.provenance)) html += '<li><code>' + esc(k) + '</code>: ' + esc(v) + '</li>';
  html += '</ul></details>';

  html += '<div class="row">' +
          '<button id="dlJson">دانلود JSON</button>' +
          '<button id="dlMd">دانلود Markdown</button>' +
          '<button id="dlHtml">دانلود HTML</button>' +
          '<button id="printPdf">چاپ / ذخیره PDF</button>' +
          '<button id="dlLandmarks">دانلود نقاط بدن</button></div>';
  if (data.run_id) { html += '<div class="hint">این تحلیل در دیتابیس محلی ثبت شد: <code>' + esc(data.run_id) + '</code></div>'; }
  html += '<div class="notice">' + esc(r.disclaimer_fa) + '</div>';
  html += '</div>';

  $('result').innerHTML = '<h2>۲. گزارش</h2>' + html;

  // The photo and the silhouette stay local: views are drawn from data already in
  // the browser plus the mask returned by the server for this single response.
  state.result = data;
  $('tabs').hidden = false;
  renderStage();

  const download = (name, text, type) => {
    const blob = new Blob([text], { type: type });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  $('saveArtifacts').disabled = false;
  $('saveArtifacts').onclick = async () => {
    $('saveArtifacts').disabled = true;
    $('artifactResult').textContent = 'در حال نوشتن فایل‌ها…';
    try {
      const response = await fetch('/api/artifacts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_base64: state.dataUrl, segmentation_backend: data.segmentation_backend || null })
      });
      const saved = await response.json();
      if (state.result !== data) return;
      if (!response.ok) { $('artifactResult').textContent = saved.message_fa || 'ذخیره انجام نشد.'; return; }
      $('artifactResult').innerHTML = 'ذخیره شد در <code>' + esc(saved.folder) + '</code><br>روش: ' +
        esc(saved.segmentation_backend || '—') + ' · فایل‌ها: ' + saved.files.map(esc).join('، ');
    } catch (err) {
      if (state.result === data) $('artifactResult').textContent = 'ارتباط با سرور برقرار نشد.';
    } finally {
      if (state.result === data) $('saveArtifacts').disabled = false;
    }
  };

  $('dlJson').onclick = () => download('posture-lab-report.json', JSON.stringify(r, null, 2), 'application/json');
  $('dlMd').onclick = () => download('posture-lab-report.md', data.markdown, 'text/markdown');
  $('dlLandmarks').onclick = () => download('posture-lab-landmarks.json',
    JSON.stringify(data.landmarks || { note: 'no landmarks' }, null, 2), 'application/json');
  $('dlHtml').onclick = () => download('posture-lab-report.html', data.html, 'text/html');
  $('printPdf').onclick = () => {
    // PDF is produced by the browser print engine, which shapes Persian correctly.
    // Images are injected client-side so the server-side HTML stays text-only.
    const visuals =
      '<h2>تصاویر تحلیل</h2>' +
      '<div style="display:flex;gap:12px;flex-wrap:wrap;align-items:flex-start">' +
      '<figure style="margin:0"><img src="' + state.dataUrl + '" alt="عکس انتخاب‌شده" style="max-width:200px;border-radius:8px">' +
      '<figcaption class="muted">عکس انتخاب‌شده (گزارش شامل تصویر شخص است)</figcaption></figure>' +
      (data.silhouette_png ? '<figure style="margin:0"><img src="' + data.silhouette_png + '" alt="سیلوئت" style="max-width:180px;border:1px solid #d1d5db">' +
        '<figcaption class="muted">سیلوئت: سیاه روی سفید</figcaption></figure>' : '') +
      (data.overlay_svg ? '<figure style="margin:0"><div style="width:180px">' + data.overlay_svg + '</div>' +
        '<figcaption class="muted">اسکلت نقاط بدن</figcaption></figure>' : '') +
      '</div>';
    const frame = document.createElement('iframe');
    frame.style.position = 'fixed';
    frame.style.width = '0';
    frame.style.height = '0';
    frame.style.border = '0';
    frame.srcdoc = data.html.replace('</body>', visuals + '</body>');
    frame.onload = async () => {
      try {
        const doc = frame.contentDocument;
        await Promise.all(Array.from(doc.images, (img) => img.decode().catch(() => {})));
        if (doc.fonts && doc.fonts.ready) await doc.fonts.ready;
        frame.contentWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) { frame.remove(); setState('چاپ گزارش انجام نشد؛ تنظیمات چاپ مرورگر را بررسی کنید.'); }
    };
    document.body.appendChild(frame);
  };
}

function loadBackends() {
  fetch('/api/segmentation_backends').then((r) => r.json()).then((data) => {
    state.backends = data.backends || {};
    const select = $('backend');
    for (const [name, info] of Object.entries(state.backends)) {
      const option = document.createElement('option');
      option.value = name;
      option.textContent = info.label_fa + (info.requires_landmarks === 'yes' ? ' (نیازمند نقاط بدن)' : '');
      select.appendChild(option);
    }
  }).catch(() => {});
}
loadBackends();

function loadHistory() {
  fetch('/api/history?limit=8').then((r) => r.json()).then((h) => {
    if (!h.enabled) return;
    $('historyCard').hidden = false;
    if (!h.runs.length) { $('history').textContent = h.error ? ('خطا در خواندن تاریخچه: ' + h.error) : 'هنوز اجرایی ثبت نشده است.'; return; }
    let table = '<table><thead><tr><th>زمان</th><th>وضعیت</th><th>کیفیت</th><th>نقاط بدن</th><th>مدل</th><th>شناسه</th></tr></thead><tbody>';
    for (const run of h.runs) {
      table += '<tr><td>' + esc(run.created_at) + '</td><td>' + esc(run.status) + '</td><td>' + esc(run.quality) + '</td><td>' +
               esc(run.pose_backend || '—') + '</td><td>' + esc(run.vision_model || '—') + '</td><td><code>' + esc(run.run_id) + '</code></td></tr>';
    }
    $('history').innerHTML = table + '</tbody></table>';
  }).catch(() => {});
}
loadHistory();

const VISION_REASON_FA = {
  ollama_unreachable: 'سرویس Ollama پاسخ نمی‌دهد.',
  ollama_has_no_models: 'هیچ مدلی در Ollama نصب نشده است.',
  model_not_pulled: 'مدل خواسته‌شده در Ollama دریافت نشده است.',
  model_dir_not_configured: 'پوشهٔ مدل محلی تنظیم نشده است.',
  model_dir_missing: 'پوشهٔ مدل محلی پیدا نشد.',
  manifest_missing: 'فایل شناسنامهٔ مدل در پوشه نیست (tools/prepare_qwen_local.py را اجرا کنید).',
  manifest_unreadable: 'فایل شناسنامهٔ مدل خوانده نشد.',
  manifest_has_no_files: 'شناسنامهٔ مدل هیچ فایلی فهرست نکرده است.',
  file_missing: 'یکی از فایل‌های مدل در پوشه نیست.',
  file_hash_mismatch: 'فایل مدل با نسخهٔ ثبت‌شده نمی‌خواند.',
  llama_server_unreachable: 'سرور محلی llama.cpp پاسخ نمی‌دهد.',
  transformers_missing: 'کتابخانهٔ transformers روی این دستگاه نصب نیست.',
  capture_unusable: 'کیفیت عکس برای مدل بینایی کافی نبود.',
  retake_required_before_vision: 'پیش از توصیف تصویری باید عکس تکرار شود.'
};

function visionReasonFa(reason) {
  if (!reason) return '—';
  const key = String(reason).split(':')[0];
  return VISION_REASON_FA[key] || 'دلیل فنی در بخش پشتیبانی ثبت شد.';
}

let VISION_BACKENDS = [];

function updateVisionHint() {
  const on = $('useVision').checked;
  $('visionBackend').disabled = !on;
  if (!on) {
    $('visionStatus').textContent = 'فقط MediaPipe اجرا می‌شود؛ هیچ مدل بینایی صدا زده نمی‌شود.';
    return;
  }
  const chosen = $('visionBackend').value;
  if (!chosen || chosen === 'auto') {
    const anywhere = VISION_BACKENDS.some((b) => b.name === 'auto' ? b.available : b.available);
    $('visionStatus').textContent = anywhere
      ? 'حالت خودکار: مدل بینایی محلی پیدا شد و بدون تیک‌زدن اضافه، خودکار صدا زده می‌شود.'
      : 'حالت خودکار: هیچ مدل بینایی محلی پیدا نشد؛ تحلیل هندسی اجرا می‌شود و گزارش دلیل را می‌گوید.';
    return;
  }
  const item = VISION_BACKENDS.filter((b) => b.name === chosen)[0];
  if (!item) {
    $('visionStatus').textContent = '';
    return;
  }
  $('visionStatus').textContent = item.available
    ? item.label_fa + ' آماده است؛ مدل: ' + (item.model || '—')
    : item.label_fa + ' در دسترس نیست: ' + (item.reason_fa || 'دلیل نامشخص') +
      ' تحلیل با MediaPipe و بدون توصیف تصویری اجرا می‌شود.';
}

function loadVisionBackends() {
  fetch('/api/vision_backends').then((r) => r.json()).then((data) => {
    VISION_BACKENDS = data.backends || [];
    const select = $('visionBackend');
    select.innerHTML = '<option value="">پیش‌فرض دستگاه</option>' + VISION_BACKENDS.map((b) =>
      '<option value="' + b.name + '">' + esc(b.label_fa) + (b.available ? ' ✅' : ' ⛔') + '</option>').join('');
    if (data.default && VISION_BACKENDS.some((b) => b.name === data.default)) select.value = data.default;
    updateVisionHint();
    updateMvVisionHint();
  }).catch(() => {
    $('visionStatus').textContent = 'وضعیت مدل بینایی خوانده نشد؛ تحلیل بدون توصیف تصویری اجرا می‌شود.';
  });
}

$('useVision').addEventListener('change', updateVisionHint);
$('visionBackend').addEventListener('change', updateVisionHint);
loadVisionBackends();
function updateMvVisionHint() {
  const box = $('mvVisionHint');
  if (!box) return;
  if (!VISION_BACKENDS.length) {
    box.textContent = 'وضعیت مدل بینایی خوانده نشد؛ اگر تیک بزنید و مدلی نباشد، گزارش صریح می‌گوید بینایی اجرا نشد.';
    return;
  }
  const anywhere = VISION_BACKENDS.some((item) => item.available);
  box.textContent = anywhere
    ? 'مدل بینایی محلی به‌صورت خودکار صدا زده می‌شود؛ توصیف کیفی به نتیجهٔ هندسی اضافه می‌شود و هیچ عددی از آن گرفته نمی‌شود.'
    : 'هیچ مدل بینایی محلی در دسترس نیست؛ این نما با هندسه ارزیابی می‌شود و گزارش می‌گوید توصیف تصویری اجرا نشد. اگر Ollama نصب و یک مدل بینایی دریافت شود، دوباره خودکار فعال می‌شود.';
}

fetch('/api/health').then((r) => r.json()).then((h) => {
  const rows = [
    ['موتور نقاط بدن', (h.pose_label_fa || '—') + (h.pose_available ? ' ✅' : ' ⛔')],
    ['دلیل نبود موتور', h.pose_reason_fa || '—'],
    ['مدل بینایی', h.vision_model + (h.vision_available ? ' ✅' : ' ⛔')],
    ['دلیل نبود مدل', visionReasonFa(h.vision_reason)],
    ['مسیر اجرای مدل بینایی', h.vision_backend === 'llama_server' ? 'سرور محلی llama.cpp'
      : (h.vision_backend === 'transformers' ? 'درون‌برنامه‌ای (transformers)' : 'Ollama')],
    ['پروانهٔ مدل محلی', (h.vision_local && h.vision_local.licence) || '—'],
    ['نسخه', h.version]
  ];
  $('health').innerHTML = '<table><tbody>' + rows.map(([k, v]) =>
    '<tr><th>' + esc(k) + '</th><td>' + esc(v) + '</td></tr>').join('') + '</tbody></table>' +
    (h.pose_available ? '' : '<details class="tech"><summary>راهنمای فنی فعال‌سازی موتور</summary>' +
      '<div class="hint">' + esc(techHint) + '</div></details>');
  const techHint = 'برای فعال‌سازی موتور نقاط بدن: pip install "mediapipe==0.10.15" ' +
    'یا مسیر فایل مدل .task را در POSTURE_AI_POSE_MODEL بگذار.';
  if (!h.pose_available) {
    document.getElementById('notice').textContent =
      'این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است. موتور نقاط بدن در این محیط فعال نیست: ' +
      (h.pose_reason_fa || 'دلیل آن ثبت نشده است.') +
      ' تا فعال‌شدن آن، هیچ شاخص هندسی ساخته نمی‌شود. راهنمای فنی در جدول وضعیت موتورها آمده است.';
  } else if (!h.vision_available) {
    document.getElementById('notice').textContent =
      'این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است. مدل بینایی محلی در دسترس نیست (' + visionReasonFa(h.vision_reason) + '); تحلیل هندسی به‌تنهایی اجرا می‌شود.';
  }
}).catch(() => { $('health').textContent = 'وضعیت موتورها قابل خواندن نیست.'; });
/* ---------------- ارزیابی سه‌نمایی: شش صفحه ---------------- */
const MV_ORDER = ['front', 'side', 'back'];
const MV_LABEL = { front: 'نمای روبه‌رو', side: 'نمای جانبی', back: 'نمای پشت' };
const MV_GUIDE = {
  front: [
    'کل بدن از سر تا پا داخل کادر باشد؛ فاصلهٔ کافی بالای سر و زیر پاها بماند.',
    'دوربین هم‌سطح سینه یا کمر، در فاصلهٔ حدود دو تا سه متر و کاملاً روبه‌رو.',
    'ایستادن طبیعی؛ پاها به عرض لگن، بازوها آزاد و کمی دور از تنه.',
    'نگاه مستقیم به دوربین؛ شانه‌ها را نچرخانید و خم نکنید.',
    'پس‌زمینهٔ ساده و نور یکنواخت؛ بدون فیلتر، بدون برش و بدون لرزش دوربین.',
    'لباس معمولی کافی است؛ کفش پاشنه‌بلند نپوشید و موها روی گردن نیفتد.'
  ],
  side: [
    'بدن را نود درجه بچرخانید تا نیم‌رخ کامل دیده شود؛ سر همچنان رو به جلو.',
    'کل بدن از سر تا پا در کادر باشد و پاها روی زمین مشخص باشند.',
    'بازوها آزاد و کنار تنه، بدون اینکه جلوی تنه را بپوشانند.',
    'دوربین هم‌سطح کمر و عمود بر بدن؛ بدون کج‌شدن به بالا یا پایین.',
    'پس‌زمینهٔ ساده و نور یکنواخت؛ لباس گشاد جلوی خط بدن را نپوشاند.',
    'همان جایی بایستید که برای نمای روبه‌رو ایستادید.'
  ],
  back: [
    'پشت به دوربین بایستید؛ سر رو به جلو و نگاه افقی.',
    'کل بدن از سر تا پا در کادر باشد؛ پاشنه‌ها دیده شوند.',
    'بازوها آزاد و کمی دور از تنه تا خط کمر و شانه‌ها دیده شود.',
    'موها را کنار بزنید تا گردن و بالای پشت دیده شود.',
    'پس‌زمینهٔ ساده و نور یکنواخت؛ بدون فیلتر و بدون برش.',
    'پاها را جابه‌جا نکنید؛ همان حالت نمای روبه‌رو را حفظ کنید.'
  ]
};

const mv = {
  sessionId: null, step: 1, index: 0,
  views: {}, previews: {}, report: null, html: '', busy: false
};

function mvFarsiDigits(value) {
  return String(value).replace(/[0-9]/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}

function mvNotice(text) {
  $('mvSessionHint').textContent = text;
}

function mvStatus(text, spinning) {
  $('mvStatus').textContent = (spinning ? '⏳ ' : '') + text;
}

function mvRenderGuides() {
  $('mvGuides').innerHTML = MV_ORDER.map((view) => {
    const items = MV_GUIDE[view].map((line) => '<li>' + esc(line) + '</li>').join('');
    return '<div class="guide"><h3>' + esc(MV_LABEL[view]) + '</h3><ul>' + items + '</ul></div>';
  }).join('');
}

function mvShow(step) {
  mv.step = step;
  document.querySelectorAll('#multiPane > section[data-step]').forEach((section) => {
    const own = Number(section.dataset.step);
    const visible = own === step || (own === 2 && step >= 2 && step <= 4);
    section.hidden = !visible;
  });
  document.querySelectorAll('#mvStepper li').forEach((item) => {
    const own = Number(item.dataset.step);
    item.classList.toggle('active', own === step);
    item.classList.toggle('done', own < step);
  });
  if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}

function mvStageChip(stage) {
  const tone = stage.status === 'ok' ? 'good'
    : (stage.status === 'blocked' ? 'bad' : 'warn');
  return '<span class="chip ' + tone + '">' + esc(stage.label_fa) + ': ' + esc(stage.status_fa) + '</span>';
}

function mvLandmarkChip(item) {
  const tone = item.state === 'observed' ? 'good' : (item.state === 'estimated' ? 'warn' : 'bad');
  return '<span class="chip ' + tone + '">' + esc(item.name_fa) + ' — ' + esc(item.state_fa) + '</span>';
}

function mvVisibilityText(value) {
  if (value === null || value === undefined) return '—';
  return mvFarsiDigits(String(Math.round(Number(value) * 100))) + '٪';
}

function mvTechDetails(result) {
  const tech = result.technical || {};
  let html = '<details class="tech"><summary>جزئیات فنی (برای پیگیری خطا)</summary>';
  html += '<div class="hint">این بخش برای عیب‌یابی است و در گزارش خواننده نمی‌آید.</div>';
  if (result.stages && result.stages.length) {
    html += '<table><thead><tr><th>مرحله</th><th>وضعیت</th><th>کد</th></tr></thead><tbody>';
    result.stages.forEach((stage) => {
      const codes = (stage.codes && stage.codes.length) ? stage.codes.join('، ') : '—';
      html += '<tr><td>' + esc(stage.label_fa) + '</td><td>' + esc(stage.status) +
        '</td><td class="hint">' + esc(codes) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
  if (result.landmarks && result.landmarks.length) {
    html += '<table><thead><tr><th>نقطه</th><th>کد</th><th>دید</th><th>وضعیت</th></tr></thead><tbody>';
    result.landmarks.forEach((item) => {
      html += '<tr><td>' + esc(item.name_fa) + '</td><td class="hint">' + esc(item.name) +
        '</td><td>' + esc(mvVisibilityText(item.visibility)) + '</td><td>' + esc(item.state) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
  if (result.technical && result.technical.measurement_reasons) {
    const reasons = Object.keys(result.technical.measurement_reasons);
    if (reasons.length) {
      html += '<div class="hint">دلیل خام شاخص‌های ارزیابی‌نشده:</div><ul>' + reasons.map((id) =>
        '<li class="hint">' + esc(id) + ': ' + esc(result.technical.measurement_reasons[id]) + '</li>').join('') + '</ul>';
    }
  }
  html += '</details>';
  return html;
}

function mvBindCard(result) {
  if (!result) return '';
  const tone = result.state === 'ACCEPTED' ? 'b-good'
    : (result.state === 'NEEDS_RETAKE' ? 'b-bad' : 'b-warn');
  let html = '<div class="view-card"><h3>' + esc(MV_LABEL[result.view]) +
    '<span class="badge ' + tone + '">' + esc(result.state_label_fa) + '</span>' +
    (result.quality_label_fa ? '<span class="hint">کیفیت تصویر: ' + esc(result.quality_label_fa) + '</span>' : '') +
    '</h3>';
  if (result.failure) {
    html += '<div class="fail"><b>تحلیل این نما در مرحلهٔ «' + esc(result.failure.label_fa) + '» متوقف شد.</b><br>' +
      esc(result.failure.reason_fa) + '</div>';
  }
  if (result.messages_fa && result.messages_fa.length) {
    html += '<ul>' + result.messages_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>';
  }
  if (result.warnings_fa && result.warnings_fa.length) {
    html += '<div class="warnbox"><b>هشدار اجرایی:</b><ul>' +
      result.warnings_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul></div>';
  }
  if (result.stages && result.stages.length) {
    html += '<div class="hint">مراحل این تصویر:</div><div class="chips">' +
      result.stages.map(mvStageChip).join('') + '</div>';
  }
  if (result.occlusion && (result.occlusion.estimated_fa.length || result.occlusion.missing_fa.length)) {
    html += '<div class="chips">' +
      result.occlusion.estimated_fa.map((name) => '<span class="chip warn">تخمینی: ' + esc(name) + '</span>').join('') +
      result.occlusion.missing_fa.map((name) => '<span class="chip bad">دیده نشد: ' + esc(name) + '</span>').join('') +
      '</div>';
  }
  if (result.measurements && result.measurements.length) {
    html += '<table><thead><tr><th>شاخص</th><th>مقدار</th><th>توضیح</th></tr></thead><tbody>';
    result.measurements.forEach((item) => {
      const value = item.value === null || item.value === undefined
        ? '—'
        : '<span class="n">' + esc(mvFarsiDigits(String(item.value))) + '</span> ' + esc(item.unit_label_fa);
      const note = item.reason_fa || '—';
      html += '<tr><td>' + esc(item.name_fa) + '</td><td>' + value + '</td><td class="hint">' + esc(note) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
  if (result.vision) {
    const v = result.vision;
    if (!v.requested) {
      html += '<div class="hint">توصیف تصویری برای این نما درخواست نشده بود؛ نتیجه فقط هندسی است.</div>';
    } else if (!v.ran) {
      html += '<div class="warnbox"><b>' + esc(v.status_fa) + '</b>' +
        (v.warnings_fa && v.warnings_fa.length
          ? '<ul>' + v.warnings_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>' : '') +
        '<div class="hint">هیچ جمله‌ای از مدل در این نما استفاده نشد و هیچ ادعایی دربارهٔ اجرای آن ثبت نمی‌شود.</div></div>';
    } else {
      html += '<div class="hint">' + esc(v.status_fa) + ' — منبع: توصیف تصویری (نه اندازه‌گیری)</div>';
      html += '<ul>' + v.observations.map((item) =>
        '<li>' + esc(item.text) +
        (item.evidence ? '<div class="hint">شاهد تصویری: ' + esc(item.evidence) + '</div>' : '') +
        '<div class="chips"><span class="chip">' + esc(item.severity_fa) + '</span>' +
        '<span class="chip">عدم‌قطعیت: ' + esc(item.uncertainty_fa) + '</span>' +
        (item.occlusion ? '<span class="chip warn">پوشیدگی احتمالی: ' + esc(item.occlusion) + '</span>' : '') +
        '</div></li>').join('') + '</ul>';
      if (v.rejected_count) {
        html += '<div class="hint">' + mvFarsiDigits(v.rejected_count) +
          ' مورد از پاسخ مدل پذیرفته نشد (در جزئیات فنی).</div>';
      }
    }
  }
  if (result.limitations_fa && result.limitations_fa.length) {
    html += '<div class="hint">محدودیت‌های این نما:</div><ul class="hint">' +
      result.limitations_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>';
  }
  html += mvTechDetails(result);
  html += '</div>';
  return html;
}

function mvRenderCapture() {
  const view = MV_ORDER[mv.index];
  const result = mv.views[view];
  $('mvCaptureTitle').textContent = mvFarsiDigits(mv.index + 1) + ' از ۳ — ' + MV_LABEL[view];
  $('mvGuideBox').innerHTML = '<b>پیش از عکاسی:</b><ul>' +
    MV_GUIDE[view].map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>';
  $('mvDropTitle').textContent = 'عکس ' + MV_LABEL[view] + ' را اینجا رها کن یا کلیک کن';
  $('mvPreview').innerHTML = mv.previews[view]
    ? '<div class="fig-slot"><img src="' + mv.previews[view] + '" alt="پیش‌نمایش ' + esc(MV_LABEL[view]) + '">' +
      (result && result.overlay_svg && result.state !== 'NEEDS_RETAKE'
        ? '<div class="skel">' + result.overlay_svg + '</div>' : '') + '</div>'
    : '';
  $('mvViewResult').innerHTML = result
    ? mvBindCard(result)
    : '<div class="hint">این نما هنوز بررسی نشده است.</div>';
  $('mvAnalyze').disabled = !mv.previews[view] || mv.busy;
  $('mvRetake').hidden = !result;
  $('mvNext').hidden = !result;
  $('mvNext').textContent = mv.index < MV_ORDER.length - 1
    ? 'نگه‌داشتن و رفتن به ' + MV_LABEL[MV_ORDER[mv.index + 1]]
    : 'نگه‌داشتن و بازبینی کیفیت';
}

function mvReadFile(file) {
  if (!file) return;
  const view = MV_ORDER[mv.index];
  const reader = new FileReader();
  reader.onload = () => {
    mv.previews[view] = String(reader.result);
    delete mv.views[view];
    mvStatus('تصویر آمادهٔ بررسی است.', false);
    mvRenderCapture();
  };
  reader.readAsDataURL(file);
}

async function mvPost(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.message_fa || 'درخواست انجام نشد.');
  return data;
}

async function mvAnalyze() {
  const view = MV_ORDER[mv.index];
  if (!mv.previews[view]) return;
  if (!mv.sessionId) {
    mvStatus('ابتدا ارزیابی را شروع کنید.', false);
    return;
  }
  mv.busy = true;
  mvStatus('در حال بررسی این تصویر…', true);
  mvRenderCapture();
  try {
    const data = await mvPost('/api/multiview/view', {
      session_id: mv.sessionId, view: view, image_base64: mv.previews[view],
      use_vision: !!($('mvUseVision') && $('mvUseVision').checked)
    });
    mv.views[view] = data.view_result;
    // A new capture invalidates the report: showing the previous document next to
    // a fresh picture would describe a session that no longer exists.
    mv.report = null;
    mv.html = '';
    mvStatus(data.view_result.state === 'ACCEPTED'
      ? 'این تصویر پذیرفته شد. می‌توانید ادامه دهید.'
      : 'این تصویر نیاز به اصلاح دارد؛ می‌توانید همان نما را دوباره بگیرید یا نتیجه را ببینید.', false);
  } catch (error) {
    mvStatus(error.message, false);
  } finally {
    mv.busy = false;
    mvRenderCapture();
  }
}

function mvNext() {
  if (mv.index < MV_ORDER.length - 1) {
    mv.index += 1;
    mvShow(2 + mv.index);
    mvRenderCapture();
    return;
  }
  mvReview();
}

async function mvReview() {
  mvShow(5);
  $('mvReview').innerHTML = '<div class="hint">در حال جمع‌بندی وضعیت نماها…</div>';
  try {
    const data = await mvPost('/api/multiview/report', { session_id: mv.sessionId });
    mv.report = data.report;
    mv.html = data.html;
    const cards = MV_ORDER.map((view) => {
      const result = mv.views[view];
      const head = '<div class="view-card"><h3>' + esc(MV_LABEL[view]);
      if (!result) {
        return head + '<span class="badge b-warn">بارگذاری نشده</span></h3>' +
          '<div class="hint">برای این نما تصویری ثبت نشده است. در گزارش هم ارزیابی‌نشده می‌ماند.</div>' +
          '<div class="row"><button data-mv-fix="' + view + '">گرفتن عکس این نما</button></div></div>';
      }
      const tone = result.state === 'ACCEPTED' ? 'b-good'
        : (result.state === 'NEEDS_RETAKE' ? 'b-bad' : 'b-warn');
      const message = (result.messages_fa || [])[0] || 'مشکلی ثبت نشد.';
      const where = result.failure
        ? '<div class="fail">متوقف در مرحلهٔ «' + esc(result.failure.label_fa) + '»</div>'
        : '';
      return head + '<span class="badge ' + tone + '">' + esc(result.state_label_fa) + '</span></h3>' +
        '<div class="hint">' + esc(message) + '</div>' + where +
        '<div class="row"><button data-mv-fix="' + view + '">اصلاح این تصویر</button></div></div>';
    }).join('');
    const coverage = mv.report && mv.report.coverage ? mv.report.coverage : {};
    $('mvReview').innerHTML =
      '<div class="stages"><div class="stage"><b>شاخص‌های ارزیابی‌شده</b><span class="n">' +
      mvFarsiDigits(coverage.evaluated || 0) + '</span></div>' +
      '<div class="stage"><b>شاخص‌های ارزیابی‌نشده</b><span class="n">' +
      mvFarsiDigits(coverage.not_evaluated || 0) + '</span></div>' +
      '<div class="stage"><b>تعارض بین نماها</b><span class="n">' +
      mvFarsiDigits((mv.report.conflicts || []).length) + '</span></div></div>' + cards;
    $('mvReview').querySelectorAll('[data-mv-fix]').forEach((button) => {
      button.addEventListener('click', () => {
        mv.index = MV_ORDER.indexOf(button.dataset.mvFix);
        mvShow(2 + mv.index);
        mvRenderCapture();
      });
    });
  } catch (error) {
    $('mvReview').innerHTML = '<div class="empty">' + esc(error.message) + '</div>';
  }
}

function mvRenderResult() {
  const report = mv.report;
  if (!report) {
    $('mvResult').innerHTML = '<div class="empty">نتیجه‌ای برای نمایش نیست.</div>';
    return;
  }
  const coverage = report.coverage || {};
  const counts = report.counts || {};
  const chips = (report.metrics || []).reduce((acc, item) => {
    const key = item.status_label_fa || 'نامشخص';
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const chipHtml = Object.keys(chips).map((key) =>
    '<div class="stage"><b>' + esc(key) + '</b><span class="n">' +
    mvFarsiDigits(chips[key]) + '</span></div>').join('');
  let html = '<div class="card stack"><h3>کارت خلاصه</h3><p>' + esc(report.summary_fa || '') + '</p>' +
    '<p class="hint"><span class="n">' + mvFarsiDigits(coverage.evaluated || 0) + '</span> شاخص ارزیابی شد و ' +
    '<span class="n">' + mvFarsiDigits(counts.total ? (counts.total - (coverage.evaluated || 0)) : (coverage.not_evaluated || 0)) +
    '</span> شاخص ارزیابی نشد.</p>' +
    '<p class="hint">گزارش کامل، با شاهد هندسی، مشاهدهٔ تصویری و دلیل ارزیابی‌نشدن هر شاخص، در مرحلهٔ بعد و در فایل قابل چاپ آمده است؛ همین متن مبنای دانلود است.</p></div>';
  html += '<div class="stages">' + chipHtml + '</div>';
  const host = $('mvDocument');
  if (host) {
    host.innerHTML = '';
    const docHtml = mvPrintableHtml();
    if (docHtml) {
      const frame = document.createElement('iframe');
      frame.className = 'mv-doc-frame';
      frame.title = 'گزارش ارزیابی';
      frame.srcdoc = docHtml;
      host.appendChild(frame);
    } else {
      host.innerHTML = '<p class="hint">گزارش هنوز آماده نیست؛ دوباره «دیدن نتیجه» را بزنید.</p>';
    }
  }
  if (report.conflicts && report.conflicts.length) {
    html += '<h3>تعارض بین نماها</h3><ul>' +
      report.conflicts.map((item) => '<li>' + esc(item.note_fa) + '</li>').join('') + '</ul>' +
      '<p class="hint">هیچ‌کدام از دو مقدار جایگزین دیگری نشده و میانگینی گرفته نشده است.</p>';
  }
  $('mvResult').innerHTML = html;
}

async function mvBuild() {
  $('mvBuild').disabled = true;
  try {
    if (!mv.report) {
      const data = await mvPost('/api/multiview/report', { session_id: mv.sessionId });
      mv.report = data.report;
      mv.html = data.html;
    }
    mvRenderResult();
    mvShow(6);
  } catch (error) {
    $('mvReview').innerHTML = '<div class="empty">' + esc(error.message) + '</div>';
  } finally {
    $('mvBuild').disabled = false;
  }
}

function mvPrintableHtml() {
  if (!mv.html) return '';
  const doc = new DOMParser().parseFromString(mv.html, 'text/html');
  MV_ORDER.forEach((view) => {
    const figure = doc.querySelector('[data-mv-figure="' + view + '"]');
    const body = figure ? figure.querySelector('.fig-body') : null;
    if (!body) return;
    const preview = mv.previews[view];
    const result = mv.views[view];
    if (!preview) {
      body.textContent = 'تصویری برای این نما ثبت نشد.';
      return;
    }
    body.className = 'fig-body';
    body.innerHTML = '';
    const wrapper = doc.createElement('div');
    wrapper.className = 'fig-skel';
    const image = doc.createElement('img');
    image.src = preview;
    image.alt = 'تصویر ' + MV_LABEL[view];
    wrapper.appendChild(image);
    if (result && result.overlay_svg && result.state !== 'NEEDS_RETAKE') {
      const skeleton = doc.createElement('div');
      skeleton.className = 'skel';
      skeleton.innerHTML = result.overlay_svg;
      wrapper.appendChild(skeleton);
    }
    body.appendChild(wrapper);
    if (result) {
      const note = doc.createElement('div');
      note.className = 'muted';
      note.textContent = result.state_label_fa +
        (result.quality_label_fa ? ' · کیفیت تصویر: ' + result.quality_label_fa : '');
      body.appendChild(note);
    }
  });
  return '<!DOCTYPE html>' + doc.documentElement.outerHTML;
}

function mvPrint() {
  const html = mvPrintableHtml();
  if (!html) {
    $('mvPrintHint').textContent = 'ابتدا نتیجه را بسازید.';
    return;
  }
  const frame = document.createElement('iframe');
  frame.style.cssText = 'position:fixed;left:-9999px;width:820px;height:1160px;border:0';
  document.body.appendChild(frame);
  frame.onload = () => setTimeout(() => {
    try {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } finally {
      setTimeout(() => frame.remove(), 4000);
    }
  }, 80);
  frame.srcdoc = html;
}

function mvDownload() {
  const html = mvPrintableHtml();
  if (!html) {
    $('mvPrintHint').textContent = 'ابتدا نتیجه را بسازید.';
    return;
  }
  const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'posture-multiview-report.html';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}

async function mvStart() {
  mv.sessionId = null;
  mv.index = 0;
  mv.views = {};
  mv.previews = {};
  mv.report = null;
  mv.html = '';
  $('mvStart').disabled = true;
  mvNotice('در حال آماده‌سازی ارزیابی…');
  try {
    const data = await mvPost('/api/multiview/session');
    mv.sessionId = data.session_id;
    mvNotice('ارزیابی شروع شد. تصویرها فقط در حافظهٔ همین جلسه می‌مانند و روی سرور ذخیره نمی‌شوند.');
    mvShow(2);
    mvRenderCapture();
  } catch (error) {
    mvNotice(error.message);
  } finally {
    $('mvStart').disabled = false;
  }
}

function mvReset() {
  mv.sessionId = null;
  mv.index = 0;
  mv.views = {};
  mv.previews = {};
  mv.report = null;
  mv.html = '';
  $('mvResult').innerHTML = '';
  $('mvDocument').innerHTML = '';
  $('mvReview').innerHTML = '';
  $('mvStatus').textContent = '';
  mvNotice('برای شروع، دکمهٔ بالا را بزنید.');
  mvShow(1);
}

// ---------------------------------------------------------------------------
// مسیر واحد: عکس‌ها ← پرونده ← برنامه
// ---------------------------------------------------------------------------
const ONE = { setId: null, caps: { total: 12, per: 4 }, photos: [], summary: null, dossier: null, program: null, week: 1, person: null };

const ONE_VIEW_FA = { front: 'روبه‌رو', side: 'جانبی', back: 'پشت', unknown: 'نامشخص' };
const ONE_STATE_FA = {
  queued: 'در صف', analyzing: 'در حال تحلیل', accepted: 'پذیرفته شد', needs_retake: 'نیاز به عکس دوباره',
  failed: 'تحلیل نشد', duplicate: 'تکراری', unassigned: 'نما انتخاب نشده'
};
// فرم فقط همان چیزی را نشان می‌دهد که سیاست موتور می‌پذیرد؛ فهرست دستی ندارد.
const LAB_OPTIONS = __LAB_OPTIONS__;
const ONE_RED_FLAGS = LAB_OPTIONS.red_flags.map((item) => [
  item.value, item.label_fa + (item.hint_fa ? ' — ' + item.hint_fa : '')
]);
const ONE_UNIT_FA = { degrees: 'درجه', ratio: 'نسبت', percent: 'درصد', cm: 'سانتی‌متر', mm: 'میلی‌متر', px: 'پیکسل' };
const ONE_REPORTED = LAB_OPTIONS.reported.map((item) => [item.value, item.label_fa]);
const ONE_PRIORITY = (LAB_OPTIONS.priority_muscles || []).map((item) => [item.value, item.label_fa]);
const ONE_PAIN = (LAB_OPTIONS.pain_areas || []).map((item) => [item.value, item.label_fa]);
const ONE_MAX_PRIORITY = LAB_OPTIONS.max_priority_muscles || 2;

function oneFillSelect(id, options, selected) {
  const select = $(id);
  if (!select) return;
  select.innerHTML = options.map((item) => {
    const value = typeof item === 'object' ? item.value : item;
    const label = typeof item === 'object' ? item.label_fa : oneFarsi(item);
    const active = String(value) === String(selected) ? ' selected' : '';
    return '<option value="' + esc(String(value)) + '"' + active + '>' + esc(String(label)) + '</option>';
  }).join('');
}

function oneFillForm() {
  const defaults = LAB_OPTIONS.defaults || {};
  oneFillSelect('oneGoal', LAB_OPTIONS.goals, defaults.goal);
  oneFillSelect('oneExperience', LAB_OPTIONS.experience, defaults.experience);
  oneFillSelect('oneEquipment', LAB_OPTIONS.equipment, defaults.equipment);
  oneFillSelect('oneAgeBand', LAB_OPTIONS.age_bands, defaults.age_band);
  oneFillSelect('oneDays', LAB_OPTIONS.days_per_week, defaults.days_per_week);
  oneFillSelect('oneMinutes', LAB_OPTIONS.session_minutes, defaults.session_minutes);
}

function oneShow(step) {
  document.querySelectorAll('#onePane > section[data-step]').forEach((section) => {
    section.hidden = Number(section.dataset.step) !== step;
  });
  document.querySelectorAll('#oneStepper li').forEach((item) => {
    const value = Number(item.dataset.step);
    item.classList.toggle('active', value === step);
    item.classList.toggle('done', value < step);
  });
  if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}

function oneStatus(text, spinning) {
  $('oneStatus').textContent = text || '';
  $('oneStatus').style.color = spinning ? 'var(--accent)' : 'var(--muted)';
}

function oneFarsi(value) {
  return String(value).replace(/\d/g, (digit) => '۰۱۲۳۴۵۶۷۸۹'[Number(digit)]);
}

async function onePost(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.message_fa || data.error || 'درخواست انجام نشد.');
  return data;
}

async function oneEnsureSet() {
  if (ONE.setId) return ONE.setId;
  const session = await onePost('/api/capture/set', {});
  ONE.setId = session.set_id;
  ONE.caps = { total: session.caps.soft_cap_total, per: session.caps.soft_cap_per_view };
  $('oneCapTotal').textContent = oneFarsi(ONE.caps.total);
  $('oneCapView').textContent = oneFarsi(ONE.caps.per);
  return ONE.setId;
}

function oneRenderList() {
  $('oneListEmpty').hidden = ONE.photos.length > 0;
  $('oneAnalyze').disabled = ONE.photos.length === 0;
  $('oneList').innerHTML = ONE.photos.map((photo, index) => {
    const options = ['', 'front', 'side', 'back'].map((view) =>
      '<option value="' + view + '"' + ((photo.capture.view || '') === view ? ' selected' : '') + '>' +
      (view ? ONE_VIEW_FA[view] : 'خودکار') + '</option>'
    ).join('');
    return '<div class="one-photo" data-id="' + esc(photo.capture.capture_id) + '">' +
      '<img alt="" src="' + photo.dataUrl + '">' +
      '<div class="meta"><strong>عکس ' + oneFarsi(index + 1) + '</strong>' +
      '<span class="hint">' + esc(photo.capture.file_name || '') + ' · ' +
      esc(ONE_STATE_FA[photo.capture.state] || photo.capture.state) +
      (photo.capture.duplicate_of ? ' (تکراری)' : '') + '</span></div>' +
      '<select class="one-view" data-pick="' + esc(photo.capture.capture_id) + '">' + options + '</select>' +
      '<button data-drop="' + esc(photo.capture.capture_id) + '">حذف</button></div>';
  }).join('');
  $('oneList').querySelectorAll('[data-pick]').forEach((select) => {
    select.addEventListener('change', () => oneSetView(select.dataset.pick, select.value));
  });
  $('oneList').querySelectorAll('[data-drop]').forEach((button) => {
    button.addEventListener('click', () => oneRemove(button.dataset.drop));
  });
}

async function oneAddFile(file) {
  if (!file) return;
  const dataUrl = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('این فایل خوانده نشد.'));
    reader.readAsDataURL(file);
  });
  try {
    await oneEnsureSet();
    const data = await onePost('/api/capture/add', { set_id: ONE.setId, image_base64: dataUrl });
    ONE.photos.push({ dataUrl, capture: { ...data.capture, file_name: file.name } });
    oneStatus(data.warnings_fa && data.warnings_fa.length ? data.warnings_fa[0] : 'عکس اضافه شد.', false);
  } catch (error) {
    oneStatus(error.message, false);
  }
  oneRenderList();
}

async function oneSetView(captureId, view) {
  if (!ONE.setId) return;
  try {
    const data = await onePost('/api/capture/view', { set_id: ONE.setId, capture_id: captureId, view: view });
    const photo = ONE.photos.find((item) => item.capture.capture_id === captureId);
    if (photo) photo.capture = { ...photo.capture, ...data.capture };
    oneStatus('نما دستی ثبت شد؛ این عکس در تحلیل بعدی دوباره بررسی می‌شود.', false);
  } catch (error) {
    oneStatus(error.message, false);
  }
}

async function oneRemove(captureId) {
  if (!ONE.setId) return;
  try {
    await onePost('/api/capture/remove', { set_id: ONE.setId, capture_id: captureId });
    ONE.photos = ONE.photos.filter((item) => item.capture.capture_id !== captureId);
    oneStatus('عکس حذف شد.', false);
  } catch (error) {
    oneStatus(error.message, false);
  }
  oneRenderList();
}

async function oneAnalyze() {
  if (!ONE.photos.length) return;
  $('oneAnalyze').disabled = true;
  oneStatus('تحلیل عکس‌ها…', true);
  oneShow(2);
  $('oneResults').innerHTML = '<div class="empty">در حال تحلیل هر عکس…</div>';
  try {
    const data = await onePost('/api/capture/analyze', { set_id: ONE.setId });
    ONE.summary = data.summary;
    oneRenderSummary();
    oneStatus('تحلیل تمام شد.', false);
  } catch (error) {
    $('oneResults').innerHTML = '<div class="empty">' + esc(error.message) + '</div>';
    oneStatus(error.message, false);
  }
  $('oneAnalyze').disabled = false;
}

function oneRenderSummary() {
  const summary = ONE.summary || { captures: [], views_ready: [], views_missing: [] };
  const rows = summary.captures.map((row) => {
    const badgeClass = row.state === 'accepted' ? 'b-good' : (row.state === 'duplicate' ? '' : 'b-warn');
    const messages = (row.messages_fa || []).map((text) => '<div class="hint">' + esc(text) + '</div>').join('');
    return '<div class="one-row"><span>' + esc(ONE_VIEW_FA[row.view] || row.view) + '</span><div>' +
      '<span class="badge ' + badgeClass + '">' + esc(ONE_STATE_FA[row.state] || row.state) + '</span>' +
      (row.is_representative ? ' <span class="badge b-good">نماینده</span>' : '') +
      (row.quality_status ? ' <span class="hint">کیفیت: ' + esc(row.quality_status) + '</span>' : '') + messages +
      '</div><span class="hint">' + esc(row.capture_id) + '</span></div>';
  }).join('');
  const perView = summary.counts && summary.counts.per_view ? summary.counts.per_view : {};
  const tally = Object.keys(perView).map((view) => ONE_VIEW_FA[view] + ': ' + oneFarsi(perView[view])).join(' · ');
  $('oneResults').innerHTML = (rows || '<div class="empty">هیچ عکسی تحلیل نشد.</div>') +
    '<div class="hint" style="margin-top:10px">' + (tally || '') + '</div>';
  const missing = (summary.views_missing || []).map((view) => ONE_VIEW_FA[view] || view).join('، ');
  $('oneMissing').textContent = missing
    ? 'نماهای بی‌عکس: ' + missing + ' — می‌توانی عکس بیشتری اضافه کنی یا با همین عکس‌ها ادامه بدهی.'
    : 'برای هر سه نما عکس پذیرفته‌شده هست.';
  $('oneToDossier').disabled = !(summary.counts && summary.counts.accepted > 0);
  ONE.photos.forEach((photo) => {
    const row = summary.captures.find((item) => item.capture_id === photo.capture.capture_id);
    if (row) photo.capture = { ...photo.capture, ...row };
  });
}

function oneChecks(containerId, items, name) {
  $(containerId).innerHTML = items.map(([value, label]) =>
    '<label><input type="checkbox" name="' + name + '" value="' + value + '"> ' + label + '</label>'
  ).join('');
}

function oneChecked(name) {
  return Array.from(document.querySelectorAll('input[name="' + name + '"]:checked')).map((input) => input.value);
}

async function oneBuildDossier() {
  $('oneBuildStatus').textContent = 'در حال ساخت پرونده…';
  $('oneBuild').disabled = true;
  const height = $('oneHeight').value ? Number($('oneHeight').value) : null;
  const weight = $('oneWeight').value ? Number($('oneWeight').value) : null;
  try {
    const data = await onePost('/api/dossier', {
      set_id: ONE.setId,
      person: {
        person_key: $('onePersonKey').value.trim() || 'p_01',
        name: $('oneName').value.trim(),
        age_band: $('oneAgeBand').value,
        height_cm: height,
        weight_kg: weight
      },
      goals: {
        goal: $('oneGoal').value,
        experience: $('oneExperience').value,
        days_per_week: Number($('oneDays').value),
        session_minutes: Number($('oneMinutes').value),
        equipment: $('oneEquipment').value,
        include_posture_emphasis: true
      },
      safety: { red_flags: oneChecked('oneRedFlag') },
      context: {
        lab_reported: oneChecked('oneReported'),
        priority_muscles: oneChecked('onePriorityPick'),
        pain_areas: oneChecked('onePainPick')
      }
    });
    ONE.dossier = data;
    oneRenderDossier();
    $('oneBuildStatus').textContent = 'پرونده ساخته و ذخیره شد.';
    $('oneProgram').disabled = false;
  } catch (error) {
    $('oneBuildStatus').textContent = error.message;
  }
  $('oneBuild').disabled = false;
}

function oneRenderDossier() {
  const data = ONE.dossier || {};
  const metrics = (data.metrics || []).map((row) => {
    const value = row.status === 'valid' && row.value !== null && row.value !== undefined
      ? oneFarsi(Number(row.value).toFixed(1)) + ' ' + (ONE_UNIT_FA[row.unit] || row.unit || '')
      : 'ارزیابی نشد';
    return '<div class="one-row"><span>' + esc(row.id || row.measurement_id || '') + '</span><div>' + esc(row.name_fa || '') +
      (row.status === 'valid' ? '' : '<div class="hint">' + esc(row.reason_fa || 'داده‌ای برای این شاخص نبود.') + '</div>') +
      '</div><span>' + value + '</span></div>';
  }).join('');
  const dispersion = (data.dispersion_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('');
  const notes = (data.notes_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('');
  const referral = (data.referral_fa || []).map((line) => '<div class="hint" style="color:#f8d17a">' + esc(line) + '</div>').join('');
  $('oneDossier').innerHTML = '<h2 style="font-size:16px">شاخص‌های پرونده</h2>' +
    (metrics || '<div class="empty">شاخص پاسچری ثبت نشد؛ برنامهٔ عمومی ساخته می‌شود.</div>') +
    dispersion + notes + referral +
    '<div class="hint">شناسهٔ پرونده: <code>' + esc(data.dossier_id || '') + '</code> · اثر انگشت محتوا: <code>' +
    esc((data.content_sha256 || '').slice(0, 16)) + '…</code></div>';
}

async function oneLoadSaved() {
  $('oneSavedStatus').textContent = 'در حال خواندن…';
  try {
    const response = await fetch('/api/dossier?limit=12');
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'فهرست خوانده نشد.');
    oneRenderSaved(data);
    $('oneSavedStatus').textContent = data.total
      ? oneFarsi(data.total) + ' پرونده در حافظه'
      : 'هنوز پرونده‌ای ذخیره نشده است.';
  } catch (error) {
    $('oneSavedStatus').textContent = error.message;
  }
}

function oneWhen(value) {
  const text = String(value || '');
  if (!text) return '';
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return text;
  return oneFarsi(date.toLocaleDateString('fa-IR')) + ' ' + oneFarsi(date.toLocaleTimeString('fa-IR', { hour: '2-digit', minute: '2-digit' }));
}

function oneRenderSaved(data) {
  const rows = (data.dossiers || []).map((row) =>
    '<div class="one-photo" data-saved="' + esc(row.dossier_id) + '">' +
      '<div class="meta"><strong>' + oneWhen(row.updated_at) + '</strong>' +
      '<span class="hint">' + esc(row.dossier_id) + ' · ' + oneFarsi(row.captures) + ' عکس · ' +
      oneFarsi(row.programs) + ' برنامه</span></div>' +
      '<button data-open="' + esc(row.dossier_id) + '">باز کردن</button>' +
      '<button data-program="' + esc(row.dossier_id) + '">برنامه</button>' +
      '<button data-remove="' + esc(row.dossier_id) + '">حذف</button></div>'
  ).join('');
  $('oneSaved').innerHTML = rows || '<div class="hint">هنوز پرونده‌ای ذخیره نشده است.</div>';
  $('oneSaved').dataset.loaded = '1';
  $('oneSaved').querySelectorAll('[data-open]').forEach((button) => {
    button.addEventListener('click', () => oneOpenSaved(button.dataset.open));
  });
  $('oneSaved').querySelectorAll('[data-program]').forEach((button) => {
    button.addEventListener('click', () => oneOpenSaved(button.dataset.program, true));
  });
  $('oneSaved').querySelectorAll('[data-remove]').forEach((button) => {
    button.addEventListener('click', () => oneDeleteSaved(button.dataset.remove));
  });
}

function onePersonGoals(person) {
  const goals = (person.profile && person.profile.goals) || [];
  return goals.map((row) => row.goal);
}

function oneRenderPerson(person) {
  const profile = person.profile || {};
  const goals = profile.goals || [];
  const programs = person.programs || [];
  const decisions = person.decisions || [];
  const labels = LAB_OPTIONS.goals.reduce((acc, item) => {
    acc[item.value] = item.label_fa; return acc;
  }, {});
  $('onePerson').innerHTML =
    '<div class="hint">هویت: ' + esc((profile.fingerprint || '').slice(0, 12)) +
    ' · قد/وزن: ' + esc([profile.height_cm, profile.weight_kg].filter(Boolean).join(' / ') || '—') +
    ' · تجهیزات: ' + esc(profile.equipment || '—') +
    ' · سطح: ' + esc(profile.experience || '—') + '</div>' +
    (goals.length
      ? '<div class="hint">تاریخ هدف‌ها: ' + goals.map((row) =>
          esc(labels[row.goal] || row.goal) + ' (' + esc(oneWhen(row.delivered_at)) + ')').join(' ← ') + '</div>'
      : '<div class="hint">هنوز هدفی برای این شخص ثبت نشده است.</div>') +
    (programs.length
      ? '<table class="program-html"><thead><tr><th>برنامه</th><th>هدف</th><th>وضعیت</th><th>ست هفتگی</th><th>زمان</th></tr></thead><tbody>' +
        programs.map((row) =>
          '<tr><td>' + esc(row.program_id) + '</td><td>' + esc(labels[row.goal] || row.goal) +
          '</td><td>' + esc(row.status) + '</td><td>' + esc(oneFarsi(row.weekly_sets)) +
          '</td><td>' + esc(oneWhen(row.created_at)) + '</td></tr>').join('') +
        '</tbody></table>'
      : '<div class="hint">برنامه‌ای ذخیره نشده است.</div>') +
    (person.latest_feedback
      ? '<div class="hint">آخرین بازخورد: ' + esc(person.latest_feedback.label_fa || person.latest_feedback.felt) +
        (person.latest_feedback.note_fa ? ' — «' + esc(person.latest_feedback.note_fa) + '»' : '') +
        ' (' + esc(oneWhen(person.latest_feedback.occurred_at)) + ')</div>'
      : '') +
    (decisions.length
      ? '<div class="hint">آخرین تصمیم: ' + esc(oneWhen(decisions[0].created_at)) + ' — هدف ' +
        esc(labels[decisions[0].goal] || decisions[0].goal) + '، مسیر ' + esc(decisions[0].strategy) + '</div>'
      : '');
}

async function oneSendFeedback(felt) {
  if (!ONE.program) return;
  const key = (ONE.program.coach && ONE.program.coach.person_key) ||
    ($('onePersonKey').value || '').trim();
  if (!key) { $('oneFeedbackStatus').textContent = 'کد شخص لازم است.'; return; }
  const note = ($('oneFeedbackNote') && $('oneFeedbackNote').value) || '';
  $('oneFeedbackStatus').textContent = 'در حال ثبت…';
  try {
    const response = await fetch('/api/coach/' + encodeURIComponent(key) + '/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        felt: felt,
        note_fa: note,
        program_id: ONE.program.program_id,
        week_index: ONE.week || 1
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'ثبت نشد.');
    $('oneFeedbackNote').value = '';
    $('oneFeedbackStatus').textContent = 'ثبت شد — برنامهٔ بعد از همین بازخورد ساخته می‌شود.';
    if ($('onePersonBox').open) oneLoadPerson();
  } catch (error) {
    $('oneFeedbackStatus').textContent = error.message;
  }
}

async function oneLoadPerson() {
  const key = ($('oneLookupKey').value || '').trim() || ($('onePersonKey').value || '').trim();
  if (!key) { $('onePersonStatus').textContent = 'کد شخص لازم است.'; return; }
  $('onePersonStatus').textContent = 'در حال خواندن پروندهٔ شخص…';
  try {
    const response = await fetch('/api/coach/' + encodeURIComponent(key));
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'پرونده خوانده نشد.');
    ONE.person = data;
    oneRenderPerson(data);
    $('onePersonStatus').textContent = (data.programs || []).length + ' برنامه و ' +
      (data.decisions || []).length + ' تصمیم در حافظه است.';
  } catch (error) {
    $('onePerson').innerHTML = '';
    $('onePersonStatus').textContent = error.message;
  }
}

async function oneForgetPerson() {
  const key = ($('oneLookupKey').value || '').trim() || ($('onePersonKey').value || '').trim();
  if (!key) { $('onePersonStatus').textContent = 'کد شخص لازم است.'; return; }
  $('onePersonStatus').textContent = 'در حال حذف کامل پروندهٔ شخص…';
  try {
    const response = await fetch('/api/coach/' + encodeURIComponent(key), { method: 'DELETE' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'حذف انجام نشد.');
    $('onePerson').innerHTML = '';
    $('onePersonStatus').textContent = 'حذف شد: ' + (data.dossiers || 0) + ' پرونده، ' +
      (data.programs || 0) + ' برنامه و ' + (data.decisions || 0) + ' تصمیم.';
    if (ONE.dossier && ONE.dossier.dossier_id) { ONE.dossier = null; ONE.program = null; }
    $('oneSaved').dataset.loaded = '';
  } catch (error) {
    $('onePersonStatus').textContent = error.message;
  }
}

async function oneOpenSaved(dossierId, showProgram) {
  if (!dossierId) return;
  $('oneSavedStatus').textContent = 'در حال باز کردن پرونده…';
  try {
    const response = await fetch('/api/dossier/' + encodeURIComponent(dossierId));
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'پرونده خوانده نشد.');
    const posture = (data.dossier && data.dossier.posture) || {};
    ONE.dossier = {
      dossier_id: data.dossier_id,
      content_sha256: data.content_sha256,
      metrics: posture.metrics || [],
      dispersion_fa: posture.dispersion_fa || [],
      notes_fa: data.notes_fa || [],
      referral_fa: data.referral_fa || [],
      programs: data.programs || []
    };
    oneRenderDossier();
    $('oneLoadedHint').textContent = 'این پرونده از حافظه خوانده شد؛ برنامه از همین پرونده ساخته می‌شود.';
    $('oneProgram').disabled = false;
    $('oneSavedStatus').textContent = 'پرونده باز شد.';
    if (showProgram) {
      oneShow(4);
      await oneLoadStoredProgram(dossierId);
      return;
    }
    oneShow(3);
  } catch (error) {
    $('oneSavedStatus').textContent = error.message;
  }
}

async function oneLoadStoredProgram(dossierId) {
  $('oneProgramStatus').textContent = 'در حال خواندن برنامهٔ ذخیره‌شده…';
  try {
    const response = await fetch('/api/dossier/' + encodeURIComponent(dossierId) + '/program');
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'برنامه خوانده نشد.');
    oneShowProgram(data, data.stored ? 'برنامهٔ همین پرونده (بدون نوشتن دوباره نمایش داده شد)' : 'برنامه از پرونده ساخته شد');
  } catch (error) {
    $('oneProgramStatus').textContent = error.message;
  }
}

async function oneDeleteSaved(dossierId) {
  if (!dossierId) return;
  try {
    const response = await fetch('/api/dossier/' + encodeURIComponent(dossierId), { method: 'DELETE' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'حذف انجام نشد.');
    if (ONE.dossier && ONE.dossier.dossier_id === dossierId) {
      ONE.dossier = null;
      $('oneProgram').disabled = true;
      $('oneDossier').innerHTML = '';
      $('oneLoadedHint').textContent = '';
    }
    $('oneSavedStatus').textContent = data.deleted ? 'پرونده حذف شد.' : 'این پرونده پیدا نشد.';
    await oneLoadSaved();
  } catch (error) {
    $('oneSavedStatus').textContent = error.message;
  }
}

function oneWeeksValue() {
  const select = $('oneWeeks');
  return select ? Number(select.value) || 1 : 1;
}

function oneRenderCycle(cycle) {
  const row = $('oneCycleRow');
  if (!row) return;
  const weeks = (cycle && cycle.weeks) || [];
  if (weeks.length < 2) {
    row.hidden = true;
    row.innerHTML = '';
    return;
  }
  row.hidden = false;
  const active = (ONE.week || weeks[0].index);
  row.innerHTML =
    '<span class="hint">چرخهٔ ' + esc(oneFarsi(weeks.length)) + ' هفته‌ای — ' + esc(cycle.cycle_id) + ':</span>' +
    weeks.map((week) =>
      '<button data-week="' + esc(String(week.index)) + '"' + (week.index === active ? ' class="primary"' : '') +
      ' title="' + esc(week.note_fa || '') + '">' + esc(week.label_fa) +
      ' · ' + esc(oneFarsi(week.total_weekly_sets)) + ' ست</button>'
    ).join('');
  row.querySelectorAll('[data-week]').forEach((button) => {
    button.addEventListener('click', () => {
      ONE.week = Number(button.dataset.week);
      oneRenderCycle(cycle);
      oneShowProgram(ONE.program, '', ONE.week);
    });
  });
}

function oneCurrentWeek() {
  const cycle = ONE.program && ONE.program.cycle;
  if (!cycle || !cycle.weeks || cycle.weeks.length < 2) return null;
  const index = ONE.week || cycle.weeks[0].index;
  return cycle.weeks.find((week) => week.index === index) || cycle.weeks[0];
}

function oneShowProgram(data, note, weekIndex) {
  ONE.program = data;
  if (weekIndex) ONE.week = weekIndex;
  else if (!ONE.week) ONE.week = 1;
  const cycleWeek = oneCurrentWeek();
  if (cycleWeek) {
    const body = cycleWeek.status === 'withheld_for_safety'
      ? '<div class="notice">' + esc(data.status_label_fa) + '</div>'
      : '<div class="hint">' + esc(cycleWeek.label_fa) + (cycleWeek.is_deload ? ' — هفتهٔ سبک' : '') + '</div>' +
        '<div class="program-html">' + cycleWeek.html + '</div>';
    $('oneProgramBox').innerHTML = body;
    $('oneProgramStatus').textContent = (note ? note + ' · ' : '') + esc('شناسهٔ برنامه: ' + cycleWeek.program_id);
    $('oneDownloadMd').hidden = false;
    $('oneDownloadHtml').hidden = false;
    $('onePrint').hidden = false;
    $('oneFeedbackRow').hidden = data.status === 'withheld_for_safety';
    oneRenderCycle(data.cycle);
    oneRenderCoach(data.coach);
    return;
  }
  const body = data.status === 'withheld_for_safety'
    ? '<div class="notice">' + esc(data.status_label_fa) + '</div>' +
      (data.withheld_reason_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('') +
      (data.withheld_actions_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('')
    : '<div class="program-html">' + data.html + '</div>';
  $('oneProgramBox').innerHTML = body;
  $('oneProgramStatus').textContent = (note ? note + ' · ' : '') + 'شناسهٔ برنامه: ' + data.program_id;
  $('oneDownloadMd').hidden = false;
  $('oneDownloadHtml').hidden = false;
  $('onePrint').hidden = data.status === 'withheld_for_safety';
  $('oneFeedbackRow').hidden = data.status === 'withheld_for_safety';
  oneRenderCycle(data.cycle);
  oneRenderCoach(data.coach);
}

function oneRenderCoach(coach) {
  if (!coach) {
    $('oneGoalRow').hidden = true;
    $('oneExplanation').innerHTML = '';
    return;
  }
  const labels = coach.goal_labels_fa || {};
  const goals = ['health', 'corrective', 'general_fitness', 'fat_loss', 'hypertrophy', 'strength'];
  $('oneGoalRow').hidden = false;
  $('oneGoalRow').innerHTML =
    '<span class="hint">هدف همین شخص را عوض کن — پرونده، سابقه و ایمنی نمی‌عوض شود:</span>' +
    goals.map((key) => {
      const active = key === coach.goal;
      return '<button data-goal="' + esc(key) + '"' + (active ? ' class="primary"' : '') + '>' +
        esc(labels[key] || key) + '</button>';
    }).join('');
  $('oneGoalRow').querySelectorAll('[data-goal]').forEach((button) => {
    button.addEventListener('click', () => oneSwitchGoal(button.dataset.goal));
  });
  const safety = coach.safety || {};
  const check = coach.validation || {};
  const continuity = coach.continuity || {};
  const explanation = coach.explanation_markdown || '';
  $('oneExplanation').innerHTML =
    '<div class="hint">' + esc(coach.identity || '') + ' · مسیر: ' + esc(coach.strategy_label_fa || coach.strategy) +
    ' · هویت پرونده: ' + esc((coach.profile_fingerprint || '').slice(0, 10)) + '</div>' +
    (safety.veto ? '<div class="notice">' + esc(safety.label_fa || '') + '</div>' : '') +
    '<details><summary>چرا این برنامه؟ (دلیل و شاهد)</summary><pre class="why">' + esc(explanation) + '</pre></details>' +
    (check.warnings || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('') +
    (continuity.warnings_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('');
}

async function oneSwitchGoal(goal) {
  if (!ONE.dossier) return;
  $('oneProgramStatus').textContent = 'در حال عوض کردن هدف…';
  $('oneProgram').disabled = true;
  try {
    const data = await onePost(
      '/api/dossier/' + encodeURIComponent(ONE.dossier.dossier_id) + '/program',
      { goal: goal, weeks: ONE.program && ONE.program.cycle && ONE.program.cycle.weeks.length > 1
        ? ONE.program.cycle.weeks.length
        : oneWeeksValue() }
    );
    oneShowProgram(data, 'هدف عوض شد؛ پرونده و سابقهٔ همان شخص حفظ شد');
  } catch (error) {
    $('oneProgramStatus').textContent = error.message;
  }
  $('oneProgram').disabled = false;
}

async function oneBuildProgram() {
  if (!ONE.dossier) return;
  $('oneProgramStatus').textContent = 'در حال ساخت برنامه…';
  $('oneProgram').disabled = true;
  try {
    const data = await onePost(
      '/api/dossier/' + encodeURIComponent(ONE.dossier.dossier_id) + '/program',
      { weeks: oneWeeksValue() }
    );
    oneShowProgram(data, 'برنامهٔ تازه ساخته و ذخیره شد');
    if ($('onePersonBox').open) oneLoadPerson();
  } catch (error) {
    $('oneProgramStatus').textContent = error.message;
  }
  $('oneProgram').disabled = false;
}

function oneDownload(name, text, type) {
  const blob = new Blob([text], { type: type });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 4000);
}

function oneReset() {
  ONE.setId = null; ONE.photos = []; ONE.summary = null; ONE.dossier = null; ONE.program = null; ONE.week = 1;
  $('oneList').innerHTML = '';
  $('oneResults').innerHTML = '';
  $('oneDossier').innerHTML = '';
  $('oneProgramBox').innerHTML = '';
  if ($('oneExplanation')) $('oneExplanation').innerHTML = '';
  if ($('oneGoalRow')) { $('oneGoalRow').hidden = true; $('oneGoalRow').innerHTML = ''; }
  $('oneMissing').textContent = '';
  $('oneBuildStatus').textContent = '';
  $('oneProgramStatus').textContent = '';
  $('oneDownloadMd').hidden = true;
  $('oneDownloadHtml').hidden = true;
  $('onePrint').hidden = true;
  $('oneProgram').disabled = true;
  oneStatus('', false);
  oneRenderList();
  oneShow(1);
}

document.querySelectorAll('.mode').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.mode').forEach((other) => other.classList.remove('active'));
    button.classList.add('active');
    const mode = button.dataset.mode;
    $('onePane').hidden = mode !== 'one';
    $('multiPane').hidden = mode !== 'multi';
    $('singlePane').hidden = mode !== 'single';
    $('singlePane').classList.toggle('mv-off', mode !== 'single');
    $('historyCard').classList.toggle('mv-off', mode !== 'single');
  });
});

oneFillForm();
oneChecks('oneRedFlags', ONE_RED_FLAGS, 'oneRedFlag');
oneChecks('oneReported', ONE_REPORTED, 'oneReported');
oneChecks('onePriority', ONE_PRIORITY, 'onePriorityPick');
oneChecks('onePain', ONE_PAIN, 'onePainPick');
// The form enforces its own limit before the server has to: two muscles.
document.querySelectorAll('input[name="onePriorityPick"]').forEach((input) => {
  input.addEventListener('change', () => {
    const picked = document.querySelectorAll('input[name="onePriorityPick"]:checked');
    if (picked.length > ONE_MAX_PRIORITY) {
      input.checked = false;
      $('oneBuildStatus').textContent = 'حداکثر ' + oneFarsi(ONE_MAX_PRIORITY) + ' اولویت عضلانی می‌توان انتخاب کرد.';
    }
  });
});
oneShow(1);
$('oneDrop').addEventListener('click', (event) => { if (event.target !== $('oneFile')) $('oneFile').click(); });
$('oneDrop').addEventListener('dragover', (event) => { event.preventDefault(); $('oneDrop').classList.add('hot'); });
$('oneDrop').addEventListener('dragleave', () => $('oneDrop').classList.remove('hot'));
$('oneDrop').addEventListener('drop', async (event) => {
  event.preventDefault();
  $('oneDrop').classList.remove('hot');
  for (const file of Array.from(event.dataTransfer.files || [])) await oneAddFile(file);
});
$('oneFile').addEventListener('change', async (event) => {
  for (const file of Array.from(event.target.files || [])) await oneAddFile(file);
  event.target.value = '';
});
$('oneSavedRefresh').addEventListener('click', oneLoadSaved);
$('oneSavedBox').addEventListener('toggle', () => {
  if ($('oneSavedBox').open && !$('oneSaved').dataset.loaded) oneLoadSaved();
});
$('oneAnalyze').addEventListener('click', oneAnalyze);
$('oneClear').addEventListener('click', oneReset);
$('oneBackTo1').addEventListener('click', () => oneShow(1));
$('oneToDossier').addEventListener('click', () => oneShow(3));
$('oneBuild').addEventListener('click', oneBuildDossier);
$('oneProgram').addEventListener('click', oneBuildProgram);
$('onePersonLoad').addEventListener('click', oneLoadPerson);
document.querySelectorAll('#oneFeedbackRow [data-felt]').forEach((button) => {
  button.addEventListener('click', () => oneSendFeedback(button.dataset.felt));
});
$('onePersonForget').addEventListener('click', oneForgetPerson);
$('oneRestart').addEventListener('click', oneReset);
$('oneDownloadMd').addEventListener('click', () => {
  if (ONE.program) {
    const cycle = ONE.program.cycle;
    const markdown = cycle && cycle.weeks.length > 1
      ? cycle.weeks.map((week) => week.markdown).join('\n\n---\n\n')
      : ONE.program.markdown;
    oneDownload('program-' + (cycle ? cycle.cycle_id : ONE.program.program_id) + '.md', markdown, 'text/markdown;charset=utf-8');
  }
});
$('oneDownloadHtml').addEventListener('click', () => {
  if (ONE.program) {
    const cycle = ONE.program.cycle;
    const htmlBody = cycle && cycle.weeks.length > 1
      ? cycle.weeks.map((week) => '<section class="week">' + week.html + '</section>').join('')
      : ONE.program.html;
    oneDownload('program-' + (cycle ? cycle.cycle_id : ONE.program.program_id) + '.html', htmlBody, 'text/html;charset=utf-8');
  }
});
$('onePrint').addEventListener('click', () => {
  if (!ONE.program) return;
  const frame = window.open('', '_blank');
  if (!frame) return;
  frame.document.write('<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="utf-8">' +
    '<title>برنامهٔ تمرینی</title></head><body>' + ONE.program.html + '</body></html>');
  frame.document.close();
  frame.focus();
  frame.print();
});

$('mvStart').addEventListener('click', mvStart);
$('mvRestart').addEventListener('click', mvReset);
$('mvDrop').addEventListener('click', (event) => {
  if (event.target !== $('mvFile')) $('mvFile').click();
});
$('mvDrop').addEventListener('dragover', (event) => {
  event.preventDefault();
  $('mvDrop').classList.add('hot');
});
$('mvDrop').addEventListener('dragleave', () => $('mvDrop').classList.remove('hot'));
$('mvDrop').addEventListener('drop', (event) => {
  event.preventDefault();
  $('mvDrop').classList.remove('hot');
  if (event.dataTransfer.files && event.dataTransfer.files[0]) mvReadFile(event.dataTransfer.files[0]);
});
$('mvFile').addEventListener('change', (event) => {
  if (event.target.files[0]) mvReadFile(event.target.files[0]);
});
$('mvAnalyze').addEventListener('click', mvAnalyze);
$('mvRetake').addEventListener('click', () => {
  const view = MV_ORDER[mv.index];
  delete mv.views[view];
  mv.previews[view] = null;
  $('mvFile').value = '';
  mvStatus('عکس دیگری انتخاب کنید.', false);
  mvRenderCapture();
});
$('mvNext').addEventListener('click', mvNext);
$('mvBackCapture').addEventListener('click', () => {
  mv.index = 0;
  mvShow(2);
  mvRenderCapture();
});
$('mvBuild').addEventListener('click', mvBuild);
$('mvPrint').addEventListener('click', mvPrint);
$('mvDownload').addEventListener('click', mvDownload);

mvRenderGuides();

</script>
</body>
</html>
"""


def page_with_options(template: str) -> str:
    """The page, with the form vocabulary generated from the policy tables.

    The JSON is injected into the template at import time (not at request time):
    the same page bytes are served for every request, and a test can read ``PAGE``
    to prove the form offers exactly what the engine accepts.
    """
    from posture_ai.lab.options import lab_form_options

    return template.replace(
        "__LAB_OPTIONS__", json.dumps(lab_form_options(), ensure_ascii=False)
    )


PAGE = page_with_options(PAGE)



if __name__ == "__main__":
    raise SystemExit(main())
