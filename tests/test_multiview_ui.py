"""The page and the picture: what the reader sees, and what is never drawn.

Phase G connects the browser to the fused evidence: the result step mounts the
same document that is printed, a new capture drops any stale report, and a joint
the model only guessed at is not painted on the body.
"""
from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.contracts import (  # noqa: E402
    OBSERVED_VISIBILITY_MIN,
    Landmark,
    LandmarkSet,
)
from posture_ai.lab.multiview import ViewName  # noqa: E402
from posture_ai.lab.overlay import render_overlay_svg  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from test_multiview_engine import _write, back_rows, front_rows, side_rows  # noqa: E402


@pytest.fixture()
def page() -> str:
    import posture_ai.lab.web_ui as web_ui

    return web_ui.PAGE


def _script(page: str) -> str:
    return re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)[-1]


# --------------------------------------------------------------------------- #
# The picture: seen joints only                                                 #
# --------------------------------------------------------------------------- #


def _landmarks(visibility: dict[str, float]) -> LandmarkSet:
    names = (
        "nose",
        "left_ear",
        "right_ear",
        "left_shoulder",
        "right_shoulder",
        "left_hip",
        "right_hip",
        "left_knee",
        "right_knee",
        "left_ankle",
        "right_ankle",
    )
    coords = {name: (0.3 + index * 0.03, 0.2 + index * 0.05) for index, name in enumerate(names)}
    return LandmarkSet(
        image_width=640,
        image_height=960,
        landmarks=tuple(
            Landmark(
                name=name,
                x=coords[name][0],
                y=coords[name][1],
                z=0.0,
                visibility=visibility.get(name, 0.95),
            )
            for name in names
        ),
    )


def test_an_estimated_joint_is_not_painted_on_the_body():
    svg = render_overlay_svg(_landmarks({"left_hip": 0.55, "right_hip": 0.0}))
    observed = [
        name
        for name in ("nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
                     "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle")
        if _landmarks({"left_hip": 0.55, "right_hip": 0.0}).observed(name, OBSERVED_VISIBILITY_MIN)
    ]
    assert set(observed) == {
        "nose",
        "left_ear",
        "right_ear",
        "left_shoulder",
        "right_shoulder",
        "left_knee",
        "right_knee",
        "left_ankle",
        "right_ankle",
    }
    assert svg.count('fill="#22c55e"') == len(observed) + 1  # + the legend dot
    for name in ("left_hip", "right_hip"):
        item = _landmarks({}).get(name)
        x = round(item.x * 640 * (420 / 640), 1)
        y = round(item.y * 960 * (420 / 640), 1)
        assert f'cx="{x}" cy="{y}"' not in svg, name  # not merely recoloured


def test_the_legend_says_out_loud_that_guesses_are_not_drawn():
    svg = render_overlay_svg(_landmarks({"left_hip": 0.55}))
    assert "نقاط تخمینی رسم نمی‌شوند" in svg
    assert "#fbbf24" not in svg


def test_the_page_no_longer_promises_an_amber_ring(page):
    assert "حلقهٔ کهربایی" not in page
    assert "نقطه‌ای که مدل ندیده است رسم نمی‌شود" in page


# --------------------------------------------------------------------------- #
# The page: one document, no stale copy                                          #
# --------------------------------------------------------------------------- #


def test_the_result_step_hosts_the_printable_document(page):
    assert 'id="mvDocument"' in page
    script = _script(page)
    assert "mv-doc-frame" in page
    assert "frame.srcdoc = docHtml" in script
    assert "mvPrintableHtml()" in script
    # the frame is filled before it is mounted, and a missing document says so
    assert "گزارش هنوز آماده نیست" in script


def test_a_new_capture_drops_the_previous_report(page):
    script = _script(page)
    start = script.index("async function mvAnalyze(")
    end = script.index("function mvNext()")
    body = script[start:end]
    assert "mv.report = null;" in body
    assert "mv.html = '';" in body


def test_restarting_forgets_the_document(page):
    script = _script(page)
    reset = script[script.index("function mvReset()"):]
    assert "$('mvDocument').innerHTML = '';" in reset


# --------------------------------------------------------------------------- #
# The page and the API describe the same session                                #
# --------------------------------------------------------------------------- #


def test_the_report_endpoint_states_what_the_page_shows(monkeypatch, tmp_path):
    import threading

    import posture_ai.lab.multiview.session as mv_session
    import posture_ai.lab.web_ui as web_ui

    backend_paths = {
        ViewName.FRONT: _write(tmp_path, front_rows(), "front.json"),
        ViewName.SIDE: _write(tmp_path, side_rows(), "side.json"),
        ViewName.BACK: _write(tmp_path, back_rows(), "back.json"),
    }
    real = mv_session.analyze_view

    def replay(image_bytes, view, *, pose_backend=None, policy=None, vision=None):
        return real(image_bytes, view, pose_backend=JsonLandmarkBackend(backend_paths[view]), policy=policy, vision=vision)

    monkeypatch.setattr(mv_session, "analyze_view", replay)
    monkeypatch.setattr(web_ui, "MULTIVIEW_SESSIONS", web_ui.MultiViewSessionStore())
    httpd = web_ui.make_server("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        import urllib.request

        request = urllib.request.Request(
            base + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())

    try:
        started = post("/api/multiview/session", {})
        photo = "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode()
        states = {}
        for view in ("front", "side", "back"):
            captured = post(
                "/api/multiview/view",
                {"session_id": started["session_id"], "view": view, "image_base64": photo},
            )
            states[view] = captured["view_result"]["state"]
        report = post("/api/multiview/report", {"session_id": started["session_id"]})
    finally:
        httpd.shutdown()

    assert report["report"]["fused"] is True
    for view, state in states.items():
        assert report["report"]["views"][view]["state"] == state
    # the document the page mounts is the same one the API returns
    assert "data-mv-figure=" in report["html"]
    assert report["report"]["counts"]["total"] == 15
    # every status the page counts is a label the document also prints
    labels = {metric["status_label_fa"] for metric in report["report"]["metrics"]}
    assert report["summary_fa"].startswith("نمای ")
    for label in labels:
        assert label in report["html"]
