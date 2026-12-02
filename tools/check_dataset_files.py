#!/usr/bin/env python3
"""Check a downloaded dataset against datasets/acquisition_plan.json.

The plan records what *should* arrive; this tool says what actually did. It never
downloads anything and never copies data into the repository.

    python tools/check_dataset_files.py --source coco_keypoints_2017 --root ~/posture-ai-datasets/coco
    python tools/check_dataset_files.py --list
    python tools/check_dataset_files.py --source mpii_human_pose --root ... --json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / "datasets" / "acquisition_plan.json"
SIZE_TOLERANCE = 0.35  # archives change slightly between mirrors


def load_plan(path: Path = PLAN) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def find_source(plan: dict, source_id: str) -> dict | None:
    for item in plan.get("sources", []):
        if item.get("id") == source_id:
            return item
    return None


def size_matches(actual: int, estimate: int | None, *, tolerance: float = SIZE_TOLERANCE) -> bool | None:
    if not estimate:
        return None
    return abs(actual - estimate) <= estimate * tolerance


def check_files(root: Path, downloads: list[dict]) -> list[dict]:
    results = []
    for item in downloads:
        file_name = item.get("file", "")
        path = root / file_name
        entry = {"file": file_name, "path": str(path), "exists": path.is_file()}
        if path.is_file():
            size = path.stat().st_size
            entry["bytes"] = size
            entry["size_ok"] = size_matches(size, item.get("bytes_estimate"))
        else:
            entry["size_ok"] = None
        results.append(entry)
    return results


def check_coco_keypoints(root: Path) -> dict:
    """Structural check of a COCO keypoint annotation file."""
    candidates = [
        root / "annotations" / "person_keypoints_val2017.json",
        root / "annotations" / "person_keypoints_train2017.json",
        root / "annotations" / "person_keypoints.json",
    ]
    path = next((item for item in candidates if item.is_file()), None)
    if path is None:
        return {"found": False, "searched": [str(item) for item in candidates]}

    payload = json.loads(path.read_text(encoding="utf-8"))
    categories = {item.get("name"): item for item in payload.get("categories", [])}
    person = categories.get("person") or categories.get("person_pose")
    annotations = payload.get("annotations", [])
    with_keypoints = [item for item in annotations if item.get("keypoints")]
    visible = sum(
        1
        for item in with_keypoints
        for index in range(2, len(item["keypoints"]), 3)
        if item["keypoints"][index] == 2
    )
    return {
        "found": True,
        "path": str(path),
        "images": len(payload.get("images", [])),
        "annotations": len(annotations),
        "annotations_with_keypoints": len(with_keypoints),
        "keypoint_count": len((person or {}).get("keypoints", []) or []),
        "visible_keypoints": visible,
        "licenses": len(payload.get("licenses", []) or []),
    }


def check_mpii(root: Path) -> dict:
    mat_files = list(root.rglob("*.mat"))
    return {
        "found": bool(mat_files),
        "mat_files": [str(item.relative_to(root)) for item in mat_files[:5]],
        "images": len(list((root / "images").glob("*.jpg"))) if (root / "images").is_dir() else 0,
    }


def check_source(plan: dict, source_id: str, root: Path) -> dict:
    source = find_source(plan, source_id)
    if source is None:
        return {"error": "unknown_source", "source": source_id}
    result = {
        "source": source_id,
        "root": str(root),
        "root_exists": root.is_dir(),
        "files": check_files(root, source.get("downloads", [])),
        "licence_verification": source.get("licence", {}).get("verification"),
    }
    if source_id == "coco_keypoints_2017":
        result["structure"] = check_coco_keypoints(root)
    elif source_id == "mpii_human_pose":
        result["structure"] = check_mpii(root)
    result["verdict"] = _verdict(result)
    return result


def _verdict(result: dict) -> str:
    if not result["root_exists"]:
        return "missing_root"
    structure = result.get("structure") or {}
    if structure and structure.get("found") is False:
        return "missing_annotations"
    present = [item for item in result["files"] if item["exists"]]
    if not present:
        return "no_files_found"
    oversize = [item for item in result["files"] if item.get("size_ok") is False]
    if oversize:
        return "size_mismatch"
    return "ok"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify downloaded dataset files against the plan")
    parser.add_argument("--plan", type=Path, default=PLAN)
    parser.add_argument("--source", default=None)
    parser.add_argument("--root", type=Path, default=None)
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    plan = load_plan(args.plan)
    if args.list or args.source is None:
        for item in plan.get("sources", []):
            print(f"{item['id']:28} priority {item['priority']}  {item['title']}")
        return 0
    if args.root is None:
        parser.error("--root is required with --source")

    result = check_source(plan, args.source, args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result.get("verdict") == "ok" else 1

    print(f"source: {result['source']} · root: {result['root']} · verdict: {result['verdict']}")
    for item in result["files"]:
        state = "found" if item["exists"] else "missing"
        size = f"{item['bytes'] / 1e6:.1f} MB" if item.get("bytes") else "—"
        size_note = "" if item.get("size_ok") in (None, True) else "  (اندازه با برآورد نمی‌خواند)"
        print(f"  - {item['file']}: {state} {size}{size_note}")
    structure = result.get("structure") or {}
    if structure.get("found"):
        for key in ("images", "annotations", "annotations_with_keypoints", "keypoint_count", "visible_keypoints"):
            if key in structure:
                print(f"  · {key}: {structure[key]}")
    print(f"  · مجوز: {result['licence_verification']} (تأیید نهایی با متن مجوز منبع)")
    return 0 if result["verdict"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
