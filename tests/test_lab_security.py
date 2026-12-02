"""Phase-1 acceptance: privacy, transport and model-contract hardening."""
import base64
import io
import json

import pytest
from PIL import Image, ImageOps

import posture_ai.lab.web_ui as web_ui
from conftest import OkVisionTransport, synthetic_photo
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.contracts import LabStatus
from posture_ai.lab.image_service import load_image, image_sha256, sanitize_image
from posture_ai.lab.qwen_service import QwenVisionClient, model_matches
from posture_ai.lab.web_ui import MAX_UPLOAD_BYTES, analyze_payload


def _image_with_gps() -> bytes:
    # Textured so the capture passes q2 and can reach the vision model.
    base = Image.new("RGB", (1200, 1800), (170, 172, 176))
    noise = Image.effect_noise((1200, 1800), 40).convert("RGB")
    image = Image.blend(base, noise, 0.45)
    exif = image.getexif()
    exif[274] = 6
    exif[34853] = {1: "N"}  # GPS IFD placeholder
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif, quality=90)
    return buffer.getvalue()


def _embedded_image(payload: dict) -> bytes:
    image_b64 = payload["messages"][0]["images"][0]
    return base64.b64decode(image_b64)


def test_sanitized_image_carries_no_metadata():
    raw = _image_with_gps()
    source = Image.open(io.BytesIO(raw))
    assert source.getexif().get(34853) is not None  # the test fixture really carries GPS
    loaded = load_image(raw)
    assert not loaded.image.getexif().get(34853)  # load already drops metadata
    clean = sanitize_image(loaded.image)
    reloaded = load_image(clean).image
    assert not reloaded.info.get("exif")
    assert not reloaded.getexif().get(34853)
    assert clean != raw
    assert clean[:2] == b"\xff\xd8"  # JPEG


def test_sanitized_image_is_downscaled_when_huge():
    big = Image.new("RGB", (4000, 6000), (200, 200, 200))
    clean = Image.open(io.BytesIO(sanitize_image(big, max_dim=1600)))
    assert max(clean.size) == 1600


def test_model_receives_only_the_sanitized_image(fixture_pose_backend):
    raw = _image_with_gps()
    transport = OkVisionTransport()
    client = QwenVisionClient(transport=transport)
    analyze_image(raw, pose_backend=fixture_pose_backend, vision_client=client)

    chat_payload = [payload for url, payload in transport.calls if url.endswith("/api/chat")][0]
    sent = _embedded_image(chat_payload)
    assert sent != raw
    sent_image = Image.open(io.BytesIO(sent))
    assert not sent_image.getexif().get(34853)
    assert not sent_image.info.get("exif")
    # Pose extraction gets the same sanitized bytes, not the original file.
    assert fixture_pose_backend.last_bytes == sent


def test_unusable_capture_is_never_sent_to_the_model(fixture_pose_backend):
    transport = OkVisionTransport()
    report = analyze_image(
        synthetic_photo(width=320, height=420),
        pose_backend=fixture_pose_backend,
        vision_client=QwenVisionClient(transport=transport),
    )
    assert report.status is LabStatus.NOT_ASSESSABLE
    assert report.vision is not None and report.vision.status == "skipped"
    assert report.vision.reason == "capture_unusable"
    assert not [url for url, _payload in transport.calls if url.endswith("/api/chat")]


def test_pose_is_skipped_for_unusable_capture(fixture_pose_backend):
    report = analyze_image(synthetic_photo(width=320, height=420), pose_backend=fixture_pose_backend, use_vision=False)
    assert report.pose is not None and report.pose.status == "skipped"
    # The backend was never invoked with image content at all.
    assert fixture_pose_backend.last_bytes is None


@pytest.mark.parametrize(
    "requested,available,expected",
    [
        ("qwen3-vl:4b", "qwen3-vl:4b", True),
        ("qwen3-vl:4b", "qwen3-vl:8b", False),
        ("qwen3-vl", "qwen3-vl:latest", True),
        ("qwen3-vl:4b", "qwen3-vl", False),
        ("qwen3-vl:8b", "qwen3-vl:8b-q4_K_M", False),
        ("llama3:8b", "qwen3-vl:4b", False),
    ],
)
def test_model_tags_must_match_exactly(requested, available, expected):
    assert model_matches(requested, available) is expected


def test_four_b_request_does_not_accept_eight_b_model():
    seen = {}

    def transport(url, payload, timeout):  # noqa: ARG001
        seen["url"] = url
        return {"models": [{"name": "qwen3-vl:8b"}]}

    ok, reason = QwenVisionClient(model="qwen3-vl:4b", transport=transport).available()
    assert ok is False
    assert reason == "model_not_pulled:qwen3-vl:4b"


def test_every_model_field_is_filtered(fixture_pose_backend):
    transport = OkVisionTransport(
        {
            "image_description": "فرد ایستاده است. زاویهٔ شانه ۷ درجه است.",
            "posture_observations": [{"region": "trunk", "observation": "تنه صاف دیده می‌شود."}],
            "not_visible": ["عمق بدن", "زاویهٔ سر 12 درجه"],
            "capture_issues": ["نور کم است", "0.8 برابر بزرگ‌نمایی"],
            "limits": ["ارزیابی انحنا ممکن نیست.", "اختلاف ۳ سانتی‌متر"],
        }
    )
    report = analyze_image(
        synthetic_photo(), pose_backend=fixture_pose_backend, vision_client=QwenVisionClient(transport=transport)
    )
    vision = report.vision
    assert vision is not None
    assert "درجه" not in vision.image_description
    assert all("درجه" not in item for item in vision.not_visible)
    assert all("برابر" not in item for item in vision.capture_issues)
    assert all("سانتی" not in item for item in vision.limits)
    assert "numeric_claim_rejected" in vision.rejected_claims
    assert "disease_claim_rejected" not in vision.rejected_claims
    dumped = json.dumps(
        {
            "description": vision.image_description,
            "observations": [item.text for item in vision.observations],
            "lists": [*vision.not_visible, *vision.capture_issues, *vision.limits],
        },
        ensure_ascii=False,
    )
    assert "۷ درجه" not in dumped and "12 درجه" not in dumped


def test_server_binds_loopback_by_default(monkeypatch):
    monkeypatch.delenv("POSTURE_AI_LAB_HOST", raising=False)
    assert web_ui.default_host() == "127.0.0.1"
    monkeypatch.setenv("POSTURE_AI_LAB_HOST", "0.0.0.0")
    assert web_ui.default_host() == "0.0.0.0"


def test_oversized_upload_is_rejected():
    payload = {"image_base64": "A" * (2 * MAX_UPLOAD_BYTES)}
    with pytest.raises(Exception) as error:
        analyze_payload(payload)
    assert getattr(error.value, "args", [""])[0] in {"image_too_large", "invalid_base64"}


def test_uploaded_payload_does_not_persist_image(fixture_pose_backend, monkeypatch):
    monkeypatch.setattr(
        "posture_ai.lab.assessment_engine.create_pose_engine", lambda preferred=None: fixture_pose_backend
    )
    encoded = "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode()
    result = analyze_payload({"image_base64": encoded, "use_vision": False})
    assert result["report"]["image"]["stored"] is False
    assert "image_base64" not in json.dumps(result["report"])


def test_retake_required_capture_is_not_sent_to_the_model(fixture_pose_backend):
    """q1 must ask for a new photo instead of being interpreted by the model."""
    transport = OkVisionTransport()
    report = analyze_image(
        synthetic_photo(width=700, height=950),
        pose_backend=fixture_pose_backend,
        vision_client=QwenVisionClient(transport=transport),
    )
    assert report.status is LabStatus.RETAKE_REQUIRED
    assert report.vision is not None
    assert report.vision.status == "skipped"
    assert report.vision.reason == "retake_required_before_vision"
    assert not [url for url, _payload in transport.calls if url.endswith("/api/chat")]
    vision_stage = next(item for item in report.stage_quality if item.stage == "vision")
    assert vision_stage.status == "skipped"
    assert "retake_required_before_vision" in vision_stage.reasons
