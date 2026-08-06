#!/usr/bin/env python3
"""Fail CI when product code/config introduces unsupported diagnostic claims.

Historical audit/research documents are intentionally not scanned. The allowed
product vocabulary is defined in docs/terminology.md.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = (ROOT / "src", ROOT / "configs")
# Terms are lower-case substrings; diagnostics/disclaimer documents are outside TARGETS.
BANNED = ("diagnosis", "diagnose", "cobb angle", "craniovertebral angle", "medical-grade")


def main() -> int:
    errors: list[str] = []
    for target in TARGETS:
        if not target.exists():
            continue
        for path in target.rglob("*"):
            if not path.is_file() or path.suffix not in {".py", ".yaml", ".yml", ".json"}:
                continue
            text = path.read_text(encoding="utf-8").lower()
            for term in BANNED:
                if term in text:
                    errors.append(f"{path.relative_to(ROOT)}: prohibited product term '{term}'")
    if errors:
        print("Terminology check failed:", *errors, sep="\n- ")
        return 1
    print("Terminology check passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
