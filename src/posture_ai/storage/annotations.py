"""Append-only research annotations, separate from derived feature datasets."""
from __future__ import annotations

import csv
import hashlib
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

VALID_LABELS = frozenset({
    "within_configured_reference",
    "minor_deviation",
    "attention",
    "high_attention",
    "not_assessable",
})
FIELDS = ("annotation_id", "sample_id", "assessment_type", "label", "annotator_id", "created_at", "label_schema_version", "notes")


class AnnotationValidationError(ValueError):
    """Raised when an annotation cannot become a durable research record."""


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

    def validate(self) -> None:
        required = {
            "sample_id": self.sample_id,
            "assessment_type": self.assessment_type,
            "annotator_id": self.annotator_id,
            "label_schema_version": self.label_schema_version,
        }
        empty = [name for name, value in required.items() if not value or not value.strip()]
        if empty:
            raise AnnotationValidationError(f"missing_required_fields:{','.join(empty)}")
        if not self.sample_id.startswith("sha256:") or len(self.sample_id) != 71:
            raise AnnotationValidationError("invalid_sample_id")
        if self.label not in VALID_LABELS:
            raise AnnotationValidationError(f"invalid_label:{self.label}")

    def finalized(self) -> "ExpertAnnotation":
        self.validate()
        return ExpertAnnotation(
            **{
                **asdict(self),
                "annotation_id": self.annotation_id or str(uuid4()),
                "created_at": self.created_at or datetime.now(timezone.utc).isoformat(),
            }
        )


def append_annotation(csv_path: Path, annotation: ExpertAnnotation) -> ExpertAnnotation:
    """Append a new event. Existing annotation records are never modified."""
    record = annotation.finalized()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not csv_path.exists()
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(asdict(record))
    return record


def read_annotations(csv_path: Path, sample_id: str | None = None) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    with csv_path.open(newline="", encoding="utf-8") as handle:
        records = list(csv.DictReader(handle))
    return [record for record in records if sample_id is None or record["sample_id"] == sample_id]
