#!/usr/bin/env python3
"""Automated evidence checks for P0 exit; not a regulatory certification."""
from __future__ import annotations

from pathlib import Path
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_DOCS = (
    "docs/intended_use.md",
    "docs/terminology.md",
    "docs/architecture.md",
    "docs/data_handling.md",
    "docs/research/P0_evidence_review.md",
    "docs/research/P0_annotation_integrity_review.md",
    "docs/research/P0_audit_event_design.md",
    "docs/research/P0_export_and_retention_review.md",
)


def main() -> int:
    missing = [name for name in REQUIRED_DOCS if not (ROOT / name).is_file()]
    registry = yaml.safe_load((ROOT / "configs" / "feature_registry.yaml").read_text(encoding="utf-8"))
    enabled = [feature["feature_id"] for feature in registry["features"] if feature.get("enabled")]
    if missing or enabled:
        if missing:
            print("P0 gate failed; missing documentation:", *missing, sep="\n- ")
        if enabled:
            print("P0 gate failed; no feature may be enabled before P1/P3:", *enabled, sep="\n- ")
        return 1
    print("P0 automated gate passed: required documentation present; no measurement feature enabled.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
