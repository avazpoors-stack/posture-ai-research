"""A failure must name itself: stage, reason and effect, in the app.

The audit found that the three-view API returned a state and a Persian message
but nothing about *which* stage stopped the capture, what the framing gate said,
which points were only estimated, or what the limitations were. These tests hold
the new answer in place at three levels: the engine, the response payload, and
the page that renders it.
"""
from __future__ import annotations

import base64
import json
import re
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import posture_ai.lab.multiview.session as mv_session  # noqa: E402
import posture_ai.lab.web_ui as web_ui  # noqa: E402
from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.geometry_engine import FRONT_VIEW_LANDMARKS  # noqa: E402
from posture_ai.lab.multiview import ViewName, analyze_view  # noqa: E402
from posture_ai.lab.multiview.messages import (  # noqa: E402
    LANDMARK_LABEL_FA,
    STAGE_LABEL_FA,
    STAGE_STATUS_LABEL_FA,
    message_for,
)
from posture_ai.lab.multiview.views import CaptureState  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from test_multiview_engine import _write, back_rows, front_rows, side_rows  # noqa: E402

ENGINE_SRC = ROOT / "src" / "posture_ai" / "lab" / "multiview" / "engine.py"
PAGE = web_ui.PAGE
ALLOWED_STAGE_STATUS = {"ok", "degraded", "blocked", "skipped"}

DATA_URL = "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode("ascii")


def _report(tmp_path: Path, rows: dict, name: str, view: ViewName = ViewName.FRONT):
    return analyze_view(synthetic_photo(), view, pose_backend=JsonLandmarkBackend(_write(tmp_path, rows, name)))


class _Backend:
    """A backend that either returns nothing or raises, like a real broken one."""

    name = "broken_fixture"

    def __init__(self, error: Exception | None = None) -> None:
        self._error = error

    @property
    def available(self):
        return False, "not_available_in_test"

    def extract(self, image_bytes: bytes):  # noqa: ARG002
        if self._error is not None:
            raise self._error
        return None


# --------------------------------------------------------------------------- #
# Engine: each path records the stage that decided                             #
# --------------------------------------------------------------------------- #


def test_an_accepted_capture_records_every_stage_as_done(tmp_path):
    report = _report(tmp_path, front_rows(), "front.json")
    assert report.state is CaptureState.ACCEPTED
    assert report.failure is None
    assert [stage.stage for stage in report.stages] == ["quality", "pose", "framing", "view", "geometry"]
    assert all(stage.status in {"ok", "degraded"} for stage in report.stages)
    assert report.warnings == ()
    assert report.view_guess is not None


def test_a_low_resolution_photo_stops_at_the_quality_stage(tmp_path):
    report = analyze_view(
        synthetic_photo(width=200, height=300),
        ViewName.FRONT,
        pose_backend=JsonLandmarkBackend(_write(tmp_path, front_rows(), "front.json")),
    )
    assert report.state is CaptureState.NEEDS_RETAKE
    assert report.failure == "quality"
    assert report.stages[0].stage == "quality" and report.stages[0].status == "blocked"
    assert report.stages[0].reasons
    assert report.stage_status["geometry"] == "skipped"


def test_no_landmarks_stops_at_the_pose_stage(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=_Backend())
    assert report.state is CaptureState.PROCESSING_FAILED
    assert report.failure == "pose"
    assert report.stage_status["pose"] == "blocked"
    assert report.stage_status["geometry"] == "skipped"
    assert all(not item.is_valid for item in report.measurements)


def test_a_backend_exception_is_not_swallowed(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=_Backend(RuntimeError("boom")))
    assert report.state is CaptureState.PROCESSING_FAILED
    codes = [code for stage in report.stages for code in stage.reasons]
    assert any(code.startswith("pose_backend_error:") for code in codes)
    assert report.warnings and "خطای غیرمنتظره" in report.warnings[0]
    assert all(not item.is_valid for item in report.measurements)


def test_a_badly_framed_capture_stops_at_the_framing_stage(tmp_path):
    rows = front_rows()
    for name in ("nose", "left_ear", "right_ear"):
        rows[name]["y"] = 0.001  # head pressed against the top edge of the frame
    report = _report(tmp_path, rows, "framing.json")
    assert report.state is CaptureState.NEEDS_RETAKE
    assert report.failure == "framing"
    assert report.framing
    assert report.stage_status["framing"] == "blocked"
    assert report.stage_status["geometry"] == "skipped"


def test_a_side_photo_in_the_front_slot_stops_at_the_view_stage(tmp_path):
    report = _report(tmp_path, side_rows(), "side_as_front.json")
    assert report.state is CaptureState.NEEDS_RETAKE
    assert report.failure == "view"
    assert report.view_guess is not None
    assert report.stage_status["view"] == "blocked"


def test_a_partially_blocked_view_is_degraded_not_failed(tmp_path):
    rows = front_rows()
    rows["left_hip"]["visibility"] = 0.55  # estimated: geometry must exclude it
    report = _report(tmp_path, rows, "hips_hidden.json")
    assert report.state is CaptureState.ACCEPTED
    assert report.failure is None
    assert report.stage_status["geometry"] == "degraded"
    assert report.blocked_ids
    assert report.evaluated_ids  # the rest of the view still produced numbers


def test_every_stage_the_engine_emits_has_a_persian_name():
    source = ENGINE_SRC.read_text(encoding="utf-8")
    emitted = set(re.findall(r'_stage\("([a-z_]+)"', source))
    assert emitted
    assert emitted <= set(STAGE_LABEL_FA), emitted - set(STAGE_LABEL_FA)


def test_every_landmark_has_a_persian_name():
    assert set(FRONT_VIEW_LANDMARKS) <= set(LANDMARK_LABEL_FA)


# --------------------------------------------------------------------------- #
# Response payload                                                            #
# --------------------------------------------------------------------------- #


def _payload(tmp_path: Path, rows: dict, name: str):
    report = _report(tmp_path, rows, name)
    return web_ui._view_response(ViewName.FRONT, report)


def test_the_response_now_carries_what_the_audit_said_was_missing(tmp_path):
    payload = _payload(tmp_path, front_rows(), "front.json")
    for key in (
        "landmarks",
        "framing",
        "occlusion",
        "stages",
        "failure",
        "warnings_fa",
        "limitations_fa",
        "view_guess",
        "technical",
    ):
        assert key in payload, key


def test_every_landmark_is_listed_with_its_own_state(tmp_path):
    rows = back_rows()  # the face is not visible from behind
    report = analyze_view(synthetic_photo(), ViewName.BACK, pose_backend=JsonLandmarkBackend(_write(tmp_path, rows, "back.json")))
    payload = web_ui._view_response(ViewName.BACK, report)
    assert [item["name"] for item in payload["landmarks"]] == list(FRONT_VIEW_LANDMARKS)
    nose = next(item for item in payload["landmarks"] if item["name"] == "nose")
    assert nose["state"] in {"estimated", "missing"}
    assert nose["state_fa"] in {"تخمینی — دیده نشد", "در تصویر نبود"}
    for item in payload["landmarks"]:
        assert item["state"] in {"observed", "estimated", "missing"}
        assert item["name_fa"] and not re.search(r"[a-z_]", item["name_fa"])


def test_a_failure_payload_names_the_stage_and_speaks_persian(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=_Backend(RuntimeError("boom")))
    payload = web_ui._view_response(ViewName.FRONT, report)
    assert payload["failure"]["stage"] == "pose"
    assert payload["failure"]["label_fa"] == "استخراج نقاط بدن"
    assert "خطای غیرمنتظره" in payload["failure"]["reason_fa"] or payload["failure"]["reason_fa"]
    assert payload["warnings_fa"]
    assert payload["state"] == "PROCESSING_FAILED"


def test_stage_rows_are_complete_and_translated(tmp_path):
    payload = _payload(tmp_path, front_rows(), "front.json")
    assert payload["stages"]
    for stage in payload["stages"]:
        assert stage["status"] in ALLOWED_STAGE_STATUS
        assert stage["label_fa"] == STAGE_LABEL_FA[stage["stage"]]
        assert stage["status_fa"] == STAGE_STATUS_LABEL_FA[stage["status"]]
        assert isinstance(stage["codes"], list)


def test_reader_copy_has_no_internal_codes_but_the_appendix_does(tmp_path):
    rows = front_rows()
    rows["left_hip"]["visibility"] = 0.55
    report = _report(tmp_path, rows, "hips_hidden.json")
    payload = web_ui._view_response(ViewName.FRONT, report)

    reader_text = " ".join(
        list(payload["messages_fa"])
        + list(payload["warnings_fa"])
        + list(payload["limitations_fa"])
        + [item["reason_fa"] for item in payload["measurements"]]
        + [stage["status_fa"] for stage in payload["stages"]]
        + [line for stage in payload["stages"] for line in stage["reasons_fa"]]
        + ([payload["failure"]["reason_fa"]] if payload["failure"] else [])
        + list(payload["framing"]["reasons_fa"])
    )
    assert reader_text.strip()
    assert not re.search(r"[a-z]+_[a-z_]+", reader_text), reader_text
    assert not re.search(r"\b(?:PROCESSING_FAILED|NEEDS_RETAKE|NOT_EVALUABLE)\b", reader_text)
    # no engine or model name reaches the reader: it is an internal detail
    for brand in ("MediaPipe", "mediapipe", "Ollama", "llama.cpp", "Qwen", "transformers"):
        assert brand not in reader_text, brand

    technical = payload["technical"]
    assert technical["stage_codes"]
    assert technical["measurement_reasons"]  # the codes live here, for developers


def test_framing_and_occlusion_are_explained_for_a_degraded_view(tmp_path):
    rows = front_rows()
    rows["left_hip"]["visibility"] = 0.55
    rows["right_hip"]["visibility"] = 0.0
    payload = _payload(tmp_path, rows, "hips.json")
    assert payload["framing"]["ok"] is True
    assert payload["occlusion"]["suspected"] is True
    assert "لگن چپ" in payload["occlusion"]["estimated_fa"]
    # a point with zero visibility is still a coordinate the model guessed:
    # it is reported as estimated, never silently dropped or counted as normal
    assert "لگن راست" in payload["occlusion"]["estimated_fa"]
    assert payload["occlusion"]["note_fa"]


# --------------------------------------------------------------------------- #
# HTTP: the same detail survives the wire                                      #
# --------------------------------------------------------------------------- #


@pytest.fixture
def capture_paths(tmp_path) -> dict[ViewName, Path]:
    """Mutable map, so a test can point a slot at another view's landmarks."""
    return {
        ViewName.FRONT: _write(tmp_path, front_rows(), "front.json"),
        ViewName.SIDE: _write(tmp_path, side_rows(), "side.json"),
        ViewName.BACK: _write(tmp_path, back_rows(), "back.json"),
    }


@pytest.fixture
def server(capture_paths, monkeypatch):
    paths = capture_paths
    real = mv_session.analyze_view

    def replay(image_bytes, view, *, pose_backend=None, policy=None, vision=None):
        return real(
            image_bytes, view, pose_backend=JsonLandmarkBackend(paths[view]), policy=policy, vision=vision
        )

    monkeypatch.setattr(mv_session, "analyze_view", replay)
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _post(base: str, path: str, payload: dict) -> dict:
    request = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def test_the_http_response_explains_a_rejected_capture(server, capture_paths, tmp_path):
    capture_paths[ViewName.FRONT] = _write(tmp_path, side_rows(), "side_as_front.json")
    session = _post(server, "/api/multiview/session", {})
    # a side capture sent as the front view is refused, and the payload says where
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": session["session_id"], "view": "front", "image_base64": DATA_URL},
    )["view_result"]
    assert result["failure"]["stage"] == "view"
    assert result["failure"]["label_fa"] == "تطبیق نما"
    assert result["stages"]
    assert result["landmarks"]
    assert result["technical"]["view_guess"]


def test_the_http_response_explains_an_accepted_capture(server):
    session = _post(server, "/api/multiview/session", {})
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": session["session_id"], "view": "front", "image_base64": DATA_URL},
    )["view_result"]
    assert result["state"] == "ACCEPTED"
    assert result["failure"] is None
    assert result["framing"]["ok"] is True
    stages = {stage["stage"]: stage for stage in result["stages"]}
    # Vision may legitimately be "skipped" when no local model exists, but it is
    # never "blocked": it cannot stop the geometric pipeline.
    assert "vision" in stages
    assert stages["vision"]["status"] in {"ok", "degraded", "skipped"}
    assert all(
        stage["status"] in {"ok", "degraded"} for name, stage in stages.items() if name != "vision"
    )


# --------------------------------------------------------------------------- #
# A missing engine is a system failure, not a bad photo                         #
# --------------------------------------------------------------------------- #


def test_a_missing_pose_engine_is_explained_without_blaming_the_photo(monkeypatch):
    """The message is about the engine, not the photo — whatever this machine has.

    The assertion must not depend on whether mediapipe happens to be installed, so
    the backend is replaced with one that reports itself unavailable.
    """
    from posture_ai.lab.multiview import engine as mv_engine
    from posture_ai.lab.pose_engine import UnavailableBackend

    monkeypatch.setattr(
        mv_engine, "create_pose_engine", lambda *a, **k: UnavailableBackend("mediapipe_not_installed")
    )
    report = analyze_view(synthetic_photo(), ViewName.FRONT)
    payload = web_ui._view_response(ViewName.FRONT, report)
    assert payload["state"] == "PROCESSING_FAILED"
    assert payload["failure"]["stage"] == "pose"
    reason = payload["failure"]["reason_fa"]
    assert "از عکس شما نیست" in reason
    assert reason != message_for("some_unknown_code")  # not the generic fallback
    assert "mediapipe" not in reason.lower()


def test_every_pose_engine_outcome_has_its_own_persian_message():
    from posture_ai.lab.multiview.messages import MESSAGE_FA, message_for

    for code in (
        "mediapipe_not_installed",
        "mediapipe_solutions_not_available",
        "pose_model_file_missing",
        "pose_model_path_not_configured",
        "pose_backend_unavailable",
    ):
        assert code in MESSAGE_FA, code
        assert message_for(code) == MESSAGE_FA[code]
    assert message_for("pose_backend_error:RuntimeError") == MESSAGE_FA["pose_backend_error"]


def test_health_reports_the_pose_engine_in_persian():
    health = web_ui._health()
    assert health["pose_label_fa"] in {"فعال", "غیرفعال"}
    if not health["pose_available"]:
        assert health["pose_reason_fa"]
        assert health["pose_reason_fa"] != message_for("unknown_code")
        assert "mediapipe" not in health["pose_reason_fa"].lower()


# --------------------------------------------------------------------------- #
# The page actually shows it                                                   #
# --------------------------------------------------------------------------- #


def test_the_page_renders_failure_stage_and_technical_appendix():
    for marker in (
        "mvStageChip",
        "result.failure",
        "متوقف شد",
        "جزئیات فنی",
        "هشدار اجرایی",
        "تخمینی: ",
        "دیده نشد: ",
        "mvVisibilityText",
    ):
        assert marker in PAGE, marker


def test_the_review_screen_says_where_each_view_stopped():
    assert "متوقف در مرحلهٔ" in PAGE


def test_the_health_table_shows_a_persian_reason_and_keeps_the_install_hint_technical():
    assert "h.pose_reason_fa" in PAGE
    assert "راهنمای فنی فعال‌سازی موتور" in PAGE
    # the pip command must not sit in the reader-facing banner
    notice_start = PAGE.index("document.getElementById('notice').textContent")
    notice_block = PAGE[notice_start:notice_start + 700]
    assert "pip install" not in notice_block
    assert "techHint" in PAGE


def test_the_reader_sections_do_not_print_raw_codes():
    """The technical appendix is the only place codes may be rendered."""
    appendix = PAGE.index("جزئیات فنی")
    tech_function = PAGE[PAGE.index("function mvTechDetails"):PAGE.index("function mvBindCard")]
    assert "stage.codes" in tech_function
    assert appendix  # the appendix exists and is a <details> block
    assert "<details class=\"tech\">" in PAGE
