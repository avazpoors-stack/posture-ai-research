"""The three guarantees this change adds.

1. A phone photo of any modern format (HEIC from Samsung, AVIF, TIFF, …) and a
   generous size budget are accepted, with a Persian reason when they are not.
2. Vision never reports «متوقف شد» (blocked): a missing model is ``skipped``, an
   unusable answer is ``degraded``, and a crash inside a client is a state, not a
   500.
3. The model is called by the application itself: no flag, no env var, and the
   first backend that actually answers wins.
"""
from __future__ import annotations

import base64
import io

import pytest
from PIL import Image

import posture_ai.lab.web_ui as web_ui
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.contracts import VisionOutput
from posture_ai.lab.multiview.engine import analyze_view
from posture_ai.lab.multiview.views import ViewName
from posture_ai.lab.multiview.vision import VisionEvidence, parse_vision_payload_v2
from posture_ai.lab.qwen_local import AutoVisionClient, build_backend_client, create_vision_client
from posture_ai.lab.qwen_service import QwenVisionClient, extract_json_object

from conftest import FixturePoseBackend, synthetic_photo

ROOT_LANDMARKS = __import__("pathlib").Path(__file__).resolve().parent / "fixtures" / "lab"


def _pose():
    return FixturePoseBackend(ROOT_LANDMARKS / "landmarks_front_symmetric.json")


VALID_OBSERVATION_JSON = (
    '{"observations": [{"observation": "خط شانه راست کمی پایین‌تر دیده می‌شود",'
    ' "related_view": "front", "visual_evidence": "لبهٔ شانه تا گودی گردن",'
    ' "possible_occlusion": null, "uncertainty": "low", "severity": "minor",'
    ' "metric_ids": ["F01"], "limitations": []}], "not_visible": [], "capture_issues": []}'
)


class RecordingClient:
    """A vision client that returns whatever it was told to return."""

    model = "stub-vl"

    def __init__(self, output: VisionOutput, answer: str = VALID_OBSERVATION_JSON) -> None:
        self.output = output
        self.answer = answer
        self.calls: list[bytes] = []
        self.prompts: list[str] = []

    def analyze(self, image_bytes, context_lines=None, *, skip_availability_check=False):  # noqa: ANN001, ARG002
        self.calls.append(image_bytes)
        return self.output

    def ask(self, prompt: str, image_bytes: bytes) -> str:
        self.calls.append(image_bytes)
        self.prompts.append(prompt)
        return self.answer

    def available(self):
        return True, None


class BrokenClient:
    model = "broken-vl"

    def analyze(self, *args, **kwargs):  # noqa: ANN002, ANN003
        raise RuntimeError("socket closed")

    def available(self):
        return True, None


# --------------------------------------------------------------------------- #
# 1. Vision is never "blocked"
# --------------------------------------------------------------------------- #
def _vision_stage(report):
    return next(stage for stage in report.stage_quality if stage.stage == "vision")


@pytest.mark.parametrize(
    "output,expected",
    [
        (VisionOutput(model="m", image_description="", status="unavailable", reason="ollama_unreachable"), "skipped"),
        (VisionOutput(model="m", image_description="", status="skipped", reason="capture_unusable"), "skipped"),
        (VisionOutput(model="m", image_description="", status="invalid_response", reason="response_not_json"), "degraded"),
        (VisionOutput(model="m", image_description="", status="rejected", reason="policy"), "degraded"),
    ],
)
def test_vision_stage_is_never_blocked(output, expected):
    report = analyze_image(synthetic_photo(), pose_backend=_pose(), vision_client=RecordingClient(output))
    stage = _vision_stage(report)
    assert stage.status == expected
    assert stage.status != "blocked"


def test_a_crashing_client_is_a_state_not_an_exception():
    report = analyze_image(synthetic_photo(), pose_backend=_pose(), vision_client=BrokenClient())
    stage = _vision_stage(report)
    assert stage.status == "skipped"
    assert "vision_call_failed" in stage.reasons[0]
    assert report.measurements  # geometry survives


def test_multiview_report_carries_a_vision_row():
    def evidence(_bytes):  # noqa: ANN001
        return VisionEvidence(view="front", status="unavailable", model="m", reason="ollama_unreachable")

    report = analyze_view(synthetic_photo(), ViewName.FRONT, pose_backend=_pose(), vision=evidence)
    rows = {stage.stage: stage for stage in report.stages}
    assert "vision" in rows
    assert rows["vision"].status == "skipped"
    assert rows["vision"].status != "blocked"


# --------------------------------------------------------------------------- #
# 2. The model is called without being asked
# --------------------------------------------------------------------------- #
def test_analyze_payload_calls_the_model_without_a_flag(monkeypatch):
    stub = RecordingClient(
        VisionOutput(
            model="stub-vl",
            image_description="فرد ایستاده است.",
            status="ok",
        )
    )
    response = web_ui.analyze_payload(
        {"image_base64": "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode()},
        pose_backend=_pose(),
        vision_client=stub,
    )
    assert stub.calls, "the vision client must be invoked even when no use_vision flag is sent"
    assert response["report"]["vision"]["status"] == "ok"


def test_multiview_view_calls_the_model_without_a_flag(monkeypatch):
    stub = RecordingClient(VisionOutput(model="stub-vl", image_description="", status="unavailable", reason="ollama_unreachable"))
    monkeypatch.setattr(web_ui, "create_vision_client", lambda **kwargs: stub)  # noqa: ARG005
    session = web_ui.multiview_start_payload()["session_id"]
    payload = web_ui.multiview_view_payload(
        {
            "session_id": session,
            "view": "front",
            "image_base64": "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode(),
        },
        pose_backend=_pose(),
    )
    assert stub.calls
    assert stub.prompts, "the model is asked with the view prompt"
    assert payload["view_result"]["vision"]["requested"] is True


def test_auto_client_uses_the_first_backend_that_answers():
    class Unavailable:
        model = "a"

        def available(self):
            return False, "ollama_unreachable"

        def ask(self, prompt, image_bytes):  # noqa: ANN001, ARG002
            raise AssertionError("must not be asked")

        def analyze(self, *args, **kwargs):  # noqa: ANN002, ANN003
            raise AssertionError("must not be analysed")

    class Working:
        model = "b"

        def available(self):
            return True, None

        def ask(self, prompt, image_bytes):  # noqa: ANN001, ARG002
            return '{"observations": []}'

        def analyze(self, *args, **kwargs):  # noqa: ANN002, ANN003
            return VisionOutput(model="b", image_description="ok", status="ok")

    client = AutoVisionClient([("ollama", Unavailable()), ("llama_server", Working())])
    assert client.available() == (True, None)
    assert client.analyze(b"x").status == "ok"
    assert client.ask("p", b"x").startswith("{")


def test_default_client_is_auto_and_reports_every_attempt(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_VISION_BACKEND", raising=False)
    monkeypatch.delenv("POSTURE_AI_LAB_QWEN_DIR", raising=False)
    client = create_vision_client()
    assert isinstance(client, AutoVisionClient)
    ok, reason = client.available()
    assert ok is False and reason
    attempts = client.describe_backend()["attempts"]
    assert [row["backend"] for row in attempts] == ["ollama", "llama_server", "transformers"]


def test_ollama_uses_another_pulled_vision_model_in_the_application():
    """A user with `llava` installed must not be told «در دسترس نیست»."""

    def transport(url, payload, timeout):  # noqa: ANN001, ARG002
        assert url.endswith("/api/tags")
        return {"models": [{"name": "llava:7b"}]}

    client = build_backend_client("ollama", transport=transport)
    ok, reason = client.available()
    assert ok is True and reason is None
    assert client.request_model() == "llava:7b"


def test_a_strict_client_still_refuses_a_different_checkpoint():
    def transport(url, payload, timeout):  # noqa: ANN001, ARG002
        return {"models": [{"name": "qwen3-vl:8b"}]}

    ok, reason = QwenVisionClient(model="qwen3-vl:4b", transport=transport).available()
    assert ok is False
    assert reason == "model_not_pulled:qwen3-vl:4b"


# --------------------------------------------------------------------------- #
# 3. Broken answers are parsed tolerantly, then refused explicitly
# --------------------------------------------------------------------------- #
def test_fenced_and_chatty_json_is_understood():
    fenced = "```json\n" + VALID_OBSERVATION_JSON + "\n```"
    evidence = parse_vision_payload_v2(fenced, view=ViewName.FRONT, model="m")
    assert evidence.status == "ok"

    single = extract_json_object('پاسخ من: {"image_description": "ایستاده", "posture_observations": []}')
    assert single == {"image_description": "ایستاده", "posture_observations": []}


def test_ollama_retries_once_when_the_first_answer_is_not_json():
    responses = iter(
        [
            {"message": {"content": "متأسفم، نمی‌توانم."}},
            {"message": {"content": '{"image_description": "ایستاده", "posture_observations": []}'}},
        ]
    )

    def transport(url, payload, timeout):  # noqa: ANN001, ARG002
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3-vl:4b"}]}
        return next(responses)

    result = QwenVisionClient(transport=transport).analyze(b"image")
    assert result.status == "ok"
    assert result.image_description == "ایستاده"


def test_two_bad_answers_are_reported_as_invalid_not_as_blocked():
    def transport(url, payload, timeout):  # noqa: ANN001, ARG002
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3-vl:4b"}]}
        return {"message": {"content": "no json here"}}

    report = analyze_image(
        synthetic_photo(),
        pose_backend=_pose(),
        vision_client=QwenVisionClient(transport=transport),
    )
    stage = _vision_stage(report)
    assert stage.status == "degraded"
    assert stage.reasons


# --------------------------------------------------------------------------- #
# 4. Phone formats and the larger budget reach the whole pipeline
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("image_format", ["HEIF", "AVIF", "TIFF", "WEBP"])
def test_a_phone_photo_reaches_the_analysis(image_format):
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    buffer = io.BytesIO()
    Image.new("RGB", (900, 1400), (150, 150, 150)).save(buffer, format=image_format)
    response = web_ui.analyze_payload(
        {"image_base64": "data:image/heic;base64," + base64.b64encode(buffer.getvalue()).decode()},
        pose_backend=_pose(),
        vision_client=RecordingClient(VisionOutput(model="m", image_description="", status="unavailable", reason="x")),
    )
    assert response["report"]["measurements"]


def test_a_13_megabyte_photo_is_no_longer_rejected():
    """The old ceiling was 12 MB; Samsung photos routinely exceed it."""
    padding = b"\x00" * (13 * 1024 * 1024)
    payload = synthetic_photo() + padding
    response = web_ui.analyze_payload(
        {"image_base64": "data:image/jpeg;base64," + base64.b64encode(payload).decode()},
        pose_backend=_pose(),
        vision_client=RecordingClient(VisionOutput(model="m", image_description="", status="unavailable", reason="x")),
    )
    assert response["report"]["measurements"]
