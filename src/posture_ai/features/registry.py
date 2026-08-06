"""Feature registry validation for P1 research candidates."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

REQUIRED_FEATURE_KEYS = frozenset({
    "feature_id", "name", "allowed_views", "required_landmarks", "unit", "formula",
    "quality_requirements", "scientific_status", "clinical_equivalence", "evidence_status",
    "enabled", "known_limitations", "references",
})
VALID_VIEWS = frozenset({"front", "back", "side_left", "side_right"})


class FeatureRegistryError(ValueError):
    """Raised when candidate feature definitions lack required research safeguards."""


def load_registry(path: Path) -> dict[str, Any]:
    registry = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(registry, dict) or registry.get("registry_status") != "research_candidates_only":
        raise FeatureRegistryError("invalid_registry_status")
    features = registry.get("features")
    if not isinstance(features, list) or not features:
        raise FeatureRegistryError("registry_has_no_features")
    seen: set[str] = set()
    for feature in features:
        missing = REQUIRED_FEATURE_KEYS.difference(feature)
        if missing:
            raise FeatureRegistryError(f"missing_feature_keys:{','.join(sorted(missing))}")
        if feature["feature_id"] in seen:
            raise FeatureRegistryError(f"duplicate_feature_id:{feature['feature_id']}")
        seen.add(feature["feature_id"])
        if feature["enabled"] is not False:
            raise FeatureRegistryError(f"feature_must_remain_disabled:{feature['feature_id']}")
        if not set(feature["allowed_views"]).issubset(VALID_VIEWS):
            raise FeatureRegistryError(f"invalid_feature_view:{feature['feature_id']}")
        if feature["scientific_status"] != "geometric_proxy" or feature["clinical_equivalence"] != "none":
            raise FeatureRegistryError(f"unsupported_feature_claim:{feature['feature_id']}")
        if not feature["known_limitations"] or not feature["references"]:
            raise FeatureRegistryError(f"feature_lacks_evidence_or_limitations:{feature['feature_id']}")
    return registry
