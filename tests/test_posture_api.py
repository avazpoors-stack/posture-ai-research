"""HTTP contract tests for the optional posture router.

No MediaPipe is needed: the router accepts a pose-backend factory, and the
landmark rows come from the same synthetic builders the multiview tests use.
"""
from __future__ import annotations

import base64
import sys
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from conftest import synthetic_photo  # noqa: E402
from test_multiview_engine import (  # noqa: E402
    _write,
    back_rows,
    front_rows,
    pose,
    side_rows,
)

from posture_ai.lab.api import create_posture_router  # noqa: E402
from posture_ai.lab.multiview.views import ViewName  # noqa: E402


def _client(tmp_path: Path, rows_by_view: dict[ViewName, dict], **kwargs: Any) -> TestClient:
    backends = {
        view: pose(_write(tmp_path, rows, f"{view.value}.json"))
        for view, rows in rows_by_view.items()
    }
    app = FastAPI()
    app.include_router(
        create_posture_router(
            pose_backend_factory=lambda view: backends.get(view),
            **kwargs,
        ),
        prefix="/api/v1",
    )
    return TestClient(app)


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _post(client: TestClient, images: dict[str, str]):
    return client.post("/api/v1/posture/reports", json={"images": images})


def _metrics(document: dict) -> dict[str, dict]:
    return {item["metric_id"]: item for item in document["metrics"]}


def test_front_photo_returns_front_metrics_and_coach_report(tmp_path):
    client = _client(tmp_path, {ViewName.FRONT: front_rows()})
    response = _post(client, {"front": _b64(synthetic_photo())})

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["views_requested"] == ["front"]
    assert data["coach_supported"] is True
    assert data["coach_note_fa"] is None
    assert data["coach_posture"]["metrics"]

    metrics = _metrics(data)
    for metric_id in ("F01", "F02", "F03", "L01", "L02"):
        assert metrics[metric_id]["status"] == "EVALUATED"
        assert metrics[metric_id]["value"] is not None
    assert data["notice_fa"]


def test_back_photo_is_measured_but_does_not_claim_coach_support(tmp_path):
    client = _client(tmp_path, {ViewName.BACK: back_rows()})
    response = _post(client, {"back": _b64(synthetic_photo())})

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["coach_supported"] is False
    assert "برنامه" in data["coach_note_fa"]
    assert data["coach_posture"] is None

    metrics = _metrics(data)
    for metric_id in ("B01", "B02"):
        assert metrics[metric_id]["status"] == "EVALUATED"
        assert metrics[metric_id]["source_views"] == ["back"]
    for metric_id in ("F01", "F02"):
        assert metrics[metric_id]["status"] == "UNSUPPORTED_VIEW"


def test_side_photo_returns_side_metrics(tmp_path):
    client = _client(tmp_path, {ViewName.SIDE: side_rows()})
    response = _post(client, {"side": _b64(synthetic_photo())})

    assert response.status_code == 200
    data = response.json()
    assert data["coach_supported"] is False
    metrics = _metrics(data)
    for metric_id in ("S01", "S02"):
        assert metrics[metric_id]["status"] == "EVALUATED"


def test_three_photos_cover_nine_metrics(tmp_path):
    client = _client(
        tmp_path,
        {
            ViewName.FRONT: front_rows(),
            ViewName.BACK: back_rows(),
            ViewName.SIDE: side_rows(),
        },
    )
    response = _post(
        client,
        {
            "front": _b64(synthetic_photo()),
            "back": _b64(synthetic_photo()),
            "side": _b64(synthetic_photo()),
        },
    )

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert set(data["views_requested"]) == {"front", "back", "side"}
    evaluated = {
        item["metric_id"]
        for item in data["metrics"]
        if item["status"] == "EVALUATED"
    }
    assert evaluated == {"F01", "F02", "F03", "L01", "L02", "B01", "B02", "S01", "S02"}


def test_missing_images_is_a_persian_422():
    client = _client(Path("/tmp"), {})
    response = _post(client, {})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "posture_no_images"
    assert any("\u0600" <= ch <= "\u06ff" for ch in detail["message_fa"])


def test_unknown_view_is_rejected():
    client = _client(Path("/tmp"), {})
    response = _post(client, {"top": _b64(b"x")})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "posture_view_invalid"


def test_invalid_base64_is_rejected():
    client = _client(Path("/tmp"), {})
    response = _post(client, {"front": "not base64!!"})
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "posture_image_invalid"


def test_oversized_image_is_rejected_before_decoding():
    client = _client(Path("/tmp"), {}, max_image_bytes=64)
    response = _post(client, {"front": _b64(synthetic_photo())})
    assert response.status_code == 413
    assert response.json()["detail"]["code"] == "posture_image_too_large"


def test_unreadable_photo_stays_honest(tmp_path):
    client = _client(tmp_path, {ViewName.FRONT: front_rows()})
    response = _post(client, {"front": _b64(b"not an image at all" * 10)})

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "unusable"
    assert data["coach_supported"] is True  # the view exists; values do not
    for item in data["metrics"]:
        assert item["value"] is None
        assert item["status"] != "EVALUATED"


def test_auth_can_be_required():
    client = _client(Path("/tmp"), {}, require_auth=True)
    response = _post(client, {"front": _b64(synthetic_photo())})
    assert response.status_code == 401
    assert response.json()["detail"]["code"] == "auth_required"


def test_daily_cap_is_enforced(tmp_path):
    client = _client(
        tmp_path,
        {ViewName.FRONT: front_rows()},
        max_reports_per_day=1,
    )
    body = {"front": _b64(synthetic_photo())}
    assert _post(client, body).status_code == 200
    second = _post(client, body)
    assert second.status_code == 429
    assert second.json()["detail"]["code"] == "posture_rate_limited"
