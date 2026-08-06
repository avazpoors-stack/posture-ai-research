"""P0 contracts: preserve uncertainty instead of inventing measurements."""
from __future__ import annotations
from dataclasses import dataclass
from enum import StrEnum
from math import isnan
from typing import Optional

class AssessmentStatus(StrEnum):
    NOT_ASSESSABLE = "not_assessable"
    WITHIN_CONFIGURED_REFERENCE = "within_configured_reference"
    MINOR_DEVIATION = "minor_deviation"
    ATTENTION = "attention"
    HIGH_ATTENTION = "high_attention"

@dataclass(frozen=True)
class FeatureValue:
    value: Optional[float]
    unit: str
    status: str = "valid"
    reason: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.status == "valid" and self.value is not None and not isnan(self.value)

@dataclass(frozen=True)
class ScreeningAssessment:
    assessment_type: str
    status: AssessmentStatus
    allowed_views: tuple[str, ...]
    reason: Optional[str] = None


def require_supported_view(view: str, allowed_views: tuple[str, ...]) -> Optional[ScreeningAssessment]:
    if view not in allowed_views:
        return ScreeningAssessment(
            assessment_type="unavailable",
            status=AssessmentStatus.NOT_ASSESSABLE,
            allowed_views=allowed_views,
            reason=f"unsupported_view:{view}",
        )
    return None


def require_feature(feature: FeatureValue, allowed_views: tuple[str, ...]) -> Optional[ScreeningAssessment]:
    if not feature.is_valid:
        return ScreeningAssessment(
            assessment_type="unavailable",
            status=AssessmentStatus.NOT_ASSESSABLE,
            allowed_views=allowed_views,
            reason=feature.reason or "missing_or_invalid_feature",
        )
    return None
