from pathlib import Path
from posture_ai.screening.contracts import FeatureValue, AssessmentStatus, require_feature, require_supported_view
from posture_ai.storage.annotations import ExpertAnnotation, append_annotation, read_annotations, sample_id_for_image

def test_missing_feature_is_not_silently_zero():
    result = require_feature(FeatureValue(feature_id="F01", value=None, unit="degrees", status="missing", reason="ear_not_visible"), ("side_left",))
    assert result is not None
    assert result.status == AssessmentStatus.NOT_ASSESSABLE
    assert result.reason == "ear_not_visible"

def test_nan_feature_is_not_valid():
    result = require_feature(FeatureValue(feature_id="F01", value=float("nan"), unit="degrees"), ("side_left",))
    assert result is not None
    assert result.status == AssessmentStatus.NOT_ASSESSABLE

def test_unsupported_view_is_not_assessable():
    result = require_supported_view("front", ("side_left", "side_right"))
    assert result is not None
    assert result.status == AssessmentStatus.NOT_ASSESSABLE
    assert result.reason == "unsupported_view:front"

def test_annotations_survive_derived_dataset_rebuild(tmp_path: Path):
    image = tmp_path / "sample.png"
    image.write_bytes(b"original image bytes")
    sample_id = sample_id_for_image(image)
    annotations = tmp_path / "registry" / "expert_annotations.csv"
    append_annotation(annotations, ExpertAnnotation(sample_id, "frontal_trunk_asymmetry_indicator", "attention", "physio_01"))

    # Simulate a replaceable derived feature dataset being rebuilt.
    derived = tmp_path / "derived" / "feature_dataset.csv"
    derived.parent.mkdir()
    derived.write_text("sample_id,feature\n" + sample_id + ",0.04\n", encoding="utf-8")
    derived.write_text("sample_id,feature\n" + sample_id + ",0.05\n", encoding="utf-8")

    records = read_annotations(annotations)
    assert len(records) == 1
    assert records[0]["sample_id"] == sample_id
