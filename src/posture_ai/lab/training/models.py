"""Baselines for structured geometric features — small, deterministic, inspectable.

Two things this module refuses to do:

* train anything on an image (features only, see ``features.py``);
* hide the model behind a pickle when it can be weights in JSON. The default
  backend is a multinomial logistic regression written out here in numpy, so a
  reviewer can read every weight and the whole training is reproducible bit for
  bit. A random forest is available when scikit-learn is installed, because the
  comparison is the point — but it is an alternative, not a default.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Sequence

from .dataset import Sample
from .features import COLUMNS, FEATURE_IDS, medians, vectorise


@dataclass
class LogitModel:
    """Multinomial logistic regression on standardised geometric features."""

    classes: tuple[str, ...]
    feature_names: tuple[str, ...]
    fill: dict[str, float]
    means: list[float]
    scales: list[float]
    weights: list[list[float]] = field(default_factory=list)
    kind: str = "logit"

    def _row(self, features: dict[str, float]) -> list[float]:
        values, _missing = vectorise(features, self.fill)
        scaled = [(value - mean) / scale for value, mean, scale in zip(values, self.means, self.scales)]
        return [1.0] + scaled

    def probabilities(self, sample: Sample) -> dict[str, float]:
        row = self._row(sample.features)
        scores = [sum(weight * value for weight, value in zip(per_class, row)) for per_class in self.weights]
        top = max(scores)
        exps = [math.exp(score - top) for score in scores]
        total = sum(exps)
        return {name: value / total for name, value in zip(self.classes, exps)}

    def predict(self, sample: Sample) -> str:
        probabilities = self.probabilities(sample)
        return max(self.classes, key=lambda name: probabilities[name])

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "classes": list(self.classes),
            "feature_names": list(self.feature_names),
            "fill": dict(self.fill),
            "means": list(self.means),
            "scales": list(self.scales),
            "weights": [list(row) for row in self.weights],
        }

    @classmethod
    def from_dict(cls, payload: dict) -> "LogitModel":
        return cls(
            classes=tuple(payload["classes"]),
            feature_names=tuple(payload["feature_names"]),
            fill=dict(payload["fill"]),
            means=list(payload["means"]),
            scales=list(payload["scales"]),
            weights=[list(row) for row in payload["weights"]],
            kind=str(payload.get("kind", "logit")),
        )


def _standardise(samples: Sequence[Sample], fill: dict[str, float]) -> tuple[list[list[float]], list[float], list[float]]:
    rows = [vectorise(sample.features, fill)[0] for sample in samples]
    width = len(rows[0]) if rows else len(COLUMNS)
    means: list[float] = []
    scales: list[float] = []
    for index in range(width):
        column = [row[index] for row in rows]
        mean = sum(column) / len(column)
        variance = sum((value - mean) ** 2 for value in column) / len(column)
        means.append(mean)
        scales.append(math.sqrt(variance) or 1.0)
    return rows, means, scales


def fit_logit(
    samples: Sequence[Sample],
    *,
    epochs: int = 400,
    learning_rate: float = 0.5,
    l2: float = 1e-3,
) -> LogitModel:
    """Full-batch softmax regression; zero initial weights, so the run is repeatable."""
    if not samples:
        raise ValueError("no training samples")
    classes = tuple(sorted({sample.label for sample in samples}))
    fill = medians([sample.features for sample in samples])
    rows, means, scales = _standardise(samples, fill)
    design = [[1.0] + [(value - mean) / scale for value, mean, scale in zip(row, means, scales)] for row in rows]
    targets = [[1.0 if sample.label == name else 0.0 for name in classes] for sample in samples]
    width = len(design[0])
    weights = [[0.0] * width for _ in classes]

    for _ in range(epochs):
        gradients = [[0.0] * width for _ in classes]
        for row, target in zip(design, targets):
            scores = [sum(weight * value for weight, value in zip(per_class, row)) for per_class in weights]
            top = max(scores)
            exps = [math.exp(score - top) for score in scores]
            total = sum(exps)
            for index in range(len(classes)):
                error = exps[index] / total - target[index]
                for column in range(width):
                    gradients[index][column] += error * row[column]
        for index in range(len(classes)):
            for column in range(width):
                gradient = gradients[index][column] / len(design)
                if column:
                    gradient += l2 * weights[index][column]
                weights[index][column] -= learning_rate * gradient

    return LogitModel(
        classes=classes,
        feature_names=COLUMNS,
        fill=fill,
        means=means,
        scales=scales,
        weights=weights,
    )


@dataclass
class ForestModel:
    """A scikit-learn random forest, kept behind the same tiny interface."""

    classes: tuple[str, ...]
    feature_names: tuple[str, ...]
    fill: dict[str, float]
    estimator: object
    kind: str = "random_forest"

    def probabilities(self, sample: Sample) -> dict[str, float]:
        row, _missing = vectorise(sample.features, self.fill)
        proba = self.estimator.predict_proba([row])[0]  # type: ignore[attr-defined]
        return {name: float(value) for name, value in zip(self.classes, proba)}

    def predict(self, sample: Sample) -> str:
        probabilities = self.probabilities(sample)
        return max(self.classes, key=lambda name: probabilities[name])


def sklearn_available() -> bool:
    try:  # pragma: no cover - import probe
        import sklearn  # noqa: F401
    except Exception:  # pragma: no cover - any import failure means "not usable"
        return False
    return True


def available_backends() -> tuple[str, ...]:
    """``logit`` always works; ``random_forest`` needs scikit-learn installed."""
    return ("logit", "random_forest") if sklearn_available() else ("logit",)


def fit(backend: str, samples: Sequence[Sample], *, seed: int = 0) -> LogitModel | ForestModel:
    if backend == "logit":
        return fit_logit(samples)
    if backend == "random_forest":
        from sklearn.ensemble import RandomForestClassifier

        fill = medians([sample.features for sample in samples])
        rows = [vectorise(sample.features, fill)[0] for sample in samples]
        labels = [sample.label for sample in samples]
        estimator = RandomForestClassifier(n_estimators=200, random_state=seed, min_samples_leaf=2)
        estimator.fit(rows, labels)
        return ForestModel(
            classes=tuple(estimator.classes_),
            feature_names=COLUMNS,
            fill=fill,
            estimator=estimator,
        )
    raise ValueError(f"unknown backend: {backend}")


def feature_importances(model: LogitModel | ForestModel) -> dict[str, float]:
    """A readable weight summary — the point of a baseline is that it can be read."""
    if isinstance(model, LogitModel):
        usable = [sum(abs(row[column]) for row in model.weights) for column in range(1, len(model.feature_names) + 1)]
    else:  # pragma: no cover - covered when scikit-learn is installed
        usable = [float(value) for value in getattr(model.estimator, "feature_importances_")]
    total = sum(usable) or 1.0
    return {name: value / total for name, value in zip(FEATURE_IDS + ("missing_count",), usable)}
