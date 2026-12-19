import json
import threading
import urllib.error
import urllib.request

import pytest

import posture_ai.lab.web_ui as web_ui


@pytest.fixture
def server(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LLM_BACKEND", raising=False)
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _get(base: str, path: str):
    with urllib.request.urlopen(base + path) as response:  # noqa: S310 - local test server
        return response.status, response.read().decode("utf-8")


def _post(base: str, path: str, payload: dict):
    request = urllib.request.Request(
        base + path,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request) as response:  # noqa: S310
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def coach_profile() -> dict:
    return {
        "goal": "hypertrophy",
        "experience": "beginner",
        "days_per_week": 3,
        "session_minutes": 60,
        "equipment": "dumbbells",
        "age_band": "adult_18_39",
    }


def test_coach_page_is_served(server):
    status, body = _get(server, "/coach")
    assert status == 200
    assert 'dir="rtl"' in body
    assert "/api/coach/program" in body
    assert "ابزار پزشکی نیست" in body


def test_coach_options_are_exposed(server):
    status, body = _get(server, "/api/coach/options")
    payload = json.loads(body)
    assert status == 200
    goal_ids = [item["id"] for item in payload["goals"]]
    assert set(goal_ids) == {
        "health",
        "corrective",
        "general_fitness",
        "fat_loss",
        "hypertrophy",
        "strength",
    }
    # سلامت اول: ابزارهای سلامت پیش از اهداف عملکردی می‌آیند.
    assert goal_ids[:2] == ["health", "corrective"]
    assert goal_ids[-1] == "strength"
    assert {item["id"] for item in payload["equipment"]} == {
        "bodyweight",
        "dumbbells",
        "barbell",
        "machines",
        "full_gym",
    }
    assert payload["session_minutes"] == [30, 45, 60, 75, 90]
    assert any(item["severity"] == "absolute" for item in payload["red_flags"])


def test_llm_status_reports_a_disabled_model(server):
    status, body = _get(server, "/api/coach/llm")
    payload = json.loads(body)
    assert status == 200
    assert payload["available"] is False
    assert payload["config"]["backend"] == "none"
    assert payload["reason_fa"]


def test_program_endpoint_builds_a_week(server):
    status, payload = _post(server, "/api/coach/program", {"profile": coach_profile()})
    assert status == 200
    program = payload["program"]
    assert program["status"] == "ready"
    assert len(program["days"]) == 3
    assert program["days"][0]["exercises"]
    assert "وضعیت ایمنی" in payload["markdown"]
    assert "ابزار پزشکی نیست" in payload["markdown"]


def test_program_endpoint_withholds_for_a_red_flag(server):
    profile = coach_profile()
    profile["red_flags"] = ["chest_pain"]
    status, payload = _post(server, "/api/coach/program", {"profile": profile})
    assert status == 200
    program = payload["program"]
    assert program["status"] == "withheld_for_safety"
    assert program["days"] == []
    assert program["withheld"]["reason_fa"]


def test_program_endpoint_accepts_a_posture_report(server):
    posture = {
        "quality": {"status": "q2_acceptable"},
        "measurements": [
            {"id": "F01", "status": "valid", "value": 4.0, "unit": "degrees"},
            {"id": "F02", "status": "not_assessable", "value": None, "reason": "landmark_missing:left_hip"},
        ],
    }
    status, payload = _post(
        server, "/api/coach/program", {"profile": coach_profile(), "posture_report": posture}
    )
    assert status == 200
    assert payload["program"]["posture"]["used"] is True


def test_narrative_endpoint_returns_the_template_without_a_model(server):
    status, payload = _post(
        server,
        "/api/coach/narrative",
        {"profile": coach_profile(), "use_model": False},
    )
    assert status == 200
    narrative = payload["narrative"]
    assert narrative["source"] == "template"
    assert narrative["summary_fa"]
    assert "بدون مدل زبانی" in narrative["notice_fa"]


def test_invalid_profile_is_a_400(server):
    profile = coach_profile()
    profile["days_per_week"] = 9
    status, payload = _post(server, "/api/coach/program", {"profile": profile})
    assert status == 400
    assert payload["error"] == "coach_input_invalid"
    assert payload["message_fa"]


def test_broken_posture_report_is_a_400(server):
    status, payload = _post(
        server,
        "/api/coach/program",
        {"profile": coach_profile(), "posture_report": {"measurements": []}},
    )
    assert status == 400
    assert payload["error"] == "coach_input_invalid"
