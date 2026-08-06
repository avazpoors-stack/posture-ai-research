#!/usr/bin/env python3
"""Validate P1 feature definitions before tests or future extraction work."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.features.registry import FeatureRegistryError, load_registry

if __name__ == "__main__":
    try:
        registry = load_registry(ROOT / "configs" / "feature_registry.yaml")
    except FeatureRegistryError as exc:
        raise SystemExit(f"Feature registry check failed: {exc}") from exc
    print(f"Feature registry check passed: {len(registry['features'])} disabled research candidates.")
