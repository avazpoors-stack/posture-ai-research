"""Model manifest and download endpoints (optional FastAPI).

The app downloads a model once and keeps it in its own storage; the server only
publishes what is available. This avoids shipping hundreds of megabytes inside
the APK and keeps the download URL in the operator's control.

Layout::

    MODELS_DIR/
      manifest.json
      qwen3-0.6b-q4_k_m.gguf

``manifest.json`` is a JSON list of entries::

    [{"id": "qwen3-0.6b-q4",
      "name_fa": "مدل روایت فارسی",
      "file": "qwen3-0.6b-q4_k_m.gguf",
      "license": "Apache-2.0",
      "kind": "llm",
      "min_ram_mb": 2048,
      "description_fa": "..."}]

The size and SHA-256 are computed from the file on disk (cached by mtime and
size) and never trusted from the manifest. A missing file is listed as
``available: false`` so the app can say «هنوز روی سرور قرار نگرفته» instead of
offering a broken download.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict

__all__ = ["create_models_router", "read_manifest"]

NOT_AVAILABLE_FA = "این مدل هنوز روی سرور قرار نگرفته است."
UNKNOWN_MODEL_FA = "مدل خواسته‌شده وجود ندارد."
AUTH_REQUIRED_FA = "برای دریافت فهرست مدل‌ها باید وارد حساب شوی."
BAD_MANIFEST_FA = "فهرست مدل‌ها معتبر نیست."


class ModelEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name_fa: str
    file: str
    license: str = "unknown"
    kind: str = "llm"
    min_ram_mb: int = 0
    description_fa: str = ""


def read_manifest(models_dir: Path) -> list[ModelEntry]:
    """Read and validate ``manifest.json``; a broken manifest yields no models."""
    path = models_dir / "manifest.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(raw, list):
        return []
    entries: list[ModelEntry] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        try:
            entry = ModelEntry(**item)
        except (TypeError, ValueError):
            continue
        if entry.id in seen or not entry.id or not entry.file:
            continue
        seen.add(entry.id)
        entries.append(entry)
    return entries


def _file_state(path: Path, cache: dict[str, tuple[float, int, str]]) -> Optional[dict[str, Any]]:
    if not path.is_file():
        return None
    stat = path.stat()
    key = str(path)
    cached = cache.get(key)
    if cached and cached[0] == stat.st_mtime and cached[1] == stat.st_size:
        return {"size_bytes": stat.st_size, "sha256": cached[2]}
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    sha = digest.hexdigest()
    cache[key] = (stat.st_mtime, stat.st_size, sha)
    return {"size_bytes": stat.st_size, "sha256": sha}


def create_models_router(
    *,
    models_dir: Path,
    current_user: Optional[Callable[..., Any]] = None,
    require_auth: bool = False,
) -> APIRouter:
    """Build the model manifest/download router."""
    if current_user is None:

        async def _anonymous() -> None:
            return None

        user_dependency: Callable[..., Any] = _anonymous
    else:
        user_dependency = current_user

    root = models_dir.resolve()
    cache: dict[str, tuple[float, int, str]] = {}
    router = APIRouter(tags=["models"])

    def _guard(user: Any) -> None:
        if require_auth and user is None:
            raise HTTPException(
                status_code=401,
                detail={"code": "auth_required", "message_fa": AUTH_REQUIRED_FA},
            )

    def _safe_path(entry: ModelEntry) -> Optional[Path]:
        candidate = (root / entry.file).resolve()
        try:
            candidate.relative_to(root)
        except ValueError:
            return None
        return candidate

    @router.get("/models")
    def list_models(user: Any = Depends(user_dependency)) -> list[dict[str, Any]]:
        _guard(user)
        items: list[dict[str, Any]] = []
        for entry in read_manifest(root):
            path = _safe_path(entry)
            state = _file_state(path, cache) if path is not None else None
            items.append(
                {
                    "id": entry.id,
                    "name_fa": entry.name_fa,
                    "kind": entry.kind,
                    "license": entry.license,
                    "minRamMb": entry.min_ram_mb,
                    "descriptionFa": entry.description_fa,
                    "available": state is not None,
                    "sizeBytes": state["size_bytes"] if state else None,
                    "sha256": state["sha256"] if state else None,
                    "downloadPath": f"/models/{entry.id}/file",
                    "fileName": Path(entry.file).name,
                }
            )
        return items

    @router.get("/models/{model_id}/file")
    def download_model(
        model_id: str,
        user: Any = Depends(user_dependency),
    ):
        _guard(user)
        for entry in read_manifest(root):
            if entry.id != model_id:
                continue
            path = _safe_path(entry)
            if path is None or not path.is_file():
                raise HTTPException(
                    status_code=404,
                    detail={"code": "model_not_available", "message_fa": NOT_AVAILABLE_FA},
                )
            return FileResponse(
                path,
                media_type="application/octet-stream",
                filename=path.name,
            )
        raise HTTPException(
            status_code=404,
            detail={"code": "model_unknown", "message_fa": UNKNOWN_MODEL_FA},
        )

    return router
