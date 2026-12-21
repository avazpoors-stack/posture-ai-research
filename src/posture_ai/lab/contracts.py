"""Data contracts for the isolated single-image lab.

Values are always explicit about provenance: a number can only come from the
geometry engine, and text can only come from a named source. Missing data is
represented as ``status="not_assessable"`` with a machine-readable reason, never
as a zero.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids an import cycle
    from PIL import Image

    from posture_ai.lab.silhouette_engine import SilhouetteResult


class LabStatus(str, Enum):
    """Flow state of one lab analysis."""

    COMPLETED_GEOMETRY_ONLY = "completed_geometry_only"
    COMPLETED_WITH_VISION = "completed_with_vision"
    RETAKE_REQUIRED = "retake_required"
    NOT_ASSESSABLE = "not_assessable"


class MeasurementStatus(str, Enum):
    VALID = "valid"
    NOT_ASSESSABLE = "not_assessable"


class MeasurementProvenance(str, Enum):
    GEOMETRY_ENGINE = "geometry_engine"


class ObservationSource(str, Enum):
    VISION_MODEL = "vision_model"
    GEOMETRY_ENGINE = "geometry_engine"
    PROTOCOL = "protocol"


class QualityStatus(str, Enum):
    Q0_UNUSABLE = "q0_unusable"
    Q1_RETAKE_REQUIRED = "q1_retake_required"
    Q2_ACCEPTABLE = "q2_acceptable"
    Q3_PROTOCOL_COMPLIANT = "q3_protocol_compliant"


QUALITY_ORDER = (
    QualityStatus.Q0_UNUSABLE,
    QualityStatus.Q1_RETAKE_REQUIRED,
    QualityStatus.Q2_ACCEPTABLE,
    QualityStatus.Q3_PROTOCOL_COMPLIANT,
)


# A landmark is treated as *observed* only above this visibility. Between the
# measurement floor (0.6 in the quality policy) and this value the model is
# guessing: the coordinate exists, but nobody saw the point. Geometry must not
# be computed from a guess, so such a landmark blocks its measurements instead.
OBSERVED_VISIBILITY_MIN = 0.70


@dataclass(frozen=True)
class Landmark:
    """One normalized BlazePose-style landmark (x, y in [0, 1])."""

    name: str
    x: float
    y: float
    z: float = 0.0
    visibility: float = 0.0
    presence: float = 0.0

    @property
    def usable(self) -> bool:
        return self.visibility > 0.0 and self.presence >= 0.0

    def is_observed(self, minimum: float = OBSERVED_VISIBILITY_MIN) -> bool:
        """True only when the model is confident the point was actually seen."""
        return self.visibility >= minimum

    @property
    def observation_state(self) -> str:
        return "observed" if self.is_observed() else "estimated"


@dataclass(frozen=True)
class LandmarkSet:
    """Normalized landmarks plus the image size they were normalized against."""

    image_width: int
    image_height: int
    landmarks: tuple[Landmark, ...] = ()

    def get(self, name: str) -> Optional[Landmark]:
        for landmark in self.landmarks:
            if landmark.name == name:
                return landmark
        return None

    def visible(self, name: str, minimum: float) -> Optional[Landmark]:
        landmark = self.get(name)
        if landmark is None or landmark.visibility < minimum:
            return None
        return landmark

    def observed(self, name: str, minimum: float = OBSERVED_VISIBILITY_MIN) -> Optional[Landmark]:
        landmark = self.get(name)
        if landmark is None or not landmark.is_observed(minimum):
            return None
        return landmark

    def observation_states(
        self, names: tuple[str, ...], minimum: float = OBSERVED_VISIBILITY_MIN
    ) -> dict[str, str]:
        """Map each requested landmark to observed / estimated / missing.

        ``estimated`` means MediaPipe returned a coordinate the model is not
        confident it saw — typically a limb hidden by loose clothing, a coat or
        a manteau. ``missing`` means there is no coordinate at all.
        """
        states: dict[str, str] = {}
        for name in names:
            landmark = self.get(name)
            if landmark is None:
                states[name] = "missing"
            elif landmark.is_observed(minimum):
                states[name] = "observed"
            else:
                states[name] = "estimated"
        return states


@dataclass(frozen=True)
class ImageQuality:
    """Candidate image-quality assessment (heuristics, not validated thresholds)."""

    status: QualityStatus
    width: int
    height: int
    sharpness: float
    brightness: float
    contrast: float
    reasons: tuple[str, ...] = ()
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class PoseEstimate:
    """Result of a pose backend, including the backend identity for provenance."""

    backend: str
    landmarks: Optional[LandmarkSet] = None
    status: str = "ok"
    reason: Optional[str] = None

    @property
    def available(self) -> bool:
        return self.landmarks is not None and self.status == "ok"


@dataclass(frozen=True)
class Measurement:
    """One geometric value or an explicit not_assessable outcome."""

    measurement_id: str
    name_fa: str
    unit: str
    status: MeasurementStatus
    value: Optional[float] = None
    reason: Optional[str] = None
    registry_id: Optional[str] = None
    registry_status: str = "not_registered_display_only"
    formula: Optional[str] = None
    limitations: tuple[str, ...] = ()
    provenance: MeasurementProvenance = MeasurementProvenance.GEOMETRY_ENGINE

    @property
    def is_valid(self) -> bool:
        return self.status is MeasurementStatus.VALID and self.value is not None


@dataclass(frozen=True)
class StageQuality:
    """Confidence and status of one pipeline stage, for the report and the DB."""

    stage: str
    status: str  # ok | degraded | blocked | skipped
    confidence: Optional[str] = None  # high | medium | low
    score: Optional[float] = None
    reasons: tuple[str, ...] = ()
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Observation:
    """A qualitative statement that carries its source."""

    source: ObservationSource
    region: str
    text: str
    confidence: Optional[str] = None


@dataclass(frozen=True)
class VisionOutput:
    """Strictly limited output accepted from the vision-language model."""

    model: str
    image_description: str
    observations: tuple[Observation, ...] = ()
    not_visible: tuple[str, ...] = ()
    capture_issues: tuple[str, ...] = ()
    limits: tuple[str, ...] = ()
    rejected_claims: tuple[str, ...] = ()
    status: str = "ok"
    reason: Optional[str] = None


@dataclass(frozen=True)
class LabReport:
    """Complete report: quality, measurements, observations and disclaimers."""

    status: LabStatus
    quality: ImageQuality
    measurements: tuple[Measurement, ...] = ()
    observations: tuple[Observation, ...] = ()
    not_assessable: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    provenance: dict[str, str] = field(default_factory=dict)
    vision: Optional[VisionOutput] = None
    pose: Optional[PoseEstimate] = None
    silhouette: Optional["SilhouetteResult"] = None
    # In-memory only: never serialized, never stored. Used by the UI/report to
    # render the black-on-white silhouette for the current analysis.
    silhouette_mask: Optional["Image.Image"] = None
    stage_quality: tuple[StageQuality, ...] = ()
    occlusion: dict[str, object] = field(default_factory=dict)
    generated_at: str = ""
    version: str = ""
    image_meta: dict[str, object] = field(default_factory=dict)
