"""Adapters from lab JSON reports to the coach's posture snapshot.

The coach package does not import the lab. It reads a plain JSON object with
either shape:

* single-image lab report: ``measurements`` with ``valid`` / ``not_assessable``;
* multi-view report: ``metrics`` with ``evaluated`` and other metric states.

Only the metrics the coach has display bands for (F01, F02, F03, L01, L02) are
carried over. Everything else is ignored rather than reinterpreted.
"""
from __future__ import annotations

from typing import Any

from posture_ai.lab.program.contracts import (
    CoachInputError,
    MeasurementStatus,
    PostureMeasurement,
    PostureSnapshot,
)
from posture_ai.lab.program.policy import POSTURE_METRIC_IDS, POSTURE_METRIC_UNIT

_NOT_PERSIAN_RANGE = ("\u0600", "\u06ff")

_GENERIC_REASON_FA = "این شاخص در گزارش بالادست ارزیابی نشد."


def _is_persian(text: str) -> bool:
    return any(_NOT_PERSIAN_RANGE[0] <= char <= _NOT_PERSIAN_RANGE[1] for char in text)


def _reason_fa(raw_reason: Any) -> str:
    text = str(raw_reason or "").strip()
    if text and _is_persian(text):
        return text
    return _GENERIC_REASON_FA


def _from_single_image(report: dict[str, Any]) -> tuple[PostureMeasurement, ...]:
    items: list[PostureMeasurement] = []
    for raw in report.get("measurements", []):
        metric_id = str(raw.get("id") or raw.get("measurement_id") or "")
        if metric_id not in POSTURE_METRIC_IDS:
            continue
        state = raw.get("status")
        if state == MeasurementStatus.VALID.value:
            if raw.get("value") is None:
                raise CoachInputError(f"valid measurement {metric_id} has no value")
            items.append(
                PostureMeasurement(
                    measurement_id=metric_id,
                    status=MeasurementStatus.VALID,
                    value=raw.get("value"),
                    unit=str(raw.get("unit") or POSTURE_METRIC_UNIT[metric_id]),
                    name_fa=str(raw.get("name_fa") or ""),
                )
            )
        elif state == MeasurementStatus.NOT_ASSESSABLE.value:
            if raw.get("value") is not None:
                raise CoachInputError(
                    f"not_assessable measurement {metric_id} carries a number; refusing to use it"
                )
            items.append(
                PostureMeasurement(
                    measurement_id=metric_id,
                    status=MeasurementStatus.NOT_ASSESSABLE,
                    unit=str(raw.get("unit") or POSTURE_METRIC_UNIT[metric_id]),
                    name_fa=str(raw.get("name_fa") or ""),
                    reason=_reason_fa(raw.get("reason_label_fa") or raw.get("reason")),
                )
            )
        else:
            raise CoachInputError(f"unknown measurement status for {metric_id}")
    return tuple(items)


#: A number is usable under either vocabulary: the multi-view report says
#: ``evaluated``, the dossier says ``valid``. Anything else stays unassessed.
_VALID_STATES = ("evaluated", "valid")


def _from_multiview(report: dict[str, Any]) -> tuple[PostureMeasurement, ...]:
    items: list[PostureMeasurement] = []
    for raw in report.get("metrics", []):
        metric_id = str(raw.get("metric_id") or raw.get("id") or "")
        if metric_id not in POSTURE_METRIC_IDS:
            continue
        state = raw.get("status")
        if state in _VALID_STATES and raw.get("value") is not None:
            items.append(
                PostureMeasurement(
                    measurement_id=metric_id,
                    status=MeasurementStatus.VALID,
                    value=raw.get("value"),
                    unit=str(raw.get("unit") or POSTURE_METRIC_UNIT[metric_id]),
                    name_fa=str(raw.get("name_fa") or ""),
                )
            )
        else:
            items.append(
                PostureMeasurement(
                    measurement_id=metric_id,
                    status=MeasurementStatus.NOT_ASSESSABLE,
                    unit=str(raw.get("unit") or POSTURE_METRIC_UNIT[metric_id]),
                    name_fa=str(raw.get("name_fa") or ""),
                    reason=_reason_fa(raw.get("reason_fa") or raw.get("reason")),
                )
            )
    return tuple(items)


def snapshot_from_lab_report(
    report: dict[str, Any],
    *,
    source: str = "posture_ai.lab",
) -> PostureSnapshot:
    """Convert a lab report dict into a snapshot, preserving missing values."""
    if not isinstance(report, dict):
        raise CoachInputError("lab report must be a JSON object")

    if isinstance(report.get("measurements"), list):
        measurements = _from_single_image(report)
        default_view = "front"
        quality = report.get("quality") or {}
        quality_status = str(quality.get("status") or "unknown")
        captured_at = str(report.get("generated_at") or "")
    elif isinstance(report.get("metrics"), list):
        measurements = _from_multiview(report)
        default_view = "front+side+back"
        quality_status = "per_view"
        captured_at = str(report.get("generated_at") or "")
    else:
        raise CoachInputError("lab report has neither 'measurements' nor 'metrics'")

    if not measurements:
        raise CoachInputError("lab report has no posture metric the coach supports")

    return PostureSnapshot(
        measurements=measurements,
        source=source,
        view=default_view,
        quality_status=quality_status,
        captured_at=captured_at,
    )
