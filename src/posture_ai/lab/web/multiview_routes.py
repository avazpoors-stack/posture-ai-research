"""The three-view session: guides, per-view analysis, fusion and save.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


import base64
import binascii
import os
from typing import Optional


from posture_ai.lab import LAB_VERSION
from posture_ai.lab.assessment_engine import QUALITY_LABEL_FA, UNIT_LABEL_FA
from posture_ai.lab.image_service import (
    ImageRejected,
)
from posture_ai.lab.overlay import render_overlay_svg
from posture_ai.lab.multiview import (
    SessionNotFound,
    ViewName,
)
from posture_ai.lab.contracts import OBSERVED_VISIBILITY_MIN, QualityStatus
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

from .errors import MAX_UPLOAD_BYTES
from . import state
from .media_routes import VISION_BACKENDS
from . import deps
from posture_ai.lab.multiview.head_shoulder import ear_to_shoulder_angle
from posture_ai.lab.multiview.robustness import camera_tilt, visible_side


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
        "side_head_shoulder": _side_head_shoulder_payload(report) if view is ViewName.SIDE else None,
        "view_guess": report.view_guess,
        # --- phase D: what the photo itself allows ------------------------------
        # A tilted phone rotates every horizontal line, so this warning is placed
        # next to the numbers rather than replacing them: it is a prompt to retake.
        "camera_tilt": camera_tilt(
            report.pose.landmarks if report.pose is not None else None
        ).as_dict(),
        "visible_side": visible_side(
            report.pose.landmarks if report.pose is not None else None
        ).as_dict(),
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


def _side_head_shoulder_payload(report) -> dict:  # noqa: ANN001 - ViewReport
    """S03, computed only for a side view, only above the q2 floor.

    The measurement is kept out of ``measurements`` on purpose: the default
    per-view set stays exactly what the engine returns, and this optional row is
    labelled as optional everywhere it appears.
    """
    landmarks = report.pose.landmarks if report.pose is not None else None
    quality = report.quality.status if report.quality is not None else None
    allowed = quality in {QualityStatus.Q2_ACCEPTABLE, QualityStatus.Q3_PROTOCOL_COMPLIANT}
    chosen = visible_side(landmarks)
    measurement = ear_to_shoulder_angle(
        landmarks,
        side=chosen.side,
        measurement_allowed=allowed,
    )
    return {
        "id": measurement.measurement_id,
        "name_fa": measurement.name_fa,
        "unit": measurement.unit,
        "unit_label_fa": UNIT_LABEL_FA.get(measurement.unit, measurement.unit),
        "status": measurement.status.value,
        "value": measurement.value,
        "reason": measurement.reason,
        "reason_fa": message_for(measurement.reason) if measurement.reason else "ارزیابی نشد.",
        "limitations_fa": list(measurement.limitations),
        "label_fa": "پراکسی دوبعدی؛ زاویهٔ ستون فقرات نیست",
    }


def multiview_start_payload() -> dict:
    session = state.MULTIVIEW_SESSIONS.create()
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
        client = deps.create_vision_client(backend=requested_backend)
        stage = vision_stage(client, view)
    try:
        report = state.MULTIVIEW_SESSIONS.replace_view(session_id, view, raw, pose_backend=pose_backend, vision=stage)
    except SessionNotFound as exc:
        raise ImageRejected("session_not_found") from exc
    return {
        "session_id": session_id,
        "view_result": _view_response(view, report, vision_requested=stage is not None),
        "session_views": {
            name.value: item.state.value
            for name, item in state.MULTIVIEW_SESSIONS.views(session_id).items()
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
        views = state.MULTIVIEW_SESSIONS.views(session_id)
        fusion, unified = state.MULTIVIEW_SESSIONS.fused(session_id)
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
        views = state.MULTIVIEW_SESSIONS.views(session_id)
        fusion, document = state.MULTIVIEW_SESSIONS.fused(session_id)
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


def multiview_compare_payload(payload: dict) -> dict:
    """Two stored sessions, compared with their own spreads left visible.

    Both sessions must already be saved; the comparison is computed from what is in
    the database, never from a number the browser sends.
    """
    from posture_ai.lab.comparison import (
        TrendPoint,
        compare_sessions,
        render_comparison_html_fa,
        trend_note_fa,
        trend_svg,
    )

    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    first_id = payload.get("first_session_id")
    second_id = payload.get("second_session_id")
    if not isinstance(first_id, str) or not first_id:
        raise ImageRejected("missing_session")
    if not isinstance(second_id, str) or not second_id:
        raise ImageRejected("missing_session")
    db_path = payload.get("db_path") or os.environ.get("POSTURE_AI_LAB_DB")
    if not isinstance(db_path, str) or not db_path:
        raise ImageRejected("save_unavailable")

    from posture_ai.lab.database import LabRepository

    with LabRepository(db_path) as repository:
        first = repository.load_multiview_report(first_id)
        second = repository.load_multiview_report(second_id)
    if first is None or second is None:
        raise ImageRejected("session_not_found")

    comparison = compare_sessions(first, second)
    # The trend uses the first shared metric that has two numbers; the spread of the
    # two sessions is the uncertainty, so the sentence cannot overclaim.
    shared = [row for row in comparison.rows if row.first is not None and row.second is not None]
    trend = ""
    note = "برای نمودار روند، دست‌کم یک شاخص مشترک با دو عدد لازم است."
    if shared:
        row = shared[0]
        points = [
            TrendPoint(label_fa=str(first.get("created_at") or "جلسهٔ اول"), value=row.first),
            TrendPoint(label_fa=str(second.get("created_at") or "جلسهٔ دوم"), value=row.second),
        ]
        trend = trend_svg(points)
        note = trend_note_fa(points, uncertainty=row.uncertainty)
    return {
        "comparison": comparison.as_dict(),
        "trend": {"svg": trend, "note_fa": note},
        # Rendered on the server so the browser has no table logic of its own: the
        # same bytes the report would print are the bytes shown on screen.
        "html": render_comparison_html_fa(
            comparison, trend=(trend + f'<p class="muted">{note}</p>') if trend else f'<p class="muted">{note}</p>'
        ),
    }
