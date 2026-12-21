"""Repeatability and agreement statistics for the measurement proxies.

Two questions, two answers, no thresholds:

- **Repeatability.** Two photos of the same person in the same session should give
  nearly the same value. ``icc21`` answers "how much of the variation is between
  people rather than within one person", and ``sem`` answers "how much would a
  second photo of the same person move the number".
- **Agreement.** Compared with a reference (landmarks placed by hand), the proxy
  has a bias and a spread. ``agreement`` reports both, plus the Bland–Altman
  limits of agreement, which is the only honest way to say "these two methods
  differ by this much".

The verdict is deliberately boring. Under 30 paired observations the answer is
``insufficient_n`` and nothing else: a number computed from nine pairs is a
description of nine pairs, not a property of the measurement. Even above the
floor the verdict is ``descriptive_only`` — these functions never decide that a
metric may be enabled, and no threshold in this project comes from anywhere but a
published protocol.
"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass

MIN_PAIRS = 30
"""Below this many paired observations the report says only ``insufficient_n``."""

VERDICT_INSUFFICIENT = "insufficient_n"
VERDICT_DESCRIPTIVE = "descriptive_only"

_BOOTSTRAP_RESAMPLES = 2000
_BOOTSTRAP_SEED = 20260101


@dataclass(frozen=True)
class Repeatability:
    """How stable one metric is when the same person is photographed twice."""

    n: int
    icc: float
    icc_low: float
    icc_high: float
    sem: float
    mdc95: float
    verdict: str

    @property
    def ci_width(self) -> float:
        return self.icc_high - self.icc_low

    def as_dict(self) -> dict[str, float | int | str]:
        return {
            "n": self.n,
            "icc_2_1": round(self.icc, 4),
            "icc_ci_low": round(self.icc_low, 4),
            "icc_ci_high": round(self.icc_high, 4),
            "sem": round(self.sem, 4),
            "mdc95": round(self.mdc95, 4),
            "verdict": self.verdict,
        }


@dataclass(frozen=True)
class Agreement:
    """How far a proxy sits from its reference, in the metric's own unit."""

    n: int
    bias: float
    bias_low: float
    bias_high: float
    sd_diff: float
    loa_low: float
    loa_high: float
    mae: float
    rmse: float
    verdict: str

    def as_dict(self) -> dict[str, float | int | str]:
        return {
            "n": self.n,
            "bias": round(self.bias, 4),
            "bias_ci_low": round(self.bias_low, 4),
            "bias_ci_high": round(self.bias_high, 4),
            "sd_diff": round(self.sd_diff, 4),
            "loa_low": round(self.loa_low, 4),
            "loa_high": round(self.loa_high, 4),
            "mae": round(self.mae, 4),
            "rmse": round(self.rmse, 4),
            "verdict": self.verdict,
        }


def verdict_for(n: int) -> str:
    """The only two verdicts this project allows a statistics run to produce."""
    return VERDICT_INSUFFICIENT if n < MIN_PAIRS else VERDICT_DESCRIPTIVE


def _anova_msr_mse(rows: list[tuple[float, ...]]) -> tuple[float, float, float]:
    """Between-subject and residual mean squares for a two-way layout."""
    n = len(rows)
    k = len(rows[0])
    grand = sum(value for row in rows for value in row) / (n * k)
    row_means = [sum(row) / k for row in rows]
    col_means = [sum(row[j] for row in rows) / n for j in range(k)]
    ss_rows = k * sum((mean - grand) ** 2 for mean in row_means)
    ss_cols = n * sum((mean - grand) ** 2 for mean in col_means)
    ss_error = sum(
        (rows[i][j] - row_means[i] - col_means[j] + grand) ** 2 for i in range(n) for j in range(k)
    )
    ms_rows = ss_rows / (n - 1)
    ms_cols = ss_cols / (k - 1)
    ms_error = ss_error / ((n - 1) * (k - 1))
    return ms_rows, ms_cols, ms_error


def _icc_from_squares(ms_rows: float, ms_cols: float, ms_error: float, n: int, k: int) -> float:
    denominator = ms_rows + (k - 1) * ms_error + k * (ms_cols - ms_error) / n
    if denominator <= 0:  # every value identical: no variance to apportion
        return 0.0
    return (ms_rows - ms_error) / denominator


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return float("nan")
    position = fraction * (len(ordered) - 1)
    low = int(math.floor(position))
    high = min(low + 1, len(ordered) - 1)
    weight = position - low
    return ordered[low] * (1 - weight) + ordered[high] * weight


def icc21(rows: list[tuple[float, ...]], *, resamples: int = _BOOTSTRAP_RESAMPLES) -> Repeatability:
    """ICC(2,1) with a bootstrap interval, plus SEM and MDC95.

    ``rows`` is one tuple per person holding that person's repeats in the same
    order. Two repeats is the normal case; any k>=2 works.
    """
    if len(rows) < 3:
        raise ValueError("icc21 needs at least three paired observations")
    k = len(rows[0])
    if any(len(row) != k for row in rows):
        raise ValueError("every row must hold the same number of repeats")
    if k < 2:
        raise ValueError("icc21 needs at least two repeats per person")

    ms_rows, ms_cols, ms_error = _anova_msr_mse([tuple(float(v) for v in row) for row in rows])
    icc = _icc_from_squares(ms_rows, ms_cols, ms_error, len(rows), k)
    sem = math.sqrt(max(ms_error, 0.0))
    mdc95 = 1.96 * math.sqrt(2) * sem

    rng = random.Random(_BOOTSTRAP_SEED)
    samples: list[float] = []
    for _ in range(resamples):
        draw = [rows[rng.randrange(len(rows))] for _ in range(len(rows))]
        try:
            sr, sc, se = _anova_msr_mse([tuple(float(v) for v in row) for row in draw])
        except ZeroDivisionError:  # degenerate resample; skip rather than invent
            continue
        samples.append(_icc_from_squares(sr, sc, se, len(draw), k))
    low = _percentile(samples, 0.025) if samples else float("nan")
    high = _percentile(samples, 0.975) if samples else float("nan")

    return Repeatability(
        n=len(rows),
        icc=icc,
        icc_low=low,
        icc_high=high,
        sem=sem,
        mdc95=mdc95,
        verdict=verdict_for(len(rows)),
    )


def agreement(
    pairs: list[tuple[float, float]], *, resamples: int = _BOOTSTRAP_RESAMPLES
) -> Agreement:
    """Bias, Bland–Altman limits and error size for (proxy, reference) pairs."""
    if len(pairs) < 3:
        raise ValueError("agreement needs at least three paired observations")

    differences = [float(measured) - float(reference) for measured, reference in pairs]
    n = len(differences)
    bias = sum(differences) / n
    variance = sum((value - bias) ** 2 for value in differences) / (n - 1)
    sd_diff = math.sqrt(variance)
    mae = sum(abs(value) for value in differences) / n
    rmse = math.sqrt(sum(value * value for value in differences) / n)

    rng = random.Random(_BOOTSTRAP_SEED)
    draws: list[float] = []
    for _ in range(resamples):
        sample = [differences[rng.randrange(n)] for _ in range(n)]
        draws.append(sum(sample) / n)
    low = _percentile(draws, 0.025)
    high = _percentile(draws, 0.975)

    return Agreement(
        n=n,
        bias=bias,
        bias_low=low,
        bias_high=high,
        sd_diff=sd_diff,
        loa_low=bias - 1.96 * sd_diff,
        loa_high=bias + 1.96 * sd_diff,
        mae=mae,
        rmse=rmse,
        verdict=verdict_for(n),
    )


def grouped_repeatability(
    observations: list[tuple[str, str, int, float]],
) -> dict[str, Repeatability]:
    """Group ``(session, metric, repeat_index, value)`` rows and score each metric."""
    grouped: dict[str, dict[str, dict[int, float]]] = {}
    for session, metric, repeat, value in observations:
        grouped.setdefault(metric, {}).setdefault(session, {})[int(repeat)] = float(value)

    results: dict[str, Repeatability] = {}
    for metric, sessions in sorted(grouped.items()):
        rows: list[tuple[float, ...]] = []
        repeats = min(len(values) for values in sessions.values())
        if repeats < 2:
            continue
        for values in sessions.values():
            rows.append(tuple(values[index] for index in sorted(values)[:repeats]))
        if len(rows) >= 3:
            results[metric] = icc21(rows)
    return results


def grouped_agreement(
    pairs: list[tuple[str, float, float]],
) -> dict[str, Agreement]:
    """Group ``(metric, measured, reference)`` rows and score each metric."""
    grouped: dict[str, list[tuple[float, float]]] = {}
    for metric, measured, reference in pairs:
        grouped.setdefault(metric, []).append((float(measured), float(reference)))
    results: dict[str, Agreement] = {}
    for metric, values in sorted(grouped.items()):
        if len(values) >= 3:
            results[metric] = agreement(values)
    return results
