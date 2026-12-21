"""The feature contract a trainable posture model is allowed to see.

A model never sees a photo here. It sees the same geometric proxies the lab
already computes (``F01``–``L02``) plus one explicit count of how many of them
were missing. That keeps the input auditable: if a number cannot be traced back
to the geometry engine, it cannot enter a training set.

``missing_count`` exists because "not assessable" is information. A sample with
three missing proxies is not the same as a sample whose three proxies happened to
be zero, and the model is told the difference instead of being fed a silent zero.
"""

from __future__ import annotations

import statistics
from typing import Iterable, Mapping, Optional, Sequence

FEATURE_SCHEMA = "geometric-proxies-v1"
FEATURE_IDS: tuple[str, ...] = ("F01", "F02", "F03", "L01", "L02")
MISSING_COUNT = "missing_count"
COLUMNS: tuple[str, ...] = FEATURE_IDS + (MISSING_COUNT,)


def medians(samples: Iterable[Mapping[str, float]]) -> dict[str, float]:
    """Median of each proxy over the training fold; the only imputation source."""
    result: dict[str, float] = {}
    for column in FEATURE_IDS:
        values = [float(item[column]) for item in samples if column in item]
        result[column] = statistics.median(values) if values else 0.0
    return result


def vectorise(features: Mapping[str, float], fill: Mapping[str, float]) -> tuple[list[float], int]:
    """One row of numbers plus the count of values that had to be imputed."""
    row: list[float] = []
    missing = 0
    for column in FEATURE_IDS:
        value: Optional[float] = features.get(column)
        if value is None:
            row.append(float(fill.get(column, 0.0)))
            missing += 1
        else:
            row.append(float(value))
    row.append(float(missing))
    return row, missing


def matrix(samples: Sequence[Mapping[str, float]], fill: Mapping[str, float]) -> list[list[float]]:
    return [vectorise(item, fill)[0] for item in samples]


def unknown_keys(features: Mapping[str, float]) -> tuple[str, ...]:
    """Keys a sample carries that the schema does not know — a contract violation."""
    return tuple(sorted(key for key in features if key not in FEATURE_IDS))
