"""Model manifest/download contract tests (no network, no real model)."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from posture_ai.coach.models_api import create_models_router  # noqa: E402

PAYLOAD = b"tiny-model-bytes" * 32


def _dir(tmp_path: Path, *, files: bool = True, traversal: bool = False) -> Path:
    models = tmp_path / "models"
    models.mkdir()
    if files:
        (models / "demo.gguf").write_bytes(PAYLOAD)
    entry = {
        "id": "demo",
        "name_fa": "مدل آزمایشی",
        "file": "../../etc/passwd" if traversal else "demo.gguf",
        "license": "Apache-2.0",
        "kind": "llm",
        "min_ram_mb": 512,
        "description_fa": "برای تست دانلود",
    }
    (models / "manifest.json").write_text(json.dumps([entry]), encoding="utf-8")
    return models


def _client(models: Path, **kwargs) -> TestClient:
    app = FastAPI()
    app.include_router(create_models_router(models_dir=models, **kwargs), prefix="/api/v1")
    return TestClient(app)


def test_manifest_reports_size_and_sha(tmp_path):
    client = _client(_dir(tmp_path))
    response = client.get("/api/v1/models")
    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    item = items[0]
    assert item["id"] == "demo"
    assert item["available"] is True
    assert item["sizeBytes"] == len(PAYLOAD)
    assert item["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    assert item["downloadPath"] == "/models/demo/file"
    assert item["fileName"] == "demo.gguf"
    assert item["license"] == "Apache-2.0"


def test_missing_file_is_listed_unavailable(tmp_path):
    client = _client(_dir(tmp_path, files=False))
    item = client.get("/api/v1/models").json()[0]
    assert item["available"] is False
    assert item["sizeBytes"] is None
    assert item["sha256"] is None

    response = client.get("/api/v1/models/demo/file")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "model_not_available"


def test_download_returns_the_exact_bytes(tmp_path):
    client = _client(_dir(tmp_path))
    response = client.get("/api/v1/models/demo/file")
    assert response.status_code == 200
    assert response.content == PAYLOAD


def test_unknown_model_is_404(tmp_path):
    client = _client(_dir(tmp_path))
    response = client.get("/api/v1/models/nope/file")
    assert response.status_code == 404
    assert response.json()["detail"]["code"] == "model_unknown"


def test_path_traversal_is_refused(tmp_path):
    client = _client(_dir(tmp_path, traversal=True))
    item = client.get("/api/v1/models").json()[0]
    assert item["available"] is False
    assert client.get("/api/v1/models/demo/file").status_code == 404


def test_broken_manifest_yields_no_models(tmp_path):
    models = _dir(tmp_path)
    (models / "manifest.json").write_text("{not json", encoding="utf-8")
    assert client_get_models(models) == []


def client_get_models(models: Path) -> list:
    return _client(models).get("/api/v1/models").json()


def test_auth_can_be_required(tmp_path):
    client = _client(_dir(tmp_path), require_auth=True)
    response = client.get("/api/v1/models")
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "auth_required"


def test_task_model_resumes_with_range(tmp_path):
    """The app resumes a half download with Range; a .task model must serve 206."""
    models = tmp_path / "models"
    models.mkdir()
    payload = b"TFL3" + bytes(range(256)) * 64
    (models / "gemma3-1b-it-int4.task").write_bytes(payload)
    entry = {
        "id": "gemma-3-1b-it-int4",
        "name_fa": "مدل روایت",
        "file": "gemma3-1b-it-int4.task",
        "license": "Gemma Terms of Use",
        "kind": "llm",
        "min_ram_mb": 4096,
        "description_fa": "روی گوشی اجرا می‌شود",
    }
    (models / "manifest.json").write_text(json.dumps([entry]), encoding="utf-8")
    client = _client(models)

    item = client.get("/api/v1/models").json()[0]
    assert item["fileName"] == "gemma3-1b-it-int4.task"
    assert item["available"] is True
    assert item["sizeBytes"] == len(payload)

    full = client.get("/api/v1/models/gemma-3-1b-it-int4/file")
    assert full.status_code == 200

    partial = client.get(
        "/api/v1/models/gemma-3-1b-it-int4/file",
        headers={"Range": "bytes=1000-"},
    )
    assert partial.status_code == 206
    assert partial.content == payload[1000:]
