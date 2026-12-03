#!/usr/bin/env python3
"""Download the SelfMadeHumanPose dataset **outside** the repository.

Nothing is written into the Git checkout: the default target is
``~/posture-ai-datasets/selfmadehumanpose``. The script verifies the expected
file counts and the presence of the licence file, then prints the evaluation
command.

    python datasets/download_scripts/fetch_selfmadehumanpose.py
    python datasets/download_scripts/fetch_selfmadehumanpose.py --target /data/ds/selfmade
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ARCHIVE_URL = "https://codeload.github.com/Super-Zuo-Tian/SelfMadeHumanPose-Dataset/tar.gz/refs/heads/main"
DEFAULT_TARGET = Path.home() / "posture-ai-datasets" / "selfmadehumanpose"
EXPECTED_IMAGES = 774
EXPECTED_POSE_ANNOTATIONS = 450


def _inside_repository(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch the public pose dataset outside the repository")
    parser.add_argument("--target", type=Path, default=DEFAULT_TARGET)
    parser.add_argument("--force", action="store_true", help="allow writing inside the repository checkout")
    args = parser.parse_args(argv)

    if _inside_repository(args.target) and not args.force:
        print(
            f"refusing to write dataset files inside the repository: {args.target}\n"
            "choose a path outside the checkout, e.g. ~/posture-ai-datasets/selfmadehumanpose",
            file=sys.stderr,
        )
        return 2

    args.target.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((ROOT / "datasets" / "manifest.json").read_text(encoding="utf-8"))
    entry = next(item for item in manifest["datasets"] if item["id"] == "selfmadehumanpose")

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "dataset.tar.gz"
        print(f"downloading {ARCHIVE_URL}")
        urllib.request.urlretrieve(ARCHIVE_URL, archive)  # noqa: S310 - fixed public URL
        with tarfile.open(archive) as tar:
            tar.extractall(Path(tmp) / "extracted", filter="data")
        roots = [path for path in (Path(tmp) / "extracted").iterdir() if path.is_dir()]
        if len(roots) != 1:
            print("unexpected archive layout", file=sys.stderr)
            return 1
        for name in ("images", "annotations", "LICENSE", "dataset_manifest.json"):
            source = roots[0] / name
            if not source.exists():
                print(f"missing expected path in archive: {name}", file=sys.stderr)
                return 1
            destination = args.target / name
            if destination.is_dir():
                shutil.rmtree(destination)
            elif destination.exists():
                destination.unlink()
            if source.is_dir():
                shutil.move(str(source), str(destination))
            else:
                shutil.copy2(source, destination)

    images = list((args.target / "images").glob("*.jpg"))
    print(f"images: {len(images)} (expected {EXPECTED_IMAGES})")
    if len(images) != EXPECTED_IMAGES:
        print("image count mismatch; dataset may have changed since the manifest was written", file=sys.stderr)

    annotations = json.loads((args.target / "annotations" / "person_keypoints.json").read_text(encoding="utf-8"))
    pose_count = sum(1 for item in annotations.get("annotations", []) if item.get("category_id") == 2)
    print(f"pose annotations: {pose_count} (expected {EXPECTED_POSE_ANNOTATIONS})")
    print(f"licence: {entry['license']} — see datasets/{entry['license_file']}")
    print(
        "\nnext:\n"
        f"  python tools/run_dataset_eval.py --dataset {args.target} --limit 40 --out /tmp/lab_eval\n"
        f"  python tools/run_dataset_eval.py --dataset {args.target} --out /tmp/lab_eval_full\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
