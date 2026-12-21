"""Phase F acceptance: who gets in, how often, and what the log may say.

Three behaviours, three tests groups:

* loopback is unchanged (no token, every existing test still passes untouched);
* a network bind without a token refuses to start, and with one it answers 401 to a
  caller who does not send it — ``/api/health`` stays open for a monitor;
* the rate limit is a 429 in the wire vocabulary, counted in the database;
* the structured log drops every key it does not know and hashes the identifiers
  it does accept.
"""
from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request

import pytest

from posture_ai.lab import structured_log
from posture_ai.lab.web import server as web_server
from posture_ai.lab.web.auth import (
    AUTH_REQUIRED_FA,
    RATE_LIMIT_FA,
    AuthConfigError,
    PersistentRateLimiter,
    bearer_from_header,
    caller_bucket,
    check_startup,
    enforce_token,
    rate_limit_config,
    require_auth,
    token_matches,
)


# --------------------------------------------------------------------------- #
# The rule itself
# --------------------------------------------------------------------------- #
def test_loopback_is_local_mode_and_network_is_server_mode():
    for host in ("127.0.0.1", "localhost", "::1", ""):
        assert require_auth(host) is False
    for host in ("0.0.0.0", "192.168.1.10", "lab.example.org"):
        assert require_auth(host) is True


def test_a_network_bind_without_a_token_refuses_to_start():
    with pytest.raises(AuthConfigError) as excinfo:
        check_startup("0.0.0.0", {})
    assert "POSTURE_AI_LAB_TOKEN" in str(excinfo.value)


def test_the_escape_hatch_is_explicit_and_loopback_never_needs_it():
    check_startup("0.0.0.0", {"POSTURE_AI_LAB_ALLOW_NO_AUTH": "1"})
    check_startup("0.0.0.0", {"POSTURE_AI_LAB_TOKEN": "s3cret"})
    check_startup("127.0.0.1", {})


def test_the_opt_out_opens_the_api_but_a_token_still_enforces_it():
    assert enforce_token("127.0.0.1", {"POSTURE_AI_LAB_TOKEN": "s3cret"}) is False
    assert enforce_token("0.0.0.0", {}) is False  # check_startup refuses this case
    assert enforce_token("0.0.0.0", {"POSTURE_AI_LAB_TOKEN": "s3cret"}) is True
    assert enforce_token(
        "0.0.0.0", {"POSTURE_AI_LAB_ALLOW_NO_AUTH": "1"}
    ) is False


def test_an_open_network_server_answers_without_a_token(monkeypatch):
    """The opt-in must actually work, not only silence the startup refusal."""
    monkeypatch.delenv("POSTURE_AI_LAB_TOKEN", raising=False)
    monkeypatch.setenv("POSTURE_AI_LAB_ALLOW_NO_AUTH", "1")
    server = web_server.make_server("0.0.0.0", 0)
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, payload = _get(f"{base}/api/options")
        assert status == 200
        assert "goals" in payload
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_make_server_refuses_a_network_bind_without_a_token(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_TOKEN", raising=False)
    monkeypatch.delenv("POSTURE_AI_LAB_ALLOW_NO_AUTH", raising=False)
    with pytest.raises(AuthConfigError):
        web_server.make_server("0.0.0.0", 0)


def test_token_comparison_is_constant_time_and_rejects_empty():
    assert token_matches("abc", "abc") is True
    assert token_matches("abd", "abc") is False
    assert token_matches("", "") is False
    assert token_matches("anything", "") is False


def test_the_bearer_header_is_read_exactly():
    assert bearer_from_header("Bearer abc123") == "abc123"
    assert bearer_from_header("bearer  abc123 ") == "abc123"
    assert bearer_from_header("Basic abc123") == ""
    assert bearer_from_header("") == ""


def test_the_rate_limit_config_falls_back_instead_of_crashing():
    assert rate_limit_config({})[0] > 0
    assert rate_limit_config({"POSTURE_AI_LAB_RATE_LIMIT": "oops"})[0] > 0
    assert rate_limit_config({"POSTURE_AI_LAB_RATE_LIMIT": "7"})[0] == 7


# --------------------------------------------------------------------------- #
# On the wire
# --------------------------------------------------------------------------- #
def _serve(monkeypatch, *, token: str, limiter=None):  # noqa: ANN001, ANN202
    monkeypatch.setenv("POSTURE_AI_LAB_TOKEN", token)
    monkeypatch.setenv("POSTURE_AI_LAB_ALLOW_NO_AUTH", "1")
    # ``0.0.0.0`` selects server mode; binding it in a test is fine on Linux.
    server = web_server.make_server("0.0.0.0", 0, rate_limiter=limiter)
    import threading

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


def _get(url: str, token: str = "") -> tuple[int, dict]:
    request = urllib.request.Request(url, headers={})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8"))


def test_a_caller_without_the_token_is_refused_but_health_is_open(monkeypatch):
    server, thread = _serve(monkeypatch, token="s3cret")
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        status, payload = _get(f"{base}/api/health")
        assert status == 200

        status, payload = _get(f"{base}/api/options")
        assert status == 401
        assert payload["error"] == "auth_required"
        assert payload["message_fa"] == AUTH_REQUIRED_FA

        status, payload = _get(f"{base}/api/options", token="s3cret")
        assert status == 200
        assert "goals" in payload and "training_days" in payload
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_the_limit_is_a_429_in_the_same_vocabulary(monkeypatch, tmp_path):
    limiter = PersistentRateLimiter(str(tmp_path / "rate.sqlite"))
    limiter.limit = 1
    server, thread = _serve(monkeypatch, token="s3cret", limiter=limiter)
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        first_status, _ = _get(f"{base}/api/options", token="s3cret")
        assert first_status == 200
        second_status, payload = _get(f"{base}/api/options", token="s3cret")
        assert second_status == 429
        assert payload["error"] == "rate_limited"
        assert payload["message_fa"] == RATE_LIMIT_FA
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_the_bucket_is_a_hash_and_the_table_cannot_reverse_it(tmp_path):
    from posture_ai.lab.database.repository import LabRepository

    limiter = PersistentRateLimiter(str(tmp_path / "rate.sqlite"))
    limiter.check("10.1.2.3:tok")
    limiter.close()

    repository = LabRepository(tmp_path / "rate.sqlite")
    try:
        buckets = [row[0] for row in repository.connection.execute("SELECT bucket FROM rate_limit_events")]
        assert buckets and all(bucket.startswith("rl_") for bucket in buckets)
        assert all("10.1.2.3" not in bucket for bucket in buckets)
        assert caller_bucket("10.1.2.3:tok") in buckets
    finally:
        repository.close()


# --------------------------------------------------------------------------- #
# The log
# --------------------------------------------------------------------------- #
def test_an_unknown_key_is_dropped_and_identifiers_are_hashed(caplog):
    with caplog.at_level(logging.INFO, logger=structured_log.LOGGER_NAME):
        line = structured_log.event(
            "program_built",
            person_ref="p_demo",
            route="/api/coach/program",
            status=200,
            name="نام واقعی",
            note_fa="یادداشت",
        )
    payload = json.loads(line)
    assert payload["event"] == "program_built"
    assert payload["route"] == "/api/coach/program"
    assert payload["status"] == 200
    assert "name" not in payload and "note_fa" not in payload
    assert payload["person_ref"].startswith("ref_")
    assert "p_demo" not in line
    assert caplog.records  # it really went through logging


def test_the_same_identifier_hashes_to_the_same_reference():
    assert structured_log.reference("p_demo") == structured_log.reference("p_demo")
    assert structured_log.reference("p_demo") != structured_log.reference("p_other")
    assert structured_log.reference("") == ""


def test_a_long_value_is_truncated_not_dumped():
    line = structured_log.event("note", detail="x" * 5000)
    payload = json.loads(line)
    assert len(payload["detail"]) <= 200


def test_a_request_logs_its_route_and_hashes_the_person_segment(caplog, monkeypatch):
    """The log says which route was used; the identifier inside it is hashed."""
    from posture_ai.lab import structured_log as logging_module

    server, thread = _serve(monkeypatch, token="s3cret")
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        with caplog.at_level(logging.INFO, logger=logging_module.LOGGER_NAME):
            _get(f"{base}/api/coach/p_secret_person/profile", token="s3cret")
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()

    lines = [json.loads(record.getMessage()) for record in caplog.records if record.getMessage().startswith("{")]
    requests = [line for line in lines if line["event"] == "request"]
    assert requests
    joined = json.dumps(requests, ensure_ascii=False)
    assert "p_secret_person" not in joined
    assert any(line["route"] == "/api/coach/<key>/profile" for line in requests)
