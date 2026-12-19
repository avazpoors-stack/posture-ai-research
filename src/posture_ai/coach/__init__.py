"""Coach v1 — a deterministic, rule-based training-program builder.

This package is a product layer and is deliberately separate from the research
lab:

* it never measures a body, opens an image or calls a model;
* posture numbers arrive through an explicit ``PostureSnapshot`` that was
  computed elsewhere (for example by the single-image lab);
* a missing measurement stays missing and is never replaced by a zero;
* every program is reproducible from its inputs and carries a fixed
  non-medical notice;
* a safety screen can withhold the whole program instead of prescribing
  exercise.

Research prototype, not a medical device.
"""
from __future__ import annotations

COACH_VERSION = "coach-v1/0.1"

COACH_NOTICE_FA = (
    "این برنامه یک چارچوب تمرینی عمومی و تولیدشده با قاعده است؛ ابزار پزشکی نیست و "
    "ادعای اصلاح وضعیت بدنی، درمان درد یا پیشگیری از آسیب ندارد."
)
