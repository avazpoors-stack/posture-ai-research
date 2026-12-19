#!/usr/bin/env python3
"""انتشار یک مدل `.task` برای دانلود در اپ — یک دستور، بدون ویرایش دستی.

    python3 server/models/publish_model.py --file ~/Downloads/gemma3-1b-it-int4.task
    python3 server/models/publish_model.py --file path/to/model.task --id my-model \\
        --name-fa "مدل روایت فارسی" --license "Gemma Terms of Use" --min-ram-mb 4096
    python3 server/models/publish_model.py --list        # چه چیزی منتشر شده؟
    python3 server/models/publish_model.py --remove my-model

چرا این ابزار: سرور حجم و SHA-256 را از خودِ فایل حساب می‌کند، پس کاربر فقط
باید فایل را بگذارد. اگر پسوند `.task` نباشد یا بسته سالم نباشد، هشدار
می‌دهد — مدلی که روی گوشی اجرا نمی‌شود نباید «قابل دانلود» نشان داده شود.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import zipfile
from pathlib import Path

DEFAULT_LICENSE = "unknown"
TASK_SIGNATURE = b"PK\x03\x04"
# ورودی‌هایی که MediaPipe LLM Inference داخل بستهٔ .task لازم دارد.
REQUIRED_HINTS = ("TF_LITE_PREFILL_DECODE", "TOKENIZER_MODEL", "METADATA")


def _load(models_dir: Path) -> list[dict]:
    path = models_dir / "manifest.json"
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []


def _save(models_dir: Path, entries: list[dict]) -> Path:
    path = models_dir / "manifest.json"
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def _check_task(path: Path) -> list[str]:
    problems: list[str] = []
    if path.suffix.lower() != ".task":
        problems.append(
            f"پسوند «{path.suffix or '—'}» است؛ گوشی فقط «.task» (بستهٔ MediaPipe) را اجرا می‌کند."
        )
    with path.open("rb") as handle:
        head = handle.read(4)
    if head != TASK_SIGNATURE:
        problems.append("فایل امضای ZIP ندارد؛ بستهٔ .task سالم نیست.")
        return problems
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
    except zipfile.BadZipFile:
        problems.append("فایل ZIP خراب است.")
        return problems
    joined = "\n".join(names)
    missing = [hint for hint in REQUIRED_HINTS if hint not in joined]
    if missing:
        problems.append("این ورودی‌ها در بسته نیست: " + "، ".join(missing))
    return problems


def _slug(text: str) -> str:
    keep = [ch if (ch.isalnum() or ch in "-_") else "-" for ch in text.lower()]
    slug = "".join(keep).strip("-")
    while "--" in slug:
        slug = slug.replace("--", "-")
    return slug or "model"


def publish(args: argparse.Namespace) -> int:
    models_dir = Path(args.models_dir).resolve()
    source = Path(args.file).expanduser().resolve()
    if not source.is_file():
        print(f"فایل پیدا نشد: {source}", file=sys.stderr)
        return 2
    if source.stat().st_size == 0:
        print("فایل خالی است؛ مدلی برای انتشار وجود ندارد.", file=sys.stderr)
        return 2

    problems = _check_task(source)
    for problem in problems:
        print(f"هشدار: {problem}")
    if problems and not args.force:
        print("متوقف شد. اگر باز هم می‌خواهی منتشر کنی: --force")
        return 1
    if source.suffix.lower() != ".task" and not args.force:
        return 1

    models_dir.mkdir(parents=True, exist_ok=True)
    target = models_dir / source.name
    if target != source:
        shutil.copy2(source, target)
        print(f"کپی شد: {target}")

    entries = _load(models_dir)
    model_id = args.id or _slug(source.stem)
    entry = {
        "id": model_id,
        "name_fa": args.name_fa or source.stem,
        "file": source.name,
        "license": args.license or DEFAULT_LICENSE,
        "kind": "llm",
        "min_ram_mb": args.min_ram_mb,
        "description_fa": args.description_fa
        or "روی خود گوشی اجرا می‌شود؛ فقط برای توضیح روان برنامه.",
    }
    replaced = False
    for index, item in enumerate(entries):
        if item.get("id") == model_id:
            entries[index] = entry
            replaced = True
            break
    if not replaced:
        entries.append(entry)
    path = _save(models_dir, entries)
    size = target.stat().st_size
    print(f"ثبت شد در {path}")
    print(f"  شناسه: {model_id}")
    print(f"  فایل: {target.name} ({size / (1024 * 1024):.1f} مگابایت)")
    print("حالا سرور را ری‌استارت کن؛ در اپ «مربی هوشمند → مدل‌ها» دکمهٔ دانلود فعال می‌شود.")
    return 0


def show(models_dir: Path) -> int:
    entries = _load(models_dir)
    if not entries:
        print("هنوز هیچ مدلی منتشر نشده است.")
        return 0
    print(f"{len(entries)} مدل در manifest:")
    for item in entries:
        file_path = models_dir / str(item.get("file", ""))
        state = "روی سرور هست" if file_path.is_file() else "فایلش نیست (دکمهٔ دانلود غیرفعال)"
        print(f"  • {item.get('id')} — {item.get('name_fa')} — {state}")
    return 0


def remove(models_dir: Path, model_id: str) -> int:
    entries = _load(models_dir)
    kept = [item for item in entries if item.get("id") != model_id]
    if len(kept) == len(entries):
        print(f"مدلی با شناسهٔ {model_id} در manifest نبود.", file=sys.stderr)
        return 1
    _save(models_dir, kept)
    print(f"«{model_id}» از فهرست حذف شد (فایل روی دیسک دست‌نخورده ماند).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--models-dir", default=str(Path(__file__).resolve().parent),
                        help="پوشهٔ مدل‌ها (پیش‌فرض: پوشهٔ همین فایل)")
    parser.add_argument("--file", help="مسیر فایل .task برای انتشار")
    parser.add_argument("--id", default="", help="شناسهٔ مدل (پیش‌فرض از نام فایل)")
    parser.add_argument("--name-fa", default="", help="نام نمایشی فارسی")
    parser.add_argument("--license", default="", help="نام مجوز (مثلاً Gemma Terms of Use)")
    parser.add_argument("--min-ram-mb", type=int, default=2048, help="حداقل حافظهٔ گوشی")
    parser.add_argument("--description-fa", default="", help="توضیح کوتاه فارسی")
    parser.add_argument("--force", action="store_true", help="حتی با هشدار هم منتشر کن")
    parser.add_argument("--list", action="store_true", help="فهرست مدل‌های منتشرشده")
    parser.add_argument("--remove", metavar="MODEL_ID", help="حذف یک مدل از فهرست")
    args = parser.parse_args(argv)

    models_dir = Path(args.models_dir).resolve()
    if args.list:
        return show(models_dir)
    if args.remove:
        return remove(models_dir, args.remove)
    if not args.file:
        parser.error("یا --file بده یا --list/--remove")
    return publish(args)


if __name__ == "__main__":
    raise SystemExit(main())
