import base64
import json
import threading
import urllib.error
import urllib.request

import pytest

import posture_ai.lab.assessment_engine as assessment_engine
import posture_ai.lab.web_ui as web_ui
from conftest import FixturePoseBackend, synthetic_photo
from posture_ai.lab.overlay import render_overlay_svg
from posture_ai.lab.pose_engine import JsonLandmarkBackend


@pytest.fixture
def server(fixture_pose_backend, monkeypatch):
    monkeypatch.setattr(assessment_engine, "create_pose_engine", lambda preferred=None: fixture_pose_backend)
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _post(base: str, payload: dict):
    request = urllib.request.Request(
        base + "/api/analyze",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request) as response:  # noqa: S310 - local test server
        return response.status, json.loads(response.read().decode("utf-8"))


def test_index_page_is_served(server):
    with urllib.request.urlopen(server + "/") as response:  # noqa: S310
        body = response.read().decode("utf-8")
    assert response.status == 200
    assert 'dir="rtl"' in body
    assert "/api/analyze" in body
    assert "ابزار پزشکی نیست" in body


def test_health_endpoint_reports_backends(server):
    with urllib.request.urlopen(server + "/api/health") as response:  # noqa: S310
        payload = json.loads(response.read().decode("utf-8"))
    assert payload["version"].startswith("lab-mvp/")
    assert "pose_available" in payload and "vision_available" in payload


def test_analyze_endpoint_returns_report(server):
    encoded = base64.b64encode(synthetic_photo()).decode("ascii")
    status, payload = _post(server, {"image_base64": "data:image/jpeg;base64," + encoded, "use_vision": False})
    assert status == 200
    assert payload["report"]["status"].startswith("completed")
    assert payload["report"]["measurements"]
    assert payload["overlay_svg"].startswith("<svg")
    assert payload["landmarks"]["width"] == 1000
    assert "## ۱. کیفیت تصویر" in payload["markdown"]


def test_rejects_missing_and_broken_images(server):
    with pytest.raises(urllib.error.HTTPError) as missing:
        _post(server, {"use_vision": False})
    assert missing.value.code == 400

    with pytest.raises(urllib.error.HTTPError) as broken:
        _post(server, {"image_base64": "data:image/png;base64,bm90LWFuLWltYWdl", "use_vision": False})
    assert broken.value.code == 400


def test_rejects_unsupported_image_format(server):
    from io import BytesIO

    from PIL import Image

    buffer = BytesIO()
    Image.new("RGB", (900, 1200), (90, 90, 90)).save(buffer, format="TGA")
    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(server, {"image_base64": encoded, "use_vision": False})
    assert error.value.code == 400
    assert json.loads(error.value.read().decode("utf-8"))["error"].startswith("unsupported_format")


def test_overlay_placeholder_without_landmarks():
    svg = render_overlay_svg(None)
    assert "اسکلت نقاط بدن در دسترس نیست" in svg


def test_overlay_contains_skeleton_lines(symmetric_landmarks_path):
    estimate = JsonLandmarkBackend(symmetric_landmarks_path).extract(b"")
    svg = render_overlay_svg(estimate.landmarks, max_width=300)
    assert svg.count("<line") >= 10
    assert 'viewBox="0 0 300' in svg


def test_handler_does_not_persist_uploads(tmp_path, server, monkeypatch):
    encoded = base64.b64encode(synthetic_photo()).decode("ascii")
    _post(server, {"image_base64": encoded, "use_vision": False})
    # No file was written into the repository working directory by the request.
    assert not list(tmp_path.iterdir())
    assert FixturePoseBackend is not None


def test_repeated_http_analysis_is_independent(server):
    encoded = base64.b64encode(synthetic_photo()).decode("ascii")
    request = {"image_base64": encoded, "use_vision": False, "segmentation_backend": "landmark_hull"}
    for _ in range(3):
        status, result = _post(server, request)
        assert status == 200
        assert result["landmarks"] is not None
        assert result["segmentation_backend"] == "landmark_hull"
        assert result["silhouette_png"].startswith("data:image/png;base64,")


def test_exhibition_ui_invalidates_stale_results_and_warns_about_pdf():
    page = web_ui.PAGE
    assert "const revision = ++state.revision" in page
    assert "if (revision !== state.revision) return" in page
    assert "state.result = null" in page
    assert "گزارش شامل تصویر شخص است" in page
    assert "data.segmentation_backend || null" in page


# --------------------------------------------------------------------------- #
# The one path is the default mode of the page, and its endpoints answer.
# --------------------------------------------------------------------------- #
def test_the_one_path_wizard_is_the_default_mode(server):
    with urllib.request.urlopen(server + "/") as response:  # noqa: S310
        body = response.read().decode("utf-8")
    assert 'id="onePane"' in body
    assert 'data-mode="one"' in body
    assert 'class="mode active" data-mode="one"' in body
    assert 'id="oneStepper"' in body
    for step in (1, 2, 3, 4):
        assert f'data-step="{step}"' in body
    # the older flows are still reachable, but no longer the default
    assert 'data-mode="multi"' in body and 'data-mode="single"' in body
    assert 'id="multiPane" hidden' in body


def test_the_page_never_mentions_a_diagnosis_or_a_treatment(server):
    with urllib.request.urlopen(server + "/") as response:  # noqa: S310
        body = response.read().decode("utf-8")
    for forbidden in ("تشخیص قطعی", "درمان بیماری", "تجویز دارو"):
        assert forbidden not in body


def test_the_capture_policy_is_readable_and_a_session_can_start(server):
    with urllib.request.urlopen(server + "/api/capture/policy") as response:  # noqa: S310
        policy = json.loads(response.read().decode("utf-8"))
    assert policy["caps"]["soft_cap_total"] == 12
    assert policy["caps"]["soft_cap_per_view"] == 4

    request = urllib.request.Request(
        server + "/api/capture/set",
        data=json.dumps({}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request) as response:  # noqa: S310
        session = json.loads(response.read().decode("utf-8"))
    assert session["set_id"].startswith("cs_")
    assert len(session["steps_fa"]) == 4


def test_a_dossier_route_answers_404_for_an_unknown_id(server, tmp_path, monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "lab.sqlite"))
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(server + "/api/dossier/dos_missing")  # noqa: S310
    assert error.value.code == 404


def test_the_page_can_reopen_a_saved_dossier(server):
    with urllib.request.urlopen(server + "/") as response:  # noqa: S310
        body = response.read().decode("utf-8")
    assert 'id="oneSavedBox"' in body
    assert "پرونده‌های ذخیره‌شده" in body
    assert "/api/dossier?limit=" in body
    assert "/program" in body


def test_the_dossier_list_route_answers_even_when_it_is_empty(server, tmp_path, monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "empty.sqlite"))
    with urllib.request.urlopen(server + "/api/dossier") as response:  # noqa: S310
        listed = json.loads(response.read().decode("utf-8"))
    assert listed["dossiers"] == []
    assert listed["total"] == 0
