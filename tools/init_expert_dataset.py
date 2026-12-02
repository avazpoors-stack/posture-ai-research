#!/usr/bin/env python3
"""Create (or validate) the expert-labelled dataset skeleton outside the repository.

The skeleton holds the protocol, the consent template and an empty ``labels.csv``
whose header matches ``datasets/expert/schema.json``. No photo, no name and no
contact detail ever lives in the repository.

    python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert
    python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert --validate
    python -m tools.init_expert_dataset --root ... --dry-run     # prints the plan only

Exit codes: 0 ok, 2 bad arguments/path, 4 validation failed.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "datasets" / "expert" / "schema.json"

README_FA = """# مجموعهٔ متخصص — Posture AI

این پوشه بیرون از Git است و هیچ تصویری از آن در مخزن نوشته نمی‌شود.

## قواعد
1. کد آزمودنی شبه‌نام است (`S001`, `S002`, ...)؛ هیچ نام یا تماسی ثبت نمی‌شود.
2. فرم رضایت در `consent/` نگه‌داری می‌شود و فقط شناسهٔ ارجاع در `labels.csv` می‌آید.
3. برای هر آزمودنی حداقل دو دست لباس و برای هر نما حداقل دو عکس.
4. برچسب متخصص باید «آنچه دیده می‌شود» باشد، نه تشخیص بیماری.
5. برای هر ردیف، محدودیت ارزیابی و سطح اطمینان الزامی است.
6. هش تصویر را با `sha256sum` محاسبه و در ستون `image_sha256` ثبت کن.

## ساختار
```
expert/
├── consent/            فرم‌های رضایت (خارج از Git)
├── captures/<S###>/<front|side|back>/*.jpg
├── labels.csv          برچسب‌های متخصص
└── README_FA.md        همین فایل
```

## بازبینی
```bash
python tools/init_expert_dataset.py --root ~/posture-ai-datasets/expert --validate
```
"""

CONSENT_TEMPLATE_FA = """# فرم رضایت (الگو)

- شناسهٔ آزمودنی: S___
- تاریخ: ____
- توضیح هدف: جمع‌آوری عکس تمام‌قد برای سنجش فنی مسیر پردازش؛ بدون تشخیص پزشکی.
- دامنهٔ استفاده: فقط پژوهش داخلی؛ تصویر منتشر نمی‌شود و در Git قرار نمی‌گیرد.
- حق انصراف: آزمودنی هر زمان می‌تواند حذف داده را بخواهد.
- امضا: ____

این فایل بیرون از Git نگه‌داری می‌شود؛ فقط شناسهٔ ارجاع در labels.csv ثبت می‌شود.
"""


def load_schema(path: Path = SCHEMA) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def header_for(schema: dict) -> list[str]:
    return [item["name"] for item in schema["label_fields"]]


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def plan_layout(schema: dict) -> dict[str, str]:
    return {
        "README_FA.md": README_FA,
        "consent/consent_template_FA.md": CONSENT_TEMPLATE_FA,
        "labels.csv": ",".join(header_for(schema)) + "\n",
    }


def create(root: Path, schema: dict, *, dry_run: bool = False) -> list[str]:
    if _inside_repo(root):
        raise ValueError("root_inside_repository")
    created: list[str] = []
    for relative, content in plan_layout(schema).items():
        path = root / relative
        if dry_run:
            created.append(str(path))
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(content, encoding="utf-8")
        created.append(str(path))
    if not dry_run:
        (root / "captures").mkdir(parents=True, exist_ok=True)
    return created


def validate_labels(path: Path, schema: dict) -> list[str]:
    """Validate labels.csv against the schema; returns human-readable problems."""
    problems: list[str] = []
    if not path.is_file():
        return [f"labels file missing: {path}"]
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        expected = header_for(schema)
        if reader.fieldnames != expected:
            return [f"header mismatch: expected {expected}, found {reader.fieldnames}"]
        rules = {item["name"]: item for item in schema["label_fields"]}
        seen_ids: set[str] = set()
        for line, row in enumerate(reader, start=2):
            for field, rule in rules.items():
                value = (row.get(field) or "").strip()
                if rule.get("required") and not value:
                    problems.append(f"line {line}: {field} is required")
                    continue
                if not value:
                    continue
                pattern = rule.get("pattern")
                if pattern and not re.match(pattern, value):
                    problems.append(f"line {line}: {field} does not match {pattern}")
                values = rule.get("values")
                if values and value not in values:
                    problems.append(f"line {line}: {field} must be one of {values}")
            sample_id = (row.get("sample_id") or "").strip()
            if sample_id:
                if sample_id in seen_ids:
                    problems.append(f"line {line}: duplicate sample_id {sample_id}")
                seen_ids.add(sample_id)
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create or validate the expert dataset skeleton")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--validate", action="store_true")
    args = parser.parse_args(argv)

    schema = load_schema()
    if args.validate:
        problems = validate_labels(args.root / "labels.csv", schema)
        if problems:
            print("validation failed:", *problems, sep="\n- ")
            return 4
        print("labels.csv is valid against datasets/expert/schema.json")
        return 0

    try:
        created = create(args.root, schema, dry_run=args.dry_run)
    except ValueError:
        print("refused: the expert dataset must live outside the repository", file=sys.stderr)
        return 2
    action = "would create" if args.dry_run else "created"
    for path in created:
        print(f"{action}: {path}")
    if not args.dry_run:
        print("\nnext: consent forms in consent/, photos in captures/<S###>/<view>/, labels in labels.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
