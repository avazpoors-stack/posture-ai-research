"""Local Qwen3-VL path: manifest, local runtimes, factory and the prepare tool.

Nothing here downloads real weights or needs torch/transformers: the model server
is replaced by a transport, and the prepare tool is pointed at a tiny local HTTP
server. The real inference can only be validated on a machine that has the folder.
"""
from __future__ import annotations

import hashlib
import json
import sys
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

import prepare_qwen_local  # noqa: E402
from posture_ai.lab.qwen_local import (  # noqa: E402
    LocalModelMissing,
    ModelManifest,
    QwenLocalClient,
    TransformersRuntime,
    create_vision_client,
    read_manifest,
    verify_model_dir,
)
from posture_ai.lab.qwen_service import QwenVisionClient  # noqa: E402


def _manifest(folder: Path, files: dict[str, str], **overrides) -> ModelManifest:
    manifest = ModelManifest(
        model_id=overrides.get("model_id", "Qwen/Qwen3-VL-4B-Instruct"),
        revision=overrides.get("revision", "main"),
        quantisation=overrides.get("quantisation", "Q4_K_M"),
        licence=overrides.get("licence", "Apache-2.0"),
        files=files,
        total_bytes=sum(len(name) for name in files),
        runtime=overrides.get("runtime", "llama_server"),
    )
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "posture_model_manifest.json").write_text(
        json.dumps(manifest.as_dict(), ensure_ascii=False), encoding="utf-8"
    )
    return manifest


def _model_dir(tmp_path: Path, *, with_files: bool = True) -> Path:
    folder = tmp_path / "qwen"
    files = {}
    if with_files:
        (folder).mkdir(parents=True, exist_ok=True)
        for name, payload in (("model-Q4_K_M.gguf", b"weights"), ("mmproj-F16.gguf", b"projector")):
            (folder / name).write_bytes(payload)
            files[name] = hashlib.sha256(payload).hexdigest()
    _manifest(folder, files)
    return folder


def _ok_transport(payload_text: str, *, calls: list | None = None):
    def transport(url: str, payload: dict, timeout: float) -> dict:
        if calls is not None:
            calls.append((url, payload))
        return {"choices": [{"message": {"content": payload_text}}]}

    return transport


VISION_JSON = json.dumps(
    {
        "image_description": "فرد ایستاده در برابر دیوار روشن؛ نور یکنواخت.",
        "posture_observations": [
            {"region": "shoulder", "observation": "خط شانه در تصویر هم‌سطح دیده می‌شود.", "confidence": "low"}
        ],
        "not_visible": ["عمق بدن"],
        "capture_issues": [],
        "limits": ["ارزیابی انحنای ستون فقرات از این نما ممکن نیست."],
    },
    ensure_ascii=False,
)


# --------------------------------------------------------------------------- #
# 1. Manifest and folder verification
# --------------------------------------------------------------------------- #
def test_missing_folder_and_missing_manifest_are_named(tmp_path):
    assert verify_model_dir(tmp_path / "nope") == (False, "model_dir_missing")
    empty = tmp_path / "empty"
    empty.mkdir()
    assert verify_model_dir(empty) == (False, "manifest_missing")


def test_manifest_round_trip_keeps_licence_and_hashes(tmp_path):
    folder = _model_dir(tmp_path)
    manifest = read_manifest(folder)
    assert manifest.licence == "Apache-2.0"
    assert manifest.quantisation == "Q4_K_M"
    assert set(manifest.files) == {"model-Q4_K_M.gguf", "mmproj-F16.gguf"}
    assert verify_model_dir(folder) == (True, None)
    assert verify_model_dir(folder, check_hashes=True) == (True, None)


def test_changed_file_fails_only_when_hashes_are_checked(tmp_path):
    folder = _model_dir(tmp_path)
    (folder / "model-Q4_K_M.gguf").write_bytes(b"tampered")
    assert verify_model_dir(folder) == (True, None)
    assert verify_model_dir(folder, check_hashes=True) == (
        False,
        "file_hash_mismatch:model-Q4_K_M.gguf",
    )


def test_missing_file_is_reported_with_its_name(tmp_path):
    folder = _model_dir(tmp_path)
    (folder / "mmproj-F16.gguf").unlink()
    ok, reason = verify_model_dir(folder)
    assert ok is False
    assert reason == "file_missing:mmproj-F16.gguf"


# --------------------------------------------------------------------------- #
# 2. The client refuses politely instead of crashing
# --------------------------------------------------------------------------- #
def test_client_without_a_folder_says_so():
    client = QwenLocalClient(model_dir=None)
    assert client.available() == (False, "model_dir_not_configured")
    result = client.analyze(b"image")
    assert result.status == "unavailable"
    assert result.reason == "model_dir_not_configured"
    assert result.image_description == ""


def test_client_with_an_incomplete_folder_says_which_file(tmp_path):
    folder = _model_dir(tmp_path)
    (folder / "model-Q4_K_M.gguf").unlink()
    client = QwenLocalClient(model_dir=folder, transport=_ok_transport(VISION_JSON))
    assert client.available() == (False, "file_missing:model-Q4_K_M.gguf")


def test_inprocess_backend_without_transformers_is_unavailable(tmp_path):
    folder = _model_dir(tmp_path)
    client = QwenLocalClient(model_dir=folder, backend="transformers")
    ok, reason = client.available()
    assert ok is False
    assert reason == "transformers_missing"


def test_unreachable_llama_server_is_named(tmp_path):
    folder = _model_dir(tmp_path)
    client = QwenLocalClient(model_dir=folder, server="http://127.0.0.1:9")
    ok, reason = client.available()
    assert ok is False
    assert reason == "llama_server_unreachable"


def test_describe_backend_exposes_licence_and_quantisation(tmp_path):
    folder = _model_dir(tmp_path)
    info = QwenLocalClient(model_dir=folder).describe_backend()
    assert info["backend"] == "llama_server"
    assert info["licence"] == "Apache-2.0"
    assert info["model_id"] == "Qwen/Qwen3-VL-4B-Instruct"


# --------------------------------------------------------------------------- #
# 3. Inference through the server transport
# --------------------------------------------------------------------------- #
def test_answer_is_parsed_and_filtered_like_the_ollama_path(tmp_path):
    folder = _model_dir(tmp_path)
    calls: list = []
    client = QwenLocalClient(model_dir=folder, transport=_ok_transport(VISION_JSON, calls=calls))
    result = client.analyze(b"image-bytes", ["وضعیت کیفیت عکس: q2_acceptable"], skip_availability_check=True)

    assert result.status == "ok"
    assert result.observations and result.observations[0].region == "shoulder"
    url, payload = calls[0]
    assert url.endswith("/v1/chat/completions")
    assert payload["response_format"] == {"type": "json_object"}
    content = payload["messages"][0]["content"]
    assert content[0]["type"] == "text" and "اندازه‌گیری" in content[0]["text"]
    assert content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")


def test_a_number_in_the_model_text_is_removed(tmp_path):
    folder = _model_dir(tmp_path)
    bad = json.dumps(
        {
            "image_description": "زاویهٔ شانه ۱۲ درجه است.",
            "posture_observations": [{"region": "shoulder", "observation": "شانه هم‌سطح است."}],
            "not_visible": [],
            "capture_issues": [],
            "limits": [],
        },
        ensure_ascii=False,
    )
    client = QwenLocalClient(model_dir=folder, transport=_ok_transport(bad))
    result = client.analyze(b"image", skip_availability_check=True)
    assert result.image_description == ""
    assert "numeric_claim_rejected" in result.rejected_claims
    assert result.observations  # the clean sentence survives


def test_non_json_answer_is_flagged(tmp_path):
    folder = _model_dir(tmp_path)
    client = QwenLocalClient(model_dir=folder, transport=_ok_transport("این یک متن آزاد است"))
    result = client.analyze(b"image", skip_availability_check=True)
    assert result.status == "invalid_response"
    assert result.reason == "response_not_json"


def test_server_error_does_not_raise(tmp_path):
    folder = _model_dir(tmp_path)

    def broken(url: str, payload: dict, timeout: float) -> dict:
        raise RuntimeError("connection reset")

    client = QwenLocalClient(model_dir=folder, transport=broken)
    result = client.analyze(b"image", skip_availability_check=True)
    assert result.status == "unavailable"
    assert result.reason == "local_vision_failed:RuntimeError"


def test_response_format_is_dropped_for_an_older_server(tmp_path):
    folder = _model_dir(tmp_path)
    seen: list[dict] = []

    def transport(url: str, payload: dict, timeout: float) -> dict:
        seen.append(dict(payload))
        if "response_format" in payload:
            raise urllib.error.HTTPError(url, 400, "unknown field", {}, None)
        return {"choices": [{"message": {"content": VISION_JSON}}]}

    client = QwenLocalClient(model_dir=folder, transport=transport)
    result = client.analyze(b"image", skip_availability_check=True)
    assert result.status == "ok"
    assert len(seen) == 2
    assert "response_format" not in seen[1]


def test_empty_answer_is_reported(tmp_path):
    folder = _model_dir(tmp_path)
    client = QwenLocalClient(model_dir=folder, transport=lambda url, payload, timeout: {"choices": []})
    result = client.analyze(b"image", skip_availability_check=True)
    assert result.status == "unavailable"
    assert result.reason == "server_returned_no_choices"


# --------------------------------------------------------------------------- #
# 4. In-process runtime contract
# --------------------------------------------------------------------------- #
class _FakeRuntime:
    def __init__(self, answer: str = VISION_JSON, error: Exception | None = None) -> None:
        self.answer = answer
        self.error = error
        self.calls: list[tuple[bytes, str]] = []

    def generate(self, image_bytes: bytes, prompt: str) -> str:
        self.calls.append((image_bytes, prompt))
        if self.error is not None:
            raise self.error
        return self.answer


def test_inprocess_runtime_is_used_and_its_failure_is_contained(tmp_path):
    folder = _model_dir(tmp_path)
    runtime = _FakeRuntime()
    client = QwenLocalClient(model_dir=folder, backend="transformers", runtime=runtime)
    result = client.analyze(b"image", skip_availability_check=True)
    assert result.status == "ok"
    assert runtime.calls and runtime.calls[0][0] == b"image"

    failing = QwenLocalClient(
        model_dir=folder,
        backend="transformers",
        runtime=_FakeRuntime(error=LocalModelMissing("generation_failed:RuntimeError")),
    )
    failed = failing.analyze(b"image", skip_availability_check=True)
    assert failed.status == "unavailable"
    assert failed.reason == "generation_failed:RuntimeError"


def test_transformers_runtime_is_imported_lazily():
    assert "torch" not in sys.modules
    runtime = TransformersRuntime("/nonexistent")
    with pytest.raises(LocalModelMissing) as error:
        runtime.generate(b"image", "prompt")
    assert str(error.value).startswith("transformers_missing")


# --------------------------------------------------------------------------- #
# 5. Backend selection keeps Ollama the default
# --------------------------------------------------------------------------- #
def test_default_backend_is_auto(monkeypatch):
    """The app no longer needs to be told which runtime exists."""
    monkeypatch.delenv("POSTURE_AI_LAB_VISION_BACKEND", raising=False)
    client = create_vision_client()
    assert getattr(client, "backend", "") == "auto"
    ok, reason = client.available()  # nothing installed here: still no crash
    assert ok is False and reason


def test_environment_switches_to_the_local_server(monkeypatch, tmp_path):
    folder = _model_dir(tmp_path)
    monkeypatch.setenv("POSTURE_AI_LAB_VISION_BACKEND", "llama_server")
    monkeypatch.setenv("POSTURE_AI_LAB_QWEN_DIR", str(folder))
    client = create_vision_client()
    assert isinstance(client, QwenLocalClient)
    assert client.backend == "llama_server"
    assert client.model_dir == folder


def test_environment_switches_to_the_inprocess_backend(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTURE_AI_LAB_VISION_BACKEND", "transformers")
    monkeypatch.setenv("POSTURE_AI_LAB_QWEN_DIR", str(tmp_path / "qwen"))
    client = create_vision_client()
    assert isinstance(client, QwenLocalClient)
    assert client.backend == "transformers"


# --------------------------------------------------------------------------- #
# 6. The preparation tool
# --------------------------------------------------------------------------- #
class _FileHandler(BaseHTTPRequestHandler):
    payloads = {"/model-Q4_K_M.gguf": b"GGUF-weights", "/mmproj-F16.gguf": b"projector-bytes"}

    def do_GET(self):  # noqa: N802 - stdlib name
        body = self.payloads.get(self.path)
        if body is None:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # noqa: A003
        return


@pytest.fixture
def file_server():
    httpd = HTTPServer(("127.0.0.1", 0), _FileHandler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def test_tool_refuses_a_destination_inside_the_repository(capsys):
    code = prepare_qwen_local.main(["--dest", str(ROOT / "model-cache")])
    assert code == prepare_qwen_local.EXIT_IN_REPO
    assert "inside the repository" in capsys.readouterr().err


def test_tool_refuses_to_download_without_the_flag(tmp_path, file_server, capsys):
    code = prepare_qwen_local.main(
        ["--dest", str(tmp_path / "m"), "--url", f"model.gguf={file_server}/model-Q4_K_M.gguf"]
    )
    assert code == prepare_qwen_local.EXIT_USAGE
    assert "allow-download" in capsys.readouterr().err
    assert not (tmp_path / "m").exists()


def test_tool_downloads_hashes_and_writes_the_manifest(tmp_path, file_server, capsys):
    dest = tmp_path / "models" / "qwen"
    code = prepare_qwen_local.main(
        [
            "--dest", str(dest),
            "--allow-download",
            "--quantisation", "Q4_K_M",
            "--url", f"model-Q4_K_M.gguf={file_server}/model-Q4_K_M.gguf",
            "--url", f"mmproj-F16.gguf={file_server}/mmproj-F16.gguf",
        ]
    )
    assert code == prepare_qwen_local.EXIT_OK
    manifest = read_manifest(dest)
    assert manifest.files["model-Q4_K_M.gguf"] == hashlib.sha256(b"GGUF-weights").hexdigest()
    assert manifest.quantisation == "Q4_K_M"
    assert manifest.licence == "Apache-2.0"
    assert verify_model_dir(dest, check_hashes=True) == (True, None)
    out = capsys.readouterr().out
    assert "llama-server" in out and "--mmproj" in out


def test_tool_check_mode_reports_an_empty_folder(tmp_path, capsys):
    dest = tmp_path / "empty"
    dest.mkdir()
    assert prepare_qwen_local.main(["--dest", str(dest), "--check"]) == prepare_qwen_local.EXIT_UNUSABLE
    assert "manifest_missing" in capsys.readouterr().err


def test_tool_check_mode_accepts_a_prepared_folder(tmp_path, file_server, capsys):
    dest = tmp_path / "models"
    prepare_qwen_local.main(
        [
            "--dest", str(dest), "--allow-download",
            "--url", f"model-Q4_K_M.gguf={file_server}/model-Q4_K_M.gguf",
        ]
    )
    capsys.readouterr()
    assert prepare_qwen_local.main(["--dest", str(dest), "--check", "--json"]) == prepare_qwen_local.EXIT_OK
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "ready"
    assert payload["command"].startswith("llama-server")


# --------------------------------------------------------------------------- #
# 7. The page explains a missing model in Persian, not with a code
# --------------------------------------------------------------------------- #
def test_page_translates_technical_reasons_for_the_reader():
    import sys as _sys

    _sys.path.insert(0, str(ROOT / "src"))
    from posture_ai.lab import web_ui

    page = web_ui.PAGE
    assert "function visionReasonFa" in page
    assert "model_dir_not_configured" in page          # in the mapping, not in the text
    assert "پوشهٔ مدل محلی تنظیم نشده است" in page
    assert "llama_server_unreachable" in page
    assert "سرور محلی llama.cpp پاسخ نمی‌دهد." in page
    markup = page.split("<script>")[0]
    for code in ("ollama_unreachable", "model_dir_not_configured", "transformers_missing"):
        assert code not in markup


# --------------------------------------------------------------------------- #
# 8. End to end: the analysis pipeline talks to a local llama.cpp-style server
# --------------------------------------------------------------------------- #
class _FakeLlamaServer(BaseHTTPRequestHandler):
    """Minimal stand-in for llama-server: /v1/models and /v1/chat/completions."""

    def do_GET(self):  # noqa: N802 - stdlib name
        if self.path == "/v1/models":
            body = json.dumps({"data": [{"id": "Qwen/Qwen3-VL-4B-Instruct"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):  # noqa: N802 - stdlib name
        length = int(self.headers.get("Content-Length", "0"))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        assert payload["messages"][0]["content"][1]["image_url"]["url"].startswith("data:image/jpeg")
        body = json.dumps({"choices": [{"message": {"content": VISION_JSON}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):  # noqa: A003
        return


def test_analysis_uses_the_local_model_end_to_end(tmp_path, monkeypatch):
    from conftest import FixturePoseBackend, synthetic_photo

    folder = _model_dir(tmp_path)
    httpd = HTTPServer(("127.0.0.1", 0), _FakeLlamaServer)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("POSTURE_AI_LAB_VISION_BACKEND", "llama_server")
        monkeypatch.setenv("POSTURE_AI_LAB_QWEN_DIR", str(folder))
        monkeypatch.setenv("POSTURE_AI_LAB_QWEN_SERVER", f"http://127.0.0.1:{httpd.server_address[1]}")

        from posture_ai.lab.assessment_engine import analyze_image

        landmarks = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"
        report = analyze_image(
            synthetic_photo(),
            pose_backend=FixturePoseBackend(landmarks),
            use_vision=True,
            use_silhouette=False,
        )
    finally:
        httpd.shutdown()
        httpd.server_close()

    assert report.vision is not None
    assert report.vision.status == "ok", report.vision.reason
    assert report.vision.model == "qwen3-vl:4b-local"
    assert report.vision.observations
    assert report.vision.image_description
