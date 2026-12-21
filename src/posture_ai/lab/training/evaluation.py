"""Evaluation and the acceptance gates a model has to pass before it means anything.

The gates are intentionally conservative and named, because "the model is good"
is not a criterion. A candidate is **promoted only when every gate passes and a
human sign-off is recorded**; a model that fails any gate is written down as
rejected, with the reason, and the previous production model is never touched.

Nothing here reads a test set twice to tune a threshold: the gates are constants,
not a search space.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Sequence

from .dataset import Sample
from .features import FEATURE_IDS


@dataclass(frozen=True)
class GateSpec:
    min_subjects: int = 20
    min_test_samples: int = 30
    min_macro_f1: float = 0.65
    min_class_recall: float = 0.55
    max_brier: float = 0.25
    max_robustness_delta: float = 0.10


@dataclass(frozen=True)
class GateResult:
    name: str
    passed: bool
    value: float
    threshold: float
    message_fa: str


def _confusion(labels: Sequence[str], predicted: Sequence[str], classes: Sequence[str]) -> list[list[int]]:
    index = {name: position for position, name in enumerate(classes)}
    matrix = [[0 for _ in classes] for _ in classes]
    for truth, guess in zip(labels, predicted):
        matrix[index[truth]][index[guess]] += 1
    return matrix


def metrics(
    labels: Sequence[str],
    probabilities: Sequence[dict[str, float]],
    classes: Sequence[str],
) -> dict:
    """Accuracy, per-class precision/recall/F1, macro F1, confusion matrix and Brier."""
    predicted = [max(classes, key=lambda name: row.get(name, 0.0)) for row in probabilities]
    matrix = _confusion(labels, predicted, classes)
    per_class: dict[str, dict[str, float]] = {}
    recalls: list[float] = []
    f1s: list[float] = []
    for position, name in enumerate(classes):
        true_positive = matrix[position][position]
        false_negative = sum(matrix[position]) - true_positive
        false_positive = sum(row[position] for row in matrix) - true_positive
        precision = true_positive / (true_positive + false_positive) if (true_positive + false_positive) else 0.0
        recall = true_positive / (true_positive + false_negative) if (true_positive + false_negative) else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        per_class[name] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "support": float(sum(matrix[position])),
        }
        recalls.append(recall)
        f1s.append(f1)
    correct = sum(1 for truth, guess in zip(labels, predicted) if truth == guess)
    brier = 0.0
    for truth, row in zip(labels, probabilities):
        for name in classes:
            target = 1.0 if name == truth else 0.0
            brier += (row.get(name, 0.0) - target) ** 2
    brier = brier / max(1, len(labels))
    return {
        "n": len(labels),
        "accuracy": correct / len(labels) if labels else 0.0,
        "macro_f1": sum(f1s) / len(f1s) if f1s else 0.0,
        "min_class_recall": min(recalls) if recalls else 0.0,
        "brier": brier,
        "per_class": per_class,
        "confusion": matrix,
        "classes": list(classes),
    }


def robustness(
    model,  # noqa: ANN001 - duck-typed: probabilities(sample)
    samples: Sequence[Sample],
    *,
    fraction: float = 0.2,
    seed: int = 0,
) -> dict:
    """Drop a share of the proxies and see how much accuracy survives.

    A model whose accuracy collapses when one landmark is missing is not ready,
    because that is exactly what happens in a real capture.
    """
    if not samples:
        return {"baseline": 0.0, "masked": 0.0, "delta": 0.0}
    generator = random.Random(seed)
    baseline = sum(1 for sample in samples if model.predict(sample) == sample.label) / len(samples)
    masked = 0
    for sample in samples:
        dropped = generator.sample(list(FEATURE_IDS), k=max(1, int(len(FEATURE_IDS) * fraction)))
        features = {key: value for key, value in sample.features.items() if key not in dropped}
        replaced = Sample(
            sample_id=sample.sample_id,
            subject_key=sample.subject_key,
            label=sample.label,
            features=features,
        )
        masked += 1 if model.predict(replaced) == sample.label else 0
    masked_rate = masked / len(samples)
    return {"baseline": baseline, "masked": masked_rate, "delta": baseline - masked_rate}


def acceptance_gates(
    result: dict,
    *,
    dataset_subjects: int,
    test_samples: int,
    spec: GateSpec = GateSpec(),
) -> list[GateResult]:
    gates = [
        GateResult(
            "subjects",
            dataset_subjects >= spec.min_subjects,
            float(dataset_subjects),
            float(spec.min_subjects),
            f"شرکت‌کننده‌های مستقل: {dataset_subjects} از حداقل {spec.min_subjects}",
        ),
        GateResult(
            "test_samples",
            test_samples >= spec.min_test_samples,
            float(test_samples),
            float(spec.min_test_samples),
            f"نمونه‌های آزمون: {test_samples} از حداقل {spec.min_test_samples}",
        ),
        GateResult(
            "macro_f1",
            result["macro_f1"] >= spec.min_macro_f1,
            result["macro_f1"],
            spec.min_macro_f1,
            f"F1 ماکرو: {result['macro_f1']:.3f} از حداقل {spec.min_macro_f1}",
        ),
        GateResult(
            "class_recall",
            result["min_class_recall"] >= spec.min_class_recall,
            result["min_class_recall"],
            spec.min_class_recall,
            f"کمترین recall کلاس: {result['min_class_recall']:.3f} از حداقل {spec.min_class_recall}",
        ),
        GateResult(
            "calibration",
            result["brier"] <= spec.max_brier,
            result["brier"],
            spec.max_brier,
            f"Brier: {result['brier']:.3f} از حداکثر {spec.max_brier}",
        ),
        GateResult(
            "robustness",
            result["robustness_delta"] <= spec.max_robustness_delta,
            result["robustness_delta"],
            spec.max_robustness_delta,
            f"افت با شاخص گم‌شده: {result['robustness_delta']:.3f} از حداکثر {spec.max_robustness_delta}",
        ),
    ]
    return gates


def verdict(gates: Sequence[GateResult], *, signoff: str) -> tuple[str, tuple[str, ...]]:
    """``promoted`` needs every gate **and** a recorded human sign-off."""
    failed = tuple(gate.message_fa for gate in gates if not gate.passed)
    if failed:
        return "rejected", failed
    if not signoff.strip():
        return "candidate", ("همهٔ دروازه‌ها گذشت، اما امضای بازبین ثبت نشده است؛ انتشار انجام نشد.",)
    return "promoted", ()
