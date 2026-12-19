"""Ollama client for the Qwen3-VL vision-language model.

The model is used for *description only*. It receives a sanitized copy of the
image plus a short qualitative context, and may return only these keys:

``image_description``, ``posture_observations``, ``not_visible``,
``capture_issues``, ``limits``

Every text field — not just the observations — passes through the same filter:
a sentence containing a measurement (number + unit/ratio) or a disease/treatment
claim is removed and the reason is recorded in ``rejected_claims``. Unknown
fields are ignored and recorded. Numbers in a report never come from here.
"""
from __future__ import annotations

import base64
import json
import os
import re
import urllib.request
from typing import Callable, Optional

from posture_ai.lab.contracts import Observation, ObservationSource, VisionOutput

DEFAULT_MODEL = os.environ.get("POSTURE_AI_VL_MODEL", "qwen3-vl:4b")
DEFAULT_HOST = os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434")
PROMPT_VERSION = "lab-vision-prompt/0.2"

ALLOWED_KEYS = frozenset(
    {"image_description", "posture_observations", "not_visible", "capture_issues", "limits"}
)
ALLOWED_REGIONS = frozenset({"head", "shoulder", "trunk", "pelvis", "legs", "general"})
MAX_DESCRIPTION_CHARS = 600
MAX_OBSERVATIONS = 6
MAX_LIST_ITEMS = 6
MAX_ITEM_CHARS = 300

_UNIT_WORDS = r"(?:°|deg|degree|درجه|%|cm|mm|سانتی‌?متر|میلی‌?متر|ratio|برابر|پیکسل|pixel)"
_NUMBER = r"[0-9\u06F0-\u06F9]+(?:[.,][0-9\u06F0-\u06F9]+)?"
NUMERIC_CLAIM_PATTERN = re.compile(rf"{_NUMBER}\s*{_UNIT_WORDS}|{_UNIT_WORDS}\s*{_NUMBER}", re.IGNORECASE)
NUMERIC_RATIO_PATTERN = re.compile(r"0[.,][0-9\u06F0-\u06F9]+")
DISEASE_CLAIM_PATTERN = re.compile(
    r"اسکولیوز|کیفوز|لوردوز|اسکلیوز|دیسک|فتق|تشخیص|درمان|scoliosis|kyphosis|lordosis|hernia|"
    r"cobb|diagnos|treatment|syndrome|سندرم|اختلال\s*شدید",
    re.IGNORECASE,
)
SENTENCE_SPLIT = re.compile(r"(?<=[.!?؛])\s+")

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
    return " ".join(str(text).split())[:limit]


def filter_model_text(text: object, rejected: list[str], limit: int = MAX_ITEM_CHARS) -> str:
    """Remove measurement and disease sentences from any model-provided text.

    Filtering is applied uniformly to the description, every observation and
    every list item, so no model text bypasses the policy.
    """
    raw = _truncate(text, limit * 4)
    if not raw:
        return ""
    kept: list[str] = []
    for sentence in SENTENCE_SPLIT.split(raw):
        candidate = sentence.strip()
        if not candidate:
            continue
        if NUMERIC_CLAIM_PATTERN.search(candidate) or NUMERIC_RATIO_PATTERN.search(candidate):
            rejected.append("numeric_claim_rejected")
            continue
        if DISEASE_CLAIM_PATTERN.search(candidate):
            rejected.append("disease_claim_rejected")
            continue
        kept.append(candidate)
    return _truncate(" ".join(kept), limit)


def _clean_list(value: object, rejected: list[str], limit: int = MAX_LIST_ITEMS) -> tuple[str, ...]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return ()
    cleaned: list[str] = []
    for item in value[:limit]:
        text = filter_model_text(item, rejected, MAX_ITEM_CHARS)
        if text:
            cleaned.append(text)
    return tuple(cleaned)


def parse_vision_payload(payload: object, model: str) -> VisionOutput:
    """Validate a model response against the allowlist and text policy."""
    if not isinstance(payload, dict):
        return VisionOutput(model=model, image_description="", status="invalid_response", reason="payload_not_object")

    rejected: list[str] = []
    for key in payload:
        if key not in ALLOWED_KEYS:
            rejected.append(f"unexpected_field:{key}")

    description = filter_model_text(payload.get("image_description", ""), rejected, MAX_DESCRIPTION_CHARS)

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
        text = filter_model_text(item.get("observation", ""), rejected)
        if not text:
            continue
        region = str(item.get("region", "general")).strip().lower()
        if region not in ALLOWED_REGIONS:
            rejected.append(f"invalid_region:{region[:24]}")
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

    return VisionOutput(
        model=model,
        image_description=description,
        observations=tuple(observations),
        not_visible=_clean_list(payload.get("not_visible", []), rejected),
        capture_issues=_clean_list(payload.get("capture_issues", []), rejected),
        limits=_clean_list(payload.get("limits", []), rejected),
        rejected_claims=tuple(dict.fromkeys(rejected)),
        status="ok",
    )


#: Names that identify a vision-capable local model. Used only to *find* a model
#: when the requested tag is absent; the prompt and the parser stay unchanged.
VISION_MODEL_HINTS = re.compile(
    r"(?:vl|vision|llava|gemma3|moondream|minicpm[-_]?v|qwen2\.?5?[-_]?vl|bakllava|pixtral)",
    re.IGNORECASE,
)

_CODE_FENCE = re.compile(r"^\s*```(?:json|JSON)?\s*|\s*```\s*$")


def extract_json_object(text: object) -> Optional[dict]:
    """Return the first JSON object inside a model answer, or ``None``.

    Small local models routinely wrap their JSON in a Markdown fence, prepend a
    sentence, or add a trailing comment. None of that changes the content, so the
    parser looks for the object instead of demanding a pure-JSON answer. This is
    the difference between "the model refused" and "the model answered, awkwardly".
    """
    if isinstance(text, dict):
        return text
    raw = str(text or "").strip()
    if not raw:
        return None
    candidates = [raw, _CODE_FENCE.sub("", raw).strip()]
    start, end = raw.find("{"), raw.rfind("}")
    if start != -1 and end > start:
        candidates.append(raw[start : end + 1])
    for candidate in candidates:
        if not candidate:
            continue
        try:
            parsed = json.loads(candidate)
        except (json.JSONDecodeError, ValueError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def model_matches(requested: str, available: str) -> bool:
    """Compare model tags exactly: ``qwen3-vl:4b`` must not accept ``:8b``."""
    if requested.strip() == available.strip():
        return True


    requested_name, _, requested_tag = requested.strip().partition(":")
    available_name, _, available_tag = available.strip().partition(":")
    if requested_name != available_name:
        return False
    return (requested_tag or "latest") == (available_tag or "latest")


class QwenVisionClient:
    """Minimal Ollama chat client with an injectable transport for tests."""

    def __init__(
        self,
        model: Optional[str] = None,
        host: str = DEFAULT_HOST,
        *,
        transport: Optional[Callable[[str, Optional[dict], float], dict]] = None,
        timeout: float = 120.0,
        allow_model_discovery: bool = False,
    ) -> None:
        self.model = model or DEFAULT_MODEL
        self.backend = "ollama"
        #: Auto-selecting another pulled vision model is an *application* behaviour.
        #: A direct client (a test, a benchmark, an audited run) keeps the strict
        #: "four-b means four-b" rule unless it opts in.
        self.allow_model_discovery = allow_model_discovery
        self.host = host.rstrip("/")
        self._transport = transport or _http_json
        self.timeout = timeout
        #: Filled in by ``available()`` when the requested tag is missing but a
        #: different vision model is pulled. Requests then use that model.
        self.resolved_model: Optional[str] = None

    def request_model(self) -> str:
        """The tag the next request must use (explicit choice, else discovered)."""
        return self.resolved_model or self.model

    def available(self) -> tuple[bool, Optional[str]]:
        try:
            tags = self._transport(f"{self.host}/api/tags", None, 5.0)
        except Exception:
            return False, "ollama_unreachable"
        names = [str(item.get("name", "")) for item in tags.get("models", []) if isinstance(item, dict)]
        if not names:
            return False, "ollama_has_no_models"
        if any(model_matches(self.model, name) for name in names):
            self.resolved_model = None
            return True, None
        # The requested tag is not pulled, but another vision model may be. Picking
        # it automatically is what makes «صدا زدن خودکار» real: the user installs a
        # model, and the lab uses it without editing an env var or a dropdown.
        if self.allow_model_discovery:
            for name in names:
                if VISION_MODEL_HINTS.search(name):
                    self.resolved_model = name
                    return True, None
        return False, f"model_not_pulled:{self.model}"

    def describe_backend(self) -> dict:
        return {
            "backend": self.backend,
            "host": self.host,
            "requested_model": self.model,
            "resolved_model": self.request_model(),
        }

    def build_prompt(self, context_lines: list[str]) -> str:
        context = "\n".join(f"- {line}" for line in context_lines) or "- بدون دادهٔ هندسی"
        return PROMPT_FA.format(context=context)

    def ask(self, prompt: str, image_bytes: bytes) -> str:
        """Send an arbitrary prompt and return the raw answer text.

        Used by the multi-view vision stage, which has its own prompt and its own
        strict parser. Failures raise: the caller decides how to report them.
        """
        payload = {
            "model": self.request_model(),
            "stream": False,
            "format": "json",
            "options": {"temperature": 0.2, "num_predict": 800},
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                    "images": [base64.b64encode(image_bytes).decode("ascii")],
                }
            ],
        }
        response = self._transport(f"{self.host}/api/chat", payload, self.timeout)
        message = response.get("message") if isinstance(response, dict) else None
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            raise RuntimeError("ollama_returned_no_content")
        return content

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
                return VisionOutput(model=self.request_model(), image_description="", status="unavailable", reason=reason)
        prompt = self.build_prompt(context_lines or [])
        payload = {
            "model": self.request_model(),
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
            return VisionOutput(
                model=self.request_model(),
                image_description="",
                status="unavailable",
                reason=f"ollama_request_failed:{type(exc).__name__}",
            )
        content = ""
        message = response.get("message")
        if isinstance(message, dict):
            content = str(message.get("content", ""))
        elif isinstance(response.get("response"), str):
            content = str(response["response"])
        parsed = extract_json_object(content)
        if parsed is None:
            # One retry, with the format rule restated. A local model that ignored
            # "JSON only" the first time usually complies the second; a model that
            # still refuses is reported as unavailable evidence, never as a result.
            try:
                retry = self._transport(
                    f"{self.host}/api/chat",
                    {
                        **payload,
                        "messages": [
                            {
                                "role": "user",
                                "content": prompt + "\n\nپاسخ فقط یک شیء JSON معتبر باشد؛ بدون توضیح و بدون Markdown.",
                                "images": payload["messages"][0]["images"],
                            }
                        ],
                    },
                    self.timeout,
                )
            except Exception as exc:
                return VisionOutput(
                    model=self.request_model(),
                    image_description="",
                    status="unavailable",
                    reason=f"ollama_request_failed:{type(exc).__name__}",
                )
            message = retry.get("message") if isinstance(retry, dict) else None
            content = str(message.get("content", "")) if isinstance(message, dict) else str(retry.get("response", ""))
            parsed = extract_json_object(content)
            if parsed is None:
                return VisionOutput(
                    model=self.request_model(),
                    image_description="",
                    status="invalid_response",
                    reason="response_not_json",
                )
        return parse_vision_payload(parsed, self.request_model())
