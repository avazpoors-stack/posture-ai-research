#!/usr/bin/env python3
"""Compare the two segmentation backends on our *own* protocol photos.

The two methods stay independent: every run below uses exactly one backend, the
backend name travels with the result, and nothing is merged. This tool only
measures; it never changes a default, a threshold or a registry flag.

What is measured (see docs/LAB_MVP_FA.md §۴.۳ for the protocol):

* **failure rate** — how often a backend ends in ``not_assessable`` and why;
* **limb coverage** — share of the eleven key landmarks that fall inside the mask,
  plus the mask band profile (relative trunk width at fixed heights);
* **boundary agreement with landmarks** — relative deviation between the mask's
  shoulder/hip band width and the landmark distance in the same image. This is a
  *proxy*: the landmarks come from the same MediaPipe pipeline, so it is not an
  independent reference;
* **boundary agreement with a manual outline** — IoU against a polygon the
  operator drew by hand (``--outlines outlines.json``). This is the independent
  check; without such a file the report says so instead of pretending;
* **stability across clothing** — coefficient of variation of the normalised
  metrics inside a subject group where the outfits differ.

    python tools/compare_segmentation_protocol.py --images ~/protocol_shots \\
        --groups groups.json --outlines outlines.json --out /tmp/seg_compare

``groups.json``: ``{"img1.jpg": {"subject_id": "s01", "outfit_id": "a"}, ...}``
``outlines.json``: ``{"img1.jpg": [[x, y], [x, y], ...]}`` (image pixels, one polygon)
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image, ImageDraw  # noqa: E402

from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from posture_ai.lab.silhouette_engine import SEGMENTATION_BACKENDS, mask_iou  # noqa: E402

KEY_LANDMARKS = (
    "nose", "left_ear", "right_ear", "left_shoulder", "right_shoulder",
    "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle",
)
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}


def _landmark_width(landmarks, left: str, right: str, axis: str) -> float | None:
    a, b = landmarks.get(left), landmarks.get(right)
    if a is None or b is None or a.visibility < 0.6 or b.visibility < 0.6:
        return None
    return abs(a.x - b.x) if axis == "x" else abs(a.y - b.y)


def _landmark_containment(mask: Image.Image, landmarks) -> float | None:
    """Share of key landmarks that fall inside the mask (limb coverage proxy)."""
    if landmarks is None:
        return None
    width, height = mask.size
    if width == 0 or height == 0:
        return None
    pixels = mask.load()
    inside = total = 0
    for name in KEY_LANDMARKS:
        item = landmarks.get(name)
        if item is None or item.visibility < 0.6:
            continue
        total += 1
        x = min(width - 1, max(0, int(item.x * width)))
        y = min(height - 1, max(0, int(item.y * height)))
        if pixels[x, y] > 127:
            inside += 1
    return round(inside / total, 4) if total else None


def _outline_iou(mask: Image.Image, polygon: list[list[float]] | None) -> float | None:
    if not polygon or len(polygon) < 3:
        return None
    reference = Image.new("L", mask.size, 0)
    ImageDraw.Draw(reference).polygon([tuple(point) for point in polygon], fill=255)
    return mask_iou(mask, reference)


def _relative_deviation(mask_ratio: float | None, landmark_ratio: float | None) -> float | None:
    if mask_ratio is None or landmark_ratio in (None, 0):
        return None
    return round(abs(mask_ratio - landmark_ratio) / landmark_ratio, 4)


def measure_image(path: Path, backend: str, outline: list[list[float]] | None = None) -> dict:
    raw = path.read_bytes()
    report = analyze_image(raw, use_vision=False, segmentation_backend=backend)
    entry: dict = {
        "image": path.name,
        "backend": backend,
        "status": report.status.value,
        "quality": report.quality.status.value,
        "silhouette_status": report.silhouette.status if report.silhouette else "disabled",
        "silhouette_reason": report.silhouette.reason if report.silhouette else None,
        "pose_status": report.pose.status,
        "mask_iou_with_outline": None,
        "landmark_containment": None,
        "shoulder_width_deviation": None,
        "hip_width_deviation": None,
    }
    if report.silhouette is None or not report.silhouette.available or report.silhouette_mask is None:
        return entry

    silhouette = report.silhouette
    entry.update(
        {
            "coverage": silhouette.coverage,
            "shoulder_width_ratio": silhouette.shoulder_width_ratio,
            "hip_width_ratio": silhouette.hip_width_ratio,
            "symmetry": silhouette.symmetry_score,
            "fill": silhouette.fill_ratio,
            "centroid_offset": silhouette.centroid_offset_ratio,
            "band_profile": list(silhouette.band_profile),
        }
    )
    landmarks = report.pose.landmarks if report.pose.available else None
    entry["landmark_containment"] = _landmark_containment(report.silhouette_mask, landmarks)
    entry["mask_iou_with_outline"] = _outline_iou(report.silhouette_mask, outline)

    if landmarks is not None:
        body_height = abs(
            (landmarks.get("left_ankle").y if landmarks.get("left_ankle") else 0.95)
            - (landmarks.get("nose").y if landmarks.get("nose") else 0.1)
        ) or 1.0
        shoulder = _landmark_width(landmarks, "left_shoulder", "right_shoulder", "x")
        hip = _landmark_width(landmarks, "left_hip", "right_hip", "x")
        entry["shoulder_width_deviation"] = _relative_deviation(
            silhouette.shoulder_width_ratio, None if shoulder is None else shoulder / body_height
        )
        entry["hip_width_deviation"] = _relative_deviation(
            silhouette.hip_width_ratio, None if hip is None else hip / body_height
        )
    return entry


def summarize(records: list[dict]) -> dict:
    """Aggregate per backend: failure rate and the measured quality proxies."""
    summary: dict[str, dict] = {}
    for backend in sorted({item["backend"] for item in records}):
        rows = [item for item in records if item["backend"] == backend]
        usable = [item for item in rows if item.get("coverage") is not None]
        failures: dict[str, int] = {}
        for item in rows:
            if item.get("coverage") is None:
                reason = item.get("silhouette_reason") or item.get("silhouette_status") or "unknown"
                failures[reason] = failures.get(reason, 0) + 1

        def values(key: str) -> list[float]:
            return [item[key] for item in usable if item.get(key) is not None]

        summary[backend] = {
            "images": len(rows),
            "usable": len(usable),
            "failure_rate": round(1 - len(usable) / len(rows), 4) if rows else None,
            "failure_reasons": failures,
            "landmark_containment_mean": round(statistics.fmean(values("landmark_containment")), 4)
            if values("landmark_containment")
            else None,
            "shoulder_width_deviation_mean": round(statistics.fmean(values("shoulder_width_deviation")), 4)
            if values("shoulder_width_deviation")
            else None,
            "hip_width_deviation_mean": round(statistics.fmean(values("hip_width_deviation")), 4)
            if values("hip_width_deviation")
            else None,
            "outline_iou_mean": round(statistics.fmean(values("mask_iou_with_outline")), 4)
            if values("mask_iou_with_outline")
            else None,
            "outline_images": len(values("mask_iou_with_outline")),
        }
    return summary


def group_stability(records: list[dict], groups: dict[str, dict]) -> dict:
    """Stability across clothing: dispersion of normalised metrics per subject."""
    result: dict[str, dict] = {}
    for backend in sorted({item["backend"] for item in records}):
        per_subject: dict[str, list[dict]] = {}
        for item in records:
            if item["backend"] != backend or item.get("coverage") is None:
                continue
            meta = groups.get(item["image"])
            if not meta:
                continue
            per_subject.setdefault(str(meta.get("subject_id")), []).append(item)

        subjects: dict[str, dict] = {}
        for subject, rows in per_subject.items():
            outfits = {str((groups.get(row["image"]) or {}).get("outfit_id")) for row in rows}
            entry: dict = {"images": len(rows), "outfits": sorted(outfits)}
            for key in ("shoulder_width_ratio", "hip_width_ratio", "symmetry"):
                values = [row[key] for row in rows if row.get(key) is not None]
                if len(values) >= 2 and statistics.fmean(values):
                    entry[f"{key}_cv"] = round(statistics.pstdev(values) / statistics.fmean(values), 4)
            entry["evaluable"] = len(outfits) >= 2
            subjects[subject] = entry
        result[backend] = subjects
    return result


def _decision(summary: dict) -> list[str]:
    """Plain-language reading of the numbers; no automatic default change."""
    notes: list[str] = []
    for backend, data in summary.items():
        if not data["images"]:
            continue
        note = f"{backend}: نرخ شکست {data['failure_rate']}"
        if data["outline_iou_mean"] is not None:
            note += f"، IoU با خط دستی {data['outline_iou_mean']} (روی {data['outline_images']} تصویر)"
        else:
            note += "، بدون خط دستی (دقت مرز مستقل سنجیده نشد)"
        notes.append(note)
    notes.append("تصمیم دربارهٔ روش پیش‌فرض فقط پس از این ارزیابی و با ثبت تاریخ گرفته می‌شود.")
    return notes


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare segmentation backends on protocol photos")
    parser.add_argument("--images", type=Path, required=True)
    parser.add_argument("--groups", type=Path, default=None)
    parser.add_argument("--outlines", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=Path("/tmp/seg_compare"))
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--backends", nargs="*", default=list(SEGMENTATION_BACKENDS))
    args = parser.parse_args(argv)

    if not args.images.is_dir():
        print(f"images folder not found: {args.images}", file=sys.stderr)
        return 2
    groups = json.loads(args.groups.read_text(encoding="utf-8")) if args.groups else {}
    outlines = json.loads(args.outlines.read_text(encoding="utf-8")) if args.outlines else {}

    files = sorted(path for path in args.images.iterdir() if path.suffix.lower() in IMAGE_SUFFIXES)
    if args.limit is not None:
        files = files[: args.limit]
    if not files:
        print("no images found", file=sys.stderr)
        return 2

    records: list[dict] = []
    for backend in args.backends:
        if backend not in SEGMENTATION_BACKENDS:
            print(f"unknown backend: {backend}", file=sys.stderr)
            return 2
        for path in files:
            records.append(measure_image(path, backend, outlines.get(path.name)))

    payload = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "images": [path.name for path in files],
        "groups_provided": bool(groups),
        "outlines_provided": bool(outlines),
        "backends": args.backends,
        "records": records,
        "summary": summarize(records),
        "stability": group_stability(records, groups),
        "notes": _decision(summarize(records)),
        "independence_note": (
            "Two backends are reported separately; no mask is merged here. "
            "Landmark deviation is a proxy, not an independent reference."
        ),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "segmentation_comparison.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(payload["summary"], ensure_ascii=False, indent=2))
    print("\n".join(payload["notes"]))
    print(f"\nwrote {args.out / 'segmentation_comparison.json'}")
    if not groups:
        print("warning: no groups file, stability across clothing was not measured")
    if not outlines:
        print("warning: no outlines file, independent boundary accuracy was not measured")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
