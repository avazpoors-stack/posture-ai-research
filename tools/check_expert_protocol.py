#!/usr/bin/env python3
"""Check that the expert-dataset protocol, the schema and the doc still agree.

The protocol is the thing an operator will actually follow, so it must not drift
from the machine-readable schema or from the lab's own quality policy. This
script fails loudly instead of letting three files disagree quietly.

Checked:

1. field parity — every ``label_fields`` entry in the schema appears in the
   protocol's ``record_fields`` and vice versa;
2. landmark coverage — the annotation guide covers exactly the geometry
   landmarks the engine computes, and each rule names its COCO index;
3. scope — phase 1 collects front views only; side and back are deferred;
4. numbers — resolution and framing stay within ``configs/lab_quality_policy.json``;
5. documentation — every ``doc_sections`` heading exists in the doc, and the
   doc keeps the research-only disclaimer;
6. no clinical claim — forbidden phrases are absent from protocol and doc.

    python tools/check_expert_protocol.py
    python tools/check_expert_protocol.py --json

Exit codes: 0 ok, 2 unreadable input, 4 checks failed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Optional

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.dataset_format import GEOMETRY_LANDMARKS  # noqa: E402

PROTOCOL = ROOT / "datasets" / "expert" / "protocol.json"
SCHEMA = ROOT / "datasets" / "expert" / "schema.json"
QUALITY_POLICY = ROOT / "configs" / "lab_quality_policy.json"
REQUIRED_DISCLAIMER = "ابزار تشخیص پزشکی نیست"
FORBIDDEN_CLAIMS = ("تشخیص قطعی", "تشخیص بیماری", "توصیه درمان", "اعتبار بالینی اثبات‌شده")


class ProtocolCheckError(Exception):
    """Raised when an input file cannot be read or parsed."""


def display(path: Path) -> str:
    """Relative when the path is inside the repo, absolute otherwise."""
    try:
        return str(path.relative_to(ROOT))
    except ValueError:
        return str(path)


def load_json(path: Path) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ProtocolCheckError(f"missing file: {display(path)}") from exc
    except json.JSONDecodeError as exc:
        raise ProtocolCheckError(f"invalid JSON in {display(path)}: {exc}") from exc


def check_field_parity(protocol: dict, schema: dict) -> list[str]:
    problems: list[str] = []
    schema_fields = [field["name"] for field in schema.get("label_fields", [])]
    protocol_fields = list(protocol.get("record_fields", []))
    if not schema_fields:
        problems.append("schema declares no label_fields")
    if protocol_fields != schema_fields:
        missing = sorted(set(schema_fields) - set(protocol_fields))
        extra = sorted(set(protocol_fields) - set(schema_fields))
        if missing:
            problems.append(f"protocol is missing record fields: {', '.join(missing)}")
        if extra:
            problems.append(f"protocol declares unknown record fields: {', '.join(extra)}")
        if not missing and not extra:
            problems.append("record field order differs from the schema")
    return problems


def check_landmarks(protocol: dict) -> list[str]:
    problems: list[str] = []
    guides = (protocol.get("annotation") or {}).get("landmarks") or []
    names = [entry.get("name") for entry in guides]
    if len(set(names)) != len(names):
        problems.append("annotation guide repeats a landmark name")
    missing = sorted(set(GEOMETRY_LANDMARKS) - set(names))
    extra = sorted(set(names) - set(GEOMETRY_LANDMARKS))
    if missing:
        problems.append(f"annotation guide misses geometry landmarks: {', '.join(missing)}")
    if extra:
        problems.append(f"annotation guide documents unknown landmarks: {', '.join(extra)}")

    seen_indexes: dict[int, str] = {}
    for entry in guides:
        name = entry.get("name", "?")
        if not entry.get("rule_fa"):
            problems.append(f"landmark {name} has no annotation rule")
        if not entry.get("occluded_policy"):
            problems.append(f"landmark {name} has no occlusion policy")
        index = entry.get("coco_index")
        if not isinstance(index, int) or not 0 <= index <= 16:
            problems.append(f"landmark {name} has an invalid coco_index: {index!r}")
        elif index in seen_indexes:
            problems.append(f"coco_index {index} is used by both {seen_indexes[index]} and {name}")
        else:
            seen_indexes[index] = name

    states = (protocol.get("annotation") or {}).get("states") or []
    if states != ["visible", "occluded", "not_visible"]:
        problems.append(f"annotation states must be visible/occluded/not_visible, got {states}")
    if not (protocol.get("annotation") or {}).get("never_zero_fill_fa"):
        problems.append("protocol does not state the never-zero-fill rule")
    return problems


def check_scope(protocol: dict, schema: dict) -> list[str]:
    problems: list[str] = []
    phase_1 = protocol.get("phase_1") or {}
    views = list(phase_1.get("views") or [])
    if views != ["front"]:
        problems.append(f"phase 1 must be front-only, got {views}")
    schema_views = list(schema.get("views") or [])
    unknown = sorted(set(views) - set(schema_views))
    if unknown:
        problems.append(f"phase 1 uses views the schema does not declare: {', '.join(unknown)}")
    deferred = phase_1.get("deferred_views") or {}
    for view in schema_views:
        if view != "front" and view not in deferred:
            problems.append(f"view {view!r} is neither collected nor explicitly deferred")
    return problems


def check_numbers(protocol: dict, policy: dict) -> list[str]:
    problems: list[str] = []
    capture = protocol.get("capture") or {}
    resolution = capture.get("min_resolution") or {}
    policy_resolution = policy.get("resolution") or {}
    for axis, key in (("width", "q3_min_width"), ("height", "q3_min_height")):
        value = resolution.get(axis)
        floor = policy_resolution.get(key)
        if not isinstance(value, int) or value <= 0:
            problems.append(f"min_resolution.{axis} is missing or invalid: {value!r}")
        elif isinstance(floor, int) and value < floor:
            problems.append(f"min_resolution.{axis}={value} is below the lab q3 floor {floor}")

    ratio = capture.get("body_height_ratio") or {}
    low, high = ratio.get("min"), ratio.get("max")
    policy_low = (policy.get("pose_framing") or {}).get("body_height_ratio_min")
    if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
        problems.append("body_height_ratio must define numeric min and max")
    else:
        if not 0 < low < high <= 1:
            problems.append(f"body_height_ratio range is not sane: {low}–{high}")
        if isinstance(policy_low, (int, float)) and low < policy_low:
            problems.append(
                f"body_height_ratio.min={low} is below the lab policy floor {policy_low}"
            )

    subjects = protocol.get("subjects") or {}
    if int(subjects.get("min_subjects", 0)) < 12:
        problems.append("min_subjects must be at least 12 for a usable first round")
    if int(subjects.get("shots_per_subject_per_view", 0)) < 2:
        problems.append("at least two shots per subject per view are required")
    if int(subjects.get("outfits_per_subject", 0)) < 2:
        problems.append("at least two outfits per subject are required for stability checks")

    qc_ids = [check.get("id") for check in (protocol.get("qc") or {}).get("checks", [])]
    for required in ("resolution", "sharpness", "framing", "rotation", "view", "metadata"):
        if required not in qc_ids:
            problems.append(f"QC is missing the {required!r} check")
    for check in (protocol.get("qc") or {}).get("checks", []):
        if check.get("severity") not in {"reject", "retake", "warn"}:
            problems.append(f"QC check {check.get('id')!r} has an unknown severity")
    return problems


def check_documentation(protocol: dict) -> list[str]:
    problems: list[str] = []
    relative = protocol.get("documentation")
    if not relative:
        return ["protocol does not name its documentation file"]
    path = ROOT / relative
    if not path.is_file():
        return [f"documentation file is missing: {relative}"]
    text = path.read_text(encoding="utf-8")
    for heading in protocol.get("doc_sections") or []:
        if heading not in text:
            problems.append(f"documentation is missing the section {heading!r}")
    if REQUIRED_DISCLAIMER not in text:
        problems.append("documentation lost the research-only disclaimer")
    for phrase in FORBIDDEN_CLAIMS:
        if phrase in text:
            problems.append(f"documentation contains a forbidden claim: {phrase}")
    return problems


def run_checks() -> tuple[list[str], dict[str, Any]]:
    protocol = load_json(PROTOCOL)
    schema = load_json(SCHEMA)
    policy = load_json(QUALITY_POLICY)

    problems: list[str] = []
    problems += check_field_parity(protocol, schema)
    problems += check_landmarks(protocol)
    problems += check_scope(protocol, schema)
    problems += check_numbers(protocol, policy)
    problems += check_documentation(protocol)

    for phrase in FORBIDDEN_CLAIMS:
        if phrase in json.dumps(protocol, ensure_ascii=False):
            problems.append(f"protocol contains a forbidden claim: {phrase}")

    summary = {
        "protocol_version": protocol.get("protocol_version"),
        "schema_version": schema.get("schema_version"),
        "phase_1_views": (protocol.get("phase_1") or {}).get("views"),
        "geometry_landmarks_covered": len(
            {entry.get("name") for entry in (protocol.get("annotation") or {}).get("landmarks", [])}
        ),
        "record_fields": len(protocol.get("record_fields") or []),
        "qc_checks": len((protocol.get("qc") or {}).get("checks", [])),
        "doc_sections": len(protocol.get("doc_sections") or []),
        "problems": len(problems),
    }
    return problems, summary


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate the expert-dataset protocol")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)

    try:
        problems, summary = run_checks()
    except ProtocolCheckError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"summary": summary, "problems": problems}, ensure_ascii=False, indent=2))
    else:
        print(json.dumps(summary, ensure_ascii=False))
        for problem in problems:
            print(f"FAIL: {problem}")
        print("expert protocol: " + ("PASS" if not problems else f"FAIL ({len(problems)})"))
    return 0 if not problems else 4


if __name__ == "__main__":
    raise SystemExit(main())
