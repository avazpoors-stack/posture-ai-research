"""Multi-view assessment layer (phase 1: contracts and catalogue).

Import surface stays small on purpose. The aggregator and the per-view engine
arrive in later phases; today this package only names things:

    from posture_ai.lab.multiview import ViewName, CaptureState, MetricStatus, CATALOG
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
from .engine import analyze_view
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
    "MESSAGE_FA",
    "analyze_view",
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
