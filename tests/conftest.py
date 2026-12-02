"""Shared fixtures for the isolated lab tests (no mediapipe/Ollama required)."""
from __future__ import annotations

import io
import json
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

FIXTURES = Path(__file__).parent / "fixtures" / "lab"


def synthetic_photo(width: int = 1200, height: int = 1800, *, grain: int = 42) -> bytes:
    """Deterministic 'person in front of a wall' image with controllable grain."""
    image = Image.new("RGB", (width, height), (232, 234, 238))
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, int(height * 0.86), width, height], fill=(206, 208, 212))
    centre = width // 2
    draw.ellipse([centre - width // 16, int(height * 0.08), centre + width // 16, int(height * 0.18)], fill=(58, 62, 72))
    draw.rectangle([centre - width // 12, int(height * 0.17), centre + width // 12, int(height * 0.55)], fill=(44, 66, 120))
    draw.rectangle([centre - width // 12, int(height * 0.55), centre + width // 26, int(height * 0.93)], fill=(38, 42, 52))
    draw.rectangle([centre + width // 60, int(height * 0.55), centre + width // 12, int(height * 0.93)], fill=(38, 42, 52))
    if grain:
        noise = Image.effect_noise((width, height), grain).convert("RGB")
        image = Image.blend(image, noise, 0.35)
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


def solid_photo(width: int = 1200, height: int = 1800, colour: int = 128) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (width, height), (colour, colour, colour)).save(buffer, format="PNG")
    return buffer.getvalue()


@pytest.fixture
def symmetric_landmarks_path() -> Path:
    return FIXTURES / "landmarks_front_symmetric.json"


@pytest.fixture
def asymmetric_landmarks_path() -> Path:
    return FIXTURES / "landmarks_front_shoulder_asymmetry.json"


@pytest.fixture
def symmetric_landmarks() -> dict:
    return json.loads((FIXTURES / "landmarks_front_symmetric.json").read_text(encoding="utf-8"))


class FixturePoseBackend:
    """Pose backend that replays a landmark fixture (stands in for MediaPipe)."""

    name = "fixture_replay"

    def __init__(self, path: Path) -> None:
        self.path = path
        self.last_bytes: bytes | None = None

    def available(self) -> tuple[bool, str | None]:
        return True, None

    def extract(self, image_bytes: bytes):
        from posture_ai.lab.pose_engine import JsonLandmarkBackend

        self.last_bytes = image_bytes
        return JsonLandmarkBackend(self.path).extract(b"")


@pytest.fixture
def fixture_pose_backend(symmetric_landmarks_path: Path) -> FixturePoseBackend:
    return FixturePoseBackend(symmetric_landmarks_path)


class OkVisionTransport:
    """Fake Ollama transport returning a clean, allow-listed response."""

    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or {
            "image_description": "فرد ایستاده در برابر دیوار روشن؛ نور یکنواخت و بدن در کادر است.",
            "posture_observations": [
                {"region": "shoulder", "observation": "خط شانه در تصویر نسبتاً هم‌سطح دیده می‌شود.", "confidence": "low"},
                {"region": "trunk", "observation": "تنه در تصویر عمود به نظر می‌رسد.", "confidence": "low"},
            ],
            "not_visible": ["عمق بدن و چرخش سه‌بعدی"],
            "capture_issues": [],
            "limits": ["ارزیابی انحنای ستون فقرات از این نما ممکن نیست."],
        }
        self.calls: list[tuple[str, dict | None]] = []

    def __call__(self, url: str, payload: dict | None, timeout: float) -> dict:  # noqa: ARG002
        self.calls.append((url, payload))
        if url.endswith("/api/tags"):
            return {"models": [{"name": "qwen3-vl:4b"}]}
        return {"message": {"content": json.dumps(self.payload, ensure_ascii=False)}}


@pytest.fixture
def ok_vision_transport() -> OkVisionTransport:
    return OkVisionTransport()
