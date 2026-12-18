"""Evidence fusion: match the three views' evidence and refuse to guess (phase C).

This is the step the mission calls *Evidence Fusion* — the place where geometry
and vision stop being two unrelated paragraphs and become one statement per
metric, with conflicts recorded instead of averaged.

What it does, and only this:

1. one finding per catalogue metric, always — 15 metrics in, 15 findings out;
2. the number for a metric can only come from geometry in the metric's own
   view; fusion never computes, converts or averages a value;
3. a conflict is recorded when two views measure the same construct and
   disagree beyond the threshold the aggregator already uses — both views'
   numbers are kept as candidates and the metric carries no result;
4. a vision observation can lower confidence, add an observation and explain a
   gap; it can never create a value, raise confidence to ``HIGH``, or contradict
   a number numerically (it has no number to compare);
5. every non-assessed finding carries a Persian sentence saying why, built from
   the existing message table, not from a new one.

``HIGH`` is unreachable here on purpose: the formulae are engineering starting
points that no expert protocol has validated yet, so the honest ceiling before
that protocol is ``MODERATE``.

Nothing in this module touches the network, the filesystem or a model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional, Sequence

from posture_ai.lab.evidence import (
    AssessmentStatus,
    ConfidenceLevel,
    EvidenceSource,
    MetricContract,
    MetricEvidence,
    VisionObservation,
    VisionSeverity,
    metric_contracts,
    to_jsonable,
)
from posture_ai.lab.multiview.aggregator import (
    AGGREGATE_CONFLICT_THRESHOLD_DEG,
    CROSS_VIEW_PAIRS,
)
from posture_ai.lab.multiview.messages import fa_number, message_for
from posture_ai.lab.multiview.views import MetricStatus, ViewName, reason_status_pairs

__all__ = [
    "view_label_fa",
    "view_evidence_from_report",
    "MetricFinding",
    "ConflictRecord",
    "FusionReport",
    "PRE_VALIDATION_CONFIDENCE",
    "fuse",
]

#: The ceiling until the expert protocol validates the formulae. There is no
#: path to ``HIGH`` in this module, by design.
PRE_VALIDATION_CONFIDENCE = ConfidenceLevel.MODERATE

#: Old vocabulary -> mission vocabulary. The old statuses keep their meaning so
#: a reader of the three-view JSON is not told something new.
_STATUS_MAP = {
    MetricStatus.EVALUATED: AssessmentStatus.ASSESSED,
    MetricStatus.LOW_CONFIDENCE: AssessmentStatus.ASSESSED,
    MetricStatus.NOT_EVALUABLE: AssessmentStatus.NOT_EVALUABLE,
    MetricStatus.INSUFFICIENT_VISIBILITY: AssessmentStatus.INSUFFICIENT_EVIDENCE,
    MetricStatus.UNSUPPORTED_VIEW: AssessmentStatus.UNSUPPORTED_VIEW,
    MetricStatus.PROCESSING_FAILED: AssessmentStatus.NOT_EVALUABLE,
}

#: Reasons that mean "a point was not really seen" rather than "this picture is
#: unusable": the difference decides INSUFFICIENT_EVIDENCE vs NOT_EVALUABLE.
_INSUFFICIENT_PREFIXES = (
    "landmark_estimated_not_observed",
    "landmark_visibility_below_threshold",
    "landmark_missing",
)

_REASON_TO_STATUS = {code: _STATUS_MAP[status] for code, status in reason_status_pairs()}


def _status_for_reason(reason: Optional[str]) -> AssessmentStatus:
    """Map a blocked reason onto a mission status, conservatively.

    A picture that *was* provided but is the wrong view is not an absent view:
    ``UNSUPPORTED_VIEW`` is reserved for a capture that never arrived, so the
    report cannot tell the reader a view is missing when it was refused.
    """
    text = reason or ""
    if text.startswith("view_mismatch"):
        return AssessmentStatus.NOT_EVALUABLE
    for code, status in _REASON_TO_STATUS.items():
        if text.startswith(code):
            return status
    for prefix in _INSUFFICIENT_PREFIXES:
        if text.startswith(prefix):
            return AssessmentStatus.INSUFFICIENT_EVIDENCE
    return AssessmentStatus.NOT_EVALUABLE


def _why_fa(reason: Optional[str], status: AssessmentStatus) -> str:
    """A reader-facing sentence. Internal codes stay in ``reason``."""
    if status is AssessmentStatus.CONFLICTING_EVIDENCE:
        return (
            "دو نما برای این شاخص مقدار یکسانی نشان نمی‌دهند. برای پرهیز از ساختن نتیجهٔ ساختگی، "
            "هیچ عددی گزارش نمی‌شود و هیچ میانگینی هم گرفته نمی‌شود؛ هر دو مقدار در بخش شواهد آمده است."
        )
    if status is AssessmentStatus.UNSUPPORTED_VIEW:
        return "تصویر نمای لازم برای این شاخص در این تحلیل وجود ندارد."
    if reason:
        return message_for(reason)
    return "برای این شاخص شاهد کافی برای ارزیابی وجود ندارد."


@dataclass(frozen=True)
class ConflictRecord:
    """Two views disagreeing about the same construct. Never averaged."""

    metric_a: str
    metric_b: str
    view_a: str
    view_b: str
    value_a: float
    value_b: float
    delta: float
    threshold: float

    @property
    def note_fa(self) -> str:
        return (
            f"اختلاف {fa_number(self.delta)} درجه بین نمای {view_label_fa(self.view_a)} و نمای "
            f"{view_label_fa(self.view_b)} از حد مجاز {fa_number(self.threshold)} درجه بیشتر است؛ "
            "هیچ میانگینی گرفته نمی‌شود و هر دو مقدار در شواهد ثبت شده است."
        )

    def as_dict(self) -> dict:
        payload = to_jsonable(self)
        payload["note_fa"] = self.note_fa
        return payload


@dataclass(frozen=True)
class MetricFinding:
    """One metric's fused statement: status, optional number, and the evidence."""

    metric_id: str
    name_fa: str
    unit: str
    status: AssessmentStatus
    confidence: Optional[ConfidenceLevel] = None
    value: Optional[float] = None
    view: Optional[str] = None
    reason: Optional[str] = None
    why_not_evaluated_fa: Optional[str] = None
    geometry: tuple[MetricEvidence, ...] = ()
    vision: tuple[VisionObservation, ...] = ()
    conflicts: tuple[ConflictRecord, ...] = ()
    candidates: tuple[tuple[str, float], ...] = ()
    uncertainty: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    contract: Optional[MetricContract] = None

    def __post_init__(self) -> None:
        assessed = self.status is AssessmentStatus.ASSESSED
        if assessed:
            if self.value is None or self.confidence is None or self.view is None:
                raise ValueError(f"{self.metric_id}: ASSESSED needs a value, a confidence and a view")
            if self.why_not_evaluated_fa is not None:
                raise ValueError(f"{self.metric_id}: an assessed metric has nothing to explain")
        else:
            if self.value is not None:
                raise ValueError(f"{self.metric_id}: {self.status.value} may not carry a value")
            if not self.why_not_evaluated_fa:
                raise ValueError(f"{self.metric_id}: a non-assessed metric must say why")
        if self.candidates and self.status is not AssessmentStatus.CONFLICTING_EVIDENCE:
            raise ValueError(f"{self.metric_id}: candidate values belong to a conflict only")
        if self.confidence is not None and not isinstance(self.confidence, ConfidenceLevel):
            raise TypeError("confidence must be a ConfidenceLevel, never a number")

    @property
    def has_number(self) -> bool:
        return self.value is not None

    @property
    def source_views(self) -> tuple[str, ...]:
        """The view that supplied the number, if there is one."""
        return (self.view,) if self.view else ()

    @property
    def assessed(self) -> bool:
        """True only for a real assessment with a number behind it."""
        return self.status is AssessmentStatus.ASSESSED and self.value is not None

    @property
    def sources(self) -> tuple[EvidenceSource, ...]:
        found: list[EvidenceSource] = []
        for item in self.geometry:
            if item.source not in found:
                found.append(item.source)
        if self.vision and EvidenceSource.VISION_MODEL not in found:
            found.append(EvidenceSource.VISION_MODEL)
        return tuple(found)

    def as_dict(self) -> dict:
        payload = to_jsonable(self)
        payload["status_label_fa"] = self.status.label_fa
        payload["confidence_label_fa"] = self.confidence.label_fa if self.confidence else None
        payload["sources"] = [source.value for source in self.sources]
        payload["source_views"] = list(self.source_views)
        payload["conflicts"] = [record.as_dict() for record in self.conflicts]
        return payload


@dataclass(frozen=True)
class FusionReport:
    """All findings for one session, plus what the reader must be told."""

    findings: tuple[MetricFinding, ...] = ()
    views: tuple[str, ...] = ()
    vision_used: bool = False
    warnings: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    conflict_threshold: float = AGGREGATE_CONFLICT_THRESHOLD_DEG

    def finding(self, metric_id: str) -> MetricFinding:
        for item in self.findings:
            if item.metric_id == metric_id:
                return item
        raise KeyError(metric_id)

    def by_status(self, status: AssessmentStatus) -> tuple[MetricFinding, ...]:
        return tuple(item for item in self.findings if item.status is status)

    @property
    def assessed(self) -> tuple[MetricFinding, ...]:
        return self.by_status(AssessmentStatus.ASSESSED)

    @property
    def counts(self) -> dict[str, int]:
        counts = {status.value: 0 for status in AssessmentStatus}
        for item in self.findings:
            counts[item.status.value] += 1
        counts["total"] = len(self.findings)
        return counts

    @property
    def conflicts(self) -> tuple[ConflictRecord, ...]:
        found: list[ConflictRecord] = []
        for item in self.findings:
            for record in item.conflicts:
                if record not in found:
                    found.append(record)
        return tuple(found)

    def as_dict(self) -> dict:
        return {
            "views": list(self.views),
            "vision_used": self.vision_used,
            "counts": self.counts,
            "conflict_threshold": self.conflict_threshold,
            "warnings": list(self.warnings),
            "limitations": list(self.limitations),
            "findings": [item.as_dict() for item in self.findings],
        }


def view_evidence_from_report(report, *, session_id: str):  # noqa: ANN001 - ViewReport
    """Bridge a phase-1 ``ViewReport`` into the shared ``ViewEvidence`` contract.

    This is the only place the two vocabularies meet: the engine keeps producing
    its own report, and the fusion layer reads it through this adapter instead of
    reaching into fields it does not own.
    """
    from posture_ai.lab.contracts import OBSERVED_VISIBILITY_MIN
    from posture_ai.lab.evidence import (
        AssessmentStatus,
        ConfidenceLevel,
        FramingEvidence,
        GeometryEvidence,
        LandmarkEvidence,
        OcclusionEvidence,
        ViewEvidence,
    )
    from posture_ai.lab.geometry_engine import FRONT_VIEW_LANDMARKS
    from posture_ai.lab.multiview.views import CaptureState

    landmarks = report.pose.landmarks if getattr(report, "pose", None) is not None else None
    points = []
    for name in FRONT_VIEW_LANDMARKS:
        point = landmarks.get(name) if landmarks is not None else None
        points.append(
            LandmarkEvidence.missing_point(name)
            if point is None
            else LandmarkEvidence.from_landmark(point, observed_min=OBSERVED_VISIBILITY_MIN)
        )
    geometry = tuple(GeometryEvidence.from_measurement(item) for item in report.measurements)
    assessed = report.state is CaptureState.ACCEPTED and any(item.is_valid for item in geometry)
    return ViewEvidence(
        session_id=str(session_id),
        view=report.view.value,
        image_quality=report.quality,
        framing=FramingEvidence.from_reasons(tuple(getattr(report, "framing", ()))),
        landmarks=tuple(points),
        geometry=geometry,
        vision=getattr(report, "vision", None),
        occlusion=OcclusionEvidence.from_block(report.occlusion),
        status=AssessmentStatus.ASSESSED if assessed else AssessmentStatus.NOT_EVALUABLE,
        confidence=ConfidenceLevel.MODERATE if assessed else None,
        warnings=tuple(getattr(report, "warnings", ())),
        limitations=tuple(getattr(report, "limitations", ())),
    )


def _normalise(views: Sequence[object] | Mapping[object, object]) -> tuple[object, ...]:
    """Accept a sequence or a ``view -> evidence`` mapping, in a stable order."""
    if isinstance(views, Mapping):
        ordered = sorted(views.values(), key=lambda item: str(getattr(item, "view", "")))
        return tuple(ordered)
    return tuple(views)


def view_label_fa(view: str) -> str:
    """Short Persian name of a view, taken from the one place that names views.

    ``ViewName.label_fa`` says «نمای روبه‌رو»; inside a sentence about two views
    the word «نمای» is already there, so it is stripped here rather than retyped
    in a second table that could drift.
    """
    try:
        return ViewName(str(view)).label_fa.removeprefix("نمای ")
    except ValueError:
        return str(view)


def _view_label(evidence: object) -> str:
    view = getattr(evidence, "view", "")
    return str(getattr(view, "value", view))


def _vision_for(metric_id: str, views: Iterable[object]) -> tuple[VisionObservation, ...]:
    """Observations that explicitly declare this metric. Text is never parsed."""
    found: list[VisionObservation] = []
    for evidence in views:
        vision = getattr(evidence, "vision", None)
        if vision is None:
            continue
        for observation in vision.observations:
            if metric_id in observation.metric_ids:
                found.append(observation)
    return tuple(found)


def _geometry_for(metric_id: str, view_evidence: object) -> Optional[MetricEvidence]:
    for item in getattr(view_evidence, "geometry", ()):  # GeometryEvidence entries
        if item.measurement_id != metric_id:
            continue
        return MetricEvidence.from_geometry(item, view=_view_label(view_evidence))
    return None


def _confidence_for(observations: Sequence[VisionObservation]) -> tuple[ConfidenceLevel, tuple[str, ...], tuple[str, ...]]:
    """Vision may lower confidence; it may never raise it above the ceiling."""
    problems: list[str] = []
    uncertainties: list[str] = []
    for observation in observations:
        if observation.severity is VisionSeverity.MARKED:
            problems.append(
                "در تصویر نشانه‌ای دیده شده که با نتیجهٔ عددی این شاخص هم‌راستا نیست؛ "
                "سطح اطمینان کاهش یافت و هر دو شاهد در گزارش ثبت شده‌اند."
            )
        elif observation.severity is VisionSeverity.MINOR:
            uncertainties.append("مشاهدهٔ تصویری، نشانه‌ای خفیف گزارش کرده است.")
    confidence = ConfidenceLevel.LOW if problems else PRE_VALIDATION_CONFIDENCE
    return confidence, tuple(problems), tuple(uncertainties)


def _blocked_finding(
    contract: MetricContract,
    status: AssessmentStatus,
    *,
    reason: Optional[str],
    geometry: tuple[MetricEvidence, ...] = (),
    vision: tuple[VisionObservation, ...] = (),
    warnings: tuple[str, ...] = (),
    why_fa: Optional[str] = None,
) -> MetricFinding:
    return MetricFinding(
        metric_id=contract.metric_id,
        name_fa=contract.name_fa,
        unit=contract.unit,
        status=status,
        reason=reason,
        why_not_evaluated_fa=why_fa or _why_fa(reason, status),
        geometry=geometry,
        vision=vision,
        warnings=warnings,
        limitations=(),
        contract=contract,
    )


def fuse(
    views: Sequence[object] | Mapping[object, object],
    *,
    contracts: Sequence[MetricContract] | None = None,
    conflict_threshold: float = AGGREGATE_CONFLICT_THRESHOLD_DEG,
) -> FusionReport:
    """Fuse per-view evidence into one finding per metric.

    ``views`` holds ``lab.evidence.ViewEvidence`` objects (or anything with the
    same attributes: ``view``, ``geometry``, ``vision``, ``status``).
    """
    ordered = _normalise(views)
    by_view = {_view_label(evidence): evidence for evidence in ordered}
    catalogue = tuple(contracts) if contracts is not None else metric_contracts()

    findings: list[MetricFinding] = []
    warnings: list[str] = []

    for contract in catalogue:
        observations = _vision_for(contract.metric_id, ordered)

        if not contract.evaluable:
            findings.append(
                _blocked_finding(
                    contract,
                    AssessmentStatus.NOT_EVALUABLE,
                    reason="permanently_not_evaluable",
                    vision=observations,
                    why_fa=contract.not_evaluable_reason or _why_fa(None, AssessmentStatus.NOT_EVALUABLE),
                )
            )
            continue

        if not contract.suitable_views:
            findings.append(
                _blocked_finding(contract, AssessmentStatus.UNSUPPORTED_VIEW, reason="no_suitable_view")
            )
            continue

        view_name = contract.suitable_views[0]
        view_evidence = by_view.get(view_name)
        if view_evidence is None:
            # A missing capture is a missing view, not a gap in the evidence:
            # no amount of observation in the other views supplies this number.
            findings.append(
                _blocked_finding(
                    contract,
                    AssessmentStatus.UNSUPPORTED_VIEW,
                    reason="view_not_provided",
                    vision=observations,
                )
            )
            continue

        geometry_item = _geometry_for(contract.metric_id, view_evidence)
        vision_view_status = getattr(view_evidence, "status", None)

        if geometry_item is None:
            reason = "metric_not_reported_by_view"
            status = AssessmentStatus.NOT_EVALUABLE
            if vision_view_status is AssessmentStatus.ASSESSED:
                status = AssessmentStatus.INSUFFICIENT_EVIDENCE
            findings.append(
                _blocked_finding(
                    contract,
                    status,
                    reason=reason,
                    vision=observations,
                    warnings=(f"شاخص {contract.metric_id} در خروجی این نما نیامده است.",)
                    if vision_view_status is AssessmentStatus.ASSESSED
                    else (),
                )
            )
            continue

        if geometry_item.status is not AssessmentStatus.ASSESSED:
            status = _status_for_reason(geometry_item.reason)
            if status is AssessmentStatus.ASSESSED:  # defensive: a blocked item is never a result
                status = AssessmentStatus.NOT_EVALUABLE
            # An observation cannot rescue a blocked number: it stays a note in
            # ``vision`` and is never promoted to a measurement.
            findings.append(
                _blocked_finding(
                    contract,
                    status,
                    reason=geometry_item.reason or "unspecified_block",
                    geometry=(geometry_item,),
                    vision=observations,
                )
            )
            continue

        confidence, vision_warnings, uncertainties = _confidence_for(observations)
        findings.append(
            MetricFinding(
                metric_id=contract.metric_id,
                name_fa=contract.name_fa,
                unit=contract.unit,
                status=AssessmentStatus.ASSESSED,
                confidence=confidence,
                value=float(geometry_item.value),  # type: ignore[arg-type]
                view=view_name,
                geometry=(geometry_item,),
                vision=observations,
                uncertainty=uncertainties,
                warnings=vision_warnings,
                limitations=tuple(geometry_item.limitations),
                contract=contract,
            )
        )

    # Cross-view agreement: the same construct seen twice. A disagreement above
    # the documented threshold removes both results and keeps both candidates.
    index = {finding.metric_id: position for position, finding in enumerate(findings)}
    replaced: dict[int, MetricFinding] = {}
    for metric_a, metric_b in CROSS_VIEW_PAIRS:
        first = findings[index[metric_a]]
        second = findings[index[metric_b]]
        if not (first.has_number and second.has_number):
            continue
        delta = abs(abs(float(first.value)) - abs(float(second.value)))
        if delta <= conflict_threshold:
            continue
        record = ConflictRecord(
            metric_a=metric_a,
            metric_b=metric_b,
            view_a=str(first.view),
            view_b=str(second.view),
            value_a=float(first.value),  # type: ignore[arg-type]
            value_b=float(second.value),  # type: ignore[arg-type]
            delta=float(delta),
            threshold=float(conflict_threshold),
        )
        for finding, other in ((first, second), (second, first)):
            replaced[index[finding.metric_id]] = MetricFinding(
                metric_id=finding.metric_id,
                name_fa=finding.name_fa,
                unit=finding.unit,
                status=AssessmentStatus.CONFLICTING_EVIDENCE,
                reason="cross_view_conflict",
                why_not_evaluated_fa=_why_fa(None, AssessmentStatus.CONFLICTING_EVIDENCE),
                geometry=finding.geometry,
                vision=finding.vision,
                conflicts=(record,),
                candidates=((str(finding.view), float(finding.value)), (str(other.view), float(other.value))),
                uncertainty=finding.uncertainty,
                warnings=finding.warnings + ("شواهد این شاخص با نمای دیگر هم‌خوان نیست.",),
                limitations=finding.limitations,
                contract=finding.contract,
            )

    final = tuple(replaced.get(position, finding) for position, finding in enumerate(findings))

    matched = any(finding.vision for finding in final)
    unmatched = [
        observation
        for evidence in ordered
        for observation in (getattr(getattr(evidence, "vision", None), "observations", ()) or ())
        if not any(finding.vision and observation in finding.vision for finding in final)
    ]
    if unmatched:
        warnings.append("بخشی از مشاهدات تصویری به هیچ شاخصی نسبت داده نشد و در نتیجه استفاده نشد.")
    if any(getattr(getattr(evidence, "vision", None), "status", None) == "unavailable" for evidence in ordered):
        warnings.append("مدل بینایی در دسترس نبود؛ تحلیل هندسی ادامه یافت و گزارش ادعا نمی‌کند بینایی اجرا شده است.")

    limitations = (
        "هیچ سطح اطمینانی بالاتر از «متوسط» داده نمی‌شود: فرمول‌های هندسی نقطهٔ شروع مهندسی‌اند "
        "و تا اجرای پروتکل کارشناس، اعتبارسنجی نشده‌اند.",
        "هم‌راستایی سه نما به معنای درستی نتیجه نیست؛ شاهد هم‌جهت، حقیقت را اثبات نمی‌کند.",
    )

    return FusionReport(
        findings=final,
        views=tuple(_view_label(evidence) for evidence in ordered),
        vision_used=matched,
        warnings=tuple(dict.fromkeys(warnings)),
        limitations=limitations,
        conflict_threshold=float(conflict_threshold),
    )
