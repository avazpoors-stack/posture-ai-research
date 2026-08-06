"""P0 domain models.

These contracts intentionally model measurement uncertainty. They contain no
clinical-determination status and never infer a numeric value from missing data.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isnan
from typing import Optional


class CaptureView(str, Enum):
    FRONT = "front"
    BACK = "back"
    SIDE_LEFT = "side_left"
    SIDE_RIGHT = "side_right"


class QualityLevel(str, Enum):
    Q0_UNUSABLE = "q0_unusable"
    Q1_RETAKE_REQUIRED = "q1_retake_required"
    Q2_ACCEPTABLE = "q2_acceptable"
    Q3_PROTOCOL_COMPLIANT = "q3_protocol_compliant"


class AssessmentStatus(str, Enum):
    NOT_ASSESSABLE = "not_assessable"
    WITHIN_CONFIGURED_REFERENCE = "within_configured_reference"
    MINOR_DEVIATION = "minor_deviation"
    ATTENTION = "attention"
    HIGH_ATTENTION = "high_attention"


@dataclass(frozen=True)
class FeatureValue:
    """One versioned geometric measurement or unavailable measurement."""

    feature_id: str
    value: Optional[float]
    unit: str
    status: str = "valid"
    reason: Optional[str] = None

    @property
    def is_valid(self) -> bool:
        return self.status == "valid" and self.value is not None and not isnan(self.value)


@dataclass(frozen=True)
class ScreeningAssessment:
    """A non-clinical-determination assessment with explicit provenance and quality."""

    assessment_type: str
    status: AssessmentStatus
    allowed_views: tuple[str, ...]
    quality_level: QualityLevel = QualityLevel.Q1_RETAKE_REQUIRED
    reason: Optional[str] = None
