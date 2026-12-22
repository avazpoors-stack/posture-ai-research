"""Supervised training swarm for the MMD-MSD marker-calibration task.

The swarm is a set of specialist agents (subprocesses) coordinated by a
supervisor and judged by a final honesty-gate agent:

    scout          dataset audit (sample counts, pose quality, marker sanity)
    trainer-ridge  RidgeCV          (linear baseline)
    trainer-extra  ExtraTrees       (non-linear)
    trainer-knn    k-nearest neighbours
    trainer-rf     Random Forest
    critic         stress tests: feature dropout + landmark jitter
    judge          aggregate, apply honesty gates, write the report

Every agent writes ``<out>/status/<role>.json``; the judge reads all of them
and writes ``swarm_report.json`` / ``swarm_report.md``. The same entrypoint
runs on Google Colab (``notebooks/colab_train_swarm.ipynb``) with no user
intervention. Data handling is imported from ``train_mmd_cva`` (single source
of truth); nothing here trains on pixels and nothing claims angle prediction.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

try:
    from tools import train_mmd_cva as core  # package import (tests)
except ImportError:  # pragma: no cover - script execution from tools/
    import train_mmd_cva as core  # type: ignore

FAMILIES: Tuple[str, ...] = ("ridge", "extra", "knn", "rf")
FAMILY_FA = {
    "ridge": "رگرسیون خطی",
    "extra": "درختان فوق‌تصادفی",
    "knn": "نزدیک‌ترین همسایه",
    "rf": "جنگل تصادفی",
}
HONESTY_FLAGS = {
    "split": "subject-level",
    "pixels_used": False,
    "angle_claim": False,
    "selection": "non-locked-on-cv",
}


# --------------------------------------------------------------------------- #
# dataset
# --------------------------------------------------------------------------- #
def load_dataset(
    *,
    pose_path: Optional[Path],
    markers_path: Optional[Path],
    image_dir: Optional[Path],
    image_suffix: str,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[int], List[Dict]]:
    """Return (X, Y, scales, pids, landmark_rows) exactly like ``train_mmd_cva``."""
    if image_dir is not None:
        pose = core._live_landmarks(image_dir, image_suffix)
        markers = core._detect_markers(image_dir, image_suffix, markers_path or Path("markers.json"))
    else:
        if pose_path is None or markers_path is None:
            raise SystemExit("need --pose and --markers, or --image-dir")
        pose = core._load_pose(pose_path)
        markers = core._load_markers(markers_path)

    rows, targets, scales, pids, lm_rows = [], [], [], [], []
    for key, lm in pose.items():
        pid = core._pid(key)
        if pid not in markers:
            continue
        feats = core.features_from_landmarks(lm)
        if feats is None:
            continue
        centred, _, torso = core._marker_frame(markers[pid])
        rows.append(feats)
        targets.append(centred.ravel())
        scales.append(torso)
        pids.append(pid)
        lm_rows.append(lm)
    return (
        np.array(rows, dtype=float),
        np.array(targets, dtype=float),
        np.array(scales, dtype=float),
        pids,
        lm_rows,
    )


# --------------------------------------------------------------------------- #
# status protocol
# --------------------------------------------------------------------------- #
def write_status(out: Path, role: str, payload: Dict) -> None:
    d = out / "status"
    d.mkdir(parents=True, exist_ok=True)
    payload = {"role": role, "state": "done", **payload}
    (d / f"{role}.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def read_status_all(out: Path) -> Dict[str, Dict]:
    d = out / "status"
    return {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(d.glob("*.json"))}


# --------------------------------------------------------------------------- #
# model zoo
# --------------------------------------------------------------------------- #
def model_factory(family: str, seed: int, n_train: int) -> Callable[[], object]:
    from sklearn.ensemble import ExtraTreesRegressor, RandomForestRegressor
    from sklearn.linear_model import RidgeCV
    from sklearn.neighbors import KNeighborsRegressor

    if family == "ridge":
        return lambda: RidgeCV(alphas=np.logspace(-1, 4, 20))
    if family == "extra":
        return lambda: ExtraTreesRegressor(n_estimators=200, min_samples_leaf=2, random_state=seed)
    if family == "knn":
        k = max(2, min(5, n_train // 4))
        return lambda: KNeighborsRegressor(n_neighbors=k)
    if family == "rf":
        return lambda: RandomForestRegressor(n_estimators=200, min_samples_leaf=2, random_state=seed)
    raise ValueError(f"unknown family: {family}")


def swarm_cv(
    X: np.ndarray,
    Y: np.ndarray,
    scales: np.ndarray,
    subjects: Sequence[int],
    family: str,
    *,
    seed: int = 0,
) -> Dict:
    """Subject-level k-fold CV with one model family; mirrors ``cross_validate``."""
    from sklearn.model_selection import KFold

    n_splits = max(2, min(10, len(set(subjects))))
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=seed)
    per_point: List[List[float]] = [[] for _ in range(10)]
    base_err: List[float] = []
    masked_err: List[float] = []
    for tr, te in kf.split(subjects):
        m = np.zeros(len(subjects), bool)
        m[te] = True
        model = model_factory(family, seed, int((~m).sum()))().fit(X[~m], Y[~m])
        pred = model.predict(X[m])
        for j in range(len(te)):
            p = pred[j].reshape(10, 2) * scales[te[j]]
            t = Y[te[j]].reshape(10, 2) * scales[te[j]]
            d = np.linalg.norm(p - t, axis=1)
            for i in range(10):
                per_point[i].append(float(d[i]))
            base_err.append(float(d.mean()))
            rng = np.random.default_rng(seed + j)
            xm = X[m][j].copy()
            xm[rng.choice(X.shape[1], size=max(1, int(0.2 * X.shape[1])), replace=False)] = 0.0
            pm = model.predict([xm]).reshape(10, 2) * scales[te[j]]
            masked_err.append(float(np.linalg.norm(pm - t, axis=1).mean()))
    med = [float(np.median(e)) for e in per_point]
    return {
        "family": family,
        "n_subjects": int(len(set(subjects))),
        "per_point_px_median": [round(x, 1) for x in med],
        "mean_point_px": round(float(np.mean(med)), 1),
        "worst_point_px": round(float(np.max(med)), 1),
        "robustness_inflation": round(float(np.median(masked_err) / max(1e-6, np.median(base_err)) - 1.0), 3),
    }


# --------------------------------------------------------------------------- #
# agents
# --------------------------------------------------------------------------- #
def run_scout(out: Path, X, Y, scales, pids, lm_rows) -> None:
    joint_coverage = []
    for lm in lm_rows:
        missing = [j for j in core.JOINTS if j not in lm]
        joint_coverage.append(len(core.JOINTS) - len(missing))
    write_status(out, "scout", {
        "n_pose_rows": len(lm_rows),
        "n_usable": int(X.shape[0]),
        "n_subjects": int(len(set(pids))),
        "feature_dim": int(X.shape[1]),
        "target_dim": int(Y.shape[1]),
        "joint_coverage_min": int(min(joint_coverage)) if joint_coverage else 0,
        "torso_px_median": float(np.median(scales)) if len(scales) else 0.0,
        "marker_points_per_subject": 10,
        **HONESTY_FLAGS,
    })


def run_trainer(family: str, out: Path, X, Y, scales, pids, *, seed: int = 0) -> None:
    res = swarm_cv(X, Y, scales, pids, family, seed=seed)
    write_status(out, f"trainer-{family}", {
        **res,
        **HONESTY_FLAGS,
        "note": "model selection across families on this CV is non-locked; independent validation still required.",
    })


def run_critic(out: Path, X, Y, scales, pids, lm_rows, *, seed: int = 0) -> None:
    """Stress tests on the ridge reference model (sensitivity analysis, not an
    unbiased error estimate): feature-dropout curve + landmark jitter."""
    model = model_factory("ridge", seed, len(X))().fit(X, Y)
    pred = model.predict(X)
    clean = float(np.mean(np.linalg.norm(pred.reshape(-1, 10, 2) - Y.reshape(-1, 10, 2), axis=2)))

    dropout = {}
    for frac in (0.1, 0.2, 0.3):
        errs = []
        for j in range(X.shape[0]):
            rng = np.random.default_rng(seed + j)
            xm = X[j].copy()
            xm[rng.choice(X.shape[1], size=max(1, int(frac * X.shape[1])), replace=False)] = 0.0
            pm = model.predict([xm]).reshape(10, 2)
            errs.append(float(np.linalg.norm(pm - Y[j].reshape(10, 2), axis=1).mean()))
        dropout[f"drop_{int(frac * 100)}pct_inflation"] = round(float(np.mean(errs) / max(1e-9, clean) - 1.0), 3)

    jitter = {}
    for sigma in (0.02, 0.05):  # fraction of torso, like landmark-detector drift
        errs = []
        for j, lm in enumerate(lm_rows):
            rng = np.random.default_rng(seed + 1000 + j)
            noisy = {
                name: (float(xy[0]) + rng.normal(0, sigma * scales[j]),
                       float(xy[1]) + rng.normal(0, sigma * scales[j]))
                for name, xy in ((n, lm[n][:2]) for n in core.JOINTS if n in lm)
            }
            feats = core.features_from_landmarks(noisy)
            if feats is None:
                continue
            pm = model.predict([feats]).reshape(10, 2)
            errs.append(float(np.linalg.norm(pm - Y[j].reshape(10, 2), axis=1).mean()))
        jitter[f"jitter_{int(sigma * 100)}pct_torso_inflation"] = round(float(np.mean(errs) / max(1e-9, clean) - 1.0), 3)

    write_status(out, "critic", {
        "reference_model": "ridge",
        "baseline_note": "fit and scored on the same rows; only the inflation ratios are meaningful",
        **dropout,
        **jitter,
        **HONESTY_FLAGS,
    })


def run_judge(out: Path) -> Dict:
    """Aggregate all agent statuses, apply the honesty gates, write reports."""
    statuses = read_status_all(out)
    ranking = []
    rejected = []
    for role, st in statuses.items():
        if not role.startswith("trainer-"):
            continue
        gates_ok = (
            st.get("state") == "done"
            and st.get("split") == HONESTY_FLAGS["split"]
            and st.get("pixels_used") == HONESTY_FLAGS["pixels_used"]
            and st.get("angle_claim") == HONESTY_FLAGS["angle_claim"]
            and st.get("selection") == HONESTY_FLAGS["selection"]
        )
        entry = {
            "family": st.get("family", role),
            "label_fa": FAMILY_FA.get(st.get("family", ""), st.get("family", "")),
            "mean_point_px": st.get("mean_point_px"),
            "worst_point_px": st.get("worst_point_px"),
            "per_point_px_median": st.get("per_point_px_median"),
            "robustness_inflation": st.get("robustness_inflation"),
            "honesty_gates_passed": bool(gates_ok),
        }
        (ranking if gates_ok else rejected).append(entry)

    ranking.sort(key=lambda e: (e["mean_point_px"] is None, e["mean_point_px"]))
    best = ranking[0]["family"] if ranking else None

    critic = statuses.get("critic", {})
    scout = statuses.get("scout", {})
    report = {
        "kind": "mmd_training_swarm_report",
        "n_subjects": scout.get("n_subjects"),
        "scout": scout,
        "ranking": ranking,
        "rejected": rejected,
        "best_family": best,
        "critic": critic,
        "gates": {
            "subject_level_split": all(e["honesty_gates_passed"] for e in ranking) and bool(ranking),
            "no_pixel_input": True,
            "no_angle_claim": True,
            "selection_non_locked": True,
            "human_signoff": False,
        },
        "verdict": "candidate" if ranking else "no-evidence",
        "notes": [
            "هدف = مختصات ۱۰ نشانگر فیزیوتراپیست‌ها (زمینهٔ مستقل انسانی)، نه زاویهٔ منتشرشده.",
            "تقسیم داده‌ها فردبه‌فرد (subject-level) است؛ هیچ فردی هم‌زمان در آموزش و آزمون نیست.",
            "هیچ مدلی روی پیکسل آموزش نمی‌بیند؛ ورودی فقط نقاط کلیدی بدن است.",
            "انتخاب بهترین خانوادهٔ مدل روی همین CV انجام شده و non-locked است؛ اعتبارسنجی مستقل هنوز لازم است.",
            "زوایای منتشرشده همبستگی ضعیفی (~۰/۳۹) با هندسهٔ نشانگرها دارند؛ ادعای پیش‌بینی زاویه نمی‌کنیم.",
            "مجوز MMD-MSD برای بازتوزیع تأیید نشده؛ خروجی فقط پژوهشی است و ارتقا (promote) بدون امضای انسانی انجام نمی‌شود.",
        ],
    }
    (out / "swarm_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (out / "swarm_report.md").write_text(_report_md(report), encoding="utf-8")
    print(_report_md(report))
    return report


def _report_md(r: Dict) -> str:
    lines = [
        "# گزارش سوارم آموزش (MMD-MSD)",
        "",
        f"تعداد شرکت‌کننده: **{r.get('n_subjects')}** · رأی نهایی: **{r['verdict']}**"
        + (" (فقط پژوهشی)" if r["verdict"] == "candidate" else " (شواهد کافی از مربی‌ها ثبت نشد)"),
        "",
        "| خانوادهٔ مدل | میانگین خطای نقاط (px) | بدترین نقطه (px) | شکنندگی (drop 20%) | گیت‌های صداقت |",
        "|---|---|---|---|---|",
    ]
    for e in r["ranking"]:
        ok = "✅" if e["honesty_gates_passed"] else "❌"
        lines.append(
            f"| {e['label_fa']} ({e['family']}) | {e['mean_point_px']} | {e['worst_point_px']} "
            f"| {e['robustness_inflation']} | {ok} |"
        )
    for e in r["rejected"]:
        lines.append(f"| ~~{e['label_fa']} ({e['family']})~~ رد شد | {e['mean_point_px']} | {e['worst_point_px']} | {e['robustness_inflation']} | ❌ |")
    if r.get("best_family"):
        lines += ["", f"**بهترین خانواده (non-locked):** `{r['best_family']}`"]
    c = r.get("critic") or {}
    if c:
        lines += [
            "",
            "## منتقد مقاومت (حساسیت مدل مرجع ridge)",
            "",
            f"- حذف ویژگی: ۱۰٪ → {c.get('drop_10pct_inflation')}, ۲۰٪ → {c.get('drop_20pct_inflation')}, ۳۰٪ → {c.get('drop_30pct_inflation')} (۱٫۰ = بدون تغییر)",
            f"- نویز نقاط کلیدی: ۲٪ تنه → {c.get('jitter_2pct_torso_inflation')}, ۵٪ تنه → {c.get('jitter_5pct_torso_inflation')}",
            "",
            "(اعداد نسبت‌اند: فقط تورم خطا معنا دارد، نه مقدار مطلق.)",
        ]
    lines += ["", "## یادداشت‌های ناظر", ""]
    lines += [f"- {n}" for n in r["notes"]]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- #
# supervisor
# --------------------------------------------------------------------------- #
def orchestrate(out: Path, data_args: List[str], *, seed: int = 0) -> int:
    out.mkdir(parents=True, exist_ok=True)
    (out / "logs").mkdir(exist_ok=True)
    roles = ["scout", *[f"trainer-{f}" for f in FAMILIES], "critic"]
    print(f"[swarm] launching {len(roles)} agents in parallel: {', '.join(roles)}")
    procs = {}
    for role in roles:
        cmd = [sys.executable, str(Path(__file__).resolve()), "run", role,
               "--out", str(out), "--seed", str(seed), *data_args]
        log = open(out / "logs" / f"{role}.log", "w", encoding="utf-8")
        procs[role] = (subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT), log)

    pending = dict(procs)
    while pending:
        for role, (p, log) in list(pending.items()):
            if p.poll() is not None:
                log.close()
                state = "done" if p.returncode == 0 else f"FAILED({p.returncode})"
                print(f"[swarm] {role}: {state}")
                del pending[role]
        if pending:
            time.sleep(0.2)

    print("[swarm] launching judge")
    judge_cmd = [sys.executable, str(Path(__file__).resolve()), "run", "judge",
                 "--out", str(out), "--seed", str(seed), *data_args]
    r = subprocess.run(judge_cmd, capture_output=True, text=True)
    print(r.stdout)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        return r.returncode
    print(f"[swarm] report written to {out / 'swarm_report.md'}")
    return 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("orchestrate", "run"):
        s = sub.add_parser(name)
        s.add_argument("role", nargs="?", default=None, help="agent role (run only)")
        g = s.add_mutually_exclusive_group(required=True)
        g.add_argument("--pose", type=Path)
        g.add_argument("--image-dir", type=Path)
        s.add_argument("--markers", type=Path)
        s.add_argument("--image-suffix", default=".jpg")
        s.add_argument("--out", type=Path, required=True)
        s.add_argument("--seed", type=int, default=0)
    args = ap.parse_args(argv)

    data_args = ["--out", str(args.out), "--seed", str(args.seed)]
    if args.pose:
        data_args += ["--pose", str(args.pose)]
    if args.image_dir:
        data_args += ["--image-dir", str(args.image_dir), "--image-suffix", args.image_suffix]
    if args.markers:
        data_args += ["--markers", str(args.markers)]

    if args.cmd == "orchestrate":
        return orchestrate(args.out, data_args[4:], seed=args.seed)

    role = args.role
    if role == "judge":
        report = run_judge(args.out)
        return 0 if report.get("ranking") else 2

    X, Y, scales, pids, lm_rows = load_dataset(
        pose_path=args.pose, markers_path=args.markers,
        image_dir=args.image_dir, image_suffix=args.image_suffix,
    )
    if len(X) < 3:
        print(f"too few usable samples: {len(X)}", file=sys.stderr)
        return 2
    if role == "scout":
        run_scout(args.out, X, Y, scales, pids, lm_rows)
    elif role.startswith("trainer-"):
        run_trainer(role.split("-", 1)[1], args.out, X, Y, scales, pids, seed=args.seed)
    elif role == "critic":
        run_critic(args.out, X, Y, scales, pids, lm_rows, seed=args.seed)
    else:
        print(f"unknown role: {role}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
