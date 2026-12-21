"""The model registry: plain JSON cards, one folder per version, nothing hidden.

A card is the only thing that makes a model usable later, so it carries what is
needed to rebuild the run (dataset id, version and fingerprint, feature schema,
config, seed, backend) next to what the run measured (metrics, gates, verdict).

Promotion is a *status on a card*, not a copy into the product. The lab keeps
using its rule-based path until the feature registry says otherwise, and no code
here flips that switch.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CARD_SCHEMA = 1
STATUSES = ("promoted", "candidate", "rejected")


def now_utc() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def next_version(dataset_version: str, existing: list[str], base: str = "posture") -> str:
    """``posture-<dataset version>-<n>``, where ``n`` never reuses a number."""
    prefix = f"{base}-{dataset_version}-"
    used = [int(name[len(prefix) :]) for name in existing if name.startswith(prefix) and name[len(prefix) :].isdigit()]
    return f"{prefix}{max(used) + 1 if used else 1}"


def list_versions(root: Path) -> list[str]:
    if not root.is_dir():
        return []
    return sorted(item.name for item in root.iterdir() if item.is_dir())


def write_card(root: Path, card: dict[str, Any]) -> Path:
    version = str(card["model_version"])
    folder = root / version
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "model_card.json"
    path.write_text(json.dumps(card, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    return path


def read_card(root: Path, version: str) -> dict[str, Any]:
    return json.loads((root / version / "model_card.json").read_text(encoding="utf-8"))


def read_cards(root: Path) -> list[dict[str, Any]]:
    return [read_card(root, version) for version in list_versions(root)]


def promoted(root: Path) -> list[str]:
    return [card["model_version"] for card in read_cards(root) if card.get("status") == "promoted"]


def config_digest(config: dict[str, Any]) -> str:
    payload = json.dumps(config, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()[:16]
