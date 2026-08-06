"""Append-only expert annotations, intentionally separate from derived datasets."""
from __future__ import annotations
import csv
import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

FIELDS = ["annotation_id", "sample_id", "assessment_type", "label", "annotator_id", "created_at", "label_schema_version", "notes"]

def sample_id_for_image(image_path: Path) -> str:
    digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
    return f"sha256:{digest}"

@dataclass(frozen=True)
class ExpertAnnotation:
    sample_id: str
    assessment_type: str
    label: str
    annotator_id: str
    label_schema_version: str = "0.1"
    notes: str = ""
    annotation_id: str = ""
    created_at: str = ""

    def finalized(self) -> "ExpertAnnotation":
        return ExpertAnnotation(
            **{**asdict(self),
               "annotation_id": self.annotation_id or str(uuid4()),
               "created_at": self.created_at or datetime.now(timezone.utc).isoformat()}
        )

def append_annotation(csv_path: Path, annotation: ExpertAnnotation) -> ExpertAnnotation:
    record = annotation.finalized()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(asdict(record))
    return record

def read_annotations(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    with csv_path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))
