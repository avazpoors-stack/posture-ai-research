"""Multi-view aggregation: keep every honest result, average nothing.

The three captures are combined under six rules:

1. a metric belongs to the view named in the catalogue; if that view is missing
   the metric is ``UNSUPPORTED_VIEW`` — never borrowed from another view;
2. two views measuring the same construct are reported side by side; they are
   **never averaged**, and a disagreement beyond a stated threshold is recorded
   as a ``Conflict``;
3. a failed view blocks only its own metrics;
4. valid results of the other views survive a failure;
5. three pictures never upgrade a metric the camera cannot measure (K01–K06);
6. every metric keeps its source views, reason and limitations.

Nothing here computes geometry: it only routes, classifies and explains.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Iterable, Mapping, Optional

from .catalog import CATALOG, MetricSpec
from .views import CaptureState, MetricStatus, ViewName, ViewReport, metric_status_for

__all__ = [
    "AggregatedMetric",
    "Conflict",
    "MultiViewReport",
    "AGGREGATE_CONFLICT_THRESHOLD_DEG",
    "CROSS_VIEW_PAIRS",
    "STATE_LABEL_FA",
    "aggregate",
    "build_summary_fa",
]

#: Same construct seen from two views. Magnitudes are compared, because the back
#: view mirrors the sign by design (see geometry_engine.BACK_MIRROR_LIMITATION).
CROSS_VIEW_PAIRS: tuple[tuple[str, str], ...] = (("F01", "B01"), ("F02", "B02"))

#: Disagreement above this many degrees is reported, not averaged away.
AGGREGATE_CONFLICT_THRESHOLD_DEG = 5.0

#: Metrics that no still image can measure; three photos do not change that.
PERMANENTLY_NOT_EVALUABLE = ("K01", "K02", "K03", "K04", "K05", "K06")

_PERSIAN_DIGITS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")


def _fa(number: int) -> str:
    """Counts are shown to a Persian reader in Persian digits."""
    return str(number).translate(_PERSIAN_DIGITS)


def _join_fa(parts: list[str]) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return "، ".join(parts[:-1]) + " و " + parts[-1]


_VIEW_LABEL = {
    ViewName.FRONT: "نمای جلو",
    ViewName.SIDE: "نمای جانبی",
    ViewName.BACK: "نمای پشت",
}


@dataclass(frozen=True)
class AggregatedMetric:
    """One row of the final report, with its provenance intact."""

    metric_id: str
    name_fa: str
    unit: str
    status: MetricStatus
    value: Optional[float] = None
    reason: Optional[str] = None
    source_views: tuple[ViewName, ...] = ()
    required_view: Optional[ViewName] = None
    limitations: tuple[str, ...] = ()
    registry_status: str = "not_registered_display_only"

    @property
    def evaluated(self) -> bool:
        return self.status is MetricStatus.EVALUATED and self.value is not None

    def as_dict(self) -> dict:
        return {
            "metric_id": self.metric_id,
            "name_fa": self.name_fa,
            "unit": self.unit,
            "status": self.status.value,
            "value": self.value,
            "reason": self.reason,
            "source_views": [view.value for view in self.source_views],
            "required_view": self.required_view.value if self.required_view else None,
            "limitations": list(self.limitations),
            "registry_status": self.registry_status,
        }


@dataclass(frozen=True)
class Conflict:
    """Two views disagree about the same construct. Both values stay."""

    metric_a: str
    metric_b: str
    value_a: float
    value_b: float
    delta: float
    threshold: float

    @property
    def note_fa(self) -> str:
        return (
            f"{self.metric_a} و {self.metric_b} در دو نما با هم اختلاف دارند "
            f"(اختلاف {abs(self.delta):.2f} درجه، آستانه {self.threshold:.1f}). "
            "هیچ عددی میانگین گرفته نشد؛ هر دو مقدار جدا گزارش می‌شوند."
        )

    def as_dict(self) -> dict:
        return {
            "metrics": [self.metric_a, self.metric_b],
            "values": [self.value_a, self.value_b],
            "delta": round(self.delta, 3),
            "threshold": self.threshold,
            "note_fa": self.note_fa,
        }


@dataclass(frozen=True)
class MultiViewReport:
    """Everything the three captures produced, plus the summary card."""

    views: Mapping[ViewName, ViewReport]
    metrics: tuple[AggregatedMetric, ...]
    conflicts: tuple[Conflict, ...] = ()
    summary_fa: str = ""
    coverage: dict[str, int] = field(default_factory=dict)
    limitations: tuple[str, ...] = ()

    @property
    def evaluated_metrics(self) -> tuple[AggregatedMetric, ...]:
        return tuple(item for item in self.metrics if item.evaluated)

    @property
    def blocked_metrics(self) -> tuple[AggregatedMetric, ...]:
        return tuple(item for item in self.metrics if not item.evaluated)

    def metric(self, metric_id: str) -> AggregatedMetric:
        for item in self.metrics:
            if item.metric_id == metric_id:
                return item
        raise KeyError(metric_id)

    def view(self, view: ViewName) -> Optional[ViewReport]:
        return self.views.get(view)

    def as_dict(self) -> dict:
        return {
            "summary_fa": self.summary_fa,
            "coverage": dict(self.coverage),
            "views": {
                view.value: {
                    "state": report.state.value,
                    "state_label_fa": report.state.label_fa,
                    "messages_fa": list(report.messages_fa),
                    "evaluated": list(report.evaluated_ids),
                }
                for view, report in self.views.items()
            },
            "metrics": [item.as_dict() for item in self.metrics],
            "conflicts": [item.as_dict() for item in self.conflicts],
            "limitations": list(self.limitations),
        }


def _specs() -> dict[str, MetricSpec]:
    return {spec.metric_id: spec for spec in CATALOG}


def _metric_from_view(spec: MetricSpec, report: ViewReport):
    measurement = report.metrics_by_id.get(spec.metric_id)
    if measurement is None:
        return None, MetricStatus.PROCESSING_FAILED, "metric_missing_from_view"

    state = report.state
    if state is CaptureState.ACCEPTED:
        return measurement, metric_status_for(measurement), measurement.reason
    if state is CaptureState.PROCESSING_FAILED:
        return None, MetricStatus.PROCESSING_FAILED, "view_state_processing_failed"
    if state is CaptureState.NEEDS_RETAKE:
        # The capture exists; it was refused (bad frame, wrong view, blur). Saying
        # "the view is missing" would be false, so it is reported as not evaluated
        # and the reason points at the retake, not at a missing upload.
        return None, MetricStatus.NOT_EVALUABLE, "view_state_needs_retake"
    return None, MetricStatus.NOT_EVALUABLE, f"view_state_{state.value.lower()}"


def aggregate(
    views: Mapping[ViewName, ViewReport],
    *,
    conflict_threshold: float = AGGREGATE_CONFLICT_THRESHOLD_DEG,
) -> MultiViewReport:
    """Combine independent view reports without inventing or averaging values."""
    metrics: list[AggregatedMetric] = []

    for spec in CATALOG:
        if spec.optional:  # S03 and friends: computed on request, never merged here
            continue
        if not spec.evaluable:  # K01–K06: fixed, independent of the captures
            metrics.append(
                AggregatedMetric(
                    metric_id=spec.metric_id,
                    name_fa=spec.name_fa,
                    unit=spec.unit,
                    status=MetricStatus.NOT_EVALUABLE,
                    reason=spec.not_evaluable_reason,
                    limitations=spec.limitations,
                    registry_status=spec.registry_status,
                )
            )
            continue

        report = views.get(spec.view) if spec.view is not None else None
        if report is None:
            metrics.append(
                AggregatedMetric(
                    metric_id=spec.metric_id,
                    name_fa=spec.name_fa,
                    unit=spec.unit,
                    status=MetricStatus.UNSUPPORTED_VIEW,
                    reason="view_not_provided",
                    required_view=spec.view,
                    limitations=spec.limitations,
                    registry_status=spec.registry_status,
                )
            )
            continue

        measurement, status, reason = _metric_from_view(spec, report)
        metrics.append(
            AggregatedMetric(
                metric_id=spec.metric_id,
                name_fa=spec.name_fa,
                unit=spec.unit,
                status=status,
                value=float(measurement.value) if status is MetricStatus.EVALUATED and measurement else None,
                reason=reason,
                source_views=(spec.view,),
                required_view=spec.view,
                limitations=spec.limitations,
                registry_status=spec.registry_status,
            )
        )

    by_id = {item.metric_id: item for item in metrics}
    conflicts: list[Conflict] = []
    for metric_a, metric_b in CROSS_VIEW_PAIRS:
        first, second = by_id[metric_a], by_id[metric_b]
        if not (first.evaluated and second.evaluated):
            continue
        delta = abs(first.value) - abs(second.value)
        if abs(delta) > conflict_threshold:
            conflicts.append(
                Conflict(
                    metric_a=metric_a,
                    metric_b=metric_b,
                    value_a=float(first.value),
                    value_b=float(second.value),
                    delta=float(delta),
                    threshold=conflict_threshold,
                )
            )

    coverage = {
        "evaluated": sum(1 for item in metrics if item.evaluated),
        "not_evaluated": sum(1 for item in metrics if not item.evaluated),
        "total": len(metrics),
    }
    for status in MetricStatus:
        if status is MetricStatus.EVALUATED:
            continue
        coverage[status.value.lower()] = sum(1 for item in metrics if item.status is status)

    limitations = _collect_limitations(views, metrics)
    summary = build_summary_fa(views, metrics, conflicts, coverage)
    return MultiViewReport(
        views=dict(views),
        metrics=tuple(metrics),
        conflicts=tuple(conflicts),
        summary_fa=summary,
        coverage=coverage,
        limitations=limitations,
    )


STATE_LABEL_FA = {
    CaptureState.NOT_UPLOADED: "بارگذاری نشده",
    CaptureState.UPLOADED: "در انتظار بررسی",
    CaptureState.QUALITY_CHECKING: "در حال بررسی",
    CaptureState.ACCEPTED: "مناسب",
    CaptureState.NEEDS_RETAKE: "نیازمند اصلاح",
    CaptureState.PROCESSING_FAILED: "نامناسب",
}


def _collect_limitations(
    views: Mapping[ViewName, ViewReport], metrics: Iterable[AggregatedMetric]
) -> tuple[str, ...]:
    texts: list[str] = []
    for view, report in views.items():
        for note in report.limitations:
            if note not in texts:
                texts.append(note)
    texts.append(
        "شاخص‌های کیفوز، لوردوز، اسکولیوز، چرخش لگن، اختلاف طول پا و انحنای ستون فقرات "
        "از تصویر دوبعدی ارزیابی نمی‌شوند؛ وجود سه تصویر این محدودیت را برطرف نمی‌کند."
    )
    return tuple(texts)


def build_summary_fa(
    views: Mapping[ViewName, ViewReport],
    metrics: Iterable[AggregatedMetric],
    conflicts: Iterable[Conflict],
    coverage: Mapping[str, int],
) -> str:
    """A short Persian paragraph built only from what actually happened."""
    metrics = tuple(metrics)
    conflicts = tuple(conflicts)
    if not views:
        return "هیچ تصویری برای ارزیابی دریافت نشد؛ گزارشی از وضعیت بدن تولید نشد."

    accepted = [view for view, report in views.items() if report.state is CaptureState.ACCEPTED]
    failed = [
        view
        for view, report in views.items()
        if report.state in (CaptureState.NEEDS_RETAKE, CaptureState.PROCESSING_FAILED)
    ]
    missing = [view for view in ViewName if view not in views]

    parts: list[str] = []
    if accepted:
        parts.append(
            "تصاویر " + _join_fa([_VIEW_LABEL[view] for view in accepted])
            + " قابل پردازش بودند و شاخص‌های خودشان محاسبه شد."
        )
    for view in failed:
        state = views[view].state
        if state is CaptureState.NEEDS_RETAKE:
            parts.append(
                _VIEW_LABEL[view] + " نیازمند اصلاح است؛ شاخص‌های وابسته به آن ارزیابی نشد."
            )
        else:
            parts.append(
                _VIEW_LABEL[view] + " پردازش نشد؛ شاخص‌های وابسته به آن ارزیابی نشد."
            )
    if missing:
        parts.append("تصویری برای " + _join_fa([_VIEW_LABEL[view] for view in missing]) + " دریافت نشد.")

    if not accepted:
        parts.append("هیچ شاخصی ارزیابی نشد و هیچ عددی تولید نشد.")

    parts.append(
        f"{_fa(coverage.get('evaluated', 0))} شاخص ارزیابی شد و "
        f"{_fa(coverage.get('not_evaluated', 0))} شاخص ارزیابی نشد."
    )
    if conflicts:
        parts.append(
            f"{_fa(len(conflicts))} تعارض بین دو نما ثبت شد؛ هیچ مقداری میانگین گرفته نشد."
        )
    parts.append(
        "این گزارش توصیفی-هندسی است و ابزار تشخیص پزشکی نیست."
    )
    return " ".join(parts)
