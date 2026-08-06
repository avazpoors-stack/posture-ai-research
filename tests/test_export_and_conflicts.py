import json
from pathlib import Path
import pytest

from posture_ai.storage.annotations import AnnotationConflictError, ExpertAnnotation, append_annotation
from posture_ai.storage.exports import export_annotation_snapshot
from posture_ai.storage.sample_registry import register_image


def annotation_fixture(tmp_path: Path):
    image = tmp_path / "capture.png"
    image.write_bytes(b"snapshot source")
    sample = register_image(tmp_path / "registry" / "samples.csv", image)
    annotations = tmp_path / "registry" / "annotations.csv"
    first = append_annotation(annotations, ExpertAnnotation(sample.sample_id, "frontal_trunk_asymmetry_indicator", "attention", "reviewer_a"))
    second = append_annotation(annotations, ExpertAnnotation(sample.sample_id, "frontal_trunk_asymmetry_indicator", "minor_deviation", "reviewer_b"))
    return annotations, sample, first, second


def test_duplicate_explicit_annotation_id_is_rejected(tmp_path: Path):
    annotations, sample, first, _ = annotation_fixture(tmp_path)
    with pytest.raises(AnnotationConflictError, match="duplicate_annotation_id"):
        append_annotation(annotations, ExpertAnnotation(
            sample.sample_id, "frontal_trunk_asymmetry_indicator", "attention", "reviewer_c", annotation_id=first.annotation_id
        ))


def test_snapshot_preserves_full_history_and_source_hash(tmp_path: Path):
    annotations, _, first, second = annotation_fixture(tmp_path)
    output = export_annotation_snapshot(annotations, tmp_path / "exports" / "annotations_snapshot.json")
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["record_count"] == 2
    assert [row["annotation_id"] for row in payload["annotations"]] == [first.annotation_id, second.annotation_id]
    assert len(payload["source_sha256"]) == 64
    assert annotations.exists()


def test_gitignore_keeps_research_data_out_of_repository():
    ignore = Path(".gitignore").read_text(encoding="utf-8")
    for required in ("data/**/*.csv", "data/**/*.db", "data/**/*.png", "data/**/*.jpg"):
        assert required in ignore
