"""Narration: turn a finished program into a short Persian note.

The model never sees an image, a raw measurement file or a user identifier. It
receives only the number-free digest of a program that the deterministic engine
already produced. If it is unavailable, slow, malformed or unsafe, the
deterministic template is returned with an explicit reason.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Optional

from posture_ai.coach.contracts import Program
from posture_ai.coach.llm.client import ChatClient, ChatUnavailable, create_client
from posture_ai.coach.llm.config import LLMConfig
from posture_ai.coach.llm.guardrails import validate_narrative
from posture_ai.coach.llm.prompts import PROMPT_VERSION, SYSTEM_PROMPT_FA, build_user_prompt
from posture_ai.coach.policy import EQUIPMENT_LABEL_FA, EXPERIENCE_LABEL_FA, GOAL_LABEL_FA

NARRATIVE_NOTICE_FA = (
    "این متن با یک مدل زبانی محلی و سبک بازنویسی شده است؛ اعداد، حرکات و قواعد ایمنی "
    "فقط از موتور قاعده‌محور می‌آیند و مدل اجازهٔ تغییر آن‌ها را ندارد."
)

TEMPLATE_NOTICE_FA = (
    "این متن به‌صورت قالبی و بدون مدل زبانی تولید شده است؛ اعداد و حرکات از موتور قاعده‌محور می‌آیند."
)


@dataclass(frozen=True)
class Narrative:
    source: str  # local_model | template
    backend: str
    model: str
    prompt_version: str
    summary_fa: str
    notes_fa: tuple[str, ...] = ()
    rejected_fa: tuple[str, ...] = ()
    reason_fa: str = ""
    notice_fa: str = NARRATIVE_NOTICE_FA

    @property
    def from_model(self) -> bool:
        return self.source == "local_model"

    def as_dict(self) -> dict[str, object]:
        return {
            "source": self.source,
            "from_model": self.from_model,
            "backend": self.backend,
            "model": self.model,
            "prompt_version": self.prompt_version,
            "summary_fa": self.summary_fa,
            "notes_fa": list(self.notes_fa),
            "rejected_fa": list(self.rejected_fa),
            "reason_fa": self.reason_fa,
            "notice_fa": self.notice_fa,
        }


def template_narrative(
    program: Program,
    *,
    reason_fa: str = "",
    backend: str = "none",
    model: str = "",
    rejected_fa: tuple[str, ...] = (),
) -> Narrative:
    """Deterministic fallback that never depends on a model."""
    if program.is_withheld:
        summary = "برنامه به دلیل ایمنی صادر نشد و متن توضیحی فقط وضعیت را بازگو می‌کند."
        notes = tuple(program.withheld_reason_fa[:2]) or ("برای شروع، ابتدا با متخصص مشورت کن.",)
    else:
        summary = (
            f"این برنامه برای هدف «{GOAL_LABEL_FA[program.goal]}» و سطح "
            f"«{EXPERIENCE_LABEL_FA[program.experience]}» با تجهیزات "
            f"«{EQUIPMENT_LABEL_FA[program.equipment]}» ساخته شده است."
        )
        notes = tuple(program.notes_fa[:3]) or ("برنامه را با بار سبک شروع کن و فرم را اصل کن.",)
    return Narrative(
        source="template",
        backend=backend,
        model=model,
        prompt_version=PROMPT_VERSION,
        summary_fa=summary,
        notes_fa=notes,
        rejected_fa=rejected_fa,
        reason_fa=reason_fa,
        notice_fa=TEMPLATE_NOTICE_FA,
    )


def _parse_json_object(raw: str) -> Optional[dict]:
    text = raw.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lstrip().lower().startswith("json"):
            text = text.lstrip()[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def build_narrative(
    program: Program,
    *,
    client: Optional[ChatClient] = None,
    config: Optional[LLMConfig] = None,
) -> Narrative:
    """Return a safe narration for ``program``; never raises for model failures."""
    active_config = config or LLMConfig.from_env()
    backend = active_config.backend.value
    model = active_config.model

    if program.is_withheld:
        return template_narrative(
            program,
            reason_fa="برای برنامهٔ صادرنشده، متن مدل تولید نمی‌شود.",
            backend=backend,
            model=model,
        )

    active_client = client or create_client(active_config)
    available, reason = active_client.available()
    if not available:
        return template_narrative(
            program,
            reason_fa=reason or "مدل زبانی محلی در دسترس نیست.",
            backend=backend,
            model=model,
        )

    try:
        raw = active_client.complete(SYSTEM_PROMPT_FA, build_user_prompt(program))
    except ChatUnavailable as exc:
        return template_narrative(
            program,
            reason_fa=f"مدل پاسخ نداد ({type(exc).__name__}).",
            backend=backend,
            model=model,
        )
    except Exception as exc:  # noqa: BLE001 - never leak model internals
        return template_narrative(
            program,
            reason_fa=f"خطای مدل ({type(exc).__name__}).",
            backend=backend,
            model=model,
        )

    parsed = _parse_json_object(raw)
    if parsed is None:
        return template_narrative(
            program,
            reason_fa="پاسخ مدل JSON معتبر نبود.",
            backend=backend,
            model=model,
        )

    summary = parsed.get("summary_fa")
    notes = parsed.get("notes_fa")
    if not isinstance(summary, str) or not isinstance(notes, list):
        return template_narrative(
            program,
            reason_fa="ساختار پاسخ مدل کامل نبود.",
            backend=backend,
            model=model,
        )

    validation = validate_narrative(summary, notes)
    if not validation.ok:
        return template_narrative(
            program,
            reason_fa="پاسخ مدل با قواعد ایمنی سازگار نبود.",
            backend=backend,
            model=model,
            rejected_fa=validation.rejected,
        )

    return Narrative(
        source="local_model",
        backend=backend,
        model=model,
        prompt_version=PROMPT_VERSION,
        summary_fa=summary.strip(),
        notes_fa=tuple(str(note).strip() for note in notes[:4]),
    )
