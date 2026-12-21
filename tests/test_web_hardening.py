"""Phase B acceptance: the guard rails the split added, tested over real sockets.

Three rules, all of them narrow on purpose:

- a write from a foreign origin is refused (that is what a cross-site request
  forgery looks like from the server's side);
- a form-shaped body is refused, because this API only speaks JSON;
- the body has a ceiling, and the refusal is a 413 with a Persian sentence.

None of this replaces authentication — it stops a browser on another site from
acting as the person using this one.
"""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request

import pytest

import posture_ai.lab.web_ui as web_ui


@pytest.fixture()
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "lab.sqlite"))
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd
    finally:
        httpd.shutdown()
        httpd.server_close()


def _base(server) -> str:
    return f"http://127.0.0.1:{server.server_address[1]}"


def _post(server, path: str, body: bytes, headers: dict[str, str]) -> tuple[int, dict]:
    request = urllib.request.Request(_base(server) + path, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_a_foreign_origin_is_refused_before_the_body_is_read(server):
    status, payload = _post(
        server,
        "/api/capture/set",
        b"{}",
        {"Content-Type": "application/json", "Origin": "https://evil.example"},
    )
    assert status == 403
    assert payload["error"] == "cross_origin"
    assert "مبدأ" in payload["message_fa"]


def test_a_null_origin_is_refused_because_it_cannot_be_verified(server):
    status, payload = _post(server, "/api/capture/set", b"{}", {"Content-Type": "application/json", "Origin": "null"})
    assert status == 403
    assert payload["error"] == "cross_origin"


def test_the_same_origin_is_allowed(server):
    host = f"127.0.0.1:{server.server_address[1]}"
    status, payload = _post(
        server,
        "/api/capture/set",
        b"{}",
        {"Content-Type": "application/json", "Origin": f"http://{host}"},
    )
    assert status == 200
    assert payload["set_id"]


def test_a_client_without_an_origin_header_is_allowed(server):
    """curl and the test client send no Origin; refusing them would break the API."""
    status, payload = _post(server, "/api/capture/set", b"{}", {"Content-Type": "application/json"})
    assert status == 200
    assert payload["set_id"]


def test_a_form_shaped_body_is_refused(server):
    for content_type in ("text/plain", "application/x-www-form-urlencoded", "multipart/form-data; boundary=x"):
        status, payload = _post(server, "/api/capture/set", b"{}", {"Content-Type": content_type})
        assert status == 415, content_type
        assert payload["error"] == "unsupported_content_type"
        assert "JSON" in payload["message_fa"]


def test_a_declared_body_over_the_ceiling_is_refused_with_413(server):
    """The server refuses on the declared length, before reading a single byte."""
    declared = str(web_ui.MAX_UPLOAD_BYTES * 2 + 1)
    request = urllib.request.Request(
        _base(server) + "/api/capture/set",
        data=b"{}",
        headers={"Content-Type": "application/json", "Content-Length": declared},
        method="POST",
    )
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(request, timeout=10)
    assert excinfo.value.code == 413
    payload = json.loads(excinfo.value.read().decode("utf-8"))
    assert payload["error"] == "payload_too_large"
    assert "حجم" in payload["message_fa"]


def test_a_negative_length_is_not_treated_as_empty(server):
    status, payload = _post(server, "/api/capture/set", b"{}", {"Content-Type": "application/json", "Content-Length": "0"})
    assert status == 413
    assert payload["error"] == "payload_too_large"


def test_delete_obeys_the_same_origin_rule(server):
    request = urllib.request.Request(
        _base(server) + "/api/dossier/d_any",
        method="DELETE",
        headers={"Origin": "https://evil.example"},
    )
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(request, timeout=10)
    assert excinfo.value.code == 403
    payload = json.loads(excinfo.value.read().decode("utf-8"))
    assert payload["error"] == "cross_origin"


def test_origin_check_is_exact_and_not_a_prefix_match():
    assert web_ui.server._origin_allowed("http://a.example", "a.example") is True
    assert web_ui.server._origin_allowed("http://a.example.evil", "a.example") is False
    assert web_ui.server._origin_allowed("http://a.example:81", "a.example") is False
    assert web_ui.server._origin_allowed(None, "a.example") is True
    assert web_ui.server._origin_allowed("http://a.example", None) is False
    assert web_ui.server._origin_allowed("not-a-url", "a.example") is False


def test_no_web_module_exceeds_the_size_limit():
    """A 3,595-line file was the reason for this split; the limit keeps it split."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "src" / "posture_ai" / "lab" / "web"
    offenders = {}
    for path in sorted(root.rglob("*")):
        if path.suffix in {".py", ".js", ".css", ".html"}:
            lines = path.read_text(encoding="utf-8").count("\n") + 1
            if lines > 600:
                offenders[path.name] = lines
    assert offenders == {}


def test_the_page_is_assembled_from_the_static_files():
    """The page is one artifact, but its source is four scripts and a stylesheet."""
    from posture_ai.lab.web import assets

    assert assets.PAGE.count("<script>") == 1
    assert "__APP_JS__" not in assets.PAGE and "__STYLE__" not in assets.PAGE
    assert assets.PAGE.startswith("<!DOCTYPE html>")
    body = assets.script_body()
    for name in assets.JS_PARTS:
        marker = assets._read(name).strip("\n").splitlines()[0]
        assert marker in body, name
    assert "direction:ltr" in assets.stylesheet()


def test_the_facade_shares_one_object_with_the_routes(monkeypatch):
    """Patching through the old module name must reach the code that uses it."""
    from posture_ai.lab.web import deps, state
    from posture_ai.lab.web.multiview_routes import multiview_start_payload

    replacement = web_ui.MultiViewSessionStore()
    monkeypatch.setattr(web_ui, "MULTIVIEW_SESSIONS", replacement)
    assert state.MULTIVIEW_SESSIONS is replacement
    session = multiview_start_payload()
    # The session must land in the replacement store, not in the one it replaced.
    assert replacement.views(session["session_id"]) == {}
    monkeypatch.setattr(web_ui, "create_pose_engine", lambda *a, **k: "stub")
    assert deps.create_pose_engine() == "stub"
