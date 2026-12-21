"""The refusals of the HTTP surface, tested one by one.

Every function here answers with a code the browser can show. The point of the
file is that a wrong request never reaches a generic 500: each refusal has its own
name, its own Persian sentence and its own status.
"""
from __future__ import annotations

import pytest

from posture_ai.lab import web_ui
from posture_ai.lab.image_service import ImageRejected


@pytest.fixture(autouse=True)
def _db(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "lab.sqlite"))


def test_status_codes_split_not_found_from_bad_input():
    assert web_ui._status_for("dossier_not_found") == 404
    assert web_ui._status_for("person_not_found") == 404
    assert web_ui._status_for("invalid_weeks") == 400
    assert web_ui._status_for("invalid_weeks: 9") == 400


def test_weeks_parameter_accepts_a_range_and_refuses_the_rest():
    assert web_ui._weeks_param(None) is None
    assert web_ui._weeks_param("") is None
    assert web_ui._weeks_param(0) is None
    assert web_ui._weeks_param("4") == 4
    assert web_ui._weeks_param(8) == 8
    for bad in ("9", "0.5", "eight", -1):
        with pytest.raises(ImageRejected) as excinfo:
            web_ui._weeks_param(bad)
        assert "invalid_weeks" in str(excinfo.value)


def test_query_value_reads_only_the_named_key():
    assert web_ui._query_value("/api/dossier?limit=5", "limit") == "5"
    assert web_ui._query_value("/api/dossier?limit=5&show_name=1", "show_name") == "1"
    assert web_ui._query_value("/api/dossier?limit=5", "show_name") is None
    assert web_ui._query_value("/api/dossier", "limit") is None
    assert web_ui._query_value("/api/dossier?limit=", "limit") is None
    # A key that merely contains the wanted name must not match.
    assert web_ui._query_value("/api/dossier?not_limit=9", "limit") is None


def test_every_refusal_speaks_persian():
    assert "پشتیبانی" in web_ui._image_error_fa("unsupported_format:image/gif")
    assert web_ui._image_error_fa("person_not_found")
    # An unknown code still gets a sentence, never an empty string.
    assert web_ui._image_error_fa("something_new") == "تصویر پذیرفته نشد."


def test_missing_ids_are_refused_before_the_database_is_opened():
    with pytest.raises(ImageRejected) as excinfo:
        web_ui.dossier_get_payload("")
    assert str(excinfo.value) == "missing_dossier"
    with pytest.raises(ImageRejected):
        web_ui.dossier_delete_payload("")
    with pytest.raises(ImageRejected):
        web_ui.person_delete_payload("  ")


def test_unknown_records_are_not_found_not_crashes():
    with pytest.raises(ImageRejected) as excinfo:
        web_ui.dossier_get_payload("d_missing")
    assert str(excinfo.value) == "dossier_not_found"
    with pytest.raises(ImageRejected) as excinfo:
        web_ui.person_delete_payload("p_missing")
    assert str(excinfo.value) == "person_not_found"
    with pytest.raises(ImageRejected) as excinfo:
        web_ui.coach_profile_payload("p_missing")
    assert str(excinfo.value) == "person_not_found"
    # Deleting an unknown dossier is idempotent: the answer says it deleted nothing.
    assert web_ui.dossier_delete_payload("d_missing")["deleted"] is False


def test_feedback_refuses_a_word_outside_the_four():
    with pytest.raises(ImageRejected) as excinfo:
        web_ui.coach_feedback_save("p_any", {"felt": "amazing"})
    assert str(excinfo.value) == "invalid_feedback"
    with pytest.raises(ImageRejected) as excinfo:
        web_ui.coach_feedback_save("", {"felt": "fine"})
    assert str(excinfo.value) == "missing_person"


def test_history_says_disabled_when_no_database_is_configured(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_DB", raising=False)
    assert web_ui.history(limit=3) == {"enabled": False, "runs": []}


def test_history_lists_runs_once_a_database_exists():
    payload = web_ui.history(limit=3)
    assert payload["enabled"] is True
    assert isinstance(payload["runs"], list)


def test_dossier_list_clamps_the_limit():
    payload = web_ui.dossier_list_payload(limit=500)
    assert payload["limit"] == 100
    assert payload["dossiers"] == []


def test_the_segmentation_fallback_survives_a_broken_policy(monkeypatch):
    import posture_ai.lab.image_service as image_service

    monkeypatch.setattr(image_service, "load_policy", lambda *a, **k: {"segmentation": {"backend": "b"}})
    assert web_ui._policy_backend() == "b"

    def explode(*a, **k):
        raise RuntimeError("policy on fire")

    monkeypatch.setattr(image_service, "load_policy", explode)
    assert web_ui._policy_backend() == "mediapipe_selfie_segmentation"


def test_main_binds_loopback_by_default_and_announces_server_mode(monkeypatch, capsys):
    class FakeServer:
        server_address = ("127.0.0.1", 9999)

        def serve_forever(self):
            raise KeyboardInterrupt

    monkeypatch.setenv("POSTURE_AI_LAB_HOST", "127.0.0.1")
    # main() lives in the server module and binds the name it can see there.
    monkeypatch.setattr(
        web_ui.server,
        "make_server",
        lambda host=None, port=None, rate_limiter=None: FakeServer(),
    )
    assert web_ui.main() == 0
    out = capsys.readouterr().out
    assert "http://127.0.0.1:9999" in out
    assert "stopped" in out
    assert "warning" not in out
    assert "server mode" not in out

    # A network bind with a token says so; without one it says the API is open.
    monkeypatch.setenv("POSTURE_AI_LAB_HOST", "0.0.0.0")
    monkeypatch.delenv("POSTURE_AI_LAB_TOKEN", raising=False)
    monkeypatch.setenv("POSTURE_AI_LAB_ALLOW_NO_AUTH", "1")
    assert web_ui.main() == 0
    out = capsys.readouterr().out
    assert "without a token" in out

    monkeypatch.setenv("POSTURE_AI_LAB_TOKEN", "s3cret")
    assert web_ui.main() == 0
    out = capsys.readouterr().out
    assert "server mode" in out
    assert "bearer token" in out
