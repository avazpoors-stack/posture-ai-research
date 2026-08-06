#!/usr/bin/env python3
"""Create an empty, local P1 pilot workspace without generating participant data."""
from __future__ import annotations

import argparse
from pathlib import Path

README = """# Local P1 Pilot Workspace

This folder is intentionally local and ignored by Git.

- `capture_metadata/`: one JSON metadata record for every capture attempt.
- `outputs/`: aggregate summaries from `summarize_pilot_captures.py`.

Do not place names, consent forms, credentials or source images in Git.
See `docs/pilot_operator_runbook.md` and `docs/capture_protocol.md`.
"""


def initialize(root: Path) -> tuple[Path, Path]:
    metadata = root / "capture_metadata"
    outputs = root / "outputs"
    metadata.mkdir(parents=True, exist_ok=True)
    outputs.mkdir(parents=True, exist_ok=True)
    (root / "README.md").write_text(README, encoding="utf-8")
    return metadata, outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an empty local P1 pilot workspace.")
    parser.add_argument("--root", type=Path, default=Path("data/pilot_workspace"))
    args = parser.parse_args()
    metadata, outputs = initialize(args.root)
    print("Created empty local pilot workspace.")
    print(f"Metadata folder: {metadata}")
    print(f"Output folder:   {outputs}")
    print("No participant data was generated.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
