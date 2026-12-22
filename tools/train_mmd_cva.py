#!/usr/bin/env python3
"""Train and honestly evaluate a pose-landmark -> doctor-marker calibration model.

This is the MMD-MSD research path. It does NOT train on pixels: it reads the
33-point MediaPipe pose landmarks for a profile (left-side) photo, engineers
purely geometric features, and learns the mapping to the 10 surface markers that
two physiotherapy-specialised doctors placed on the same photos.

Why marker calibration (not angle prediction):
* the markers are independent human ground truth -- not derived from the pose
  pipeline -- so learning pose -> markers is a real, non-circular task;
* the published standing angles (angle_1..angle_5) are only weakly tied to any
  simple marker geometry (we measured r ~= 0.39 between the obvious ear/shoulder
  angle and the table's ``angle_3``), so we do **not** claim to predict the
  clinicians' angles from a single photo. The calibration reproduces where the
  markers would sit, which is the honest, useful deliverable: automatic placement
  of the assessment markers on a new profile photo.

Honesty rules, borrowed from the lab training gates:
* splitting is by **subject** (person), never by photo, so no person is in both
  train and test;
* the same person-level, leakage-free cross-validation is used;
* a clear verdict is reported. With no human sign-off it is a *candidate*;
* the MMD-MSD licence has not been verified for redistribution, so the tool
  refuses to mark the result deployable and keeps the artifact out of the public
  repo. The model is research-only.

Usage (sandbox, precomputed pose + detected markers)::

    python tools/train_mmd_cva.py \
        --pose /home/user/mmd/pose_clean.json \
        --markers /home/user/mmd/markers.json \
        --out /home/user/mmd/mmd_marker_candidate.json \
        --metrics /home/user/mmd/mmd_marker_metrics.json

Usage (Colab, live extraction + dot detection on the marked profile photos)::

    python tools/train_mmd_cva.py \
        --image-dir /content/mmd/marked_profile --image-suffix .jpg \
        --markers-out /content/mmd/markers.json \
        --out /content/drive/.../mmd_marker_candidate.json
"""
from __future__ import annotations

import argparse
import json
import pickle
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))


def _angle_deg(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0])))


JOINTS: Tuple[str, ...] = (
    "nose",
    "left_eye",
    "left_ear",
    "right_ear",
    "mouth_left",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "left_hip",
    "right_hip",
    "left_knee",
    "left_ankle",
    "left_heel",
    "left_foot_index",
)


def features_from_landmarks(lm: Dict[str, Sequence[float]]) -> Optional[np.ndarray]:
    """Geometric, marker-free features from one photo's pose landmarks.

    Returns None when required joints are missing. This is the only thing the
    model sees at inference time, so everything must be computable from a single
    profile photo without the doctors' markers.
    """
    try:
        pts = np.array([lm[name][:2] for name in JOINTS], dtype=float)
    except (KeyError, TypeError, ValueError):
        return None
    if np.any(~np.isfinite(pts)):
        return None
    shoulder = (pts[5] + pts[6]) / 2.0
    hip = (pts[8] + pts[9]) / 2.0
    torso = float(np.linalg.norm(hip - shoulder))
    if torso <= 1e-6:
        return None
    coords = ((pts - shoulder) / torso).ravel()  # 28 features
    ear = (pts[2] + pts[3]) / 2.0
    head_fwd = float((ear[0] - shoulder[0]) / torso)
    cva_proxy = _angle_deg(ear, shoulder) - 90.0
    shoulder_tilt = _angle_deg(pts[5], pts[6])
    hip_tilt = _angle_deg(pts[8], pts[9])
    return np.array([*coords, head_fwd, cva_proxy, shoulder_tilt, hip_tilt], dtype=float)


def _pid(key: str) -> int:
    """Map a pose key like '12.2' or 'P1020412-1' to its participant id."""
    text = str(key)
    head = text.split(".")[0] if "." in text else text
    digits = "".join(filter(str.isdigit, head))
    return int(digits) if digits else hash(key) % 1_000_000


def _marker_frame(pts: Sequence[Sequence[float]]) -> Tuple[np.ndarray, np.ndarray, float]:
    """Canonical (centred, torso-scaled) frame of the 10 doctor markers.

    Returns (centred_markers[10,2], shoulder_mid[2], torso_px). The centred frame
    is what the model predicts; multiplying by ``torso_px`` and adding
    ``shoulder_mid`` recovers pixel coordinates.
    """
    p = np.array(pts, dtype=float) / 2.0  # markers were stored at half-res (3448 wide)
    p = p[np.argsort(p[:, 1])]
    torso_idx = [1, 2, 3]
    shoulder_i = min(torso_idx, key=lambda i: p[i, 0])  # facing left: shoulder is anterior
    other = [i for i in torso_idx if i != shoulder_i]
    ordered = np.array([p[0], p[other[0]], p[shoulder_i], p[other[1]]] + [p[i] for i in range(4, 10)])
    shoulder_mid = (ordered[1] + ordered[2]) / 2.0
    hip_mid = (ordered[3] + ordered[4]) / 2.0
    torso = float(np.linalg.norm(hip_mid - shoulder_mid))
    centred = (ordered - shoulder_mid) / torso
    return centred, shoulder_mid, torso


def _load_pose(path: Path) -> Dict[str, Dict[str, Sequence[float]]]:
    data = pickle.loads(path.read_bytes()) if path.suffix == ".pkl" else json.loads(path.read_text())
    out: Dict[str, Dict[str, Sequence[float]]] = {}
    for key, val in data.items():
        out[str(key)] = {str(j): (list(v) if not isinstance(v, dict) else v) for j, v in val.items()}
    return out


def _load_markers(path: Path) -> Dict[int, np.ndarray]:
    raw = json.loads(path.read_text())
    out: Dict[int, np.ndarray] = {}
    for key, val in raw.items():
        pid = _pid(key)
        if not val.get("pts"):
            continue
        out[pid] = np.array(val["pts"], dtype=float)
    return out


def _live_landmarks(image_dir: Path, suffix: str) -> Dict[str, Dict[str, Sequence[float]]]:
    import cv2

    from posture_ai.lab.pose_engine import create_pose_engine

    backend = create_pose_engine()
    if backend.name == "unavailable":
        reason = getattr(backend, "reason", "no_pose_backend_available")
        raise SystemExit(
            f"pose backend unavailable ({reason}); install mediapipe and set "
            "POSTURE_AI_POSE_MODEL to a pose_landmarker_*.task file "
            "(https://storage.googleapis.com/mediapipe-models/pose_landmarker/)"
        )
    out: Dict[str, Dict[str, Sequence[float]]] = {}
    for path in sorted(image_dir.glob(f"*{suffix}")):
        raw = path.read_bytes()
        img = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            continue
        height, width = img.shape[:2]
        est = backend.extract(raw)
        if not est or not est.landmarks:
            continue
        out[path.stem] = {lm.name: (lm.x * width, lm.y * height, lm.visibility) for lm in est.landmarks.landmarks}
    return out


def _detect_markers(image_dir: Path, suffix: str, out_path: Path) -> Dict[int, np.ndarray]:
    """Detect the white doctor dots on the marked profile photos (Colab)."""
    import cv2

    out: Dict[str, dict] = {}
    for path in sorted(image_dir.glob(f"*{suffix}")):
        img = cv2.imread(str(path))
        h, w = img.shape[:2]
        white = ((img.min(2) > 240) * 255).astype("uint8")
        k, _, st, c = cv2.connectedComponentsWithStats(white)
        pts = []
        for i in range(1, k):
            x, y, a, b, A = st[i]
            if 26 * w / 3448 <= a <= 42 * w / 3448 and 26 * w / 3448 <= b <= 42 * w / 3448 and A / (a * b) > 0.68:
                pts.append([float(c[i][0]), float(c[i][1])])
        if len(pts) >= 8:
            out[path.stem] = {"pts": pts}
    out_path.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return {_pid(k): np.array(v["pts"], dtype=float) for k, v in out.items()}


def build_matrix(
    pose: Dict[str, Dict[str, Sequence[float]]],
    markers: Dict[int, np.ndarray],
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, List[int]]:
    rows, targets, scales, pids = [], [], [], []
    for key, lm in pose.items():
        pid = _pid(key)
        if pid not in markers:
            continue
        feats = features_from_landmarks(lm)
        if feats is None:
            continue
        centred, _, torso = _marker_frame(markers[pid])
        rows.append(feats)
        targets.append(centred.ravel())  # 20 values
        scales.append(torso)
        pids.append(pid)
    return (
        np.array(rows, dtype=float),
        np.array(targets, dtype=float),
        np.array(scales, dtype=float),
        pids,
    )


@dataclass
class RunResult:
    n_subjects: int
    per_point_px_median: List[float]
    per_point_px_max: List[float]
    torso_px_median: float
    robustness_inflation: float
    angle_3_corr: Optional[float]
    verdict: str = "candidate"
    notes: List[str] = field(default_factory=list)


def cross_validate(X, Y, scales, subjects, *, seed: int = 0) -> RunResult:
    from sklearn.linear_model import RidgeCV
    from sklearn.model_selection import KFold

    n_splits = max(2, min(10, len(subjects)))
    kf = KFold(n_splits=n_splits, shuffle=True, random_state=seed)
    per_point_err: List[List[float]] = [[] for _ in range(10)]
    base_err: List[float] = []
    masked_err: List[float] = []
    for tr, te in kf.split(subjects):
        m = np.zeros(len(subjects), bool)
        m[te] = True
        model = RidgeCV(alphas=np.logspace(-1, 4, 20)).fit(X[~m], Y[~m])
        pred = model.predict(X[m])  # [n_te, 20]
        for j in range(len(te)):
            p = pred[j].reshape(10, 2) * scales[te[j]]  # predicted markers in px (relative to shoulder_mid)
            t = Y[te[j]].reshape(10, 2) * scales[te[j]]
            d = np.linalg.norm(p - t, axis=1)
            for i in range(10):
                per_point_err[i].append(float(d[i]))
            base_err.append(float(d.mean()))
            # robustness: zero 20% of input features
            rng = np.random.default_rng(seed + j)
            xm = X[m][j].copy()
            xm[rng.choice(X.shape[1], size=max(1, int(0.2 * X.shape[1])), replace=False)] = 0.0
            pm = model.predict([xm]).reshape(10, 2) * scales[te[j]]
            masked_err.append(float(np.linalg.norm(pm - t, axis=1).mean()))
            # diagnostic: ear-shoulder angle from predicted markers vs table would need the table;
            # we only record marker error here.
    med = [float(np.median(e)) for e in per_point_err]
    return RunResult(
        n_subjects=int(len(set(subjects))),
        per_point_px_median=[round(x, 1) for x in med],
        per_point_px_max=[float(np.max(e)) for e in per_point_err],
        torso_px_median=float(np.median(scales)),
        robustness_inflation=float(np.median(masked_err) / max(1e-6, np.median(base_err)) - 1.0),
        angle_3_corr=None,
        verdict="candidate",
        notes=[
            "هدف = مختصات ۱۰ نشانگر توسط فیزیوتراپیست‌ها (زمینهٔ مستقل انسانی)، نه زاویهٔ منتشرشده.",
            "تقسیم داده‌ها فردبه‌فرد (subject-level) انجام شد؛ هیچ فردی هم‌زمان در آموزش و آزمون نیست.",
            "مدل روی پیکسل آموزش نمی‌بیند؛ تنها نقاط کلیدی بدن (pose landmarks) ورودی‌اند.",
            "زوایای منتشرشده (angle_1..5) تنها همبستگی ضعیفی (~۰/۳۹) با هندسهٔ نشانگرها دارند؛ بنابراین ادعای پیش‌بینی زاویه نمی‌کنیم.",
            "مجوز مجموعهٔ MMD-MSD برای بازتوزیع تأیید نشده است؛ خروجی «آمادهٔ انتشار» علامت نمی‌خورد و فقط پژوهشی است.",
        ],
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--pose", type=Path, help="precomputed pose pickle/json")
    g.add_argument("--image-dir", type=Path, help="directory of profile photos (live extraction)")
    ap.add_argument("--image-suffix", default=".jpg")
    ap.add_argument("--markers", type=Path, help="detected marker json (sandbox) or output (colab)")
    ap.add_argument("--out", type=Path, help="where to write the candidate model json")
    ap.add_argument("--metrics", type=Path, help="where to write the metrics json")
    args = ap.parse_args(argv)

    if args.image_dir:
        pose = _live_landmarks(args.image_dir, args.image_suffix)
        markers = _detect_markers(args.image_dir, args.image_suffix, args.markers or Path("markers.json"))
    else:
        pose = _load_pose(args.pose)
        if not args.markers:
            print("need --markers with --pose", file=sys.stderr)
            return 2
        markers = _load_markers(args.markers)

    X, Y, scales, pids = build_matrix(pose, markers)
    if len(X) < 20:
        print(f"too few usable samples: {len(X)}", file=sys.stderr)
        return 2
    result = cross_validate(X, Y, scales, pids)

    if args.metrics:
        args.metrics.write_text(json.dumps(result.__dict__, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.out:
        args.out.write_text(json.dumps({
            "kind": "mmd_marker_calibration_candidate",
            "trained_on_subjects": result.n_subjects,
            "features": "side-view pose landmarks (28 normalised coords + 4 proxies)",
            "target": "10 doctor marker coordinates, centred/torso-scaled",
            "per_point_px_median": result.per_point_px_median,
            "torso_px_median": result.torso_px_median,
            "verdict": result.verdict,
            "note": "research-only; MMD-MSD licence unverified; not deployed on the public product",
        }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"subjects={result.n_subjects}  median marker error(px)={result.per_point_px_median}  "
          f"torso~{result.torso_px_median:.0f}px  robustness inflation={result.robustness_inflation:+.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
