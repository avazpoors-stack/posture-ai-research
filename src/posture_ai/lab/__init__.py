"""Isolated single-image lab (v0.2).

This package is an experimental path. It is deliberately not imported by any
P0/P1 module (``domain``, ``screening``, ``storage``, ``features``, ``ui``,
``pilot``) and it does not enable anything in ``configs/feature_registry.yaml``.

Rules enforced by design:
- every numeric posture value is produced by ``geometry_engine`` only;
- the vision-language model may describe what it sees, never emit a number;
- any missing, unmeasured or low-quality item becomes ``not_assessable``;
- nothing here produces a disease label, a radiographic angle or a treatment.

Research prototype, not a medical device.
"""
from __future__ import annotations

LAB_VERSION = "lab-mvp/0.2"

LAB_NOTICE_FA = (
    "این گزارش خروجی یک نمونهٔ پژوهشی است و ابزار پزشکی نیست. "
    "هیچ تشخیص، زاویهٔ رادیولوژیک یا توصیهٔ درمانی در آن تولید نمی‌شود."
)
