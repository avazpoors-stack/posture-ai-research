from pathlib import Path
import pytest

from posture_ai.storage.annotations import (
    AnnotationValidationError,
    ExpertAnnotation,
    append_annotation,
    read_annotations,
)
from posture_ai.storage.sample_registry import register_image


def image_and_sample(tmp_path: Path):
    image = tmp_path / "capture.png"
    image.write_bytes(b"immutable test capture")
    sample = register_image(tmp_path / "registry" / "samples.csv", image)
    return image, sample


def test_same_image_hash_is_registered_once(tmp_path: Path):
    _, first = image_and_sample(tmp_path)
    image = tmp_path / "capture.png"
    second = register_image(tmp_path / "registry" / "samples.csv", image)
    assert first.sample_id == second.sample_id
    lines = (tmp_path / "registry" / "samples.csv").read_text().splitlines()
    assert len(lines) == 2


def test_annotations_are_append_only_history(tmp_path: Path):
    _, sample = image_and_sample(tmp_path)
    path = tmp_path / "registry" / "annotations.csv"
    first = append_annotation(path, ExpertAnnotation(sample.sample_id, "frontal_trunk_asymmetry_indicator", "attention", "physio_a"))
    second = append_annotation(path, ExpertAnnotation(sample.sample_id, "frontal_trunk_asymmetry_indicator", "minor_deviation", "physio_a", notes="second review"))
    history = read_annotations(path, sample.sample_id)
    assert len(history) == 2
    assert history[0]["annotation_id"] == first.annotation_id
    assert history[1]["annotation_id"] == second.annotation_id
    assert history[0]["label"] == "attention"


def test_invalid_annotation_is_rejected_before_write(tmp_path: Path):
    _, sample = image_and_sample(tmp_path)
    path = tmp_path / "registry" / "annotations.csv"
    with pytest.raises(AnnotationValidationError, match="invalid_label"):
        append_annotation(path, ExpertAnnotation(sample.sample_id, "indicator", "severe", "physio_a"))
    assert not path.exists()
