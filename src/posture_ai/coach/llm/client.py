"""Local chat clients for the optional narration layer.

Supported transports:

* ``ollama``   — a local Ollama daemon (``/api/chat``);
* ``llamacpp`` — a local llama.cpp server (OpenAI-compatible ``/v1/chat/completions``);
* ``mediapipe``— the MediaPipe LLM Inference task API (on-device ``.task`` model);
* ``none``     — deterministic template only.

Only loopback URLs are accepted for the HTTP backends: the model is local by
design and must not receive user data over the network.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Callable, Optional, Protocol

from posture_ai.coach.llm.config import Backend, LLMConfig

Transport = Callable[[str, Optional[dict], float], dict]


class ChatUnavailable(RuntimeError):
    """The local model cannot be used; the caller falls back to the template."""


class ChatClient(Protocol):
    name: str

    def available(self) -> tuple[bool, Optional[str]]:
        ...

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        ...


def _http_json(url: str, payload: Optional[dict], timeout: float) -> dict:
    data = None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="GET" if payload is None else "POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - loopback only
        body = response.read().decode("utf-8")
    parsed = json.loads(body) if body.strip() else {}
    if not isinstance(parsed, dict):
        raise ValueError("unexpected response shape")
    return parsed


def _loopback(url: str) -> bool:
    return url.startswith("http://127.0.0.1") or url.startswith("http://localhost")


class NullChatClient:
    name = "none"

    def available(self) -> tuple[bool, Optional[str]]:
        return False, "مدل زبانی محلی تنظیم نشده است؛ متن قالبی استفاده می‌شود."

    def complete(self, system_prompt: str, user_prompt: str) -> str:  # noqa: ARG002
        raise ChatUnavailable("no local model configured")


class OllamaChatClient:
    name = "ollama"

    def __init__(
        self,
        url: str,
        model: str,
        *,
        timeout: float = 20.0,
        max_tokens: int = 320,
        temperature: float = 0.2,
        transport: Optional[Transport] = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._transport = transport or _http_json

    def available(self) -> tuple[bool, Optional[str]]:
        if not _loopback(self.url):
            return False, "آدرس مدل باید محلی (loopback) باشد."
        try:
            payload = self._transport(f"{self.url}/api/tags", None, self.timeout)
        except Exception:
            return False, "سرویس Ollama در دسترس نیست."
        names = [str(item.get("name", "")) for item in payload.get("models", []) if isinstance(item, dict)]
        if not any(name == self.model or name.split(":")[0] == self.model.split(":")[0] for name in names):
            return False, "مدل خواسته‌شده در Ollama نصب نیست."
        return True, None

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        try:
            payload = self._transport(
                f"{self.url}/api/chat",
                {
                    "model": self.model,
                    "stream": False,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "options": {"temperature": self.temperature, "num_predict": self.max_tokens},
                },
                self.timeout,
            )
        except Exception as exc:  # noqa: BLE001 - mapped to a safe message
            raise ChatUnavailable("local model did not answer") from exc
        message = payload.get("message") or {}
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ChatUnavailable("local model returned an empty answer")
        return content


class LlamaCppChatClient:
    name = "llamacpp"

    def __init__(
        self,
        url: str,
        model: str,
        *,
        timeout: float = 20.0,
        max_tokens: int = 320,
        temperature: float = 0.2,
        transport: Optional[Transport] = None,
    ) -> None:
        self.url = url.rstrip("/")
        self.model = model
        self.timeout = timeout
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._transport = transport or _http_json

    def available(self) -> tuple[bool, Optional[str]]:
        if not _loopback(self.url):
            return False, "آدرس مدل باید محلی (loopback) باشد."
        for path in ("/health", "/v1/models"):
            try:
                self._transport(f"{self.url}{path}", None, self.timeout)
                return True, None
            except Exception:
                continue
        return False, "سرور llama.cpp در دسترس نیست."

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        try:
            payload = self._transport(
                f"{self.url}/v1/chat/completions",
                {
                    "model": self.model,
                    "temperature": self.temperature,
                    "max_tokens": self.max_tokens,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                },
                self.timeout,
            )
        except Exception as exc:  # noqa: BLE001
            raise ChatUnavailable("local model did not answer") from exc
        choices = payload.get("choices") or []
        content = None
        if choices and isinstance(choices[0], dict):
            message = choices[0].get("message") or {}
            content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise ChatUnavailable("local model returned an empty answer")
        return content


class MediaPipeChatClient:
    """On-device inference through the MediaPipe LLM Inference task API."""

    name = "mediapipe"

    def __init__(self, task_path: str, model: str, *, max_tokens: int = 320, temperature: float = 0.2) -> None:
        self.task_path = task_path
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature
        self._engine = None

    def available(self) -> tuple[bool, Optional[str]]:
        if not self.task_path:
            return False, "مسیر مدل MediaPipe تنظیم نشده است."
        if not Path(self.task_path).is_file():
            return False, "فایل مدل MediaPipe پیدا نشد."
        try:
            self._load_genai()
        except Exception:
            return False, "کتابخانهٔ MediaPipe LLM روی این سیستم در دسترس نیست."
        return True, None

    @staticmethod
    def _load_genai():
        from mediapipe.tasks.python import genai  # local import: optional dependency

        return genai

    def _build_engine(self):
        if self._engine is not None:
            return self._engine
        genai = self._load_genai()
        base_options = genai.BaseOptions(model_asset_path=self.task_path)
        options_cls = getattr(genai, "LlmInferenceOptions", None) or genai.LLMInferenceOptions
        try:
            options = options_cls(
                base_options=base_options,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
            )
        except TypeError:
            options = options_cls(base_options=base_options, max_tokens=self.max_tokens)
        inference_cls = getattr(genai, "LlmInference", None) or genai.LLMInference
        self._engine = inference_cls.create_from_options(options)
        return self._engine

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        try:
            engine = self._build_engine()
            prompt = f"{system_prompt}\n\n{user_prompt}"
            result = engine.generate_response(prompt)
        except Exception as exc:  # noqa: BLE001
            raise ChatUnavailable("on-device model did not answer") from exc
        text = getattr(result, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise ChatUnavailable("on-device model returned an empty answer")
        return text


def create_client(config: LLMConfig) -> ChatClient:
    if config.backend is Backend.OLLAMA:
        return OllamaChatClient(
            config.url,
            config.model,
            timeout=config.timeout_seconds,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
        )
    if config.backend is Backend.LLAMACPP:
        return LlamaCppChatClient(
            config.url,
            config.model,
            timeout=config.timeout_seconds,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
        )
    if config.backend is Backend.MEDIAPIPE:
        return MediaPipeChatClient(
            config.task_path,
            config.model,
            max_tokens=config.max_tokens,
            temperature=config.temperature,
        )
    return NullChatClient()
