"""The one path, end to end over HTTP: photos → dossier → storage → program."""
from __future__ import annotations

import base64
import json
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import posture_ai.lab.web_ui as web_ui  # noqa: E402
from conftest import FixturePoseBackend, synthetic_photo  # noqa: E402

LANDMARKS = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "lab.sqlite"))
    monkeypatch.setattr(web_ui, "create_pose_engine", lambda *a, **k: FixturePoseBackend(LANDMARKS))
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _post(server: str, path: str, body: dict) -> dict:
    request = urllib.request.Request(
        server + path, data=json.dumps(body).encode("utf-8"), headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def _photo(index: int = 0, view: str | None = None) -> dict:
    data = synthetic_photo() + bytes([index % 251]) * (index + 1)
    payload = {"image_base64": "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii")}
    if view:
        payload["view"] = view
    return payload


def _dossier_person() -> dict:
    return {
        "person": {"person_key": "p_e2e", "name": "نمونه", "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
        "goals": {
            "goal": "health",
            "experience": "beginner",
            "days_per_week": 3,
            "session_minutes": 45,
            "equipment": "bodyweight",
        },
        "safety": {"red_flags": []},
        "context": {"lab_reported": []},
    }


def test_one_photo_reaches_a_saved_program(server):
    session = _post(server, "/api/capture/set", {})
    assert session["caps"]["soft_cap_total"] == 12
    set_id = session["set_id"]

    added = _post(server, "/api/capture/add", {"set_id": set_id, **_photo(0)})
    assert added["capture"]["state"] == "queued"
    assert len(added["capture"]["sha256"]) == 64

    analysed = _post(server, "/api/capture/analyze", {"set_id": set_id})
    summary = analysed["summary"]
    assert summary["counts"]["total"] == 1
    assert summary["views_ready"], summary
    assert summary["captures"][0]["view"] in {"front", "side", "back"}

    built = _post(server, "/api/dossier", {"set_id": set_id, **_dossier_person()})
    assert built["saved"] is True
    assert built["dossier_id"].startswith("dos_")
    assert built["metrics"], "the dossier must carry the posture rows"
    assert built["content_sha256"]

    program = _post(server, "/api/dossier/program", {"dossier_id": built["dossier_id"]})
    assert program["status"] == "ready"
    assert program["program_id"].startswith("prog_")
    assert program["program"]["days"]
    assert "برنامهٔ تمرینی" in program["markdown"]

    with urllib.request.urlopen(server + "/api/dossier/" + built["dossier_id"]) as response:  # noqa: S310
        stored = json.loads(response.read().decode("utf-8"))
    assert stored["content_sha256"] == built["content_sha256"]
    assert stored["programs"] and stored["programs"][0]["program_id"] == program["program_id"]
    assert stored["dossier"]["person"]["name"] == "", "the display name is hidden by default"


def test_the_same_dossier_reproduces_the_same_program_id(server):
    set_id = _post(server, "/api/capture/set", {})["set_id"]
    _post(server, "/api/capture/add", {"set_id": set_id, **_photo(1)})
    _post(server, "/api/capture/analyze", {"set_id": set_id})
    first = _post(server, "/api/dossier", {"set_id": set_id, **_dossier_person(), "dossier_id": "dos_fixed"})
    second = _post(server, "/api/dossier", {"set_id": set_id, **_dossier_person(), "dossier_id": "dos_fixed"})
    assert first["content_sha256"] == second["content_sha256"]
    program_a = _post(server, "/api/dossier/program", {"dossier_id": "dos_fixed"})
    program_b = _post(server, "/api/dossier/program", {"dossier_id": "dos_fixed"})
    assert program_a["program_id"] == program_b["program_id"]


def test_a_red_flag_stops_the_program_and_refers(server):
    set_id = _post(server, "/api/capture/set", {})["set_id"]
    _post(server, "/api/capture/add", {"set_id": set_id, **_photo(2)})
    _post(server, "/api/capture/analyze", {"set_id": set_id})
    person = _dossier_person()
    person["safety"] = {"red_flags": ["chest_pain"], "medical_clearance": False}
    built = _post(server, "/api/dossier", {"set_id": set_id, **person})
    program = _post(server, "/api/dossier/program", {"dossier_id": built["dossier_id"]})
    assert program["status"] == "withheld_for_safety"
    assert program["program"]["days"] == []
    assert program["withheld_actions_fa"]


def test_deleting_a_dossier_cascades(server):
    set_id = _post(server, "/api/capture/set", {})["set_id"]
    _post(server, "/api/capture/add", {"set_id": set_id, **_photo(3)})
    _post(server, "/api/capture/analyze", {"set_id": set_id})
    built = _post(server, "/api/dossier", {"set_id": set_id, **_dossier_person()})
    request = urllib.request.Request(server + "/api/dossier/" + built["dossier_id"], method="DELETE")
    with urllib.request.urlopen(request) as response:  # noqa: S310
        assert json.loads(response.read().decode("utf-8"))["deleted"] is True
    with pytest.raises(urllib.error.HTTPError) as error:
        urllib.request.urlopen(server + "/api/dossier/" + built["dossier_id"])  # noqa: S310
    assert error.value.code == 404


def test_a_manual_view_can_be_set_over_http(server):
    set_id = _post(server, "/api/capture/set", {})["set_id"]
    added = _post(server, "/api/capture/add", {"set_id": set_id, **_photo(4)})
    capture_id = added["capture"]["capture_id"]
    updated = _post(server, "/api/capture/view", {"set_id": set_id, "capture_id": capture_id, "view": "back"})
    assert updated["capture"]["view"] == "back"
    assert updated["capture"]["view_source"] == "manual"


def test_the_cap_is_enforced_over_http_with_a_code(server, monkeypatch):
    original = web_ui.load_capture_policy
    monkeypatch.setattr(web_ui, "load_capture_policy", lambda *a, **k: {**original(), "soft_cap_total": 1})
    set_id = _post(server, "/api/capture/set", {})["set_id"]
    _post(server, "/api/capture/add", {"set_id": set_id, **_photo(5)})
    with pytest.raises(urllib.error.HTTPError) as error:
        _post(server, "/api/capture/add", {"set_id": set_id, **_photo(6)})
    assert error.value.code == 400
    body = json.loads(error.value.read().decode("utf-8"))
    assert body["error"] == "soft_cap_total"
    assert body["message_fa"]


def _saved_dossier(server, index: int = 7) -> dict:
    set_id = _post(server, "/api/capture/set", {})["set_id"]
    _post(server, "/api/capture/add", {"set_id": set_id, **_photo(index)})
    _post(server, "/api/capture/analyze", {"set_id": set_id})
    return _post(server, "/api/dossier", {"set_id": set_id, **_dossier_person()})


def test_saved_dossiers_can_be_listed_and_reopened(server):
    built = _saved_dossier(server)
    with urllib.request.urlopen(server + "/api/dossier?limit=5") as response:  # noqa: S310
        listed = json.loads(response.read().decode("utf-8"))
    assert listed["total"] >= 1
    row = next(item for item in listed["dossiers"] if item["dossier_id"] == built["dossier_id"])
    assert row["captures"] == 1
    assert row["content_sha256"] == built["content_sha256"]
    assert "name" not in row

    with urllib.request.urlopen(server + "/api/dossier/" + built["dossier_id"]) as response:  # noqa: S310
        reopened = json.loads(response.read().decode("utf-8"))
    assert reopened["content_sha256"] == built["content_sha256"]
    assert reopened["dossier"]["posture"]["metrics"] == built["metrics"]


def test_the_stored_program_is_rebuilt_identically_and_only_written_on_request(server):
    built = _saved_dossier(server, index=8)
    url = server + "/api/dossier/" + built["dossier_id"] + "/program"

    with urllib.request.urlopen(url) as response:  # noqa: S310 - read-only rebuild
        preview = json.loads(response.read().decode("utf-8"))
    assert preview["stored"] is False, "a read must not write a program row"

    written = _post(server, "/api/dossier/" + built["dossier_id"] + "/program", {})
    assert written["stored"] is True
    assert written["program_id"] == preview["program_id"]
    assert written["program"] == preview["program"]

    with urllib.request.urlopen(url) as response:  # noqa: S310
        again = json.loads(response.read().decode("utf-8"))
    assert again["stored"] is True
    assert again["status"] == written["status"]


def test_the_program_path_form_matches_the_body_form(server):
    built = _saved_dossier(server, index=9)
    by_path = _post(server, "/api/dossier/" + built["dossier_id"] + "/program", {})
    by_body = _post(server, "/api/dossier/program", {"dossier_id": built["dossier_id"]})
    assert by_path["program_id"] == by_body["program_id"]
    # The program itself is identical. The attached «why» sheet is not: the first
    # call stored a delivery, so the second one legitimately reports one more
    # previous program in its inputs. The training plan must still match exactly.
    assert by_path["markdown"].split("\n---\n")[0] == by_body["markdown"].split("\n---\n")[0]
    assert "چرا این برنامه" in by_path["markdown"] and "چرا این برنامه" in by_body["markdown"]
    assert by_path["program"] == by_body["program"]


def test_unknown_dossier_ids_answer_404_on_every_program_route(server):
    for method, path in (
        ("GET", "/api/dossier/dos_missing"),
        ("GET", "/api/dossier/dos_missing/program"),
        ("POST", "/api/dossier/dos_missing/program"),
    ):
        request = urllib.request.Request(server + path, method=method)
        if method == "POST":
            request.data = json.dumps({}).encode("utf-8")
            request.add_header("Content-Type", "application/json")
        with pytest.raises(urllib.error.HTTPError) as error:
            urllib.request.urlopen(request)  # noqa: S310
        assert error.value.code == 404, (method, path)
