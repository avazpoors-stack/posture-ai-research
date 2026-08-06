#!/usr/bin/env python3
"""CLI wrapper for aggregate P1 pilot summaries."""
from __future__ import annotations
import argparse
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from posture_ai.pilot.summary import summarize


def main() -> int:
    parser = argparse.ArgumentParser(description="Create an aggregate P1 pilot summary.")
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pilot-id", required=True)
    args = parser.parse_args()
    summary = summarize(args.input_dir, args.output, args.pilot_id)
    print(f"Pilot summary written: {args.output} ({summary['capture_attempt_count']} attempts)")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
