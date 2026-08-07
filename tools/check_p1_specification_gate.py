#!/usr/bin/env python3
"""Check that the P1 specification package exists before a feasibility pilot."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "docs/capture_protocol.md",
    "docs/feasibility_pilot_plan.md",
    "docs/pilot_operator_runbook.md",
    "docs/participant_clothing_and_privacy.md",
    "docs/research/P1_inclusion_clothing_privacy_review.md",
    "docs/pilot_start_here.md",
    "tools/init_pilot_workspace.py",
    "examples/capture_metadata.example.json",
    "docs/P1_RESEARCH_PLAN.md",
    "docs/research/P1_capture_protocol_evidence.md",
    "docs/research/P1_feature_registry_evidence.md",
    "docs/research/P1_feasibility_pilot_evidence.md",
    "configs/feature_registry.yaml",
    "schemas/capture_metadata.schema.json",
    "schemas/pilot_capture_summary.schema.json",
)
missing = [item for item in REQUIRED if not (ROOT / item).is_file()]
if missing:
    print("P1 specification gate failed:", *missing, sep="\n- ")
    raise SystemExit(1)
print("P1 specification gate passed: protocol, registry and pilot plan are present.")
