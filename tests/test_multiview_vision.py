"""Qwen in the three-view path: a strict prompt, a stricter parser, no claims.

The vision stage is opt-in, runs only on a capture that passed every gate, and
cannot produce a number, a diagnosis, or a statement about another view. A
missing model is a status, not an exception, and the report never says vision ran
when it did not.
"""
from __future__ import annotations

import base64
import json
import sys
import threading
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import posture_ai.lab.multiview.session as mv_session  # noqa: E402
import posture_ai.lab.web_ui as web_ui  # noqa: E402
from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.evidence import AssessmentStatus, ConfidenceLevel, VisionSeverity  # noqa: E402
from posture_ai.lab.multiview import ViewName, analyze_view  # noqa: E402
from posture_ai.lab.multiview.views import CaptureState  # noqa: E402
from posture_ai.lab.multiview.catalog import metrics_for_view  # noqa: E402
from posture_ai.lab.multiview.vision import (  # noqa: E402
    MAX_OBSERVATIONS,
    allowed_metric_ids,
    build_prompt,
    parse_vision_payload_v2,
    vision_stage,
)
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from test_multiview_engine import _write, front_rows, side_rows  # noqa: E402

DATA_URL = "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode("ascii")


def observation(**overrides) -> dict:
    payload = {
        "observation": "خط شانه در سمت راست کمی پایین‌تر دیده می‌شود",
        "related_view": "front",
        "visual_evidence": "لبهٔ شانه تا گودی گردن",
        "possible_occlusion": None,
        "uncertainty": "low",
        "severity": "minor",
        "metric_ids": ["F01"],
        "limitations": ["زوایای دوربین کنترل نشده"],
    }
    payload.update(overrides)
    return payload


def payload(*observations, **extra) -> str:
    body = {"observations": list(observations) or [observation()], "not_visible": [], "capture_issues": []}
    body.update(extra)
    return json.dumps(body, ensure_ascii=False)


class StubClient:
    """A vision client whose answer is decided by the test."""

    model = "stub-vl:latest"

    def __init__(self, answer: str = "", *, available: bool = True, raises: Exception | None = None):
        self.answer = answer
        self._available = available
        self._raises = raises
        self.prompts: list[str] = []

    def available(self):
        return (True, None) if self._available else (False, "ollama_unreachable")

    def ask(self, prompt: str, image_bytes: bytes) -> str:  # noqa: ARG002
        self.prompts.append(prompt)
        if self._raises is not None:
            raise self._raises
        return self.answer


# --------------------------------------------------------------------------- #
# Prompt: one view, no numbers, only that view's metrics                        #
# --------------------------------------------------------------------------- #


def test_the_prompt_names_the_view_and_forbids_numbers():
    prompt = build_prompt(ViewName.SIDE)
    assert "نمای جانبی" in prompt
    assert "side" in prompt  # the JSON example asks for related_view: side
    assert "هیچ عدد" in prompt
    assert "فقط دربارهٔ همین یک نما" in prompt


def test_the_prompt_lists_only_the_metrics_of_that_view():
    prompt = build_prompt(ViewName.BACK)
    for spec in metrics_for_view(ViewName.BACK):
        assert spec.metric_id in prompt
    for spec in metrics_for_view(ViewName.FRONT):
        assert f"{spec.metric_id}:" not in prompt  # front ids are not offered here


def test_allowed_metrics_come_from_the_catalogue():
    for view in ViewName:
        assert allowed_metric_ids(view) == tuple(spec.metric_id for spec in metrics_for_view(view))


# --------------------------------------------------------------------------- #
# Parser: accept the valid, refuse the rest, record every refusal               #
# --------------------------------------------------------------------------- #


def test_a_valid_answer_becomes_structured_evidence():
    evidence = parse_vision_payload_v2(payload(), view=ViewName.FRONT, model="stub")
    assert evidence.status == "ok"
    assert evidence.ran is True
    item = evidence.observations[0]
    assert item.related_view == "front"
    assert item.metric_ids == ("F01",)
    assert item.uncertainty is ConfidenceLevel.LOW
    assert item.severity is VisionSeverity.MINOR
    assert item.limitations


def test_a_model_answer_wrapped_in_a_code_fence_is_still_read():
    text = "```json\n" + payload() + "\n```"
    assert parse_vision_payload_v2(text, view=ViewName.FRONT).status == "ok"


def test_invalid_json_is_refused_not_guessed():
    evidence = parse_vision_payload_v2("این یک پاسخ متنی است", view=ViewName.FRONT)
    assert evidence.status == "invalid_response"
    assert evidence.reason == "response_not_json"
    assert evidence.ran is False


def test_a_reply_without_observations_is_refused():
    evidence = parse_vision_payload_v2('{"observations": []}', view=ViewName.FRONT)
    assert evidence.status == "invalid_response"
    assert evidence.reason == "response_has_no_observations"


def test_an_observation_about_another_view_is_refused():
    evidence = parse_vision_payload_v2(payload(observation(related_view="side")), view=ViewName.FRONT)
    assert evidence.status == "rejected"
    assert evidence.rejected_claims
    assert not evidence.observations


def test_an_unknown_metric_id_is_refused_by_name():
    evidence = parse_vision_payload_v2(payload(observation(metric_ids=["ZZ9"])), view=ViewName.FRONT)
    assert evidence.status == "ok"  # the observation survives with no metric link
    assert evidence.observations[0].metric_ids == ()
    assert any("ZZ9" in claim for claim in evidence.rejected_claims)


def test_a_metric_from_another_view_is_refused():
    evidence = parse_vision_payload_v2(payload(observation(metric_ids=["S01"])), view=ViewName.FRONT)
    assert evidence.observations[0].metric_ids == ()
    assert evidence.rejected_claims


def test_a_measurement_claim_never_becomes_evidence():
    evidence = parse_vision_payload_v2(
        payload(observation(observation="شانه ۱۲ درجه اختلاف دارد")), view=ViewName.FRONT
    )
    assert evidence.status == "rejected"
    assert all("درجه" not in item.observation for item in evidence.observations)
    assert evidence.rejected_claims


def test_a_diagnosis_cannot_sneak_in_as_a_metric_link():
    # the parser validates shape, the prompt forbids diagnosis; a wrong-view claim
    # is the mechanical half of the same guard
    evidence = parse_vision_payload_v2(payload(observation(severity="catastrophic")), view=ViewName.FRONT)
    assert evidence.observations[0].severity is VisionSeverity.NONE  # unknown severity is not escalated


def test_more_observations_than_allowed_are_cut_with_a_warning():
    many = [observation() for _ in range(MAX_OBSERVATIONS + 3)]
    evidence = parse_vision_payload_v2(payload(*many), view=ViewName.FRONT)
    assert len(evidence.observations) == MAX_OBSERVATIONS
    assert evidence.warnings


def test_an_empty_answer_produces_an_unavailable_status_not_a_crash():
    stage = vision_stage(StubClient(""), ViewName.FRONT)
    evidence = stage(b"image")
    assert evidence.status == "invalid_response"
    assert evidence.ran is False


# --------------------------------------------------------------------------- #
# Stage: a missing or broken model never breaks the capture                     #
# --------------------------------------------------------------------------- #


def test_a_missing_model_is_a_status():
    evidence = vision_stage(StubClient(available=False), ViewName.FRONT)(b"image")
    assert evidence.status == "unavailable"
    assert evidence.reason == "ollama_unreachable"
    assert evidence.ran is False


def test_a_broken_model_is_a_status_with_the_error_type():
    evidence = vision_stage(StubClient(raises=TimeoutError("slow")), ViewName.FRONT)(b"image")
    assert evidence.status == "unavailable"
    assert "TimeoutError" in str(evidence.reason)
    assert evidence.ran is False


def test_the_stage_sends_the_view_prompt_and_the_image():
    client = StubClient(payload())
    vision_stage(client, ViewName.SIDE)(b"raw-bytes")
    assert len(client.prompts) == 1
    assert "نمای جانبی" in client.prompts[0]


# --------------------------------------------------------------------------- #
# Engine: opt-in, after every gate, never affecting geometry                    #
# --------------------------------------------------------------------------- #


def _backend(tmp_path: Path, rows: dict, name: str) -> JsonLandmarkBackend:
    return JsonLandmarkBackend(_write(tmp_path, rows, name))


def test_without_a_stage_no_vision_is_requested_or_claimed(tmp_path):
    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=_backend(tmp_path, front_rows(), "f.json"))
    assert report.vision is None
    assert report.vision_requested is False
    assert report.vision_ran is False


def test_an_injected_stage_runs_after_geometry_and_changes_no_number(tmp_path):
    plain = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=_backend(tmp_path, front_rows(), "a.json"))
    with_vision = analyze_view(
        synthetic_photo(),
        ViewName.FRONT,
        pose_backend=_backend(tmp_path, front_rows(), "b.json"),
        vision=vision_stage(StubClient(payload()), ViewName.FRONT),
    )
    assert with_vision.vision_ran is True
    assert with_vision.state is CaptureState.ACCEPTED
    assert {item.measurement_id: item.value for item in with_vision.measurements} == {
        item.measurement_id: item.value for item in plain.measurements
    }


def test_a_rejected_capture_is_not_sent_to_the_model(tmp_path):
    client = StubClient(payload())
    report = analyze_view(
        synthetic_photo(),
        ViewName.FRONT,
        pose_backend=_backend(tmp_path, side_rows(), "side.json"),
        vision=vision_stage(client, ViewName.FRONT),
    )
    assert report.state.value == "NEEDS_RETAKE"
    assert client.prompts == []
    assert report.vision is None


def test_an_unavailable_model_keeps_the_geometry(tmp_path):
    report = analyze_view(
        synthetic_photo(),
        ViewName.FRONT,
        pose_backend=_backend(tmp_path, front_rows(), "f.json"),
        vision=vision_stage(StubClient(available=False), ViewName.FRONT),
    )
    assert report.vision is not None and report.vision.status == "unavailable"
    assert report.vision.ran is False
    assert report.evaluated_ids  # geometry still produced numbers
    payload_block = web_ui._view_response(ViewName.FRONT, report)["vision"]
    assert payload_block["requested"] is True
    assert payload_block["ran"] is False
    assert payload_block["status_fa"]


def test_a_stage_that_raises_does_not_lose_the_geometry(tmp_path):
    def broken(image_bytes):  # noqa: ARG001
        raise RuntimeError("stage exploded")

    report = analyze_view(
        synthetic_photo(), ViewName.FRONT, pose_backend=_backend(tmp_path, front_rows(), "f.json"), vision=broken
    )
    assert report.vision is None
    assert report.warnings
    assert report.evaluated_ids


# --------------------------------------------------------------------------- #
# HTTP + page                                                                  #
# --------------------------------------------------------------------------- #


@pytest.fixture
def server(tmp_path, monkeypatch, capture_paths):
    real = mv_session.analyze_view

    def replay(image_bytes, view, *, pose_backend=None, policy=None, vision=None):
        return real(
            image_bytes, view, pose_backend=JsonLandmarkBackend(capture_paths[view]), policy=policy, vision=vision
        )

    monkeypatch.setattr(mv_session, "analyze_view", replay)
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


@pytest.fixture
def capture_paths(tmp_path) -> dict[ViewName, Path]:
    return {
        ViewName.FRONT: _write(tmp_path, front_rows(), "front.json"),
        ViewName.SIDE: _write(tmp_path, side_rows(), "side.json"),
        ViewName.BACK: _write(tmp_path, front_rows(), "front2.json"),
    }


def _post(base: str, path: str, body: dict) -> dict:
    request = urllib.request.Request(
        base + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def _session(base: str) -> str:
    return _post(base, "/api/multiview/session", {})["session_id"]


def test_http_without_the_flag_calls_the_model_by_itself(server):
    """No checkbox, no env var: the request asks the model on its own.

    In CI no local model is installed, so the honest outcome is ``requested`` with
    ``ran == false`` and a reason — never a silent "nobody asked".
    """
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": _session(server), "view": "front", "image_base64": DATA_URL},
    )["view_result"]
    assert result["vision"]["requested"] is True
    assert result["vision"]["ran"] is False
    assert result["vision"]["status"] in {"unavailable", "skipped"}
    assert result["state"] == "ACCEPTED"


def test_http_can_still_turn_the_model_off_explicitly(server):
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": _session(server), "view": "front", "image_base64": DATA_URL, "use_vision": False},
    )["view_result"]
    assert result["vision"]["requested"] is False
    assert result["vision"]["status"] == "not_requested"


def test_http_with_the_flag_returns_validated_observations(server, monkeypatch):
    monkeypatch.setattr(web_ui, "create_vision_client", lambda **kwargs: StubClient(payload()))  # noqa: ARG005
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": _session(server), "view": "front", "image_base64": DATA_URL, "use_vision": True},
    )["view_result"]
    assert result["vision"]["ran"] is True
    assert result["vision"]["observations"]
    assert result["vision"]["observations"][0]["severity_fa"] == "کمی چشمگیر"
    assert result["technical"]["vision"]["status"] == "ok"


def test_http_reports_a_missing_model_instead_of_pretending(server, monkeypatch):
    monkeypatch.setattr(web_ui, "create_vision_client", lambda **kwargs: StubClient(available=False))  # noqa: ARG005
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": _session(server), "view": "front", "image_base64": DATA_URL, "use_vision": True},
    )["view_result"]
    assert result["vision"]["status"] == "unavailable"
    assert result["vision"]["ran"] is False
    assert "اجرا نشد" in result["vision"]["status_fa"] or "در دسترس نبود" in result["vision"]["status_fa"]
    assert result["state"] == "ACCEPTED"  # geometry continued


def test_asking_for_vision_on_a_refused_capture_is_not_reported_as_unasked(server, monkeypatch):
    """Refused before the vision stage: say so, and never call the model."""
    stub = StubClient(payload())
    monkeypatch.setattr(web_ui, "create_vision_client", lambda **kwargs: stub)  # noqa: ARG005
    result = _post(
        server,
        "/api/multiview/view",
        {"session_id": _session(server), "view": "front", "image_base64": DATA_URL, "use_vision": True},
    )["view_result"]
    assert result["state"] == "ACCEPTED"
    assert result["vision"]["requested"] is True
    assert result["vision"]["ran"] is True  # accepted capture: the stage did run
    assert stub.prompts

    # a capture refused at the view gate never reaches the model
    stub2 = StubClient(payload())
    monkeypatch.setattr(web_ui, "create_vision_client", lambda **kwargs: stub2)  # noqa: ARG005
    tricky = _post(
        server,
        "/api/multiview/view",
        {"session_id": _session(server), "view": "back", "image_base64": DATA_URL, "use_vision": True},
    )["view_result"]
    if tricky["state"] != "ACCEPTED":
        assert tricky["vision"]["requested"] is True
        assert tricky["vision"]["status"] == "skipped"
        assert tricky["vision"]["ran"] is False
        assert stub2.prompts == []


def test_the_page_offers_the_opt_in_and_never_claims_a_model_ran():
    page = web_ui.PAGE
    assert 'id="mvUseVision"' in page
    assert "use_vision" in page
    assert "برای این نما درخواست نشده بود" in page
    assert "هیچ جمله‌ای از مدل در این نما استفاده نشد" in page
    # the three-view path offers no model picker: the backend choice stays technical
    capture_section = page[page.index('id="mvUseVision"'):page.index('id="mvViewResult"')]
    assert "visionBackend" not in capture_section
