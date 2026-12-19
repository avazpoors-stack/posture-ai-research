"""Local, lightweight language-model layer for Coach v1.

The model is a **writer**, not a decision maker:

* the program (exercises, sets, reps, RPE, rest) is produced by the
  deterministic engine before the model is called;
* the model may only rewrite a short Persian summary and a few coaching notes;
* digits, medical claims, links and new prescriptions are rejected by
  ``guardrails`` and the deterministic template is returned instead;
* no image or measurement ever leaves the machine.

Works with a local Ollama server, a llama.cpp server or the MediaPipe LLM
Inference task API. Research prototype, not a medical device.
"""
from __future__ import annotations

from posture_ai.coach.llm.client import ChatClient, ChatUnavailable, create_client
from posture_ai.coach.llm.config import Backend, LLMConfig
from posture_ai.coach.llm.narrator import (
    NARRATIVE_NOTICE_FA,
    PROMPT_VERSION,
    Narrative,
    build_narrative,
    template_narrative,
)

__all__ = [
    "Backend",
    "ChatClient",
    "ChatUnavailable",
    "LLMConfig",
    "NARRATIVE_NOTICE_FA",
    "PROMPT_VERSION",
    "Narrative",
    "build_narrative",
    "create_client",
    "template_narrative",
]
