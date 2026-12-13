import json
import re

import pytest

from posture_ai.coach.contracts import AthleteProfile, ProgramStatus
from posture_ai.coach.generator import build_program
from posture_ai.coach.llm import (
    PROMPT_VERSION,
    LLMConfig,
    Backend,
    build_narrative,
    template_narrative,
)
from posture_ai.coach.llm.client import ChatUnavailable
from posture_ai.coach.llm.guardrails import validate_narrative
from posture_ai.coach.llm.prompts import build_user_prompt


class FakeClient:
    name = "fake"

    def __init__(self, answer: str = "", available: bool = True, reason=None, error=None) -> None:
        self.answer = answer
        self.is_available = available
        self.reason = reason
        self.error = error
        self.calls: list[tuple[str, str]] = []

    def available(self):
        return self.is_available, self.reason

    def complete(self, system_prompt: str, user_prompt: str) -> str:
        self.calls.append((system_prompt, user_prompt))
        if self.error is not None:
            raise self.error
        return self.answer


CONFIG = LLMConfig(backend=Backend.OLLAMA, model="qwen3:0.6b")


def clean_answer() -> str:
    return json.dumps(
        {
            "summary_fa": "این برنامه برای شروع تدریجی و تمرین با فرم پایدار تنظیم شده است.",
            "notes_fa": ["هر جلسه با گرم کردن کامل شروع کن.", "بار را فقط پس از تسلط بر فرم بالا ببر."],
        },
        ensure_ascii=False,
    )


def program():
    return build_program(AthleteProfile(days_per_week=3, session_minutes=60))


def test_a_clean_model_answer_is_used():
    narrative = build_narrative(program(), client=FakeClient(clean_answer()), config=CONFIG)
    assert narrative.source == "local_model"
    assert narrative.from_model is True
    assert "شروع تدریجی" in narrative.summary_fa
    assert len(narrative.notes_fa) == 2
    assert narrative.prompt_version == PROMPT_VERSION
    assert narrative.backend == "ollama"
    assert narrative.model == "qwen3:0.6b"


def test_digits_send_the_answer_back_to_the_template():
    answer = json.dumps({"summary_fa": "این برنامه ۳ روز تمرین دارد.", "notes_fa": ["بار را کم کن."]}, ensure_ascii=False)
    narrative = build_narrative(program(), client=FakeClient(answer), config=CONFIG)
    assert narrative.source == "template"
    assert any("عدد" in item for item in narrative.rejected_fa)
    assert "سازگار نبود" in narrative.reason_fa


def test_medical_claim_is_rejected():
    answer = json.dumps({"summary_fa": "این برنامه درمان درد کمر است.", "notes_fa": ["بار را کم کن."]}, ensure_ascii=False)
    narrative = build_narrative(program(), client=FakeClient(answer), config=CONFIG)
    assert narrative.source == "template"
    assert narrative.rejected_fa


def test_link_is_rejected():
    result = validate_narrative("برای راهنما به https://example.com برو.", ["بار را کم کن."])
    assert not result.ok
    assert any("لینک" in item for item in result.rejected)


def test_broken_json_falls_back():
    narrative = build_narrative(program(), client=FakeClient("این یک متن آزاد است."), config=CONFIG)
    assert narrative.source == "template"
    assert "JSON" in narrative.reason_fa


def test_unavailable_model_falls_back_with_a_reason():
    narrative = build_narrative(
        program(),
        client=FakeClient(available=False, reason="مدل نصب نیست."),
        config=CONFIG,
    )
    assert narrative.source == "template"
    assert narrative.reason_fa == "مدل نصب نیست."
    assert "بدون مدل زبانی" in narrative.notice_fa


def test_model_error_falls_back_without_leaking_details():
    narrative = build_narrative(
        program(),
        client=FakeClient(error=ChatUnavailable("secret internal detail")),
        config=CONFIG,
    )
    assert narrative.source == "template"
    assert "secret" not in narrative.reason_fa
    assert "ChatUnavailable" in narrative.reason_fa


def test_a_withheld_program_is_never_sent_to_the_model():
    withheld = build_program(AthleteProfile(red_flags=("chest_pain",)))
    assert withheld.status is ProgramStatus.WITHHELD_FOR_SAFETY
    client = FakeClient(clean_answer(), error=AssertionError("should not be called"))
    narrative = build_narrative(withheld, client=client, config=CONFIG)
    assert narrative.source == "template"
    assert client.calls == []


def test_the_model_prompt_contains_no_digits():
    prompt = build_user_prompt(program())
    assert re.search(r"[0-9۰-۹]", prompt) is None


def test_default_configuration_is_disabled():
    config = LLMConfig()
    assert config.backend is Backend.NONE
    assert config.enabled is False


def test_config_reads_the_environment():
    config = LLMConfig.from_env(
        {
            "POSTURE_AI_LLM_BACKEND": "ollama",
            "POSTURE_AI_LLM_MODEL": "qwen3:0.6b",
            "POSTURE_AI_LLM_TIMEOUT": "7.5",
            "POSTURE_AI_LLM_MAX_TOKENS": "128",
            "POSTURE_AI_LLM_TEMPERATURE": "0.1",
        }
    )
    assert config.backend is Backend.OLLAMA
    assert config.timeout_seconds == 7.5
    assert config.max_tokens == 128
    assert config.model == "qwen3:0.6b"


def test_invalid_backend_is_rejected():
    with pytest.raises(ValueError):
        LLMConfig.from_env({"POSTURE_AI_LLM_BACKEND": "cloud"})


def test_template_is_deterministic_and_has_no_model_claim():
    first = template_narrative(program())
    second = template_narrative(program())
    assert first.summary_fa == second.summary_fa
    assert first.source == "template"
    assert "بدون مدل زبانی" in first.notice_fa


def test_guardrails_reject_empty_and_overlong_text():
    assert validate_narrative("", ["بار را کم کن."]).ok is False
    assert validate_narrative("متن.", []).ok is False
    assert validate_narrative("ا" * 500, ["بار را کم کن."]).ok is False
