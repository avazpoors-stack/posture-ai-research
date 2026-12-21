"""The training pipeline: dataset audit, subject-level split, gates, and the registry."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.training import (  # noqa: E402
    FEATURE_SCHEMA,
    GateSpec,
    TrainingConfig,
    audit,
    available_backends,
    fit,
    fit_logit,
    load_manifest,
    metrics,
    read_cards,
    render_report_fa,
    robustness,
    run_training,
    sklearn_available,
    split_by_subject,
    verdict,
    write_card,
)
from posture_ai.lab.training import pipeline as pipeline_module  # noqa: E402
from posture_ai.lab.training import registry  # noqa: E402
from posture_ai.lab.training.cli import main as cli_main  # noqa: E402
from posture_ai.lab.training.dataset import DatasetError, leakage_issues  # noqa: E402
from posture_ai.lab.training.evaluation import GateResult, acceptance_gates  # noqa: E402
from posture_ai.lab.training.features import COLUMNS, medians, unknown_keys, vectorise  # noqa: E402

LABELS = ("balanced", "shoulder_offset", "hip_offset")
OFFSETS = {"balanced": 0.0, "shoulder_offset": 2.0, "hip_offset": -2.0}


def _sample(subject: str, index: int, label: str, *, jitter: float = 0.2, digest: str | None = None) -> dict:
    base = OFFSETS[label]
    return {
        "sample_id": f"{subject}_{index}",
        "label": label,
        "image_sha256": digest if digest is not None else f"h_{subject}_{index}",
        "features": {
            "F01": base + jitter * index,
            "F02": -0.5 * base,
            "F03": 0.2 * base,
            "L01": base,
            "L02": 0.0,
        },
    }


def _manifest(subjects: int = 24, *, per_subject: int = 3, source: str = "synthetic", **overrides) -> dict:
    payload = {
        "dataset_id": "d_test",
        "version": "1.0.0",
        "license": "CC0-1.0",
        "source": source,
        "approved_for_training": True,
        "label_space": list(LABELS),
        "subjects": [
            {
                "subject_key": f"s{index:02d}",
                "consent": True,
                "samples": [
                    _sample(f"s{index:02d}", item, LABELS[index % len(LABELS)])
                    for item in range(per_subject)
                ],
            }
            for index in range(subjects)
        ],
    }
    payload.update(overrides)
    return payload


def _write(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return path


# ---------------------------------------------------------------- dataset audit


def test_audit_accepts_a_clean_manifest() -> None:
    dataset = audit(_manifest())
    assert dataset.trainable is True
    assert len(dataset.subjects) == 24
    assert dataset.errors == ()


def test_audit_refuses_unapproved_and_unlicensed_data() -> None:
    dataset = audit(_manifest(approved_for_training=False, license="unknown"))
    codes = {item.code for item in dataset.errors}
    assert {"not_approved", "license_unstated"} <= codes
    assert dataset.trainable is False


def test_audit_catches_duplicates_missing_consent_and_bad_labels() -> None:
    payload = _manifest(subjects=6, per_subject=2)
    payload["subjects"][0]["consent"] = False
    payload["subjects"][0]["samples"][0]["label"] = "made_up"
    payload["subjects"][1]["samples"][0]["image_sha256"] = payload["subjects"][0]["samples"][0]["image_sha256"]
    payload["subjects"][1]["samples"][1]["sample_id"] = payload["subjects"][0]["samples"][0]["sample_id"]
    payload["subjects"][2]["samples"][0]["features"]["F01"] = "not-a-number"
    codes = {item.code for item in audit(payload).errors}
    assert {"no_consent", "label_unknown", "duplicate_image", "duplicate_sample_id", "feature_not_numeric"} <= codes


def test_audit_warns_without_failing() -> None:
    payload = _manifest(subjects=6, per_subject=1)
    payload["subjects"][0]["samples"][0]["features"]["extra_proxy"] = 1.0
    dataset = audit(payload)
    codes = {item.code for item in dataset.warnings}
    assert {"single_sample_subject", "unknown_feature"} <= codes


def test_audit_survives_a_broken_subject_entry() -> None:
    payload = _manifest(subjects=4)
    payload["subjects"].append("not-an-object")
    payload["subjects"].append({"samples": []})
    codes = {item.code for item in audit(payload).errors}
    assert {"subject_not_object", "subject_key_missing"} <= codes


def test_empty_manifest_is_an_error_not_an_empty_dataset() -> None:
    payload = _manifest(subjects=0)
    assert "no_samples" in {item.code for item in audit(payload).errors}


def test_load_manifest_reports_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(DatasetError) as excinfo:
        load_manifest(tmp_path / "nothing.json")
    assert excinfo.value.code == "manifest_missing"


def test_load_manifest_reports_a_missing_key(tmp_path: Path) -> None:
    path = _write(tmp_path / "m.json", {"dataset_id": "d"})
    with pytest.raises(DatasetError) as excinfo:
        load_manifest(path)
    assert excinfo.value.code == "manifest_incomplete"


# ---------------------------------------------------------------- splitting


def test_split_is_by_subject_and_repeatable() -> None:
    dataset = audit(_manifest())
    first = split_by_subject(dataset, seed=5)
    second = split_by_subject(dataset, seed=5)
    assert {name: len(items) for name, items in first.items()} == {
        name: len(items) for name, items in second.items()
    }
    seen: dict[str, str] = {}
    for name, samples in first.items():
        for sample in samples:
            assert seen.setdefault(sample.subject_key, name) == name
    assert set(first) == {"train", "validation", "test"}


def test_split_needs_enough_subjects() -> None:
    dataset = audit(_manifest(subjects=4))
    with pytest.raises(DatasetError) as excinfo:
        split_by_subject(dataset)
    assert excinfo.value.code == "too_few_subjects"


def test_leakage_is_detected() -> None:
    dataset = audit(_manifest(subjects=6))
    sample = dataset.samples[0]
    splits = {"train": (sample,), "test": (sample,)}
    codes = {item.code for item in leakage_issues(splits)}
    assert "subject_leakage" in codes


# ---------------------------------------------------------------- features


def test_vectorise_counts_missing_values_instead_of_filling_them_with_zero() -> None:
    row, missing = vectorise({"F01": 1.0, "F02": 2.0}, {"F01": 9.0, "F02": 9.0, "F03": 3.0, "L01": 4.0, "L02": 5.0})
    assert missing == 3
    assert row[:5] == [1.0, 2.0, 3.0, 4.0, 5.0]
    assert row[-1] == 3.0
    assert len(row) == len(COLUMNS)
    assert unknown_keys({"F01": 1.0, "mystery": 2.0}) == ("mystery",)


def test_medians_ignore_absent_columns() -> None:
    assert medians([{"F01": 1.0}, {"F01": 3.0}])["F01"] == 2.0


# ---------------------------------------------------------------- metrics


def test_metrics_are_computed_from_a_known_confusion() -> None:
    labels = ["a", "a", "b", "b"]
    probabilities = [
        {"a": 0.9, "b": 0.1},
        {"a": 0.4, "b": 0.6},
        {"a": 0.3, "b": 0.7},
        {"a": 0.8, "b": 0.2},
    ]
    result = metrics(labels, probabilities, ["a", "b"])
    assert result["accuracy"] == 0.5
    assert result["confusion"] == [[1, 1], [1, 1]]
    assert result["per_class"]["a"]["recall"] == 0.5
    assert result["macro_f1"] == pytest.approx(0.5)
    assert result["brier"] > 0


def test_gates_report_each_threshold() -> None:
    spec = GateSpec(min_subjects=20, min_test_samples=30, min_macro_f1=0.65, min_class_recall=0.55)
    result = {
        "macro_f1": 0.70,
        "min_class_recall": 0.60,
        "brier": 0.10,
        "robustness_delta": 0.02,
    }
    gates = acceptance_gates(result, dataset_subjects=24, test_samples=40, spec=spec)
    assert all(gate.passed for gate in gates)
    weak = acceptance_gates({**result, "macro_f1": 0.10}, dataset_subjects=24, test_samples=40, spec=spec)
    assert not all(gate.passed for gate in weak)


def test_verdict_needs_both_gates_and_a_signoff() -> None:
    passing = [GateResult("macro_f1", True, 0.9, 0.65, "ok")]
    failing = [GateResult("macro_f1", False, 0.1, 0.65, "کم است")]
    assert verdict(failing, signoff="dr")[0] == "rejected"
    assert verdict(passing, signoff="")[0] == "candidate"
    assert verdict(passing, signoff="dr.reviewer")[0] == "promoted"


# ---------------------------------------------------------------- models


def test_logit_round_trip_keeps_predictions() -> None:
    dataset = audit(_manifest(subjects=9, per_subject=3))
    model = fit_logit(dataset.samples)
    restored = type(model).from_dict(model.as_dict())
    assert restored.predict(dataset.samples[0]) == model.predict(dataset.samples[0])
    assert sum(restored.probabilities(dataset.samples[0]).values()) == pytest.approx(1.0)


def test_robustness_measures_the_drop_when_a_proxy_is_missing() -> None:
    dataset = audit(_manifest(subjects=9, per_subject=3))
    model = fit_logit(dataset.samples)
    outcome = robustness(model, dataset.samples, seed=1)
    assert 0.0 <= outcome["masked"] <= 1.0
    assert outcome["delta"] == pytest.approx(outcome["baseline"] - outcome["masked"])


@pytest.mark.skipif(not sklearn_available(), reason="scikit-learn is not installed")
def test_forest_backend_is_available_when_sklearn_is() -> None:
    dataset = audit(_manifest(subjects=9, per_subject=3))
    model = fit("random_forest", dataset.samples, seed=2)
    assert model.kind == "random_forest"
    assert model.predict(dataset.samples[0]) in LABELS
    assert "random_forest" in available_backends()


def test_unknown_backend_is_rejected() -> None:
    dataset = audit(_manifest(subjects=9, per_subject=3))
    with pytest.raises(ValueError):
        fit("magic", dataset.samples)


# ---------------------------------------------------------------- registry


def test_registry_versions_never_reuse_a_number(tmp_path: Path) -> None:
    assert registry.next_version("1.0.0", []) == "posture-1.0.0-1"
    (tmp_path / "posture-1.0.0-1").mkdir()
    (tmp_path / "posture-1.0.0-2").mkdir()
    assert registry.next_version("1.0.0", registry.list_versions(tmp_path)) == "posture-1.0.0-3"


def test_card_is_written_and_read_back(tmp_path: Path) -> None:
    card = {"model_version": "posture-1.0.0-1", "status": "promoted", "metrics": {}}
    path = write_card(tmp_path, card)
    assert path.is_file()
    assert read_cards(tmp_path)[0]["status"] == "promoted"
    assert registry.promoted(tmp_path) == ["posture-1.0.0-1"]


# ---------------------------------------------------------------- the run


def test_run_refuses_an_unapproved_dataset(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest(approved_for_training=False))
    result = run_training(manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models")
    assert result["status"] == "refused"
    assert any("not_approved" in reason for reason in result["reasons"])
    assert (tmp_path / "run" / "refusal.json").is_file()
    assert "آموزش نداد" in (tmp_path / "run" / "report.md").read_text(encoding="utf-8")
    assert not (tmp_path / "models").exists()


def test_run_refuses_a_missing_manifest(tmp_path: Path) -> None:
    result = run_training(tmp_path / "nope.json", out_dir=tmp_path / "run", registry_dir=tmp_path / "models")
    assert result["status"] == "refused"
    assert "manifest_missing" in result["reasons"][0]


def test_run_trains_on_synthetic_data_but_never_promotes_it(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest())
    config = TrainingConfig(seed=3, spec=GateSpec(min_subjects=5, min_test_samples=5), signoff="dr.reviewer")
    result = run_training(
        manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models", config=config
    )
    assert result["status"] == "candidate"
    assert any("مصنوعی" in reason for reason in result["reasons"])
    assert (tmp_path / "run" / "model.json").is_file()
    assert (tmp_path / "run" / "metrics.json").is_file()
    cards = read_cards(tmp_path / "models")
    assert cards[0]["feature_schema"] == FEATURE_SCHEMA
    assert cards[0]["status"] == "candidate"
    assert cards[0]["dataset"]["synthetic"] is True
    assert cards[0]["split"]["train"] > 0
    assert cards[0]["gates"]


def test_run_promotes_only_a_consented_real_source_with_signoff(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest(source="pilot-2026 consent-form"))
    config = TrainingConfig(seed=1, spec=GateSpec(min_subjects=5, min_test_samples=5), signoff="dr.reviewer")
    result = run_training(
        manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models", config=config
    )
    assert result["status"] == "promoted"
    assert result["reasons"] == []
    card = read_cards(tmp_path / "models")[0]
    assert card["status"] == "promoted"
    assert card["signoff"] == "dr.reviewer"
    assert card["config_digest"]


def test_run_without_signoff_stays_a_candidate(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest(source="pilot-2026 consent-form"))
    config = TrainingConfig(spec=GateSpec(min_subjects=5, min_test_samples=5))
    result = run_training(
        manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models", config=config
    )
    assert result["status"] == "candidate"
    assert "امضای بازبین" in result["reasons"][0]


def test_run_reports_a_small_test_set_instead_of_hiding_it(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest(source="pilot-2026 consent-form"))
    result = run_training(
        manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models"
    )
    assert result["status"] == "rejected"
    assert any("نمونه‌های آزمون" in reason for reason in result["reasons"])


def test_report_contains_the_numbers_and_the_limits(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest())
    config = TrainingConfig(spec=GateSpec(min_subjects=5, min_test_samples=5), signoff="dr")
    result = run_training(
        manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models", config=config
    )
    report = render_report_fa(result)
    assert "F1 ماکرو" in report
    assert "دروازه‌های پذیرش" in report
    assert "ادعای دقت بالینی ندارد" in report
    assert "هیچ شاخصی را در محصول فعال نمی‌کند" in report


def test_empty_splits_are_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest())
    monkeypatch.setattr(
        pipeline_module, "split_by_subject", lambda dataset, **kwargs: {"train": (), "validation": (), "test": ()}
    )
    result = run_training(manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models")
    assert result["status"] == "refused"
    assert "empty_split" in result["reasons"][0]


def test_leakage_refuses_the_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest())
    dataset = audit(_manifest())
    sample = dataset.samples[0]
    monkeypatch.setattr(
        pipeline_module,
        "split_by_subject",
        lambda dataset, **kwargs: {"train": (sample,), "validation": (), "test": (sample,)},
    )
    result = run_training(manifest, out_dir=tmp_path / "run", registry_dir=tmp_path / "models")
    assert result["status"] == "refused"
    assert any("subject_leakage" in reason for reason in result["reasons"])


# ---------------------------------------------------------------- cli


def test_cli_audit_prints_json(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    manifest = _write(tmp_path / "m.json", _manifest())
    assert cli_main(["audit", "--manifest", str(manifest)]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["trainable"] is True


def test_cli_audit_reports_a_broken_manifest(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert cli_main(["audit", "--manifest", str(tmp_path / "nope.json")]) == 2


def test_cli_run_exits_four_when_refused(tmp_path: Path) -> None:
    manifest = _write(tmp_path / "m.json", _manifest(approved_for_training=False))
    code = cli_main(
        ["run", "--manifest", str(manifest), "--out", str(tmp_path / "run"), "--registry", str(tmp_path / "models")]
    )
    assert code == 4


def test_cli_run_succeeds_with_relaxed_gates(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    manifest = _write(tmp_path / "m.json", _manifest(source="pilot consent-form"))
    code = cli_main(
        [
            "run",
            "--manifest",
            str(manifest),
            "--out",
            str(tmp_path / "run"),
            "--registry",
            str(tmp_path / "models"),
            "--min-subjects",
            "5",
            "--min-test-samples",
            "5",
            "--signoff",
            "dr.reviewer",
        ]
    )
    assert code == 0
    assert "[status] promoted" in capsys.readouterr().out
