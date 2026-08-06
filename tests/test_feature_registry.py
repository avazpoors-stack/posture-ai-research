from pathlib import Path
import pytest
from posture_ai.features.registry import FeatureRegistryError, load_registry


def test_candidate_registry_has_only_disabled_geometric_proxies():
    registry = load_registry(Path("configs/feature_registry.yaml"))
    assert registry["schema_version"] == "0.2"
    assert len(registry["features"]) == 4
    assert all(item["enabled"] is False for item in registry["features"])


def test_registry_rejects_enabled_feature(tmp_path: Path):
    path = tmp_path / "invalid.yaml"
    path.write_text("registry_status: research_candidates_only\nfeatures: []\n", encoding="utf-8")
    with pytest.raises(FeatureRegistryError, match="registry_has_no_features"):
        load_registry(path)
