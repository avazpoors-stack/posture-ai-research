from pathlib import Path
import pytest

from posture_ai.storage.annotations import ExpertAnnotation, append_annotation
from posture_ai.storage.audit import read_audit_events
from posture_ai.storage.sample_registry import find_by_hash, register_image


def test_registration_and_annotation_emit_traceable_events(tmp_path: Path):
    image = tmp_path / "photo.png"
    image.write_bytes(b"capture bytes")
    audit_path = tmp_path / "registry" / "audit_events.csv"
    sample = register_image(tmp_path / "registry" / "samples.csv", image, audit_path)
    annotation = append_annotation(
        tmp_path / "registry" / "annotations.csv",
        ExpertAnnotation(sample.sample_id, "frontal_trunk_asymmetry_indicator", "attention", "physio_a"),
        audit_path,
    )
    events = read_audit_events(audit_path)
    assert [event["event_type"] for event in events] == ["sample_registered", "annotation_created"]
    assert events[1]["actor_id"] == "physio_a"
    assert annotation.annotation_id == events[1]["entity_id"]


def test_corrupt_registry_header_is_not_treated_as_empty(tmp_path: Path):
    registry = tmp_path / "registry" / "samples.csv"
    registry.parent.mkdir()
    registry.write_text("wrong,header\nvalue,value\n", encoding="utf-8")
    with pytest.raises(ValueError, match="corrupt_sample_registry_header"):
        find_by_hash(registry, "a" * 64)
