"""The one training command: audit → split → fit → evaluate → gate → card → report.

What it will not do:

* train on a dataset that is not approved, or has errors (the run is refused and
  the reasons are written down);
* promote anything by itself — a card needs every gate **and** a human sign-off;
* touch the product. The lab keeps its rule-based path; a card is a record, not
  a switch.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import registry
from .dataset import Dataset, DatasetError, audit, load_manifest, leakage_issues, split_by_subject
from .evaluation import GateResult, GateSpec, acceptance_gates, metrics, robustness, verdict
from .features import COLUMNS, FEATURE_SCHEMA
from .models import LogitModel, available_backends, feature_importances, fit


@dataclass(frozen=True)
class TrainingConfig:
    seed: int = 0
    backend: str = "logit"
    fractions: tuple[float, float, float] = (0.6, 0.2, 0.2)
    spec: GateSpec = field(default_factory=GateSpec)
    signoff: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "seed": self.seed,
            "backend": self.backend,
            "fractions": list(self.fractions),
            "gates": {
                "min_subjects": self.spec.min_subjects,
                "min_test_samples": self.spec.min_test_samples,
                "min_macro_f1": self.spec.min_macro_f1,
                "min_class_recall": self.spec.min_class_recall,
                "max_brier": self.spec.max_brier,
                "max_robustness_delta": self.spec.max_robustness_delta,
            },
            "signoff": self.signoff,
        }


def _dataset_summary(dataset: Dataset) -> dict[str, Any]:
    return {
        "dataset_id": dataset.dataset_id,
        "version": dataset.version,
        "license": dataset.license,
        "source": dataset.source,
        "synthetic": dataset.synthetic,
        "approved": dataset.approved,
        "subjects": len(dataset.subjects),
        "samples": len(dataset.samples),
        "fingerprint": dataset.fingerprint()[:16],
        "errors": [item.code for item in dataset.errors],
        "warnings": [item.code for item in dataset.warnings],
    }


def _refuse(out_dir: Path, dataset: Dataset | None, status: str, reasons: list[str]) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "status": status,
        "reasons": reasons,
        "dataset": _dataset_summary(dataset) if dataset is not None else {},
    }
    (out_dir / "refusal.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "report.md").write_text(render_report_fa(payload), encoding="utf-8")
    return payload


def _save_model(out_dir: Path, model: Any) -> str:
    if isinstance(model, LogitModel):
        (out_dir / "model.json").write_text(
            json.dumps(model.as_dict(), ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return "model.json"
    import joblib  # pragma: no cover - only for the forest backend

    joblib.dump(model.estimator, out_dir / "model.joblib")  # pragma: no cover
    return "model.joblib"  # pragma: no cover


def run_training(
    manifest_path: Path,
    *,
    out_dir: Path,
    registry_dir: Path,
    config: TrainingConfig = TrainingConfig(),
) -> dict[str, Any]:
    """Everything a run produces, returned as one dict (and written to ``out_dir``)."""
    try:
        dataset = audit(load_manifest(manifest_path))
    except DatasetError as exc:
        return _refuse(out_dir, None, "refused", [f"{exc.code}: {exc.message_fa}"])

    if not dataset.trainable:
        reasons = [f"{item.code}: {item.message_fa}" for item in dataset.errors] or [
            "not_approved: مجموعه برای آموزش تأیید نشده است."
        ]
        return _refuse(out_dir, dataset, "refused", reasons)

    try:
        splits = split_by_subject(dataset, seed=config.seed, fractions=config.fractions)
    except DatasetError as exc:
        return _refuse(out_dir, dataset, "refused", [f"{exc.code}: {exc.message_fa}"])
    leakage = leakage_issues(splits)
    if leakage:
        return _refuse(out_dir, dataset, "refused", [f"{item.code}: {item.message_fa}" for item in leakage])

    train, validation, test = splits["train"], splits["validation"], splits["test"]
    if not train or not test:
        return _refuse(out_dir, dataset, "refused", ["empty_split: بخش آموزش یا آزمون خالی است."])

    backend = config.backend if config.backend in available_backends() else "logit"
    model = fit(backend, train, seed=config.seed)
    classes = tuple(sorted({sample.label for sample in dataset.samples}))
    test_metrics = metrics([sample.label for sample in test], [model.probabilities(sample) for sample in test], classes)
    val_metrics = (
        metrics([sample.label for sample in validation], [model.probabilities(sample) for sample in validation], classes)
        if validation
        else {"accuracy": 0.0, "macro_f1": 0.0, "n": 0}
    )
    stability = robustness(model, test, seed=config.seed)
    result: dict[str, Any] = dict(test_metrics)
    result["robustness_delta"] = stability["delta"]
    gates: list[GateResult] = acceptance_gates(
        result,
        dataset_subjects=len(dataset.subjects),
        test_samples=len(test),
        spec=config.spec,
    )
    status, verdict_reasons = verdict(gates, signoff=config.signoff)
    reasons_list = list(verdict_reasons)
    if status == "promoted" and dataset.synthetic:
        # Synthetic data can prove the machinery; it can never prove a model.
        status = "candidate"
        reasons_list = ["منبع داده مصنوعی/دمو است؛ برای انتشار، دادهٔ واقعی با رضایت لازم است."]

    out_dir.mkdir(parents=True, exist_ok=True)
    artifact = _save_model(out_dir, model)
    version = registry.next_version(dataset.version, registry.list_versions(registry_dir))
    card = {
        "schema": registry.CARD_SCHEMA,
        "model_version": version,
        "status": status,
        "status_reasons_fa": reasons_list,
        "trained_at": registry.now_utc(),
        "backend": backend,
        "artifact": artifact,
        "feature_schema": FEATURE_SCHEMA,
        "feature_columns": list(COLUMNS),
        "dataset": _dataset_summary(dataset),
        "config": config.as_dict(),
        "config_digest": registry.config_digest(config.as_dict()),
        "split": {name: len(samples) for name, samples in splits.items()},
        "split_subjects": {
            name: sorted({sample.subject_key for sample in samples}) for name, samples in splits.items()
        },
        "metrics": {
            "test": {key: test_metrics[key] for key in ("n", "accuracy", "macro_f1", "min_class_recall", "brier")},
            "validation": {key: val_metrics.get(key, 0.0) for key in ("n", "accuracy", "macro_f1")},
            "per_class": test_metrics["per_class"],
            "confusion": test_metrics["confusion"],
            "robustness": stability,
        },
        "gates": [
            {"name": gate.name, "passed": gate.passed, "value": gate.value, "threshold": gate.threshold}
            for gate in gates
        ],
        "signoff": config.signoff,
        "importances": feature_importances(model),
    }
    card_path = registry.write_card(registry_dir, card)
    (out_dir / "metrics.json").write_text(
        json.dumps(card["metrics"], ensure_ascii=False, indent=2), encoding="utf-8"
    )
    result.update(
        {
            "status": status,
            "reasons": reasons_list,
            "dataset": _dataset_summary(dataset),
            "split": card["split"],
            "backend": backend,
            "gates": [gate.__dict__ for gate in gates],
            "model_version": version,
            "card_path": str(card_path),
            "artifact": artifact,
            "validation": val_metrics,
            "robustness": stability,
            "importances": card["importances"],
            "per_class": test_metrics["per_class"],
            "confusion": test_metrics["confusion"],
            "classes": list(classes),
        }
    )
    (out_dir / "result.json").write_text(
        json.dumps({key: value for key, value in result.items()}, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    (out_dir / "report.md").write_text(render_report_fa(result), encoding="utf-8")
    return result


def render_report_fa(result: dict[str, Any]) -> str:
    """The Persian training report — the same numbers, with what they do not say."""
    if result.get("status") == "refused":
        lines = [
            "# گزارش آموزش — رد شد",
            "",
            "این اجرا **آموزش نداد**، چون داده شرایط شروع را نداشت:",
            "",
        ]
        lines += [f"- {reason}" for reason in result.get("reasons", [])]
        lines += [
            "",
            "تأیید داده و مجوز، پیش‌شرط آموزش است؛ رد کردن اجرا خودِ کار است، نه خطا.",
            "",
        ]
        return "\n".join(lines)

    dataset = result["dataset"]
    lines = [
        "# گزارش آموزش — Posture Intelligence",
        "",
        f"- نسخهٔ مدل: `{result['model_version']}` · حکم: **{result['status']}**",
        f"- داده: `{dataset['dataset_id']}` نسخهٔ {dataset['version']} · مجوز {dataset['license']} · "
        f"اثر انگشت {dataset['fingerprint']}",
        f"- نفرها: {dataset['subjects']} · نمونه‌ها: {dataset['samples']} · "
        f"تقسیم (آموزش/اعتبارسنجی/آزمون): {result['split']['train']}/{result['split']['validation']}/"
        f"{result['split']['test']}",
        f"- الگوریتم: `{result['backend']}` · شاخص‌ها: {FEATURE_SCHEMA}",
        "",
        "## نتیجه روی مجموعهٔ آزمون",
        "",
        "| معیار | مقدار |",
        "|---|---|",
        f"| نمونه | {result['n']} |",
        f"| دقت | {result['accuracy']:.3f} |",
        f"| F1 ماکرو | {result['macro_f1']:.3f} |",
        f"| کمترین recall کلاس | {result['min_class_recall']:.3f} |",
        f"| Brier | {result['brier']:.3f} |",
        f"| افت با شاخص گم‌شده | {result['robustness_delta']:.3f} |",
        "",
        "| کلاس | precision | recall | F1 | نمونه |",
        "|---|---|---|---|---|",
    ]
    for name, row in sorted(result["per_class"].items()):
        lines.append(
            f"| {name} | {row['precision']:.3f} | {row['recall']:.3f} | {row['f1']:.3f} | {int(row['support'])} |"
        )
    lines += ["", "## دروازه‌های پذیرش", "", "| دروازه | نتیجه |", "|---|---|"]
    for gate in result["gates"]:
        lines.append(f"| {gate['name']} | {'✅' if gate['passed'] else '❌'} {gate['message_fa']} |")
    lines += ["", "## حکم", ""]
    if result["status"] == "promoted":
        lines.append("همهٔ دروازه‌ها گذشت و امضای بازبین ثبت شد. نسخهٔ قبلی دست‌نخورده است.")
    else:
        lines.append("این نسخه **منتشر نشد**:")
        lines += [f"- {reason}" for reason in result["reasons"]]
    lines += [
        "",
        "## این گزارش چه چیزی نمی‌گوید",
        "",
        "- ادعای دقت بالینی ندارد؛ برچسب‌ها از مانیفست می‌آیند و اعتبارشان به پروتکل برچسب‌گذاری",
        "  وابسته است، نه به این عدد.",
        "- هیچ شاخصی را در محصول فعال نمی‌کند؛ رجیستری ویژگی دست‌نخورده است.",
        "- با نمونهٔ آزمون کوچک، بازهٔ اطمینان عدد پهن است و حکم `insufficient_n` ممکن است",
        "  همچنان صادق باشد؛ برای همین دروازهٔ «تعداد نمونهٔ آزمون» جدا سنجیده می‌شود.",
        "",
    ]
    return "\n".join(lines)
