"""The vision stage for one view: a v2 prompt, and a parser that trusts nothing.

The language model is allowed to *describe* what it sees in one photograph. It is
not allowed to measure, to name a condition, or to speak about another view. This module makes
that enforceable:

* the prompt names the view and the only metric ids that view can evidence;
* the parser accepts a strict shape, drops anything outside it, and records every
  dropped item instead of quietly repairing it;
* a measurement-like sentence (degree, percent, centimetre) is refused by
  ``VisionObservation`` itself, so it can never reach the report;
* a missing model is a state (``unavailable``) with a reason, never an exception
  and never a claim that vision ran.

Nothing here calls a model on its own: the caller injects a stage
(``vision_stage(client, ...)``) and the engine runs it only when asked.
"""
from __future__ import annotations

import json
from typing import Callable, Iterable, Optional, Sequence

from posture_ai.lab.evidence import (
    ConfidenceLevel,
    VisionEvidence,
    VisionObservation,
    VisionSeverity,
)
from posture_ai.lab.multiview.catalog import metrics_for_view
from posture_ai.lab.multiview.messages import landmark_label_fa
from posture_ai.lab.multiview.views import ViewName

__all__ = [
    "PROMPT_VERSION",
    "MAX_OBSERVATIONS",
    "MAX_TEXT_CHARS",
    "allowed_metric_ids",
    "build_prompt",
    "parse_vision_payload_v2",
    "vision_stage",
    "VISION_STATUS_FA",
]

PROMPT_VERSION = "multiview-v2"

#: A photograph supports a handful of observations, not a page of them.
MAX_OBSERVATIONS = 8
MAX_TEXT_CHARS = 400

#: Reader-facing names for the four possible outcomes of the vision stage.
VISION_STATUS_FA = {
    "ok": "توصیف تصویری انجام شد",
    "unavailable": "مدل بینایی در دسترس نبود؛ فقط هندسه اجرا شد",
    "invalid_response": "پاسخ مدل معتبر نبود و استفاده نشد",
    "rejected": "هیچ مشاهده‌ای از پاسخ مدل پذیرفته نشد",
    "not_requested": "توصیف تصویری درخواست نشده بود",
    "skipped": "تصویر پیش از مرحلهٔ بینایی رد شد؛ به مدل فرستاده نشد",
}

_PROMPT_FA = """تو یک توصیف‌گر تصویری در یک پروژهٔ پژوهشی پاسچر هستی و فقط یک عکس داری.
این عکس برای نمای «{view_fa}» گرفته شده است.

قواعد قطعی:
۱. هیچ عدد، زاویه، درصد، اندازه، نسبت یا فاصله ننویس. همهٔ اندازه‌گیری‌ها کار موتور هندسه است.
۲. هیچ نام بیماری، تشخیص، علت‌یابی یا توصیهٔ درمانی ننویس.
۳. فقط دربارهٔ همین یک نما حرف بزن؛ دربارهٔ نماهای دیگر هیچ حکمی نده.
۴. هر مشاهده باید شاهد تصویری داشته باشد: دقیقاً چه چیزی در تصویر دیده می‌شود که این حرف را پشتیبانی می‌کند.
۵. اگر چیزی پوشیده است یا مطمئن نیستی، همان را در possible_occlusion یا uncertainty بنویس.
۶. برای هر مشاهده، شاخص‌های مرتبط را از این فهرست انتخاب کن و اگر هیچ‌کدام مربوط نیست، فهرست را خالی بگذار:
{metrics}
۷. severity فقط یکی از none / minor / marked باشد.
۸. uncertainty فقط یکی از low / moderate / high باشد.
۹. فقط JSON معتبر برگردان و هیچ متن دیگری اضافه نکن.

ساختار پاسخ:
{{
  "observations": [
    {{
      "observation": "مشاهدهٔ کیفی و کوتاه",
      "related_view": "{view_code}",
      "visual_evidence": "چه چیزی در تصویر دیده می‌شود",
      "possible_occlusion": "توضیح یا null",
      "uncertainty": "low|moderate|high",
      "severity": "none|minor|marked",
      "metric_ids": ["F01"],
      "limitations": ["محدودیت تفسیر این مشاهده"]
    }}
  ],
  "not_visible": ["مواردی که در این عکس دیده نمی‌شوند"],
  "capture_issues": ["مشکلات عکس مثل نور یا بریدگی کادر"]
}}
"""


def allowed_metric_ids(view: ViewName) -> tuple[str, ...]:
    """The only metric ids an observation for this view may mention."""
    return tuple(spec.metric_id for spec in metrics_for_view(view))


def build_prompt(
    view: ViewName,
    *,
    geometry_lines: Optional[Sequence[str]] = None,
) -> str:
    """The v2 prompt for one view.

    ``geometry_lines`` are shown to the model as context only; the prompt says
    explicitly that it must not repeat them as its own measurements.
    """
    metrics = allowed_metric_ids(view)
    metric_lines = "\n".join(
        f"   - {spec.metric_id}: {spec.name_fa}" for spec in metrics_for_view(view)
    ) or "   - (هیچ شاخص هندسی برای این نما تعریف نشده است)"
    prompt = _PROMPT_FA.format(view_fa=view.label_fa, view_code=view.value, metrics=metric_lines)
    if geometry_lines:
        prompt += (
            "\nاطلاعات کمکی از موتور هندسه (فقط برای زمینه؛ این اعداد را تکرار نکن و به آن‌ها استناد نکن):\n"
            + "\n".join(f"- {line}" for line in geometry_lines)
        )
    return prompt


def _clip(text: object) -> str:
    value = str(text or "").strip()
    return value[:MAX_TEXT_CHARS]


def _level(value: object, default: ConfidenceLevel) -> ConfidenceLevel:
    table = {"low": ConfidenceLevel.LOW, "moderate": ConfidenceLevel.MODERATE, "high": ConfidenceLevel.HIGH}
    return table.get(str(value or "").strip().lower(), default)


def _severity(value: object) -> VisionSeverity:
    table = {"none": VisionSeverity.NONE, "minor": VisionSeverity.MINOR, "marked": VisionSeverity.MARKED}
    return table.get(str(value or "").strip().lower(), VisionSeverity.NONE)


def _strip_code_fence(text: str) -> str:
    """Models like to wrap JSON in ```json … ``` even when told not to."""
    body = text.strip()
    if body.startswith("```"):
        body = body.split("\n", 1)[1] if "\n" in body else ""
        if body.rstrip().endswith("```"):
            body = body.rstrip()[:-3]
    return body.strip()


def parse_vision_payload_v2(
    raw_text: str,
    *,
    view: ViewName,
    model: str = "",
) -> VisionEvidence:
    """Validate a model answer into evidence, or explain why it was refused."""
    allowed = set(allowed_metric_ids(view))
    rejected: list[str] = []
    warnings: list[str] = []

    try:
        payload = json.loads(_strip_code_fence(str(raw_text or "")))
    except (json.JSONDecodeError, ValueError):
        return VisionEvidence(
            view=view.value,
            status="invalid_response",
            model=model,
            reason="response_not_json",
            rejected_claims=(_clip(raw_text),) if raw_text else (),
        )

    if not isinstance(payload, dict):
        return VisionEvidence(
            view=view.value, status="invalid_response", model=model, reason="response_not_object"
        )

    raw_observations = payload.get("observations")
    if not isinstance(raw_observations, list) or not raw_observations:
        return VisionEvidence(
            view=view.value, status="invalid_response", model=model, reason="response_has_no_observations"
        )

    observations: list[VisionObservation] = []
    for index, item in enumerate(raw_observations[:MAX_OBSERVATIONS]):
        if not isinstance(item, dict):
            rejected.append(f"مورد {index + 1}: قالب معتبر نبود.")
            continue
        related_view = str(item.get("related_view") or "").strip()
        if related_view != view.value:
            rejected.append(
                f"مورد {index + 1}: به نمای «{related_view or 'نامشخص'}» اشاره داشت، نه به این نما."
            )
            continue
        metric_ids = item.get("metric_ids") or []
        if isinstance(metric_ids, str):
            metric_ids = [metric_ids]
        clean_ids: list[str] = []
        for metric_id in metric_ids:
            text = str(metric_id).strip().upper()
            if text in allowed:
                if text not in clean_ids:
                    clean_ids.append(text)
            elif text:
                rejected.append(f"مورد {index + 1}: شاخص «{text}» به این نما مربوط نیست.")
        try:
            observation = VisionObservation(
                observation=_clip(item.get("observation")),
                related_view=related_view,
                visual_evidence=_clip(item.get("visual_evidence")),
                possible_occlusion=_clip(item.get("possible_occlusion")) or None,
                uncertainty=_level(item.get("uncertainty"), ConfidenceLevel.MODERATE),
                limitations=tuple(_clip(line) for line in (item.get("limitations") or []) if _clip(line)),
                model=model,
                metric_ids=tuple(clean_ids),
                severity=_severity(item.get("severity")),
            )
        except (TypeError, ValueError) as exc:
            # Most often: the model stated a measurement. It is refused, and the
            # fact that it tried is recorded for the appendix.
            rejected.append(f"مورد {index + 1}: {exc}")
            continue
        observations.append(observation)

    if len(raw_observations) > MAX_OBSERVATIONS:
        warnings.append(
            f"فقط {MAX_OBSERVATIONS} مشاهدهٔ اول از پاسخ مدل بررسی شد."
        )
    not_visible = payload.get("not_visible")
    if isinstance(not_visible, list) and not_visible:
        warnings.append("مدل مواردی را «دیده‌نشده» اعلام کرد: " + "، ".join(_clip(x) for x in not_visible[:6]))

    if not observations:
        return VisionEvidence(
            view=view.value,
            status="rejected",
            model=model,
            reason="no_observation_accepted",
            rejected_claims=tuple(rejected),
            warnings=tuple(warnings),
        )
    return VisionEvidence(
        view=view.value,
        status="ok",
        model=model,
        observations=tuple(observations),
        rejected_claims=tuple(rejected),
        warnings=tuple(warnings),
    )


#: What the engine calls: one image in, one ``VisionEvidence`` out, never an exception.
VisionCall = Callable[[str, bytes], str]


def vision_stage(
    client: object,
    view: ViewName,
    *,
    geometry_lines: Optional[Sequence[str]] = None,
) -> Callable[[bytes], VisionEvidence]:
    """Bind a client to one view and return the callable the engine expects.

    The returned function never raises: a missing model, a transport error and a
    malformed answer all become a ``VisionEvidence`` with a status and a reason.
    """

    def run(image_bytes: bytes) -> VisionEvidence:
        model = str(getattr(client, "model", "") or "")
        try:
            available = getattr(client, "available", None)
            if callable(available):
                ok, reason = available()
                if not ok:
                    return VisionEvidence(
                        view=view.value, status="unavailable", model=model, reason=str(reason or "unavailable")
                    )
            ask = getattr(client, "ask", None)
            if not callable(ask):
                return VisionEvidence(
                    view=view.value, status="unavailable", model=model, reason="client_has_no_ask"
                )
            prompt = build_prompt(view, geometry_lines=geometry_lines)
            raw = ask(prompt, image_bytes)
        except Exception as exc:  # a broken model must not take the session down
            return VisionEvidence(
                view=view.value,
                status="unavailable",
                model=model,
                reason=f"vision_call_failed:{type(exc).__name__}",
            )
        evidence = parse_vision_payload_v2(raw, view=view, model=model)
        if evidence.status != "invalid_response":
            return evidence
        # One retry with the format rule restated. Local models often answer with a
        # preamble or a fenced block the first time; refusing them outright is what
        # made the stage look broken when the model was working all along.
        try:
            retry_prompt = prompt + "\n\nپاسخ فقط یک شیء JSON معتبر باشد؛ بدون توضیح و بدون Markdown."
            retry_raw = ask(retry_prompt, image_bytes)
        except Exception:
            return evidence
        retried = parse_vision_payload_v2(retry_raw, view=view, model=model)
        return retried if retried.status != "invalid_response" else evidence

    return run
