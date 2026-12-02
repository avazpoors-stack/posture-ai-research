#!/usr/bin/env python3
"""Validate the dataset manifest, licence records and (optionally) a local copy.

    python tools/validate_dataset.py
    python tools/validate_dataset.py --local ~/posture-ai-datasets/selfmadehumanpose --id selfmadehumanpose
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "datasets" / "manifest.json"
REQUIRED_KEYS = {
    "id", "name", "source_url", "license", "license_file", "license_verified",
    "permitted_use_here", "not_permitted_use_here", "known_limitations", "verified_on",
}


def validate_manifest(manifest_path: Path | None = None) -> list[str]:
    problems: list[str] = []
    manifest_file = manifest_path or MANIFEST
    if not manifest_file.is_file():
        return [f"missing manifest: {manifest_file}"]
    payload = json.loads(manifest_file.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "1":
        problems.append("manifest schema_version must be '1'")
    if payload.get("policy", {}).get("raw_files") != "outside_git":
        problems.append("policy.raw_files must be 'outside_git'")
    seen: set[str] = set()
    for entry in payload.get("datasets", []):
        missing = REQUIRED_KEYS.difference(entry)
        if missing:
            problems.append(f"{entry.get('id', '?')}: missing keys {sorted(missing)}")
        if entry.get("id") in seen:
            problems.append(f"duplicate dataset id: {entry.get('id')}")
        seen.add(entry.get("id"))
        licence_path = MANIFEST.parent / str(entry.get("license_file", ""))
        if not licence_path.is_file():
            problems.append(f"{entry.get('id')}: missing licence file {licence_path}")
        if entry.get("license_verified") is False and entry.get("license_verified") is not None:
            # Unverified sources are allowed in the manifest but must be flagged in the licence record.
            text = licence_path.read_text(encoding="utf-8") if licence_path.is_file() else ""
            if "not verified" not in text.lower():
                problems.append(f"{entry.get('id')}: unverified licence must say so in {licence_path.name}")
        if not entry.get("not_permitted_use_here"):
            problems.append(f"{entry.get('id')}: must state what the dataset may not be used for")
    return problems


def validate_local(path: Path, dataset_id: str) -> list[str]:
    problems: list[str] = []
    if not path.is_dir():
        return [f"local dataset path not found: {path}"]
    if dataset_id == "selfmadehumanpose":
        images = list((path / "images").glob("*.jpg"))
        if not images:
            problems.append("no images found under images/")
        annotation = path / "annotations" / "person_keypoints.json"
        if not annotation.is_file():
            problems.append("annotations/person_keypoints.json missing")
        else:
            payload = json.loads(annotation.read_text(encoding="utf-8"))
            if not payload.get("annotations"):
                problems.append("person_keypoints.json has no annotations")
        if not (path / "LICENSE").is_file():
            problems.append("LICENSE file missing from the local copy")
        print(f"local copy: {len(images)} images, licence present: {(path / 'LICENSE').is_file()}")
    else:
        print(f"no local validator for dataset id {dataset_id}; checked path existence only")
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate dataset manifest, licences and optional local copy")
    parser.add_argument("--local", type=Path, default=None)
    parser.add_argument("--id", default="selfmadehumanpose")
    args = parser.parse_args(argv)

    problems = validate_manifest()
    if args.local is not None:
        problems += validate_local(args.local, args.id)
    if problems:
        print("dataset validation failed:", *problems, sep="\n- ")
        return 1
    print("dataset validation passed: manifest, licence records and declared limits are consistent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
