"""Tests for the supervised training swarm (offline: no MediaPipe needed)."""
from __future__ import annotations

import json

import numpy as np

from tools.train_swarm import (
    HONESTY_FLAGS,
    model_factory,
    run_judge,
    swarm_cv,
    write_status,
)


def _fake_data(n_subjects: int = 6):
    rng = np.random.default_rng(7)
    X = rng.normal(size=(n_subjects, 32))
    Y = rng.normal(size=(n_subjects, 20))
    scales = np.full(n_subjects, 150.0)
    pids = list(range(1, n_subjects + 1))
    return X, Y, scales, pids


def test_model_factory_all_families_build():
    for fam in ("ridge", "extra", "knn", "rf"):
        m = model_factory(fam, seed=0, n_train=8)()
        assert hasattr(m, "fit")


def test_swarm_cv_runs_each_family():
    X, Y, scales, pids = _fake_data()
    for fam in ("ridge", "extra", "knn", "rf"):
        res = swarm_cv(X, Y, scales, pids, fam, seed=0)
        assert res["n_subjects"] == 6
        assert len(res["per_point_px_median"]) == 10
        assert res["mean_point_px"] >= 0


def test_judge_accepts_honest_trainers(tmp_path):
    for fam, mean in (("ridge", 20.0), ("extra", 18.0)):
        write_status(tmp_path, f"trainer-{fam}", {
            "family": fam, "mean_point_px": mean, "worst_point_px": 40.0,
            "per_point_px_median": [mean] * 10, "robustness_inflation": 0.5,
            **HONESTY_FLAGS,
        })
    write_status(tmp_path, "scout", {"n_subjects": 6, **HONESTY_FLAGS})
    report = run_judge(tmp_path)
    assert report["verdict"] == "candidate"
    assert report["best_family"] == "extra"  # lower mean error wins the (non-locked) ranking
    assert all(e["honesty_gates_passed"] for e in report["ranking"])
    assert (tmp_path / "swarm_report.md").exists()
    assert "candidate" in (tmp_path / "swarm_report.json").read_text(encoding="utf-8")


def test_judge_rejects_dishonest_trainer(tmp_path):
    write_status(tmp_path, "trainer-ridge", {
        "family": "ridge", "mean_point_px": 20.0, "worst_point_px": 40.0,
        "per_point_px_median": [20.0] * 10, "robustness_inflation": 0.5,
        **HONESTY_FLAGS,
    })
    write_status(tmp_path, "trainer-bad", {
        "family": "bad", "mean_point_px": 1.0, "worst_point_px": 2.0,
        "per_point_px_median": [1.0] * 10, "robustness_inflation": 0.0,
        "split": "random",  # subject-level gate violated
        "pixels_used": False, "angle_claim": False, "selection": "non-locked-on-cv",
    })
    report = run_judge(tmp_path)
    assert report["best_family"] == "ridge"  # the suspiciously perfect one was rejected
    assert len(report["rejected"]) == 1
    assert report["rejected"][0]["family"] == "bad"


def test_verdict_never_promoted_without_human_signoff(tmp_path):
    write_status(tmp_path, "trainer-ridge", {
        "family": "ridge", "mean_point_px": 20.0, "worst_point_px": 40.0,
        "per_point_px_median": [20.0] * 10, "robustness_inflation": 0.5,
        **HONESTY_FLAGS,
    })
    report = run_judge(tmp_path)
    assert report["gates"]["human_signoff"] is False
    assert report["verdict"] == "candidate"
    payload = json.loads((tmp_path / "swarm_report.json").read_text(encoding="utf-8"))
    assert payload["verdict"] == "candidate"


def test_judge_no_evidence_without_trainers(tmp_path):
    """A swarm where every worker failed must NOT emit a candidate verdict."""
    write_status(tmp_path, "scout", {"n_subjects": 0, **HONESTY_FLAGS})
    report = run_judge(tmp_path)
    assert report["verdict"] == "no-evidence"
    assert report["ranking"] == []
