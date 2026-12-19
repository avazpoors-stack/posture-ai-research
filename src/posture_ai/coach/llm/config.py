"""Configuration for the optional local language model.

Everything is opt-in: with no environment variables the backend is ``none`` and
the coach returns the deterministic template. No network call, no model
download and no personal data are involved by default.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Mapping, Optional


class Backend(str, Enum):
    NONE = "none"
    OLLAMA = "ollama"
    LLAMACPP = "llamacpp"
    MEDIAPIPE = "mediapipe"


#: Defaults are intentionally small models (~0.4–1 GB quantized). The exact
#: catalogue changes; the model name is always explicit in the environment.
DEFAULT_MODEL = {
    Backend.NONE: "none",
    Backend.OLLAMA: "qwen3:0.6b",
    Backend.LLAMACPP: "qwen3-0.6b-q4_k_m.gguf",
    Backend.MEDIAPIPE: "gemma3-1b-it-int4.task",
}

DEFAULT_URL = {
    Backend.NONE: "",
    Backend.OLLAMA: "http://127.0.0.1:11434",
    Backend.LLAMACPP: "http://127.0.0.1:8080",
    Backend.MEDIAPIPE: "",
}

BACKEND_LABEL_FA = {
    Backend.NONE: "بدون مدل (متن قالبی)",
    Backend.OLLAMA: "سرور محلی Ollama",
    Backend.LLAMACPP: "سرور محلی llama.cpp",
    Backend.MEDIAPIPE: "مدل روی‌دستگاه MediaPipe",
}


@dataclass(frozen=True)
class LLMConfig:
    backend: Backend = Backend.NONE
    model: str = ""
    url: str = ""
    timeout_seconds: float = 20.0
    max_tokens: int = 320
    temperature: float = 0.2
    task_path: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.backend, Backend):
            raise ValueError("backend must be a Backend")
        if not 1.0 <= float(self.timeout_seconds) <= 120.0:
            raise ValueError("timeout_seconds must be between 1 and 120")
        if not 32 <= int(self.max_tokens) <= 1024:
            raise ValueError("max_tokens must be between 32 and 1024")
        if not 0.0 <= float(self.temperature) <= 1.0:
            raise ValueError("temperature must be between 0 and 1")
        model = self.model or DEFAULT_MODEL[self.backend]
        url = self.url or DEFAULT_URL[self.backend]
        object.__setattr__(self, "model", model)
        object.__setattr__(self, "url", url.rstrip("/"))
        if self.backend is not Backend.NONE and not model:
            raise ValueError("model must not be empty for a local backend")

    @property
    def enabled(self) -> bool:
        return self.backend is not Backend.NONE

    @property
    def backend_label_fa(self) -> str:
        return BACKEND_LABEL_FA[self.backend]

    def as_dict(self) -> dict[str, object]:
        """Public status payload: never includes tokens or file system paths."""
        return {
            "backend": self.backend.value,
            "backend_label_fa": self.backend_label_fa,
            "model": self.model,
            "url": self.url,
            "timeout_seconds": self.timeout_seconds,
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "task_configured": bool(self.task_path),
        }

    @classmethod
    def from_env(cls, env: Optional[Mapping[str, str]] = None) -> "LLMConfig":
        source = os.environ if env is None else env
        raw_backend = str(source.get("POSTURE_AI_LLM_BACKEND", "none")).strip().lower()
        try:
            backend = Backend(raw_backend)
        except ValueError as exc:
            allowed = ", ".join(item.value for item in Backend)
            raise ValueError(f"POSTURE_AI_LLM_BACKEND must be one of: {allowed}") from exc
        return cls(
            backend=backend,
            model=str(source.get("POSTURE_AI_LLM_MODEL", "")).strip(),
            url=str(source.get("POSTURE_AI_LLM_URL", "")).strip(),
            timeout_seconds=float(source.get("POSTURE_AI_LLM_TIMEOUT", "20")),
            max_tokens=int(source.get("POSTURE_AI_LLM_MAX_TOKENS", "320")),
            temperature=float(source.get("POSTURE_AI_LLM_TEMPERATURE", "0.2")),
            task_path=str(source.get("POSTURE_AI_LLM_TASK", "")).strip(),
        )
