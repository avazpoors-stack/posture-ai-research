"""HTTP + unit tests for the six-page three-view flow.

The pose backend is replaced by recorded landmark fixtures (front / side / back),
so these tests run without MediaPipe, without Ollama and without a network.
"""
from __future__ import annotations

import base64
import json
import re
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import posture_ai.lab.multiview.session as mv_session  # noqa: E402
import posture_ai.lab.web_ui as web_ui  # noqa: E402
from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.database import LabRepository  # noqa: E402
from posture_ai.lab.multiview import (  # noqa: E402
    MultiViewSession,
    MultiViewSessionStore,
    SessionNotFound,
    ViewName,
)
from posture_ai.lab.multiview.fusion import fuse, view_evidence_from_report  # noqa: E402
from posture_ai.lab.multiview.report import build_unified_report, render_unified_html_fa  # noqa: E402
from posture_ai.lab.multiview.messages import fa_number  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from test_multiview_engine import _write, back_rows, front_rows, side_rows  # noqa: E402

PHOTO = base64.b64encode(synthetic_photo()).decode("ascii")
DATA_URL = "data:image/jpeg;base64," + PHOTO


def _paths(tmp_path: Path) -> dict[ViewName, Path]:
    return {
        ViewName.FRONT: _write(tmp_path, front_rows(), "front.json"),
        ViewName.SIDE: _write(tmp_path, side_rows(), "side.json"),
        ViewName.BACK: _write(tmp_path, back_rows(), "back.json"),
    }


@pytest.fixture
def capture_paths(tmp_path) -> dict[ViewName, Path]:
    """Mutable map: a test can point one view at another view's landmarks."""
    return _paths(tmp_path)


@pytest.fixture
def landmarks(capture_paths) -> dict[ViewName, Path]:
    return capture_paths


@pytest.fixture
def server(tmp_path, capture_paths, monkeypatch):
    """Live lab server whose pose backend replays the capture for each view."""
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


def _post(base: str, path: str, payload: dict | None = None):
    request = urllib.request.Request(
        base + path,
        data=json.dumps(payload or {}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request) as response:  # noqa: S310 - local test server
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _start(base: str) -> str:
    status, payload = _post(base, "/api/multiview/session")
    assert status == 200
    return payload["session_id"]


def _capture(base: str, session_id: str, view: str, data_url: str = DATA_URL):
    return _post(
        base,
        "/api/multiview/view",
        {"session_id": session_id, "view": view, "image_base64": data_url},
    )


def _metric(report: dict, metric_id: str) -> dict:
    return next(item for item in report["metrics"] if item["metric_id"] == metric_id)


def _visible_text(html: str) -> str:
    """Reader-facing text only: tags and styles stripped."""
    body = html.split("<body>", 1)[1].split("</body>", 1)[0]
    body = re.sub(r"<style.*?</style>", " ", body, flags=re.DOTALL)
    return re.sub(r"<[^>]+>", " ", body)


# --------------------------------------------------------------------------- #
# 1. The page itself: six pages, Persian copy, no internal identifiers
# --------------------------------------------------------------------------- #
def test_page_offers_six_page_wizard_in_persian():
    page = web_ui.PAGE
    for step in ("1", "2", "3", "4", "5", "6"):
        assert f'data-step="{step}"' in page
    # the three capture pages share one panel that is driven per view
    assert 'data-steps="2 3 4"' in page
    assert "own === 2 && step >= 2 && step <= 4" in page
    for label in ("راهنمای عکس‌برداری", "نمای روبه‌رو", "نمای جانبی", "نمای پشت", "بازبینی کیفیت", "نتیجه"):
        assert label in page
    assert "کل بدن از سر تا پا داخل کادر باشد" in page
    assert "/api/multiview/session" in page
    assert "/api/multiview/view" in page
    assert "/api/multiview/report" in page
    # one bad image must not force the others: replace button and keep-going button
    assert "mvRetake" in page and "mvNext" in page
    # no internal reason code is shown to the reader
    markup = page.split("<script>")[0]
    assert "landmark_estimated_not_observed" not in markup
    assert "NOT_EVALUABLE" not in markup
    assert "UNSUPPORTED_VIEW" not in markup
    assert "quality_status" not in markup


def test_page_warns_that_printing_keeps_a_local_copy():
    assert "چاپ از مرورگر انجام می‌شود" in web_ui.PAGE


def test_low_confidence_overlay_is_not_injected_into_the_printout():
    page = web_ui.PAGE
    assert "result.state !== 'NEEDS_RETAKE'" in page
    assert "mvPrintableHtml" in page


# --------------------------------------------------------------------------- #
# 2. Session endpoints
# --------------------------------------------------------------------------- #
def test_session_endpoint_returns_opaque_id(server):
    session_id = _start(server)
    assert session_id.startswith("mv_")
    assert len(session_id) > 10


def test_view_endpoint_rejects_missing_session_and_unknown_view(server):
    status, payload = _post(server, "/api/multiview/view", {"view": "front", "image_base64": DATA_URL})
    assert status == 400
    assert payload["error"] == "missing_session"
    assert payload["message_fa"].strip()

    session_id = _start(server)
    status, payload = _capture(server, session_id, "top")
    assert status == 400
    assert payload["error"] == "unknown_view"


def test_unreadable_image_becomes_a_failed_view_not_a_crash(server):
    session_id = _start(server)
    status, payload = _capture(server, session_id, "front", "data:image/png;base64,bm90LWFuLWltYWdl")
    assert status == 200
    result = payload["view_result"]
    assert result["state"] == "PROCESSING_FAILED"
    assert result["messages_fa"]
    assert all(item["value"] is None for item in result["measurements"])


def test_unknown_session_cannot_build_a_report(server):
    status, payload = _post(server, "/api/multiview/report", {"session_id": "mv_missing"})
    assert status == 400
    assert payload["error"] == "session_not_found"


# --------------------------------------------------------------------------- #
# 3. Three good captures
# --------------------------------------------------------------------------- #
def test_section_numbers_are_persian_and_sequential(server):
    session_id = _start(server)
    _capture(server, session_id, "front")
    _, payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    headings = re.findall(r"<h2>([^<]+)</h2>", payload["html"])
    numbers = [headline.split(".", 1)[0] for headline in headings]
    expected = [fa_number(index, 0) for index in range(1, len(numbers) + 1)]
    assert numbers == expected
    assert len(headings) >= 5


def test_three_good_captures_produce_summary_and_report(server):
    session_id = _start(server)
    for view in ("front", "side", "back"):
        status, payload = _capture(server, session_id, view)
        assert status == 200, payload
        assert payload["view_result"]["state"] == "ACCEPTED"
        assert payload["view_result"]["state_label_fa"].strip()
        assert payload["view_result"]["overlay_svg"].startswith("<svg")

    status, payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    assert status == 200
    report = payload["report"]
    assert set(report["views"]) == {"front", "side", "back"}
    assert report["coverage"]["evaluated"] >= 6
    assert report["coverage"]["evaluated"] + report["coverage"]["not_evaluated"] == len(report["metrics"])
    assert "شاخص" in payload["summary_fa"]

    html = payload["html"]
    assert 'dir="rtl"' in html
    assert "کارت خلاصه" in html
    assert html.count("data-mv-figure=") == 3
    assert "تاریخ و ساعت" in html
    assert "محدودیت‌های علمی" in html
    assert "landmark_" not in html
    assert "NOT_EVALUABLE" not in html


def test_front_metrics_keep_the_front_view_as_source(server):
    session_id = _start(server)
    for view in ("front", "side", "back"):
        _capture(server, session_id, view)
    _, payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    report = payload["report"]
    front_metric = _metric(report, "F01")
    assert front_metric["source_views"] == ["front"]
    assert _metric(report, "B01")["source_views"] == ["back"]
    assert _metric(report, "S01")["source_views"] == ["side"]


# --------------------------------------------------------------------------- #
# 4. A bad capture is isolated to its own view
# --------------------------------------------------------------------------- #
def test_unsuitable_side_capture_keeps_front_and_back_results(server, capture_paths):
    session_id = _start(server)
    assert _capture(server, session_id, "front")[1]["view_result"]["state"] == "ACCEPTED"
    assert _capture(server, session_id, "back")[1]["view_result"]["state"] == "ACCEPTED"

    # A front-looking photo sent as the side capture: the view check refuses it.
    capture_paths[ViewName.SIDE] = capture_paths[ViewName.FRONT]
    status, payload = _capture(server, session_id, "side")
    assert status == 200
    side_state = payload["view_result"]["state"]
    assert side_state in {"NEEDS_RETAKE", "REJECTED"}
    assert payload["view_result"]["messages_fa"]
    assert payload["session_views"]["front"] == "ACCEPTED"

    _, report_payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    report = report_payload["report"]
    assert report["views"]["side"]["state"] == side_state
    # The good views still report their own values.
    assert _metric(report, "F01")["status"] == "ASSESSED"
    assert _metric(report, "B01")["status"] == "ASSESSED"
    assert _metric(report, "S01")["status"] != "ASSESSED"


def test_back_capture_with_a_weak_face_still_reaches_the_report(server, capture_paths, tmp_path):
    """The exact failure a user reported: a correct back photo refused as "front"."""
    rows = back_rows()
    rows["nose"]["visibility"] = 0.70
    capture_paths[ViewName.BACK] = _write(tmp_path, rows, "back_soft.json")

    session_id = _start(server)
    for view in ("front", "side", "back"):
        status, payload = _capture(server, session_id, view)
        assert status == 200
        assert payload["view_result"]["state"] == "ACCEPTED", view

    _, payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    assert _metric(payload["report"], "B01")["status"] == "ASSESSED"
    assert _metric(payload["report"], "B02")["status"] == "ASSESSED"
    text = _visible_text(payload["html"])
    assert "نمای لازم موجود نیست" not in text
    assert "قطعی نبود" in text  # the view check admits it was not certain


def test_refused_capture_is_explained_in_persian_without_internal_codes(server, capture_paths):
    """A back photo sent as the back view but looking frontal must not leak codes."""
    session_id = _start(server)
    _capture(server, session_id, "front")
    _capture(server, session_id, "side")
    capture_paths[ViewName.BACK] = capture_paths[ViewName.FRONT]
    _, captured = _capture(server, session_id, "back")
    assert captured["view_result"]["state"] == "NEEDS_RETAKE"

    _, payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    text = _visible_text(payload["html"])

    # 1. no internal identifier reaches the reader
    assert "view_mismatch" not in text
    assert re.findall(r"[a-z]+_[a-z_]+", text) == []
    # 2. a provided capture is never described as a missing view
    assert "نمای لازم موجود نیست" not in text
    assert _metric(payload["report"], "B01")["status"] == "NOT_EVALUABLE"
    # the real engine reason, kept for developers; the reader gets the sentence
    assert _metric(payload["report"], "B01")["reason"] == "view_mismatch"
    # 3. the reason names the retake, in Persian
    assert "نیازمند اصلاح" in text
    assert "شبیه نمای خواسته‌شده" in text
    # 4. one sentence, one place: not repeated in the limitations list
    assert text.count("شبیه نمای خواسته‌شده") == 1
    # 5. the summary names the refused view instead of saying "these views"
    assert "این نماها" not in payload["summary_fa"]
    assert "نمای پشت نیازمند اصلاح است" in payload["summary_fa"]
    # 6. counts are written with Persian digits
    assert re.search(r"[۰-۹]+ شاخص ارزیابی شد", text)


def test_replacing_one_capture_keeps_the_other_two(server):
    session_id = _start(server)
    _capture(server, session_id, "front")
    _capture(server, session_id, "back")
    _, first = _capture(server, session_id, "side")
    assert first["session_views"]["front"] == "ACCEPTED"

    # Re-upload only the side view; front and back stay untouched.
    _, second = _capture(server, session_id, "side")
    assert set(second["session_views"]) == {"front", "side", "back"}
    assert second["session_views"]["front"] == "ACCEPTED"
    assert second["session_views"]["back"] == "ACCEPTED"


def test_front_only_session_marks_the_other_views_as_unsupported(server):
    session_id = _start(server)
    _capture(server, session_id, "front")
    _, payload = _post(server, "/api/multiview/report", {"session_id": session_id})
    report = payload["report"]

    assert _metric(report, "F01")["status"] == "ASSESSED"
    for metric_id in ("S01", "S02", "B01", "B02"):
        item = _metric(report, metric_id)
        assert item["status"] == "UNSUPPORTED_VIEW"
        assert item["value"] is None
        assert item["reason"] == "view_not_provided"
    for metric_id in ("K01", "K02", "K03", "K04", "K05", "K06"):
        assert _metric(report, metric_id)["status"] == "NOT_EVALUABLE"
    assert "نمای جانبی" in payload["summary_fa"]


# --------------------------------------------------------------------------- #
# 5. Persistence is explicit
# --------------------------------------------------------------------------- #
def test_save_is_refused_without_a_configured_database(server, monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_DB", raising=False)
    session_id = _start(server)
    _capture(server, session_id, "front")
    status, payload = _post(server, "/api/multiview/save", {"session_id": session_id})
    assert status == 400
    assert payload["error"] == "save_unavailable"
    assert payload["message_fa"].strip()


def test_save_stores_the_report_when_a_database_is_given(server, tmp_path):
    session_id = _start(server)
    _capture(server, session_id, "front")
    db_path = tmp_path / "store" / "lab.sqlite"
    status, payload = _post(
        server, "/api/multiview/save", {"session_id": session_id, "db_path": str(db_path)}
    )
    assert status == 200, payload
    assert db_path.exists()
    with LabRepository(db_path) as repository:
        stored = repository.load_multiview_report(payload["stored_session_id"])
    assert stored is not None
    assert len(stored["metrics"]) == 15


# --------------------------------------------------------------------------- #
# 6. Session hygiene
# --------------------------------------------------------------------------- #
def test_session_never_keeps_image_bytes(tmp_path):
    store = MultiViewSessionStore()
    session = store.create()
    store.replace_view(
        session.session_id, ViewName.FRONT, synthetic_photo(), pose_backend=JsonLandmarkBackend(_paths(tmp_path)[ViewName.FRONT])
    )
    fields = set(MultiViewSession.__dataclass_fields__)
    assert fields == {"session_id", "created_at", "views", "last_used"}
    stored = store.get(session.session_id)
    assert stored.views[ViewName.FRONT].messages_fa is not None
    assert not hasattr(stored, "image")


def test_expired_session_is_reported_as_missing(tmp_path):
    store = MultiViewSessionStore(ttl_seconds=0)
    session = store.create()
    session.last_used -= 10
    with pytest.raises(SessionNotFound):
        store.get(session.session_id)


def test_report_renderer_is_pure_and_accepts_a_timestamp(tmp_path):
    store = MultiViewSessionStore()
    session = store.create()
    paths = _paths(tmp_path)
    store.replace_view(
        session.session_id, ViewName.FRONT, synthetic_photo(), pose_backend=JsonLandmarkBackend(paths[ViewName.FRONT])
    )
    views = store.views(session.session_id)
    fusion = fuse([view_evidence_from_report(item, session_id=session.session_id) for item in views.values()])
    unified = build_unified_report(fusion, views, generated_at="2026-12-01T09:30:00+00:00")
    html = render_unified_html_fa(unified)
    assert "کارت خلاصه" in html
    assert "۱۳۹۹" not in html  # no placeholder date
    assert "۲۰۲۶" not in html  # Jalali, not Gregorian
    assert "بارگذاری نشده" in html  # side and back were never captured


def test_analysis_through_http_writes_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_HOST", "127.0.0.1")
    monkeypatch.delenv("POSTURE_AI_LAB_DB", raising=False)
    monkeypatch.delenv("POSTURE_AI_LAB_ARTIFACTS", raising=False)
    workdir = tmp_path / "cwd"
    workdir.mkdir()
    monkeypatch.chdir(workdir)

    paths = _paths(tmp_path)
    real = mv_session.analyze_view

    def replay(image_bytes, view, *, pose_backend=None, policy=None):
        return real(image_bytes, view, pose_backend=JsonLandmarkBackend(paths[view]), policy=policy)

    monkeypatch.setattr(mv_session, "analyze_view", replay)
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{httpd.server_address[1]}"
        session_id = _start(base)
        _capture(base, session_id, "front")
        _post(base, "/api/multiview/report", {"session_id": session_id})
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert list(workdir.iterdir()) == []
