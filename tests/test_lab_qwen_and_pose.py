import json

import pytest

from posture_ai.lab.contracts import ObservationSource
from posture_ai.lab.pose_engine import (
    JsonLandmarkBackend,
    UnavailableBackend,
    create_pose_engine,
    export_landmarks,
)
from posture_ai.lab.qwen_service import QwenVisionClient, parse_vision_payload


def test_json_backend_replays_landmarks(symmetric_landmarks_path):
    result = JsonLandmarkBackend(symmetric_landmarks_path).extract(b"")
    assert result.available
    assert result.landmarks.image_width == 1000
    assert result.landmarks.get("left_shoulder").x == pytest.approx(0.40)
    assert len(result.landmarks.landmarks) == 15


def test_json_backend_missing_file_is_explicit(tmp_path):
    result = JsonLandmarkBackend(tmp_path / "nope.json").extract(b"")
    assert not result.available
    assert result.reason == "landmark_file_missing"


def test_export_landmarks_roundtrip(symmetric_landmarks_path, tmp_path):
    result = JsonLandmarkBackend(symmetric_landmarks_path).extract(b"")
    payload = export_landmarks(result.landmarks)
    exported = tmp_path / "exported.json"
    exported.write_text(json.dumps(payload), encoding="utf-8")
    replay = JsonLandmarkBackend(exported).extract(b"")
    assert replay.landmarks.get("nose").y == pytest.approx(0.16, abs=1e-5)


def test_unavailable_backend_never_invents_landmarks():
    result = UnavailableBackend("pose_model_file_missing").extract(b"any bytes")
    assert not result.available
    assert result.landmarks is None
    assert result.reason == "pose_model_file_missing"


def test_engine_selection_returns_some_backend():
    engine = create_pose_engine()
    assert engine.name in {"mediapipe_tasks", "mediapipe_solutions", "unavailable"}


def test_numeric_model_claim_is_rejected():
    output = parse_vision_payload(
        {
            "image_description": "فرد ایستاده است.",
            "posture_observations": [
                {"region": "shoulder", "observation": "زانوی چپ ۱۲ درجه انحراف دارد."},
                {"region": "trunk", "observation": "تنه در تصویر عمود به نظر می‌رسد."},
            ],
        },
        model="qwen3-vl:4b",
    )
    assert output.status == "ok"
    assert "numeric_claim_rejected" in output.rejected_claims
    assert len(output.observations) == 1
    assert output.observations[0].source is ObservationSource.VISION_MODEL


def test_decimal_ratio_and_degree_symbol_claims_are_rejected():
    output = parse_vision_payload(
        {"posture_observations": [{"region": "head", "observation": "انحراف سر 0.12 برابر عرض شانه است."}]},
        model="m",
    )
    assert "numeric_claim_rejected" in output.rejected_claims
    assert output.observations == ()

    second = parse_vision_payload(
        {"posture_observations": [{"region": "head", "observation": "زاویه 3.4° است."}]},
        model="m",
    )
    assert "numeric_claim_rejected" in second.rejected_claims


def test_disease_claim_is_rejected():
    output = parse_vision_payload(
        {
            "posture_observations": [
                {"region": "trunk", "observation": "این تصویر اسکولیوز خفیف را نشان می‌دهد."},
                {"region": "shoulder", "observation": "خط شانه در تصویر ناهمسطح دیده می‌شود."},
            ]
        },
        model="m",
    )
    assert "disease_claim_rejected" in output.rejected_claims
    assert len(output.observations) == 1


def test_unknown_fields_are_recorded_not_used():
    output = parse_vision_payload(
        {
            "posture_observations": [],
            "shoulder_tilt_deg": 7.5,
            "risk_score": 0.8,
        },
        model="m",
    )
    assert "unexpected_field:shoulder_tilt_deg" in output.rejected_claims
    assert "unexpected_field:risk_score" in output.rejected_claims
    payload = output.__dict__
    assert "shoulder_tilt_deg" not in payload


def test_non_object_payload_is_invalid():
    output = parse_vision_payload(["not", "an", "object"], model="m")
    assert output.status == "invalid_response"


def test_client_reports_unreachable_ollama():
    def failing_transport(url, payload, timeout):  # noqa: ARG001
        raise OSError("connection refused")

    client = QwenVisionClient(transport=failing_transport)
    ok, reason = client.available()
    assert ok is False and reason == "ollama_unreachable"
    output = client.analyze(b"image", [])
    assert output.status == "unavailable"
    assert output.reason == "ollama_unreachable"


def test_client_reports_missing_model_pull():
    def only_other_models(url, payload, timeout):  # noqa: ARG001
        return {"models": [{"name": "llama3:8b"}]}

    client = QwenVisionClient(transport=only_other_models)
    ok, reason = client.available()
    assert ok is False
    assert reason == "model_not_pulled:qwen3-vl:4b"


def test_client_rejects_non_json_model_answer():
    def bad_transport(url, payload, timeout):  # noqa: ARG001
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3-vl:4b"}]}
        return {"message": {"content": "بله، وضعیت خوب است."}}

    output = QwenVisionClient(transport=bad_transport).analyze(b"image", [])
    assert output.status == "invalid_response"
    assert output.reason == "response_not_json"


def test_client_sends_image_and_model_name(ok_vision_transport):
    client = QwenVisionClient(transport=ok_vision_transport)
    output = client.analyze(b"fake-jpeg-bytes", ["وضعیت کیفیت عکس: q2_acceptable"])
    assert output.status == "ok"
    chat_call = [call for call in ok_vision_transport.calls if call[0].endswith("/api/chat")][0]
    payload = chat_call[1]
    assert payload["model"] == "qwen3-vl:4b"
    assert payload["messages"][0]["images"]
    assert "q2_acceptable" in payload["messages"][0]["content"]
