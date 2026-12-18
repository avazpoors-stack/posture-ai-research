"""Multi-view assessment layer: vocabulary, catalogue, engine, sessions, aggregator, report.

    from posture_ai.lab.multiview import analyze_view, aggregate, ViewName

``analyze_view`` handles one capture; ``aggregate`` combines the three results
without averaging, and every metric keeps the view it came from.
"""
from __future__ import annotations

from .catalog import (
    CATALOG,
    KNOWN_LANDMARKS,
    MetricSpec,
    get_metric,
    metric_ids,
    metrics_for_view,
    validate_catalog,
)
from .aggregator import (
    AGGREGATE_CONFLICT_THRESHOLD_DEG,
    CROSS_VIEW_PAIRS,
    STATE_LABEL_FA,
    AggregatedMetric,
    Conflict,
    MultiViewReport,
    aggregate,
)
from .engine import analyze_view
from .fusion import fuse, view_evidence_from_report
from .report import build_unified_report, render_unified_html_fa
from .session import MultiViewSession, MultiViewSessionStore, SessionNotFound
from .messages import MESSAGE_FA, message_for, messages_for
from .views import (
    TERMINAL_CAPTURE_STATES,
    CaptureState,
    MetricStatus,
    ViewName,
    ViewReport,
    metric_status_for,
)

__all__ = [
    "AGGREGATE_CONFLICT_THRESHOLD_DEG",
    "CROSS_VIEW_PAIRS",
    "AggregatedMetric",
    "Conflict",
    "MultiViewReport",
    "STATE_LABEL_FA",
    "aggregate",
    "MultiViewSession",
    "MultiViewSessionStore",
    "SessionNotFound",
    "build_unified_report",
    "render_unified_html_fa",
    "MESSAGE_FA",
    "analyze_view",
    "fuse",
    "view_evidence_from_report",
    "message_for",
    "messages_for",
    "CATALOG",
    "KNOWN_LANDMARKS",
    "TERMINAL_CAPTURE_STATES",
    "CaptureState",
    "MetricSpec",
    "MetricStatus",
    "ViewName",
    "ViewReport",
    "get_metric",
    "metric_ids",
    "metric_status_for",
    "metrics_for_view",
    "validate_catalog",
]
