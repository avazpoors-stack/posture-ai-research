#!/usr/bin/env python3
"""Turn a private photo archive into a face-free training set.

    python tools/private_dataset.py inspect  --zip photos.zip --out DIR
    python tools/private_dataset.py convert  --zip photos.zip --out DIR --consent-all
    python tools/private_dataset.py manifest --out DIR --labels balanced,shoulder_offset

The order inside ``convert`` matters: landmarks are measured on the original
photo, in memory, and only then is the black-on-white silhouette written. Pose
estimation on a silhouette can swap left and right, so it is never done here.
Originals are read straight from the archive and never extracted to disk.

Written under ``--out`` (refused if it is inside the repository)::

    private/index.csv    original name -> sample id, person, consent. Never share.
    silhouettes/*.png    black body, white background, no metadata
    samples.jsonl        landmarks, view, quality and geometry of each photo
    labels.csv           one row per usable front photo; a human fills ``label``
    manifest.json        input of ``posture_ai.lab.training.cli``

Silhouettes and landmarks are pseudonymous, not anonymous: keep them private.
``convert`` can be repeated after an interruption; finished samples are skipped.
Exit codes: 0 success, 2 bad input, 3 output inside the repository, 4 no usable row.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
import zipfile
from collections import Counter
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image  # noqa: E402

try:  # HEIC/HEIF (iPhone photos) are decoded via pillow-heif; pip install pillow-heif.
    import pillow_heif

    pillow_heif.register_heif_opener()
except ImportError:  # HEIC files then fail the decode check with a clear skip reason.
    pillow_heif = None

from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from posture_ai.lab.image_service import DEFAULT_MAX_IMAGE_BYTES, image_sha256  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend, create_pose_engine, export_landmarks  # noqa: E402
from posture_ai.lab.silhouette_engine import binarize, silhouette_image  # noqa: E402
from posture_ai.lab.training.dataset import DatasetError, audit, split_by_subject  # noqa: E402
from posture_ai.lab.training.evaluation import GateSpec  # noqa: E402
from posture_ai.lab.training.features import FEATURE_IDS  # noqa: E402
from posture_ai.lab.view_assignment import assign_view  # noqa: E402

PHOTO_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".avif", ".tif", ".tiff", ".bmp"}
VIEW_FOLDERS = {"front", "side", "back", "left", "right", "جلو", "پهلو", "جانبی", "پشت", "چپ", "راست"}
INDEX_FIELDS = ("sample_id", "source", "person", "consent")
LABEL_FIELDS = ("sample_id", "silhouette", "label")


def guard_out(path: str) -> Path:
    resolved = Path(path).expanduser().resolve()
    if resolved == ROOT or ROOT in resolved.parents:
        print("خروجی نباید داخل مخزن باشد؛ مخزن عمومی است.", file=sys.stderr)
        raise SystemExit(3)
    return resolved


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.is_file():
        return []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [{key: (value or "").strip() for key, value in row.items() if key} for row in csv.DictReader(handle)]


def write_csv(path: Path, fields: tuple[str, ...], rows: list[dict[str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def read_samples(out: Path) -> list[dict]:
    """Finished samples; a line cut short by a disconnect is ignored and redone."""
    path = out / "samples.jsonl"
    samples: list[dict] = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.is_file() else []:
        try:
            samples.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return samples


class PhotoArchive:
    """One or more zip parts of the same collection, read as a single archive."""

    def __init__(self, paths: list[str]) -> None:
        self._parts: list[zipfile.ZipFile] = []
        self._owner: dict[str, zipfile.ZipFile] = {}
        try:
            for path in paths:
                part = zipfile.ZipFile(Path(path).expanduser())
                self._parts.append(part)
                for info in part.infolist():
                    self._owner.setdefault(info.filename, part)
        except (OSError, zipfile.BadZipFile):
            self.__exit__()
            raise

    def __enter__(self) -> "PhotoArchive":
        return self

    def __exit__(self, *_exc: object) -> None:
        for part in self._parts:
            part.close()

    def infolist(self) -> list[zipfile.ZipInfo]:
        return [part.getinfo(name) for name, part in self._owner.items()]

    def getinfo(self, name: str) -> zipfile.ZipInfo:
        return self._owner[name].getinfo(name)

    def read(self, name: str) -> bytes:
        return self._owner[name].read(name)


def archive_files(archive: PhotoArchive) -> list[zipfile.ZipInfo]:
    return [
        info
        for info in archive.infolist()
        if not info.is_dir()
        and "__MACOSX" not in info.filename
        and not PurePosixPath(info.filename).name.startswith(".")
    ]


def person_codes(names: list[str]) -> dict[str, str]:
    """A code per person folder, or nothing when folders do not mean people."""
    folders = {name: PurePosixPath(name).parts[:-1] for name in names}
    while folders and all(folders.values()) and len({parts[0] for parts in folders.values()}) == 1:
        folders = {name: parts[1:] for name, parts in folders.items()}
    heads = {parts[0] for parts in folders.values() if parts}
    if len(heads) < 2 or {head.lower() for head in heads} & VIEW_FOLDERS:
        return {}
    codes = {head: f"p{position:03d}" for position, head in enumerate(sorted(heads), start=1)}
    return {name: codes[parts[0]] for name, parts in folders.items() if parts}


def cmd_inspect(args: argparse.Namespace, archive: PhotoArchive, out: Path) -> int:
    files = archive_files(archive)
    photos = [info for info in files if PurePosixPath(info.filename).suffix.lower() in PHOTO_SUFFIXES]
    print("نوع فایل‌ها:", dict(Counter(PurePosixPath(info.filename).suffix.lower() or "-" for info in files)))
    if not photos:
        print("هیچ عکسی در آرشیو نیست.", file=sys.stderr)
        return 2
    index_path = out / "private" / "index.csv"
    rows = read_csv(index_path)
    if rows:
        print("index.csv از قبل هست و دست نخورد.")
    else:
        names = sorted(info.filename for info in photos)
        codes = person_codes(names)
        rows = [
            {"sample_id": f"s{position:04d}", "source": name, "person": codes.get(name, ""), "consent": ""}
            for position, name in enumerate(names, start=1)
        ]
        write_csv(index_path, INDEX_FIELDS, rows)
    people = Counter(row["person"] for row in rows if row["person"])
    print(f"عکس: {len(rows)} · نفر: {len(people)} · بدون کد نفر: {sum(not row['person'] for row in rows)}")
    if people:
        print("تعداد عکس هر نفر:", dict(sorted(people.items())))
    print(f"ستون person را بازبینی کن: {index_path}")
    return 0


def convert_one(data: bytes, row: dict[str, str], out: Path, backend, segmenter, max_side: int) -> dict:
    report = analyze_image(data, pose_backend=backend, use_vision=False, segmenter=segmenter)
    landmarks = report.pose.landmarks if report.pose is not None else None
    view = assign_view(landmarks).view
    silhouette = ""
    if report.silhouette_mask is not None and report.silhouette is not None and report.silhouette.available:
        mask = report.silhouette_mask.copy()
        mask.thumbnail((max_side, max_side), Image.Resampling.BILINEAR)
        silhouette = f"silhouettes/{row['sample_id']}.png"
        (out / "silhouettes").mkdir(exist_ok=True)
        silhouette_image(binarize(mask)).convert("1").save(out / silhouette)
    # F01–L02 are front-view formulas; another view must not feed the same columns.
    features = (
        {item.measurement_id: item.value for item in report.measurements if item.is_valid and item.measurement_id in FEATURE_IDS}
        if view == "front"
        else {}
    )
    return {
        "sample_id": row["sample_id"],
        "image_sha256": image_sha256(data),
        "view": view,
        "quality": report.quality.status.value,
        "reasons": list(report.quality.reasons),
        "silhouette": silhouette,
        "features": features,
        "landmarks": export_landmarks(landmarks) if landmarks is not None else None,
    }


def cmd_convert(args: argparse.Namespace, archive: PhotoArchive, out: Path, segmenter=None) -> int:
    index_path = out / "private" / "index.csv"
    rows = read_csv(index_path)
    if not rows:
        print("اول inspect را اجرا کن.", file=sys.stderr)
        return 2
    if args.consent_all:
        for row in rows:
            # An explicit refusal always wins over the blanket declaration.
            row["consent"] = row["consent"] or "yes"
        write_csv(index_path, INDEX_FIELDS, rows)
    backend = JsonLandmarkBackend(args.landmarks) if args.landmarks else create_pose_engine()
    ready, reason = backend.available()
    if not ready:
        print(f"موتور نقاط بدن در دسترس نیست: {reason}", file=sys.stderr)
        return 2

    samples = read_samples(out)
    # Engine-level failures are redone after a fix; photo-level q1 rows stay skipped.
    samples = [
        item
        for item in samples
        if not any(str(reason).startswith(("pose_backend_unavailable", "pose_backend_error")) for reason in item.get("reasons", []))
    ]
    done = {item["sample_id"] for item in samples}
    hashes = {item["image_sha256"] for item in samples if item["image_sha256"]}
    skipped: Counter[str] = Counter()
    samples_path = out / "samples.jsonl"
    # Rewriting first drops a half-written last line before anything is appended.
    samples_path.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in samples), encoding="utf-8")
    with samples_path.open("a", encoding="utf-8") as handle:
        for position, row in enumerate(rows, start=1):
            if row["sample_id"] in done:
                continue
            if row["consent"].lower() != "yes":
                skipped["no_consent"] += 1
                continue
            try:
                if archive.getinfo(row["source"]).file_size > DEFAULT_MAX_IMAGE_BYTES:
                    skipped["image_too_large"] += 1
                    continue
                data = archive.read(row["source"])
            except (KeyError, RuntimeError, zipfile.BadZipFile):
                skipped["unreadable_entry"] += 1
                continue
            if image_sha256(data) in hashes:
                skipped["duplicate"] += 1
                continue
            sample = convert_one(data, row, out, backend, segmenter, args.max_side)
            hashes.add(sample["image_sha256"])
            samples.append(sample)
            handle.write(json.dumps(sample, ensure_ascii=False) + "\n")
            handle.flush()
            print(f"[{position}/{len(rows)}] {sample['sample_id']} {sample['view']} {sample['quality']}")

    known = {row["sample_id"]: row["label"] for row in read_csv(out / "labels.csv")}
    usable = [item for item in samples if item["features"]]
    write_csv(
        out / "labels.csv",
        LABEL_FIELDS,
        [{**item, "label": known.get(item["sample_id"], "")} for item in usable],
    )
    print("نماها:", dict(Counter(item["view"] for item in samples)))
    print("کیفیت:", dict(Counter(item["quality"] for item in samples)))
    print("دلیل افت کیفیت:", dict(Counter(reason for item in samples for reason in item["reasons"])))
    print("رد شده:", dict(skipped))
    print(f"سیلوئت: {sum(bool(item['silhouette']) for item in samples)} · نمای جلوی قابل آموزش: {len(usable)}")
    return 0 if samples else 4


def cmd_manifest(args: argparse.Namespace, out: Path) -> int:
    label_space = [item.strip() for item in args.labels.split(",") if item.strip()]
    index = {row["sample_id"]: row for row in read_csv(out / "private" / "index.csv")}
    labels = {row["sample_id"]: row["label"] for row in read_csv(out / "labels.csv")}
    subjects: dict[str, list[dict]] = {}
    skipped: Counter[str] = Counter()
    for sample in read_samples(out):
        row = index.get(sample["sample_id"], {})
        label = labels.get(sample["sample_id"], "")
        if row.get("consent", "").lower() != "yes":
            skipped["no_consent"] += 1
        elif not sample["features"]:
            skipped["not_a_usable_front_photo"] += 1
        elif not row.get("person"):
            skipped["no_person"] += 1
        elif not label:
            skipped["no_label"] += 1
        else:
            subjects.setdefault(row["person"], []).append(
                {key: sample[key] for key in ("sample_id", "image_sha256", "features")} | {"label": label}
            )
    print("کنار گذاشته شد:", dict(skipped))
    if not subjects:
        print("هیچ ردیف برچسب‌داری نیست؛ manifest ساخته نشد.", file=sys.stderr)
        return 4
    manifest = {
        "dataset_id": "private-photos",
        "version": "1.0.0",
        "license": "consent-form",
        "source": "participant photos, consent held by operator",
        "approved_for_training": args.approve,
        "label_space": label_space,
        "subjects": [
            {"subject_key": key, "consent": True, "samples": items} for key, items in sorted(subjects.items())
        ],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    dataset = audit(manifest)
    for issue in dataset.issues:
        print(f"[{issue.severity}] {issue.code} {issue.subject_key} {issue.sample_id}")
    print("برچسب‌ها:", dict(Counter(sample.label for sample in dataset.samples)))
    spec = GateSpec()
    try:
        test = len(split_by_subject(dataset)["test"])
        print(
            f"نفر: {len(dataset.subjects)} از حداقل {spec.min_subjects} · "
            f"نمونهٔ آزمون: {test} از حداقل {spec.min_test_samples}"
        )
    except DatasetError as exc:
        print(exc.message_fa)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Private photo archive -> silhouettes, landmarks, manifest")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "convert", "manifest"):
        command = sub.add_parser(name)
        command.add_argument("--out", required=True, help="private folder outside the repository")
        if name != "manifest":
            command.add_argument("--zip", required=True, nargs="+", help="the archive, or all of its parts")
        if name == "convert":
            command.add_argument("--consent-all", action="store_true", help="operator declares consent for every row not marked otherwise")
            command.add_argument("--max-side", type=int, default=1024, help="longest side of the saved silhouette")
            command.add_argument("--landmarks", default="", help="replay a landmark JSON instead of pose estimation")
        if name == "manifest":
            command.add_argument("--labels", required=True, help="comma-separated label space")
            command.add_argument("--approve", action="store_true", help="operator approves this set for training")
    return parser


def main(argv: list[str] | None = None, *, segmenter=None) -> int:
    args = build_parser().parse_args(argv)
    out = guard_out(args.out)
    if args.command == "manifest":
        return cmd_manifest(args, out)
    try:
        with PhotoArchive(args.zip) as archive:
            if args.command == "inspect":
                return cmd_inspect(args, archive, out)
            return cmd_convert(args, archive, out, segmenter)
    except (OSError, zipfile.BadZipFile) as exc:
        print(f"آرشیو خوانا نیست: {type(exc).__name__}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
