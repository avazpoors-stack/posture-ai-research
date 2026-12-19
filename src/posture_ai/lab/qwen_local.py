"""Qwen3-VL-4B without an Ollama daemon: one model folder, three runtimes.

The weights are **not** in this repository and never will be: the BF16 checkpoint
is about 8.3 GB and a Q4_K_M GGUF about 3.1 GB, which is far beyond what a Git
repository should carry (and the licence, not the size, is the real reason to keep
them out of version control). What *is* in the repository is the plumbing that
makes the model part of the application:

- ``llama_server`` — talk to a ``llama-server`` that runs our own GGUF folder.
  Standard library only, no Python ML dependencies, works on CPU.
- ``transformers`` — load the checkpoint in-process with ``transformers>=4.57``.
  Optional, lazily imported, and never required by tests or CI.
- ``ollama`` — the existing path, kept as the default so nothing changes for
  anyone who already has it working.

A small manifest next to the weights records what was downloaded, its licence and
its SHA-256 digests, so ``available()`` can say *why* it is not usable instead of
guessing. The model is still used for description only: every text field passes
the same policy filter as the Ollama path, and no number in a report comes from it.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping, Optional

from posture_ai.lab.contracts import VisionOutput
from posture_ai.lab.qwen_service import (
    PROMPT_FA,
    PROMPT_VERSION,
    QwenVisionClient,
    extract_json_object,
    parse_vision_payload,
)

__all__ = [
    "AutoVisionClient",
    "BACKEND_ENV",
    "SERVER_ENV",
    "DEFAULT_MODEL_ID",
    "DEFAULT_SERVER",
    "LocalModelMissing",
    "MODEL_DIR_ENV",
    "ModelManifest",
    "QwenLocalClient",
    "TransformersRuntime",
    "build_backend_client",
    "create_vision_client",
    "read_manifest",
    "verify_model_dir",
]

BACKEND_ENV = "POSTURE_AI_LAB_VISION_BACKEND"
#: Probe order for ``auto``: the cheapest and most common path first.
AUTO_ORDER = ("ollama", "llama_server", "transformers")
MODEL_DIR_ENV = "POSTURE_AI_LAB_QWEN_DIR"
SERVER_ENV = "POSTURE_AI_LAB_QWEN_SERVER"
DEFAULT_MODEL_ID = "Qwen/Qwen3-VL-4B-Instruct"
DEFAULT_SERVER = "http://127.0.0.1:8080"
MANIFEST_NAME = "posture_model_manifest.json"
LOCAL_BACKENDS = frozenset({"llama_server", "llama-server", "llamacpp", "local"})
INPROCESS_BACKENDS = frozenset({"transformers", "inprocess"})


class LocalModelMissing(RuntimeError):
    """Raised when a model folder cannot be used; the message is for the operator."""


@dataclass(frozen=True)
class ModelManifest:
    """What the model folder contains, recorded when it was prepared."""

    model_id: str
    revision: str
    quantisation: str
    licence: str
    files: Mapping[str, str]
    total_bytes: int = 0
    runtime: str = "llama_server"

    def as_dict(self) -> dict:
        return {
            "model_id": self.model_id,
            "revision": self.revision,
            "quantisation": self.quantisation,
            "licence": self.licence,
            "files": dict(self.files),
            "total_bytes": self.total_bytes,
            "runtime": self.runtime,
        }


def read_manifest(directory: Path | str) -> ModelManifest:
    path = Path(directory) / MANIFEST_NAME
    if not path.is_file():
        raise LocalModelMissing("manifest_missing")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LocalModelMissing("manifest_unreadable") from exc
    if not isinstance(raw, dict):
        raise LocalModelMissing("manifest_unreadable")
    files = raw.get("files")
    if not isinstance(files, dict) or not files:
        raise LocalModelMissing("manifest_has_no_files")
    return ModelManifest(
        model_id=str(raw.get("model_id") or DEFAULT_MODEL_ID),
        revision=str(raw.get("revision") or ""),
        quantisation=str(raw.get("quantisation") or "unknown"),
        licence=str(raw.get("licence") or "unknown"),
        files={str(name): str(digest) for name, digest in files.items()},
        total_bytes=int(raw.get("total_bytes") or 0),
        runtime=str(raw.get("runtime") or "llama_server"),
    )


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024 * 4), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_model_dir(
    directory: Path | str, *, check_hashes: bool = False
) -> tuple[bool, Optional[str]]:
    """Check that every file the manifest lists is present (and optionally intact)."""
    folder = Path(directory)
    if not folder.is_dir():
        return False, "model_dir_missing"
    try:
        manifest = read_manifest(folder)
    except LocalModelMissing as exc:
        return False, str(exc)
    for name, expected in manifest.files.items():
        candidate = folder / name
        if not candidate.is_file():
            return False, f"file_missing:{name}"
        if check_hashes and expected and _sha256(candidate) != expected:
            return False, f"file_hash_mismatch:{name}"
    return True, None


def _post_json(url: str, payload: dict, timeout: float) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed local host
        return json.loads(response.read().decode("utf-8"))


def _image_data_url(image_bytes: bytes) -> str:
    return "data:image/jpeg;base64," + base64.b64encode(image_bytes).decode("ascii")


class TransformersRuntime:
    """In-process runtime for ``transformers>=4.57`` (optional, GPU recommended)."""

    def __init__(self, model_dir: Path | str, *, max_new_tokens: int = 700) -> None:
        self.model_dir = str(model_dir)
        self.max_new_tokens = max_new_tokens
        self._model = None
        self._processor = None
        self._torch = None

    def _load(self) -> None:
        try:
            import torch  # noqa: PLC0415 - optional dependency
            from transformers import AutoProcessor, Qwen3VLForConditionalGeneration  # noqa: PLC0415
        except Exception as exc:  # ImportError or a broken CUDA build
            raise LocalModelMissing(f"transformers_missing:{type(exc).__name__}") from exc
        self._torch = torch
        try:
            self._model = Qwen3VLForConditionalGeneration.from_pretrained(
                self.model_dir, dtype="auto", device_map="auto"
            )
            self._processor = AutoProcessor.from_pretrained(self.model_dir)
        except Exception as exc:
            raise LocalModelMissing(f"model_load_failed:{type(exc).__name__}") from exc

    def generate(self, image_bytes: bytes, prompt: str) -> str:
        """Return the raw model answer, exactly like the Ollama path does."""
        if self._model is None:
            self._load()
        assert self._torch is not None and self._model is not None and self._processor is not None
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "image", "image": _image_data_url(image_bytes)},
                    {"type": "text", "text": prompt},
                ],
            }
        ]
        try:
            inputs = self._processor.apply_chat_template(
                messages,
                tokenize=True,
                add_generation_prompt=True,
                return_dict=True,
                return_tensors="pt",
            ).to(self._model.device)
            with self._torch.no_grad():
                generated = self._model.generate(**inputs, max_new_tokens=self.max_new_tokens)
            trimmed = [
                output[len(input_ids):]
                for input_ids, output in zip(inputs.input_ids, generated)
            ]
            return self._processor.batch_decode(
                trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
            )[0]
        except Exception as exc:
            raise LocalModelMissing(f"generation_failed:{type(exc).__name__}") from exc


class QwenLocalClient:
    """Same contract as :class:`QwenVisionClient`, backed by our own model folder."""

    prompt_version = PROMPT_VERSION

    def __init__(
        self,
        *,
        model_dir: Optional[str | Path] = None,
        backend: str = "llama_server",
        server: str = DEFAULT_SERVER,
        model_tag: Optional[str] = None,
        transport: Optional[Callable[[str, dict, float], dict]] = None,
        runtime=None,
        timeout: float = 180.0,
        json_mode: bool = True,
    ) -> None:
        self.backend = "transformers" if backend in INPROCESS_BACKENDS else "llama_server"
        self.model_dir = Path(model_dir) if model_dir else None
        self.server = server.rstrip("/")
        self.timeout = timeout
        self.json_mode = json_mode
        self._transport = transport or _post_json
        self._runtime = runtime
        self._manifest: Optional[ModelManifest] = None
        self.model = model_tag or "qwen3-vl:4b-local"

    # -- introspection -----------------------------------------------------
    def manifest(self) -> ModelManifest:
        if self._manifest is None:
            if self.model_dir is None:
                raise LocalModelMissing("model_dir_not_configured")
            self._manifest = read_manifest(self.model_dir)
        return self._manifest

    def available(self) -> tuple[bool, Optional[str]]:
        if self.model_dir is None:
            return False, "model_dir_not_configured"
        ok, reason = verify_model_dir(self.model_dir)
        if not ok:
            return False, reason
        if self.backend == "transformers":
            try:
                import transformers  # noqa: F401,PLC0415 - optional dependency
            except Exception:
                return False, "transformers_missing"
            return True, None
        try:
            with urllib.request.urlopen(f"{self.server}/v1/models", timeout=5.0) as response:  # noqa: S310
                response.read()
        except Exception:
            return False, "llama_server_unreachable"
        return True, None

    def describe_backend(self) -> dict:
        """Operator-facing facts: what is loaded, from where, under which licence."""
        info: dict = {"backend": self.backend, "model_dir": str(self.model_dir or ""), "server": self.server}
        try:
            manifest = self.manifest()
        except LocalModelMissing as exc:
            info["manifest_error"] = str(exc)
            return info
        info.update(
            model_id=manifest.model_id,
            revision=manifest.revision,
            quantisation=manifest.quantisation,
            licence=manifest.licence,
            total_bytes=manifest.total_bytes,
        )
        return info

    # -- inference ---------------------------------------------------------
    def build_prompt(self, context_lines: Optional[list[str]] = None) -> str:
        context = "\n".join(f"- {line}" for line in (context_lines or [])) or "- بدون دادهٔ هندسی"
        return PROMPT_FA.format(context=context)

    def _ask_server(self, prompt: str, image_bytes: bytes) -> str:
        payload = {
            "model": self.manifest().model_id,
            "temperature": 0.2,
            "max_tokens": 700,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": _image_data_url(image_bytes)}},
                    ],
                }
            ],
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        try:
            response = self._transport(f"{self.server}/v1/chat/completions", payload, self.timeout)
        except urllib.error.HTTPError as exc:
            # Older llama.cpp builds reject response_format; the prompt still asks for JSON.
            if self.json_mode and exc.code in {400, 422}:
                payload.pop("response_format", None)
                response = self._transport(f"{self.server}/v1/chat/completions", payload, self.timeout)
            else:
                raise
        choices = response.get("choices")
        if not isinstance(choices, list) or not choices:
            raise LocalModelMissing("server_returned_no_choices")
        message = choices[0].get("message") if isinstance(choices[0], dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LocalModelMissing("server_returned_empty_content")
        return content

    def ask(self, prompt: str, image_bytes: bytes) -> str:
        """Send an arbitrary prompt to the loaded model; return the raw text."""
        if self.backend == "transformers":
            if self._runtime is None:
                if self.model_dir is None:
                    raise LocalModelMissing("model_dir_not_configured")
                self._runtime = TransformersRuntime(self.model_dir)
            return self._runtime.generate(image_bytes, prompt)
        return self._ask_server(prompt, image_bytes)

    def analyze(
        self,
        image_bytes: bytes,
        context_lines: Optional[list[str]] = None,
        *,
        skip_availability_check: bool = False,
    ) -> VisionOutput:
        """Run one description request; never raises for a missing model."""
        if not skip_availability_check:
            ok, reason = self.available()
            if not ok:
                return VisionOutput(
                    model=self.model, image_description="", status="unavailable", reason=reason
                )
        prompt = self.build_prompt(context_lines)
        try:
            if self.backend == "transformers":
                if self._runtime is None:
                    if self.model_dir is None:
                        raise LocalModelMissing("model_dir_not_configured")
                    self._runtime = TransformersRuntime(self.model_dir)
                content = self._runtime.generate(image_bytes, prompt)
            else:
                content = self._ask_server(prompt, image_bytes)
        except LocalModelMissing as exc:
            return VisionOutput(
                model=self.model, image_description="", status="unavailable", reason=str(exc)
            )
        except Exception as exc:  # a broken server must not take the session down
            return VisionOutput(
                model=self.model,
                image_description="",
                status="unavailable",
                reason=f"local_vision_failed:{type(exc).__name__}",
            )
        parsed = extract_json_object(content)
        if parsed is None:
            return VisionOutput(
                model=self.model, image_description="", status="invalid_response", reason="response_not_json"
            )
        return parse_vision_payload(parsed, self.model)


class AutoVisionClient:
    """Use whichever vision backend is actually usable, without being asked.

    The operator should not have to know whether the model arrived as an Ollama
    tag, a llama.cpp server or an in-process checkpoint. This client probes the
    backends in a fixed order at call time, remembers the winner, and reports the
    probe result so the report can explain *why* nothing ran.

    Failures never masquerade as results: if every backend is unusable the client
    returns ``VisionOutput(status="unavailable")`` with the reason of the most
    informative probe.
    """

    backend = "auto"

    def __init__(self, candidates: list[tuple[str, object]]) -> None:
        self._candidates = list(candidates)
        self._chosen: Optional[tuple[str, object]] = None
        self.attempts: list[dict] = []

    # -- probing -----------------------------------------------------------
    def _probe(self) -> list[tuple[str, object]]:
        usable: list[tuple[str, object]] = []
        self.attempts = []
        for name, client in self._candidates:
            try:
                ok, reason = client.available()  # type: ignore[attr-defined]
            except Exception as exc:  # a broken runtime must not break the page
                ok, reason = False, f"backend_error:{type(exc).__name__}"
            self.attempts.append(
                {
                    "backend": name,
                    "available": bool(ok),
                    "reason": reason,
                    "model": getattr(client, "model", None),
                }
            )
            if ok:
                usable.append((name, client))
        self._chosen = usable[0] if usable else None
        return usable

    @property
    def model(self) -> str:
        """The model the next call will actually use, not just the first candidate."""
        if self._chosen is not None:
            client = self._chosen[1]
            resolved = getattr(client, "request_model", None)
            name = resolved() if callable(resolved) else getattr(client, "model", "")
            return str(name or "")
        first = self._candidates[0] if self._candidates else None
        return str(getattr(first[1], "model", "") or "") if first else ""

    def available(self) -> tuple[bool, Optional[str]]:
        usable = self._probe()
        if usable:
            return True, None
        reasons = [row["reason"] for row in self.attempts if row.get("reason")]
        if not reasons:
            return False, "no_vision_backend"
        # ``*_unreachable`` and ``model_dir_not_configured`` are the least useful
        # explanations; prefer a concrete one (queued model, missing runtime).
        for reason in reasons:
            if not str(reason).endswith("_unreachable") and reason != "model_dir_not_configured":
                return False, str(reason)
        return False, str(reasons[0])

    def describe_backend(self) -> dict:
        return {
            "backend": self.backend,
            "chosen": self._chosen[0] if self._chosen else None,
            "attempts": list(self.attempts),
        }

    # -- inference ---------------------------------------------------------
    def ask(self, prompt: str, image_bytes: bytes) -> str:
        order = self._probe()
        if not order:
            ok, reason = self.available()
            raise RuntimeError(f"no_vision_backend:{reason}")
        errors = []
        for name, client in order:
            try:
                return client.ask(prompt, image_bytes)  # type: ignore[attr-defined]
            except Exception as exc:  # try the next usable backend
                errors.append(f"{name}:{type(exc).__name__}")
        raise RuntimeError("all_vision_backends_failed:" + ",".join(errors))

    def analyze(
        self,
        image_bytes: bytes,
        context_lines: Optional[list[str]] = None,
        *,
        skip_availability_check: bool = False,
    ) -> VisionOutput:
        """First usable backend that produces a real answer wins."""
        clients = (
            [(name, client) for name, client in self._candidates]
            if skip_availability_check
            else self._probe()
        )
        if not clients:
            ok, reason = self.available()
            return VisionOutput(model=self.model, image_description="", status="unavailable", reason=reason)
        last: Optional[VisionOutput] = None
        for name, client in clients:
            try:
                result = client.analyze(  # type: ignore[attr-defined]
                    image_bytes, context_lines, skip_availability_check=skip_availability_check
                )
            except Exception as exc:
                last = VisionOutput(
                    model=self.model,
                    image_description="",
                    status="unavailable",
                    reason=f"{name}_failed:{type(exc).__name__}",
                )
                continue
            if result.status != "unavailable":
                return result
            last = result
        return last or VisionOutput(
            model=self.model, image_description="", status="unavailable", reason="no_vision_backend"
        )


def build_backend_client(backend: str, **kwargs):
    """One concrete client for one named backend (no nesting, no recursion)."""
    backend = backend.strip().lower()
    if backend in LOCAL_BACKENDS or backend in INPROCESS_BACKENDS:
        local_kwargs = {
            "model_dir": os.environ.get(MODEL_DIR_ENV),
            "backend": "transformers" if backend in INPROCESS_BACKENDS else "llama_server",
            "server": os.environ.get("POSTURE_AI_LAB_QWEN_SERVER", DEFAULT_SERVER),
        }
        if "transport" in kwargs:
            local_kwargs["transport"] = kwargs["transport"]
        if "runtime" in kwargs:
            local_kwargs["runtime"] = kwargs["runtime"]
        return QwenLocalClient(**local_kwargs)
    ollama_kwargs = {key: value for key, value in kwargs.items() if key in {"model", "host", "transport", "timeout"}}
    # The application may use whichever vision model is actually pulled; an
    # operator who needs an audited, exact checkpoint sets this flag to 0.
    strict = os.environ.get("POSTURE_AI_LAB_QWEN_STRICT_MODEL", "").strip().lower() in {"1", "true", "yes"}
    ollama_kwargs.setdefault("allow_model_discovery", not strict)
    return QwenVisionClient(**ollama_kwargs)


def create_vision_client(*, backend: Optional[str] = None, **kwargs):
    """Pick the vision backend; ``auto`` is the default and calls the model itself.

    ``backend`` is an explicit choice from the request (the UI control); when it is
    ``None`` the value of ``POSTURE_AI_LAB_VISION_BACKEND`` decides. ``auto`` probes
    Ollama, then a local llama.cpp server, then an in-process checkpoint, and uses
    the first one that works — so a user who installs any supported model gets a
    description without setting an environment variable or ticking a box.
    """
    backend = (backend or os.environ.get(BACKEND_ENV, "auto")).strip().lower()
    if backend in {"auto", "", "any"}:
        return AutoVisionClient(
            [(name, build_backend_client(name, **kwargs)) for name in AUTO_ORDER]
        )
    return build_backend_client(backend, **kwargs)
