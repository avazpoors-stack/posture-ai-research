#!/usr/bin/env python3
"""Fail CI when the coach library, policy or narration rules drift.

Checks are deliberately data-level: no model, no image, no network.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.coach import COACH_NOTICE_FA  # noqa: E402
from posture_ai.coach.contracts import (  # noqa: E402
    AgeBand,
    AthleteProfile,
    Equipment,
    Experience,
    Goal,
)
from posture_ai.coach.generator import build_program  # noqa: E402
from posture_ai.coach.library import EXERCISES, PATTERNS  # noqa: E402
from posture_ai.coach.llm.config import Backend, LLMConfig  # noqa: E402
from posture_ai.coach.llm.guardrails import validate_narrative  # noqa: E402
from posture_ai.coach.llm.prompts import build_user_prompt  # noqa: E402
from posture_ai.coach.policy import (  # noqa: E402
    AGE_LABEL_FA,
    BAND_LABEL_FA,
    EQUIPMENT_CAPABILITIES,
    EQUIPMENT_LABEL_FA,
    EXPERIENCE_LABEL_FA,
    GOAL_LABEL_FA,
    POSTURE_BANDS,
    RED_FLAGS,
)

REQUIRED_DOCS = ("docs/COACH_V1_FA.md", "docs/COACH_LLM_FA.md")
REQUIRED_FILES = ("examples/coach_profile.example.json", "tools/run_coach_program.py")

_DIGIT_RE = re.compile(r"[0-9۰-۹]")


def check_library() -> list[str]:
    problems: list[str] = []
    ids = [item.id for item in EXERCISES]
    if len(ids) != len(set(ids)):
        problems.append("exercise ids are not unique")
    for item in EXERCISES:
        if not item.name_fa.strip():
            problems.append(f"{item.id}: empty Persian name")
        if not item.cues:
            problems.append(f"{item.id}: no technique cue")
        if item.equipment not in EQUIPMENT_CAPABILITIES["full_gym"]:
            problems.append(f"{item.id}: unknown equipment tag {item.equipment}")
    patterns = {item.pattern for item in EXERCISES}
    for pattern in PATTERNS:
        if pattern not in patterns:
            problems.append(f"pattern has no exercise: {pattern}")
            continue
        fallback = [
            item
            for item in EXERCISES
            if item.pattern == pattern and item.equipment == "bodyweight" and item.difficulty <= 2
        ]
        if not fallback:
            problems.append(f"pattern lacks a bodyweight fallback: {pattern}")
    return problems


def check_policy() -> list[str]:
    problems: list[str] = []
    for goal in Goal:
        if goal.value not in GOAL_LABEL_FA:
            problems.append(f"missing goal label: {goal.value}")
    for experience in Experience:
        if experience.value not in EXPERIENCE_LABEL_FA:
            problems.append(f"missing experience label: {experience.value}")
    for equipment in Equipment:
        if equipment.value not in EQUIPMENT_LABEL_FA:
            problems.append(f"missing equipment label: {equipment.value}")
        if equipment.value not in EQUIPMENT_CAPABILITIES:
            problems.append(f"missing equipment capability: {equipment.value}")
    for age in AgeBand:
        if age.value not in AGE_LABEL_FA:
            problems.append(f"missing age label: {age.value}")

    for metric_id, bands in POSTURE_BANDS.items():
        uppers = [upper for upper, _ in bands]
        if uppers[-1] is not None:
            problems.append(f"{metric_id}: final band must be open")
        finite = [upper for upper in uppers if upper is not None]
        if finite != sorted(finite):
            problems.append(f"{metric_id}: band thresholds are not ascending")
        for _, band in bands:
            if band not in BAND_LABEL_FA:
                problems.append(f"{metric_id}: missing band label for {band}")

    for code, info in RED_FLAGS.items():
        if info.get("severity") not in {"absolute", "conditional"}:
            problems.append(f"{code}: invalid severity")
        if not str(info.get("label_fa", "")).strip():
            problems.append(f"{code}: missing Persian label")
        if not str(info.get("guidance_fa", "")).strip():
            problems.append(f"{code}: missing guidance")
    return problems


def check_narration() -> list[str]:
    problems: list[str] = []
    clean = validate_narrative(
        "این برنامه برای شروع تدریجی و تمرین با فرم پایدار تنظیم شده است.",
        ["در دو هفتهٔ نخست بار را سبک نگه دار."],
    )
    if not clean.ok:
        problems.append("guardrails reject a clean narration")
    for summary, notes, expected in (
        ("این برنامه با ۳ روز تمرین ساخته شده است.", ["بار را کم کن."], "عدد"),
        ("این برنامه درمان درد کمر است.", ["بار را کم کن."], "ادعای ممنوع"),
        ("https://example.com را ببین.", ["بار را کم کن."], "لینک"),
    ):
        result = validate_narrative(summary, notes)
        if result.ok or not any(expected in item for item in result.rejected):
            problems.append(f"guardrails did not reject: {summary}")

    program = build_program(
        AthleteProfile(goal=Goal.HYPERTROPHY, experience=Experience.BEGINNER, days_per_week=3)
    )
    prompt = build_user_prompt(program)
    if _DIGIT_RE.search(prompt):
        problems.append("model prompt contains digits; the model must not see numbers to copy")

    if LLMConfig().enabled:
        problems.append("the default LLM backend must be disabled")
    if LLMConfig().backend is not Backend.NONE:
        problems.append("the default backend must be Backend.NONE")
    return problems


def check_files() -> list[str]:
    problems = [f"missing file: {name}" for name in REQUIRED_DOCS + REQUIRED_FILES if not (ROOT / name).is_file()]
    if "ابزار پزشکی نیست" not in COACH_NOTICE_FA:
        problems.append("the coach notice must say the tool is not a medical device")
    return problems


def main() -> int:
    problems = check_library() + check_policy() + check_narration() + check_files()
    if problems:
        print("Coach policy check failed:", *problems, sep="\n- ")
        return 1
    print(
        "Coach policy check passed: library, safety flags, posture bands, narration guardrails "
        "and documentation are consistent."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
