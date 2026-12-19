"""HTTP contract tests for the optional FastAPI adapter."""
from __future__ import annotations

from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI, Header  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from posture_ai.coach.api import create_router  # noqa: E402
from posture_ai.coach.badane import to_badane_catalog  # noqa: E402
from posture_ai.coach.policy import RED_FLAGS  # noqa: E402


def _client(**kwargs: Any) -> TestClient:
    app = FastAPI()
    app.include_router(create_router(**kwargs), prefix="/api/v1")
    return TestClient(app)


def _profile(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "goal": "hypertrophy",
        "experience": "beginner",
        "days_per_week": 3,
        "session_minutes": 60,
        "equipment": "dumbbells",
        "age_band": "adult_18_39",
        "red_flags": [],
        "medical_clearance": False,
        "include_posture_emphasis": True,
    }
    data.update(overrides)
    return data


def _body(**overrides: Any) -> dict[str, Any]:
    return {"profile": _profile(**overrides)}


def test_options_are_persian_labels_only():
    client = _client()
    response = client.get("/api/v1/coach/options")
    assert response.status_code == 200
    data = response.json()

    assert {item["value"] for item in data["goals"]} >= {"hypertrophy", "strength"}
    assert len(data["red_flags"]) == len(RED_FLAGS)
    assert data["days_per_week"] == {"min": 2, "max": 6, "default": 3}
    assert data["session_minutes"] == [30, 45, 60, 75, 90]
    assert data["notice_fa"]
    assert "profile" not in data


def test_program_returns_the_badane_shape():
    client = _client()
    response = client.post("/api/v1/coach/program", json=_body())
    assert response.status_code == 200
    data = response.json()

    assert data["status"] == "ready"
    program = data["program"]
    assert program["id"].startswith("coach_")
    assert program["daysPerWeek"] == len(program["sessions"]) == 3
    assert data["notice_fa"]

    catalog_ids = {row["id"] for row in to_badane_catalog()}
    for session in program["sessions"]:
        for item in session["exercises"]:
            assert item["exerciseId"] in catalog_ids


def test_raw_format_is_available_for_other_clients():
    client = _client()
    response = client.post(
        "/api/v1/coach/program",
        json={**_body(), "format": "raw"},
    )
    assert response.status_code == 200
    program = response.json()["program"]
    assert program["program_id"].startswith("coach_")
    assert "days" in program and "sessions" not in program


def test_withheld_program_is_a_200_with_no_sessions():
    client = _client()
    response = client.post(
        "/api/v1/coach/program",
        json=_body(red_flags=["chest_pain"]),
    )
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "withheld_for_safety"
    assert data["program"]["sessions"] == []
    assert data["program"]["coach"]["withheldReasonsFa"]


def test_invalid_profile_is_a_persian_422():
    client = _client()
    response = client.post("/api/v1/coach/program", json=_body(days_per_week=9))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "coach_input_invalid"
    assert any("\u0600" <= ch <= "\u06ff" for ch in detail["message_fa"])


def test_unknown_field_is_rejected():
    client = _client()
    response = client.post(
        "/api/v1/coach/program",
        json=_body(national_id="0012345678"),
    )
    assert response.status_code == 422


def test_invalid_posture_is_rejected_not_silently_dropped():
    client = _client()
    response = client.post(
        "/api/v1/coach/program",
        json={**_body(), "posture": {"measurements": [{"id": "F01", "status": "valid"}]}},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "coach_posture_invalid"


def test_valid_posture_is_used():
    client = _client()
    posture = {
        "view": "front",
        "measurements": [
            {"id": "F01", "status": "valid", "value": 12.0, "unit": "deg"},
        ],
    }
    response = client.post("/api/v1/coach/program", json={**_body(), "posture": posture})
    assert response.status_code == 200
    coach = response.json()["program"]["coach"]
    assert coach["postureUsed"] is True


def test_auth_can_be_required():
    client = _client(require_auth=True)
    response = client.post("/api/v1/coach/program", json=_body())
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "auth_required"

    # options stay public: the form must render before login
    assert client.get("/api/v1/coach/options").status_code == 200


def test_daily_cap_is_per_user():
    def current_user(x_user: str = Header("")) -> str:
        return x_user

    client = _client(
        current_user=current_user,
        require_auth=True,
        max_programs_per_day=2,
    )

    for _ in range(2):
        ok = client.post(
            "/api/v1/coach/program", json=_body(), headers={"X-User": "u1"}
        )
        assert ok.status_code == 200

    blocked = client.post(
        "/api/v1/coach/program", json=_body(), headers={"X-User": "u1"}
    )
    assert blocked.status_code == 429
    assert blocked.json()["detail"]["code"] == "coach_rate_limited"

    other = client.post(
        "/api/v1/coach/program", json=_body(), headers={"X-User": "u2"}
    )
    assert other.status_code == 200


def test_unknown_format_is_rejected_before_building():
    client = _client(max_programs_per_day=1)
    response = client.post(
        "/api/v1/coach/program",
        json={**_body(), "format": "xml"},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "coach_format_invalid"

    # the invalid call did not spend the daily slot
    assert client.post("/api/v1/coach/program", json=_body()).status_code == 200
