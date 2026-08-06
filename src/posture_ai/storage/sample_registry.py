"""P0 image-identity registry; P2 replaces this CSV implementation with SQLite."""
from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path

from posture_ai.storage.annotations import sample_id_for_image
from posture_ai.storage.audit import AuditEvent, append_audit_event

FIELDS = ("sample_id", "image_hash", "source_name", "registered_at")


@dataclass(frozen=True)
class RegisteredSample:
    sample_id: str
    image_hash: str
    source_name: str
    registered_at: str


def register_image(registry_path: Path, image_path: Path, audit_path: Path | None = None) -> RegisteredSample:
    """Register image bytes once; repeated registration returns the existing sample."""
    sample_id = sample_id_for_image(image_path)
    image_hash = sample_id.removeprefix("sha256:")
    existing = find_by_hash(registry_path, image_hash)
    if existing is not None:
        if audit_path is not None:
            append_audit_event(audit_path, AuditEvent("sample_reused", "sample", existing.sample_id, details={"source_name": image_path.name}))
        return existing

    record = RegisteredSample(
        sample_id=sample_id,
        image_hash=image_hash,
        source_name=image_path.name,
        registered_at=datetime.now(timezone.utc).isoformat(),
    )
    registry_path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not registry_path.exists()
    with registry_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(asdict(record))
    if audit_path is not None:
        append_audit_event(audit_path, AuditEvent("sample_registered", "sample", record.sample_id, details={"source_name": record.source_name}))
    return record


def find_by_hash(registry_path: Path, image_hash: str) -> RegisteredSample | None:
    if not registry_path.exists():
        return None
    with registry_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("corrupt_sample_registry_header")
        for row in reader:
            if row["image_hash"] == image_hash:
                return RegisteredSample(**row)
    return None
