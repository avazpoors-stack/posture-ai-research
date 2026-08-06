"""P0 guards for view and missing-feature preconditions."""
from __future__ import annotations

from posture_ai.domain.models import (
    AssessmentStatus,
    FeatureValue,
    QualityLevel,
    ScreeningAssessment,
)


def require_supported_view(view: str, allowed_views: tuple[str, ...]) -> ScreeningAssessment | None:
    if view not in allowed_views:
        return ScreeningAssessment(
            assessment_type="unavailable",
            status=AssessmentStatus.NOT_ASSESSABLE,
            allowed_views=allowed_views,
            quality_level=QualityLevel.Q1_RETAKE_REQUIRED,
            reason=f"unsupported_view:{view}",
        )
    return None


def require_feature(feature: FeatureValue, allowed_views: tuple[str, ...]) -> ScreeningAssessment | None:
    if not feature.is_valid:
        return ScreeningAssessment(
            assessment_type="unavailable",
            status=AssessmentStatus.NOT_ASSESSABLE,
            allowed_views=allowed_views,
            quality_level=QualityLevel.Q1_RETAKE_REQUIRED,
            reason=feature.reason or "missing_or_invalid_feature",
        )
    return None
