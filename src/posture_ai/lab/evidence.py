"""The shared evidence schema for the integrated multi-view pipeline (phase B).

The single-image lab and the multi-view layer each grew their own vocabulary.
This module adds the *one* vocabulary both will speak, without touching either
existing contract: nothing here replaces ``LabReport``, ``Measurement``,
``ViewReport`` or ``MetricStatus``. It wraps them.

Design rules, each enforced by the code below rather than by a comment alone:

* **Only the geometry engine may produce a number.** :class:`MetricEvidence`
  refuses to carry a value unless its status is ``ASSESSED``, and
  :class:`VisionObservation` has no numeric field at all — a language model
  cannot create or correct a measurement, because there is nowhere to put one.
* **Confidence is qualitative.** :class:`ConfidenceLevel` is ``HIGH`` /
  ``MODERATE`` / ``LOW``. There is no float, so no invented ``0.87`` can appear
  in a report.
* **Missing is a state, not a zero.** ``NOT_EVALUABLE``,
  ``INSUFFICIENT_EVIDENCE``, ``CONFLICTING_EVIDENCE`` and ``UNSUPPORTED_VIEW``
  forbid a value.
* **Estimated is not observed.** :class:`LandmarkEvidence` keeps the
  distinction and reports whether the point may be drawn.
* **No I/O.** This module is pure data plus pure helpers, so every later stage
  can be tested without an image, a model or a database.

Per-metric requirements (required landmarks, the view that can supply the
number, the source, the basis and the conditions that block evaluation) are
*derived* from the existing catalogue instead of being retyped here, so the two
cannot drift apart.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field, is_dataclass
from enum import Enum
from typing import TYPE_CHECKING, Any, Optional

if TYPE_CHECKING:  # pragma: no cover - typing only
    from posture_ai.lab.contracts import ImageQuality, Measurement

__all__ = [
    "AssessmentStatus",
    "ConfidenceLevel",
    "VisionSeverity",
    "EvidenceBasis",
    "EvidenceSource",
    "FramingStatus",
    "LandmarkEvidence",
    "OcclusionEvidence",
    "FramingEvidence",
    "GeometryEvidence",
    "VisionObservation",
    "VisionEvidence",
    "MetricEvidence",
    "ViewEvidence",
    "MetricContract",
    "FRAMING_STATUS_BY_CODE",
    "framing_status_from",
    "metric_contracts",
    "to_jsonable",
]


class EvidenceSource(str, Enum):
    """Where a piece of evidence came from. No source is an authority alone."""

    MEDIAPIPE = "MEDIAPIPE"
    GEOMETRY_ENGINE = "GEOMETRY_ENGINE"
    VISION_MODEL = "VISION_MODEL"
    PROTOCOL = "PROTOCOL"

    @property
    def label_fa(self) -> str:
        return {
            EvidenceSource.MEDIAPIPE: "استخراج نقاط بدن",
            EvidenceSource.GEOMETRY_ENGINE: "محاسبهٔ هندسی",
            EvidenceSource.VISION_MODEL: "مشاهدهٔ تصویری",
            EvidenceSource.PROTOCOL: "پروتکل عکس‌برداری",
        }[self]


class EvidenceBasis(str, Enum):
    """How directly the evidence supports a statement about the body."""

    DIRECT = "DIRECT"  # measured between observed points
    ESTIMATED = "ESTIMATED"  # an inferred coordinate, never used for numbers
    UNCERTAIN = "UNCERTAIN"  # a qualitative impression with no firm basis

    @property
    def label_fa(self) -> str:
        return {
            EvidenceBasis.DIRECT: "مستقیم",
            EvidenceBasis.ESTIMATED: "تخمینی",
            EvidenceBasis.UNCERTAIN: "نامطمئن",
        }[self]


class ConfidenceLevel(str, Enum):
    """Qualitative confidence. Deliberately not a number.

    The mission forbids percentages: a still image does not carry a calibrated
    probability, so printing ``۰٫۸۲`` would be invented precision.
    """

    HIGH = "HIGH"
    MODERATE = "MODERATE"
    LOW = "LOW"

    @property
    def label_fa(self) -> str:
        return {
            ConfidenceLevel.HIGH: "زیاد",
            ConfidenceLevel.MODERATE: "متوسط",
            ConfidenceLevel.LOW: "کم",
        }[self]


class VisionSeverity(str, Enum):
    """How marked a visible finding is, as the vision stage declares it.

    Qualitative on purpose: the model says *how obvious* something looks, never
    *how large* it is. Fusion uses this to lower confidence, never to compute.
    """

    NONE = "NONE"
    MINOR = "MINOR"
    MARKED = "MARKED"

    @property
    def label_fa(self) -> str:
        return {
            VisionSeverity.NONE: "چشمگیر نیست",
            VisionSeverity.MINOR: "کمی چشمگیر",
            VisionSeverity.MARKED: "واضح دیده می‌شود",
        }[self]


class AssessmentStatus(str, Enum):
    """The five reportable outcomes of one metric (mission §۹).

    These are *additional* to ``multiview.views.MetricStatus``; the fusion
    engine maps the older vocabulary onto this one so existing consumers keep
    working.
    """

    ASSESSED = "ASSESSED"
    NOT_EVALUABLE = "NOT_EVALUABLE"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
    CONFLICTING_EVIDENCE = "CONFLICTING_EVIDENCE"
    UNSUPPORTED_VIEW = "UNSUPPORTED_VIEW"

    @property
    def label_fa(self) -> str:
        return {
            AssessmentStatus.ASSESSED: "ارزیابی شد",
            AssessmentStatus.NOT_EVALUABLE: "قابل ارزیابی نیست",
            AssessmentStatus.INSUFFICIENT_EVIDENCE: "شاهد کافی نیست",
            AssessmentStatus.CONFLICTING_EVIDENCE: "شواهد ناهمخوان",
            AssessmentStatus.UNSUPPORTED_VIEW: "نمای لازم موجود نیست",
        }[self]

    @property
    def allows_value(self) -> bool:
        """Only ``ASSESSED`` may carry a number. Everything else stays empty."""
        return self is AssessmentStatus.ASSESSED


class FramingStatus(str, Enum):
    """Result of the framing gate, named after the codes the engine emits."""

    OK = "OK"
    POSE_UNAVAILABLE = "POSE_UNAVAILABLE"
    HEAD_NOT_VISIBLE = "HEAD_NOT_VISIBLE"
    HEAD_OUTSIDE_FRAME = "HEAD_OUTSIDE_FRAME"
    FEET_NOT_VISIBLE = "FEET_NOT_VISIBLE"
    FEET_TOUCH_EDGE = "FEET_TOUCH_EDGE"
    BODY_TOO_SMALL = "BODY_TOO_SMALL"
    UNKNOWN = "UNKNOWN"  # an unrecognised code is never treated as OK

    @property
    def label_fa(self) -> str:
        return {
            FramingStatus.OK: "قاب‌بندی مناسب",
            FramingStatus.POSE_UNAVAILABLE: "نقاط بدن در دسترس نیست",
            FramingStatus.HEAD_NOT_VISIBLE: "سر در تصویر دیده نمی‌شود",
            FramingStatus.HEAD_OUTSIDE_FRAME: "سر در لبهٔ تصویر است",
            FramingStatus.FEET_NOT_VISIBLE: "پاها در تصویر دیده نمی‌شوند",
            FramingStatus.FEET_TOUCH_EDGE: "پاها لبهٔ تصویر را لمس می‌کنند",
            FramingStatus.BODY_TOO_SMALL: "بدن در تصویر کوچک است",
            FramingStatus.UNKNOWN: "علت تأییدنشده",
        }[self]

    @property
    def forces_retake(self) -> bool:
        return self not in (FramingStatus.OK,)


#: The literal codes ``geometry_engine.framing_reasons`` appends.
FRAMING_STATUS_BY_CODE = {
    "pose_landmarks_unavailable": FramingStatus.POSE_UNAVAILABLE,
    "head_not_visible": FramingStatus.HEAD_NOT_VISIBLE,
    "head_outside_frame": FramingStatus.HEAD_OUTSIDE_FRAME,
    "feet_not_visible": FramingStatus.FEET_NOT_VISIBLE,
    "feet_touch_frame_edge": FramingStatus.FEET_TOUCH_EDGE,
    "body_too_small_in_frame": FramingStatus.BODY_TOO_SMALL,
}

#: Priority when several framing problems appear at once: the first one is the
#: one the user is told about, because it is the one that must be fixed first.
_FRAMING_PRIORITY = (
    FramingStatus.POSE_UNAVAILABLE,
    FramingStatus.HEAD_NOT_VISIBLE,
    FramingStatus.HEAD_OUTSIDE_FRAME,
    FramingStatus.FEET_NOT_VISIBLE,
    FramingStatus.FEET_TOUCH_EDGE,
    FramingStatus.BODY_TOO_SMALL,
)


def framing_status_from(reasons: tuple[str, ...] | list[str]) -> FramingStatus:
    """Fold framing reason codes into one status, conservatively.

    An unrecognised code becomes ``UNKNOWN`` — never ``OK``, because a gate the
    schema does not understand must not be reported as passed.
    """
    if not reasons:
        return FramingStatus.OK
    found = {FRAMING_STATUS_BY_CODE.get(code, FramingStatus.UNKNOWN) for code in reasons}
    if FramingStatus.UNKNOWN in found:
        return FramingStatus.UNKNOWN
    for status in _FRAMING_PRIORITY:
        if status in found:
            return status
    return FramingStatus.UNKNOWN  # pragma: no cover - defensive


def _clean_tuple(values: Any, label: str) -> tuple[str, ...]:
    """Coerce to an immutable tuple of non-empty strings."""
    if values is None:
        return ()
    if isinstance(values, str):
        raise TypeError(f"{label} must be a sequence of strings, not a single string")
    out: list[str] = []
    for value in values:
        text = str(value).strip()
        if text:
            out.append(text)
    return tuple(out)


@dataclass(frozen=True)
class LandmarkEvidence:
    """One landmark as evidence: where it is, how visible, and whether it counts."""

    name: str
    visibility: float
    presence: float = 0.0
    x: Optional[float] = None
    y: Optional[float] = None
    z: float = 0.0
    observed: bool = False
    source: EvidenceSource = EvidenceSource.MEDIAPIPE

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("a landmark needs a name")
        if not 0.0 <= float(self.visibility) <= 1.0:
            raise ValueError(f"{self.name}: visibility must be within [0, 1]")
        if not 0.0 <= float(self.presence) <= 1.0:
            raise ValueError(f"{self.name}: presence must be within [0, 1]")

    @property
    def state(self) -> str:
        """``observed`` / ``estimated`` / ``missing`` — the honest triple."""
        if self.x is None or self.y is None:
            return "missing"
        return "observed" if self.observed else "estimated"

    @property
    def is_drawable(self) -> bool:
        """Only an observed point may be drawn on the overlay."""
        return self.observed and self.x is not None and self.y is not None

    @property
    def basis(self) -> EvidenceBasis:
        return EvidenceBasis.DIRECT if self.observed else EvidenceBasis.UNCERTAIN

    @classmethod
    def from_landmark(cls, landmark: Any, *, observed_min: float) -> "LandmarkEvidence":
        return cls(
            name=landmark.name,
            visibility=float(landmark.visibility),
            presence=float(landmark.presence),
            x=float(landmark.x),
            y=float(landmark.y),
            z=float(getattr(landmark, "z", 0.0)),
            observed=bool(landmark.is_observed(observed_min)),
        )

    @classmethod
    def missing_point(
        cls, name: str, *, observed_min: float = 0.0, source: EvidenceSource = EvidenceSource.MEDIAPIPE
    ) -> "LandmarkEvidence":
        """A point the model did not return at all."""
        return cls(name=name, visibility=0.0, presence=0.0, x=None, y=None, observed=False, source=source)


@dataclass(frozen=True)
class FramingEvidence:
    """The framing gate, with the raw codes kept for the developer appendix."""

    status: FramingStatus
    reasons: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "reasons", _clean_tuple(self.reasons, "framing reasons"))

    @classmethod
    def from_reasons(cls, reasons: tuple[str, ...] | list[str]) -> "FramingEvidence":
        return cls(status=framing_status_from(reasons), reasons=tuple(reasons))

    @property
    def label_fa(self) -> str:
        return self.status.label_fa


@dataclass(frozen=True)
class OcclusionEvidence:
    """What the pose model could not see, mirroring ``occlusion_block``."""

    observed: tuple[str, ...] = ()
    estimated: tuple[str, ...] = ()
    missing: tuple[str, ...] = ()
    clothing_occlusion_suspected: bool = False
    observed_visibility_min: float = 0.0
    source: EvidenceSource = EvidenceSource.MEDIAPIPE

    def __post_init__(self) -> None:
        for name in ("observed", "estimated", "missing"):
            object.__setattr__(self, name, _clean_tuple(getattr(self, name), name))

    @classmethod
    def from_block(cls, block: dict[str, Any] | None) -> "OcclusionEvidence":
        """Adapt the existing ``occlusion_block`` dictionary."""
        if not block:
            return cls()
        return cls(
            observed=tuple(block.get("observed") or ()),
            estimated=tuple(block.get("estimated") or ()),
            missing=tuple(block.get("missing") or ()),
            clothing_occlusion_suspected=bool(block.get("clothing_occlusion_suspected", False)),
            observed_visibility_min=float(block.get("observed_visibility_min") or 0.0),
        )

    @property
    def anything_unseen(self) -> bool:
        return bool(self.estimated or self.missing)


@dataclass(frozen=True)
class GeometryEvidence:
    """One geometry result, keeping the engine's own record intact."""

    measurement_id: str
    name_fa: str
    unit: str
    value: Optional[float] = None
    reason: Optional[str] = None
    formula: Optional[str] = None
    limitations: tuple[str, ...] = ()
    source: EvidenceSource = EvidenceSource.GEOMETRY_ENGINE
    basis: EvidenceBasis = EvidenceBasis.DIRECT

    def __post_init__(self) -> None:
        object.__setattr__(self, "limitations", _clean_tuple(self.limitations, "limitations"))
        if self.value is None and self.basis is EvidenceBasis.DIRECT and self.reason is None:
            raise ValueError(f"{self.measurement_id}: a number needs a value, or a reason why not")
        if self.value is not None and self.basis is not EvidenceBasis.DIRECT:
            raise ValueError(f"{self.measurement_id}: an estimated basis cannot carry a number")

    @property
    def is_valid(self) -> bool:
        return self.value is not None

    @classmethod
    def from_measurement(cls, measurement: "Measurement") -> "GeometryEvidence":
        """Wrap an engine result without changing it.

        A blocked measurement becomes a value-less evidence item with its reason
        preserved; the engine's word is never softened into a number.
        """
        if measurement.is_valid:
            basis = EvidenceBasis.DIRECT
        else:
            basis = EvidenceBasis.UNCERTAIN
        return cls(
            measurement_id=measurement.measurement_id,
            name_fa=measurement.name_fa,
            unit=measurement.unit,
            value=float(measurement.value) if measurement.is_valid else None,
            reason=measurement.reason,
            formula=measurement.formula,
            limitations=tuple(measurement.limitations),
            basis=basis,
        )


#: A language model may describe; it may not measure. Anything that looks like a
#: degree, a percentage or a centimetre is refused before it reaches a report.
_MEASUREMENT_CLAIM = re.compile(
    r"(\d+\s*(?:\.\s*\d+)?\s*(?:°|º|درجه|درصد|%|سانتی\s*متر|سانتی‌متر|cm|mm|میلی\s*متر))",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class VisionObservation:
    """The v2 vision output contract: structured, view-bound, non-numeric."""

    observation: str
    related_view: str
    visual_evidence: str
    possible_occlusion: Optional[str] = None
    uncertainty: ConfidenceLevel = ConfidenceLevel.MODERATE
    limitations: tuple[str, ...] = ()
    source: EvidenceSource = EvidenceSource.VISION_MODEL
    model: str = ""
    #: Which catalogue metrics this observation speaks to. Declared by the vision
    #: stage; fusion never guesses from the text, so an unlinked observation
    #: informs nobody rather than everyone.
    metric_ids: tuple[str, ...] = ()
    severity: VisionSeverity = VisionSeverity.NONE

    def __post_init__(self) -> None:
        for name in ("observation", "visual_evidence"):
            text = str(getattr(self, name) or "").strip()
            if not text:
                raise ValueError(f"a vision observation needs {name}")
            match = _MEASUREMENT_CLAIM.search(text)
            if match:
                raise ValueError(
                    f"vision output may not state a measurement ({match.group(0)!r}); "
                    "geometry owns every number"
                )
            object.__setattr__(self, name, text)
        if not self.related_view:
            raise ValueError("a vision observation must name the view it belongs to")
        if not isinstance(self.uncertainty, ConfidenceLevel):
            raise TypeError("uncertainty must be a ConfidenceLevel, never a number or a free string")
        object.__setattr__(self, "limitations", _clean_tuple(self.limitations, "limitations"))
        if self.possible_occlusion is not None:
            occlusion = str(self.possible_occlusion).strip()
            object.__setattr__(self, "possible_occlusion", occlusion or None)
        object.__setattr__(self, "metric_ids", _clean_tuple(self.metric_ids, "metric ids"))
        if not isinstance(self.severity, VisionSeverity):
            raise TypeError("severity must be a VisionSeverity, not a number or a free string")

    @property
    def basis(self) -> EvidenceBasis:
        return EvidenceBasis.UNCERTAIN


@dataclass(frozen=True)
class VisionEvidence:
    """Everything the vision stage contributed for one view, validated."""

    view: str
    observations: tuple[VisionObservation, ...] = ()
    model: str = ""
    status: str = "not_requested"  # requested | ok | unavailable | rejected | not_requested
    reason: Optional[str] = None
    rejected_claims: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "rejected_claims", _clean_tuple(self.rejected_claims, "rejected claims"))
        object.__setattr__(self, "warnings", _clean_tuple(self.warnings, "warnings"))
        for observation in self.observations:
            if not isinstance(observation, VisionObservation):
                raise TypeError("observations must be VisionObservation instances")

    @property
    def ran(self) -> bool:
        """True only when the model actually produced validated output."""
        return self.status == "ok" and bool(self.observations)


@dataclass(frozen=True)
class MetricEvidence:
    """One metric's evidence as seen from one source — the fusion engine's input."""

    metric_id: str
    view: str
    source: EvidenceSource
    status: AssessmentStatus
    basis: EvidenceBasis = EvidenceBasis.UNCERTAIN
    confidence: Optional[ConfidenceLevel] = None
    value: Optional[float] = None
    unit: str = ""
    reason: Optional[str] = None
    uncertainty: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    statement: Optional[str] = None
    model: str = ""

    def __post_init__(self) -> None:
        if not self.metric_id:
            raise ValueError("metric evidence needs a metric id")
        if not self.view:
            raise ValueError("metric evidence needs a view")
        if self.status.allows_value:
            if self.value is None:
                raise ValueError(f"{self.metric_id}: ASSESSED requires a value")
            if self.confidence is None:
                raise ValueError(f"{self.metric_id}: ASSESSED requires a qualitative confidence")
        else:
            if self.value is not None:
                raise ValueError(
                    f"{self.metric_id}: {self.status.value} may not carry a value — "
                    "an unevaluated metric is never zero"
                )
            if self.basis is EvidenceBasis.DIRECT:
                raise ValueError(f"{self.metric_id}: a non-assessed item cannot claim a direct basis")
        if self.confidence is not None and not isinstance(self.confidence, ConfidenceLevel):
            raise TypeError("confidence must be a ConfidenceLevel, never a number")
        for name in ("uncertainty", "warnings", "limitations"):
            object.__setattr__(self, name, _clean_tuple(getattr(self, name), name))

    @property
    def has_number(self) -> bool:
        return self.value is not None

    @classmethod
    def blocked(
        cls,
        metric_id: str,
        view: str,
        status: AssessmentStatus,
        *,
        reason: str,
        source: EvidenceSource = EvidenceSource.GEOMETRY_ENGINE,
        warnings: tuple[str, ...] = (),
        limitations: tuple[str, ...] = (),
    ) -> "MetricEvidence":
        """Build a value-less item, the only shape a non-assessment may take."""
        if status.allows_value:
            raise ValueError("blocked() is for statuses that carry no number")
        return cls(
            metric_id=metric_id,
            view=view,
            source=source,
            status=status,
            basis=EvidenceBasis.UNCERTAIN,
            reason=reason,
            warnings=warnings,
            limitations=limitations,
        )

    @classmethod
    def from_geometry(cls, evidence: GeometryEvidence, *, view: str) -> "MetricEvidence":
        if evidence.is_valid:
            return cls(
                metric_id=evidence.measurement_id,
                view=view,
                source=EvidenceSource.GEOMETRY_ENGINE,
                status=AssessmentStatus.ASSESSED,
                basis=EvidenceBasis.DIRECT,
                confidence=ConfidenceLevel.MODERATE,  # unvalidated formula: never HIGH before the expert protocol
                value=evidence.value,
                unit=evidence.unit,
                limitations=evidence.limitations,
            )
        return cls.blocked(
            evidence.measurement_id,
            view,
            AssessmentStatus.NOT_EVALUABLE,
            reason=evidence.reason or "unspecified_block",
            limitations=evidence.limitations,
        )


@dataclass(frozen=True)
class ViewEvidence:
    """Everything one view produced, in the shared vocabulary.

    ``status`` is decided by the caller (engine today, fusion later) and is
    checked against the contents: a view may not be ``ASSESSED`` with no number.
    """

    session_id: str
    view: str
    image_quality: "Optional[ImageQuality]" = None
    framing: Optional[FramingEvidence] = None
    landmarks: tuple[LandmarkEvidence, ...] = ()
    geometry: tuple[GeometryEvidence, ...] = ()
    vision: Optional[VisionEvidence] = None
    occlusion: OcclusionEvidence = field(default_factory=OcclusionEvidence)
    status: AssessmentStatus = AssessmentStatus.NOT_EVALUABLE
    confidence: Optional[ConfidenceLevel] = None
    uncertainty: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not str(self.session_id or "").strip():
            raise ValueError("view evidence needs a session id")
        if not str(self.view or "").strip():
            raise ValueError("view evidence needs a view")
        for name in ("uncertainty", "warnings", "limitations"):
            object.__setattr__(self, name, _clean_tuple(getattr(self, name), name))
        if self.status is AssessmentStatus.ASSESSED:
            if not any(item.is_valid for item in self.geometry):
                raise ValueError("a view cannot be ASSESSED without at least one geometry value")
            if self.confidence is None:
                raise ValueError("a view cannot be ASSESSED without a qualitative confidence")
        if self.confidence is not None and not isinstance(self.confidence, ConfidenceLevel):
            raise TypeError("confidence must be a ConfidenceLevel, never a number")
        for item in self.geometry:
            if not isinstance(item, GeometryEvidence):
                raise TypeError("geometry entries must be GeometryEvidence instances")

    @property
    def landmark_visibility(self) -> dict[str, float]:
        """The mission's ``landmark_visibility`` field, derived not duplicated."""
        return {item.name: item.visibility for item in self.landmarks}

    @property
    def observed_landmarks(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.landmarks if item.observed)

    @property
    def estimated_landmarks(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.landmarks if item.state == "estimated")

    @property
    def missing_landmarks(self) -> tuple[str, ...]:
        return tuple(item.name for item in self.landmarks if item.state == "missing")

    @property
    def measured_ids(self) -> tuple[str, ...]:
        return tuple(item.measurement_id for item in self.geometry if item.is_valid)

    @property
    def blocked_ids(self) -> tuple[str, ...]:
        return tuple(item.measurement_id for item in self.geometry if not item.is_valid)

    @property
    def vision_ran(self) -> bool:
        return bool(self.vision and self.vision.ran)


@dataclass(frozen=True)
class MetricContract:
    """Per-metric requirements, derived from the catalogue (mission §۴)."""

    metric_id: str
    name_fa: str
    unit: str
    required_landmarks: tuple[str, ...] = ()
    suitable_views: tuple[str, ...] = ()
    source: EvidenceSource = EvidenceSource.GEOMETRY_ENGINE
    basis_when_assessed: EvidenceBasis = EvidenceBasis.DIRECT
    implemented: bool = False
    evaluable: bool = True
    not_evaluable_reason: Optional[str] = None
    blocking_conditions: tuple[str, ...] = ()

    @property
    def needs_number(self) -> bool:
        return self.evaluable and self.implemented

    @property
    def vision_only(self) -> bool:
        """True when no view can supply a number and only observation remains."""
        return not self.needs_number


def metric_contracts() -> tuple[MetricContract, ...]:
    """Build one contract per catalogue metric, from the real catalogue.

    Nothing is retyped: the landmarks, the suitable view, the evaluability flag
    and the fixed reason all come from ``multiview.catalog``. The blocking
    conditions are the reason prefixes the multi-view layer already maps onto
    statuses, so the schema cannot invent a gate the engine does not enforce.
    """
    from posture_ai.lab.multiview.catalog import CATALOG
    from posture_ai.lab.multiview.views import reason_status_pairs

    blocking = tuple(code for code, _status in reason_status_pairs())
    contracts = []
    for spec in CATALOG:
        # Optional rows (S03) are catalogued and documented, but they are not part of
        # the fused set: a session without a side view must not gain a row that only
        # ever says "missing".
        if spec.optional:
            continue
        contracts.append(
            MetricContract(
                metric_id=spec.metric_id,
                name_fa=spec.name_fa,
                unit=spec.unit,
                required_landmarks=tuple(spec.required_landmarks),
                suitable_views=(spec.view.value,) if spec.view is not None else (),
                implemented=spec.implemented,
                evaluable=spec.evaluable,
                not_evaluable_reason=spec.not_evaluable_reason,
                blocking_conditions=blocking,
            )
        )
    return tuple(contracts)


def to_jsonable(value: Any) -> Any:
    """Convert the schema into JSON-friendly data for the API and the tests.

    Enums become their values and dataclasses become dictionaries; nothing is
    computed, so what the report prints is exactly what the stage produced.
    """
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {key: to_jsonable(item) for key, item in value.__dict__.items() if not key.startswith("_")}
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [to_jsonable(item) for item in value]
    return value
