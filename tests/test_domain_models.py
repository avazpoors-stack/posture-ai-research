from posture_ai.domain import AssessmentStatus, CaptureView, FeatureValue, QualityLevel, ScreeningAssessment


def test_capture_views_are_explicit_about_side():
    assert CaptureView.SIDE_LEFT.value == "side_left"
    assert CaptureView.SIDE_RIGHT.value == "side_right"


def test_assessment_carries_quality_and_no_default_claim():
    result = ScreeningAssessment(
        assessment_type="frontal_trunk_asymmetry_indicator",
        status=AssessmentStatus.NOT_ASSESSABLE,
        allowed_views=(CaptureView.FRONT.value, CaptureView.BACK.value),
        quality_level=QualityLevel.Q1_RETAKE_REQUIRED,
        reason="critical_landmark_missing",
    )
    assert result.status == "not_assessable"
    assert result.quality_level == "q1_retake_required"


def test_feature_requires_stable_feature_identity():
    value = FeatureValue(feature_id="F01", value=12.5, unit="degrees")
    assert value.feature_id == "F01"
    assert value.is_valid
