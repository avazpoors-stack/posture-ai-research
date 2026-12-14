"""Multi-view data contracts (phase 1).

The single-image lab keeps its own contract (``LabReport``, ``Measurement``).
This package adds the vocabulary the multi-view layer needs, without changing
what already works:

``ViewName``      which of the three standard captures a picture belongs to;
``CaptureState``  the independent state machine of one image;
``MetricStatus``  the six reportable outcomes of one metric;
``ViewReport``    one view's result, including the messages shown to the user.

Nothing here computes geometry. A metric value still comes only from
``geometry_engine``; this layer only decides how the result is *classified*.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING, Optional

if TYPE_CHECKING:  # pragma: no cover - typing only, avoids import cycles
    from posture_ai.lab.contracts import (
        ImageQuality,
        LandmarkSet,
        Measurement,
        PoseEstimate,
        StageQuality,
        VisionEvidence,
    )

__all__ = [
    "ViewName",
    "CaptureState",
    "MetricStatus",
    "ViewReport",
    "metric_status_for",
    "reason_status_pairs",
    "TERMINAL_CAPTURE_STATES",
]


class ViewName(str, Enum):
    """The three standard captures. No other view is accepted."""

    FRONT = "front"
    SIDE = "side"
    BACK = "back"

    @property
    def label_fa(self) -> str:
        return {
            ViewName.FRONT: "نمای روبه‌رو",
            ViewName.SIDE: "نمای جانبی",
            ViewName.BACK: "نمای پشت",
        }[self]


class CaptureState(str, Enum):
    """State of one image, independent of the other two."""

    NOT_UPLOADED = "NOT_UPLOADED"
    UPLOADED = "UPLOADED"
    QUALITY_CHECKING = "QUALITY_CHECKING"
    ACCEPTED = "ACCEPTED"
    NEEDS_RETAKE = "NEEDS_RETAKE"
    PROCESSING_FAILED = "PROCESSING_FAILED"

    @property
    def label_fa(self) -> str:
        return {
            CaptureState.NOT_UPLOADED: "تصویری بارگذاری نشده",
            CaptureState.UPLOADED: "بارگذاری شد",
            CaptureState.QUALITY_CHECKING: "در حال بررسی کیفیت",
            CaptureState.ACCEPTED: "مناسب",
            CaptureState.NEEDS_RETAKE: "نیازمند اصلاح",
            CaptureState.PROCESSING_FAILED: "پردازش ناموفق",
        }[self]

    @property
    def is_terminal(self) -> bool:
        """True when the image no longer needs a quality check."""
        return self in TERMINAL_CAPTURE_STATES


TERMINAL_CAPTURE_STATES = (
    CaptureState.ACCEPTED,
    CaptureState.NEEDS_RETAKE,
    CaptureState.PROCESSING_FAILED,
)


class MetricStatus(str, Enum):
    """Reportable outcome of one metric in a multi-view report."""

    EVALUATED = "EVALUATED"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    LOW_CONFIDENCE = "LOW_CONFIDENCE"
    INSUFFICIENT_VISIBILITY = "INSUFFICIENT_VISIBILITY"
    UNSUPPORTED_VIEW = "UNSUPPORTED_VIEW"
    PROCESSING_FAILED = "PROCESSING_FAILED"

    @property
    def label_fa(self) -> str:
        return {
            MetricStatus.EVALUATED: "ارزیابی شد",
            MetricStatus.NOT_EVALUABLE: "قابل ارزیابی نیست",
            MetricStatus.LOW_CONFIDENCE: "اطمینان پایین",
            MetricStatus.INSUFFICIENT_VISIBILITY: "دیده‌شدن ناکافی نقاط",
            MetricStatus.UNSUPPORTED_VIEW: "نمای لازم موجود نیست",
            MetricStatus.PROCESSING_FAILED: "پردازش ناموفق",
        }[self]


# Reason code (from geometry_engine._require and the quality gate) -> metric status.
# Codes carry a suffix (``landmark_missing:left_hip``), so matching is by prefix.
_REASON_STATUS = (
    ("landmark_estimated_not_observed", MetricStatus.INSUFFICIENT_VISIBILITY),
    ("landmark_visibility_below_threshold", MetricStatus.INSUFFICIENT_VISIBILITY),
    ("landmark_missing", MetricStatus.INSUFFICIENT_VISIBILITY),
    ("landmark_out_of_frame", MetricStatus.NOT_EVALUABLE),
    ("pose_landmarks_unavailable", MetricStatus.PROCESSING_FAILED),
    ("degenerate_geometry", MetricStatus.PROCESSING_FAILED),
    ("capture_quality_below_q2_measurement_blocked", MetricStatus.NOT_EVALUABLE),
    ("capture_framing_failed", MetricStatus.NOT_EVALUABLE),
    ("view_mismatch", MetricStatus.UNSUPPORTED_VIEW),
    ("image_unreadable", MetricStatus.PROCESSING_FAILED),
    ("pose_model_file_missing", MetricStatus.PROCESSING_FAILED),
)


def reason_status_pairs() -> tuple[tuple[str, MetricStatus], ...]:
    """The reason-code table, for other layers that must not retype it.

    ``lab.evidence`` derives each metric's blocking conditions from this, so a
    new block reason is picked up everywhere instead of drifting between files.
    """
    return tuple(_REASON_STATUS)


def metric_status_for(measurement: "Measurement") -> MetricStatus:
    """Classify one geometry-engine result without inventing anything.

    A valid measurement is ``EVALUATED``; a blocked one keeps its reason and is
    mapped by prefix. An unknown reason is reported as ``NOT_EVALUABLE`` — the
    conservative choice, never ``EVALUATED`` and never a zero value.
    """
    if measurement.is_valid:
        return MetricStatus.EVALUATED
    reason = measurement.reason or ""
    for prefix, status in _REASON_STATUS:
        if reason.startswith(prefix):
            return status
    return MetricStatus.NOT_EVALUABLE


@dataclass(frozen=True)
class ViewReport:
    """Everything one view produced, including what the user is told."""

    view: ViewName
    state: CaptureState
    quality: Optional["ImageQuality"] = None
    pose: Optional["PoseEstimate"] = None
    measurements: tuple["Measurement", ...] = ()
    occlusion: dict[str, object] = field(default_factory=dict)
    messages_fa: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    #: Which framing gate failed, if any. Kept as codes so the UI can say what
    #: to fix and the appendix can show the raw value.
    framing: tuple[str, ...] = ()
    #: One record per pipeline stage, so a failure names its own stage instead
    #: of hiding behind a generic «پردازش ناموفق».
    stages: tuple["StageQuality", ...] = ()
    #: Real problems the report must not swallow (a backend that raised, a
    #: measurement that was silently blocked).
    warnings: tuple[str, ...] = ()
    #: What the view guess said, and which stage stopped the capture.
    view_guess: Optional[str] = None
    failure: Optional[str] = None
    #: The validated vision result for this view, when the caller asked for one.
    #: ``None`` means "not requested", which is different from "unavailable".
    vision: Optional["VisionEvidence"] = None

    @property
    def vision_requested(self) -> bool:
        return self.vision is not None

    @property
    def vision_ran(self) -> bool:
        return bool(self.vision is not None and self.vision.ran)

    @property
    def failed_stage(self) -> Optional["StageQuality"]:
        """The first stage that stopped this view, if any."""
        for stage in self.stages:
            if stage.status == "blocked":
                return stage
        return None

    @property
    def stage_status(self) -> dict[str, str]:
        return {stage.stage: stage.status for stage in self.stages}

    @property
    def skipped_stages(self) -> tuple[str, ...]:
        return tuple(stage.stage for stage in self.stages if stage.status == "skipped")

    @property
    def accepted(self) -> bool:
        return self.state is CaptureState.ACCEPTED

    @property
    def metrics_by_id(self) -> dict[str, "Measurement"]:
        return {item.measurement_id: item for item in self.measurements}

    @property
    def evaluated_ids(self) -> tuple[str, ...]:
        return tuple(item.measurement_id for item in self.measurements if item.is_valid)

    @property
    def blocked_ids(self) -> tuple[str, ...]:
        return tuple(item.measurement_id for item in self.measurements if not item.is_valid)

    @property
    def status_by_id(self) -> dict[str, MetricStatus]:
        return {item.measurement_id: metric_status_for(item) for item in self.measurements}
