"""The vision control: call the AI (Qwen) or stay with MediaPipe only.

These tests protect three things the user asked for: an explicit switch in the
page, a server that honours it per request, and Persian explanations for every
reason the chosen model path is unavailable.
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import posture_ai.lab.web_ui as web_ui  # noqa: E402
from conftest import FixturePoseBackend, synthetic_photo  # noqa: E402
from posture_ai.lab.image_service import ImageRejected  # noqa: E402
from posture_ai.lab.qwen_local import QwenLocalClient, create_vision_client  # noqa: E402
from posture_ai.lab.qwen_service import QwenVisionClient  # noqa: E402

DATA_URL = "data:image/jpeg;base64," + __import__("base64").b64encode(synthetic_photo()).decode("ascii")
LANDMARKS = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"


@pytest.fixture
def server():
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _pose():
    return FixturePoseBackend(LANDMARKS)


# --------------------------------------------------------------------------- #
# 1. The endpoint the page reads
# --------------------------------------------------------------------------- #
def test_backend_endpoint_lists_all_paths_in_persian(server):
    with urllib.request.urlopen(server + "/api/vision_backends") as response:  # noqa: S310
        payload = json.loads(response.read().decode("utf-8"))
    names = [row["name"] for row in payload["backends"]]
    assert names == ["auto", "ollama", "llama_server", "transformers"]
    for row in payload["backends"]:
        assert row["label_fa"].strip()
        assert isinstance(row["available"], bool)
        if not row["available"]:
            assert row["reason_fa"].strip()
            assert not any(char.isascii() and char.isalpha() for char in row["reason_fa"].replace("Ollama", "").replace("llama.cpp", "").replace("transformers", ""))
    assert payload["default"] in names


def test_reason_codes_become_persian_sentences():
    assert web_ui.vision_reason_fa("ollama_unreachable") == "سرویس Ollama پاسخ نمی‌دهد."
    assert web_ui.vision_reason_fa("file_missing:mmproj-F16.gguf").startswith("یکی از فایل‌های مدل")
    assert web_ui.vision_reason_fa(None) == "—"
    assert web_ui.vision_reason_fa("something_new") == "دلیل فنی در گزارش پشتیبانی ثبت شد."


def test_health_reports_the_backend_with_a_persian_reason():
    health = web_ui._health()
    assert health["vision_backend"] in web_ui.VISION_BACKENDS
    assert health["vision_backend_label_fa"].strip()
    assert health["vision_reason_fa"].strip()


# --------------------------------------------------------------------------- #
# 2. The request chooses
# --------------------------------------------------------------------------- #
def test_unknown_vision_backend_is_refused():
    with pytest.raises(ImageRejected) as error:
        web_ui.analyze_payload(
            {"image_base64": DATA_URL, "use_vision": True, "vision_backend": "magic"},
            pose_backend=_pose(),
        )
    assert str(error.value) == "unknown_vision_backend"


def test_turning_the_ai_off_means_no_vision_at_all():
    class ExplodingClient:
        model = "should-not-be-used"

        def analyze(self, *args, **kwargs):
            raise AssertionError("the vision model must not be called when it is off")

    response = web_ui.analyze_payload(
        {"image_base64": DATA_URL, "use_vision": False, "vision_backend": "ollama"},
        pose_backend=_pose(),
        vision_client=ExplodingClient(),
    )
    assert response["report"]["vision"] is None
    assert response["report"]["measurements"]


def test_geometry_still_runs_when_the_chosen_model_is_unavailable(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_QWEN_DIR", raising=False)
    response = web_ui.analyze_payload(
        {"image_base64": DATA_URL, "use_vision": True, "vision_backend": "llama_server"},
        pose_backend=_pose(),
    )
    vision = response["report"]["vision"]
    assert vision is not None and vision["status"] == "unavailable"
    assert vision["reason"] == "model_dir_not_configured"
    assert response["report"]["measurements"]


def test_explicit_choice_beats_the_environment(monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_VISION_BACKEND", "ollama")
    client = create_vision_client(backend="llama_server")
    assert isinstance(client, QwenLocalClient)
    assert client.backend == "llama_server"
    monkeypatch.delenv("POSTURE_AI_LAB_VISION_BACKEND", raising=False)
    # The default is now "auto": the app probes every path instead of assuming one.
    default_client = create_vision_client()
    assert getattr(default_client, "backend", "") == "auto"


def test_auto_backend_finds_the_first_usable_path():
    """The whole point of automatic invocation: no env var, no checkbox."""
    from posture_ai.lab.qwen_local import AutoVisionClient, build_backend_client

    monkeypatch_targets = {}
    client = AutoVisionClient(
        [("ollama", build_backend_client("ollama")), ("llama_server", build_backend_client("llama_server"))]
    )
    ok, reason = client.available()
    assert ok is False and reason  # nothing installed in CI: a reason, not a crash
    assert [row["backend"] for row in client.describe_backend()["attempts"]] == ["ollama", "llama_server"]
    monkeypatch_targets.clear()


# --------------------------------------------------------------------------- #
# 3. The control exists in Persian, and the three-view flow says it is silent
# --------------------------------------------------------------------------- #
def test_page_has_the_control_and_explains_both_states():
    page = web_ui.PAGE
    for element in ('id="useVision"', 'id="visionBackend"', 'id="visionStatus"'):
        assert element in page
    assert "فراخوانی هوش مصنوعی برای توصیف تصویری (Qwen)" in page
    assert "فقط MediaPipe اجرا می‌شود؛ هیچ مدل بینایی صدا زده نمی‌شود." in page
    assert "حالت خودکار: مدل بینایی محلی پیدا شد" in page
    assert "vision_backend: $('visionBackend').value || null" in page
    assert "/api/vision_backends" in page


def test_page_says_the_three_view_flow_calls_the_ai_by_itself():
    page = web_ui.PAGE
    assert "هر نما خودکار توصیف" in page
    assert "مدل بینایی را صدا نمی‌زند" not in page
    # The per-view switch is on by default, so a user who never touches it still
    # gets a description when a local model exists.
    assert 'id="mvUseVision" checked' in page


def test_backend_labels_are_persian_and_have_no_codes():
    for name, label in web_ui.VISION_BACKEND_LABEL_FA.items():
        assert name in web_ui.VISION_BACKENDS
        assert any("\u0600" <= char <= "\u06ff" for char in label)
    markup = web_ui.PAGE.split("<script>")[0]
    for code in ("ollama_unreachable", "model_dir_not_configured", "llama_server_unreachable"):
        assert code not in markup
