"""Ollama client for the Qwen3-VL vision-language model.

The model is used for *description only*. It receives the image plus a short
context of already-measured geometry, and may return only the keys below:

``image_description``, ``posture_observations``, ``not_visible``,
``capture_issues``, ``limits``

Any number with a unit, any disease name and any unknown field is dropped and
recorded in ``rejected_claims``. Numbers in a report never come from here.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.error
import urllib.request
from typing import Callable, Optional

from posture_ai.lab.contracts import Observation, ObservationSource, VisionOutput

DEFAULT_MODEL = os.environ.get("POSTURE_AI_VL_MODEL", "qwen3-vl:4b")
DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
PROMPT_VERSION = "lab-vision-prompt/0.1"

ALLOWED_KEYS = frozenset(
    {"image_description", "posture_observations", "not_visible", "capture_issues", "limits"}
)
ALLOWED_REGIONS = frozenset({"head", "shoulder", "trunk", "pelvis", "legs", "general"})
MAX_DESCRIPTION_CHARS = 600
MAX_OBSERVATIONS = 6
MAX_ITEM_CHARS = 300

_UNIT_WORDS = r"(?:°|deg|degree|درجه|%|cm|mm|سانتی‌?متر|میلی‌?متر|ratio|برابر)"
_NUMBER = r"[0-9\u06F0-\u06F9]+(?:[.,][0-9\u06F0-\u06F9]+)?"
NUMERIC_CLAIM_PATTERN = re.compile(rf"{_NUMBER}\s*{_UNIT_WORDS}|{_UNIT_WORDS}\s*{_NUMBER}", re.IGNORECASE)
NUMERIC_RATIO_PATTERN = re.compile(r"0[.,][0-9\u06F0-\u06F9]+")
DISEASE_CLAIM_PATTERN = re.compile(
    r"اسکولیوز|کیفوز|لوردوز|اسکلیوز|دیسک|فتق|تشخیص|درمان|scoliosis|kyphosis|lordosis|hernia|"
    r"cobb|diagnos|treatment|syndrome|سندرم",
    re.IGNORECASE,
)

PROMPT_FA = """تو یک توصیف‌گر تصویری در یک پروژهٔ پژوهشی پاسچر هستی. وظیفهٔ تو فقط توصیف دقیق آنچه در عکس دیده می‌شود است.

قواعد قطعی:
1. هیچ عدد، زاویه، درصد، اندازه یا نسبت ننویس. اندازه‌گیری‌ها را موتور هندسه انجام می‌دهد.
2. هیچ نام بیماری، تشخیص، علت‌یابی یا توصیهٔ درمانی ننویس.
3. اگر چیزی دیده نمی‌شود یا مطمئن نیستی، آن را در not_visible یا در limits بنویس.
4. فقط مشاهدات قابل مشاهده در همین یک عکس دوبعدی را بنویس.
5. فقط JSON معتبر برگردان و هیچ متن دیگری اضافه نکن.

ساختار پاسخ:
{{
  "image_description": "توصیف کوتاه صحنه، پوشش، نور و کیفیت کلی",
  "posture_observations": [
    {{"region": "head|shoulder|trunk|pelvis|legs|general", "observation": "مشاهدهٔ کیفی", "confidence": "low|medium"}}
  ],
  "not_visible": ["مواردی که در عکس قابل ارزیابی نیستند"],
  "capture_issues": ["مشکلات عکس مثل نور، بریدگی کادر یا پوشش نامناسب"],
  "limits": ["محدودیت‌های تفسیر همین عکس"]
}}

اطلاعات کمکی (این اعداد را در پاسخ تکرار نکن):
{context}
"""


class VisionUnavailable(RuntimeError):
    """Raised when no local vision model can be reached."""


def _http_json(url: str, payload: Optional[dict] = None, timeout: float = 120.0) -> dict:
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers=headers, method="POST" if data else "GET")
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed local host
        return json.loads(response.read().decode("utf-8"))


def _truncate(text: object, limit: int = MAX_ITEM_CHARS) -> str:
    value = " ".join(str(text).split())
    return value[:limit]


def _clean_list(value: object, limit: int = MAX_OBSERVATIONS) -> tuple[str, ...]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return ()
    return tuple(_truncate(item) for item in value[:limit] if str(item).strip())


def parse_vision_payload(payload: object, model: str) -> VisionOutput:
    """Validate a model response against the allowlist; drop everything else."""
    if not isinstance(payload, dict):
        return VisionOutput(model=model, image_description="", status="invalid_response", reason="payload_not_object")

    rejected: list[str] = []
    for key in payload:
        if key not in ALLOWED_KEYS:
            rejected.append(f"unexpected_field:{key}")

    description = _truncate(payload.get("image_description", ""), MAX_DESCRIPTION_CHARS)
    observations: list[Observation] = []
    raw_observations = payload.get("posture_observations", [])
    if isinstance(raw_observations, dict):
        raw_observations = [raw_observations]
    if not isinstance(raw_observations, list):
        rejected.append("invalid_observations_type")
        raw_observations = []

    for item in raw_observations[:MAX_OBSERVATIONS]:
        if not isinstance(item, dict):
            rejected.append("invalid_observation_item")
            continue
        text = _truncate(item.get("observation", ""))
        if not text:
            continue
        if NUMERIC_CLAIM_PATTERN.search(text) or NUMERIC_RATIO_PATTERN.search(text):
            rejected.append("numeric_claim_rejected")
            continue
        if DISEASE_CLAIM_PATTERN.search(text):
            rejected.append("disease_claim_rejected")
            continue
        region = str(item.get("region", "general")).strip().lower()
        if region not in ALLOWED_REGIONS:
            region = "general"
        confidence = str(item.get("confidence", "")).strip().lower()
        observations.append(
            Observation(
                source=ObservationSource.VISION_MODEL,
                region=region,
                text=text,
                confidence=confidence if confidence in {"low", "medium"} else None,
            )
        )

    if NUMERIC_CLAIM_PATTERN.search(description):
        rejected.append("numeric_claim_in_description")

    return VisionOutput(
        model=model,
        image_description=description,
        observations=tuple(observations),
        not_visible=_clean_list(payload.get("not_visible", [])),
        capture_issues=_clean_list(payload.get("capture_issues", [])),
        limits=_clean_list(payload.get("limits", [])),
        rejected_claims=tuple(dict.fromkeys(rejected)),
        status="ok",
    )


class QwenVisionClient:
    """Minimal Ollama chat client with an injectable transport for tests."""

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        host: str = DEFAULT_HOST,
        *,
        transport: Optional[Callable[[str, Optional[dict], float], dict]] = None,
        timeout: float = 120.0,
    ) -> None:
        self.model = model
        self.host = host.rstrip("/")
        self._transport = transport or _http_json
        self.timeout = timeout

    def available(self) -> tuple[bool, Optional[str]]:
        try:
            tags = self._transport(f"{self.host}/api/tags", None, 5.0)
        except Exception:
            return False, "ollama_unreachable"
        names = [str(item.get("name", "")) for item in tags.get("models", []) if isinstance(item, dict)]
        if not names:
            return False, "ollama_has_no_models"
        if not any(name == self.model or name.split(":")[0] == self.model.split(":")[0] for name in names):
            return False, f"model_not_pulled:{self.model}"
        return True, None

    def build_prompt(self, context_lines: list[str]) -> str:
        context = "\n".join(f"- {line}" for line in context_lines) or "- بدون دادهٔ هندسی"
        return PROMPT_FA.format(context=context)

    def analyze(
        self,
        image_bytes: bytes,
        context_lines: Optional[list[str]] = None,
        *,
        skip_availability_check: bool = False,
    ) -> VisionOutput:
        if not skip_availability_check:
            ok, reason = self.available()
            if not ok:
                return VisionOutput(model=self.model, image_description="", status="unavailable", reason=reason)
        prompt = self.build_prompt(context_lines or [])
        payload = {
            "model": self.model,
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.2, "num_predict": 700},
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(image_bytes).decode("ascii")],
                }
            ],
        }
        try:
            response = self._transport(f"{self.host}/api/chat", payload, self.timeout)
        except Exception as exc:
            return VisionOutput(model=self.model, image_description="", status="unavailable", reason=f"ollama_request_failed:{type(exc).__name__}")
        content = ""
        message = response.get("message")
        if isinstance(message, dict):
            content = str(message.get("content", ""))
        elif isinstance(response.get("response"), str):
            content = str(response["response"])
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError:
            return VisionOutput(model=self.model, image_description="", status="invalid_response", reason="response_not_json")
        return parse_vision_payload(parsed, self.model)
