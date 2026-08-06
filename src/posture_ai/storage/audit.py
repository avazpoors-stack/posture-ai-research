"""Append-only prototype audit events; not a tamper-proof audit system."""
from __future__ import annotations

import csv
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

FIELDS = ("event_id", "event_type", "entity_type", "entity_id", "actor_id", "created_at", "details_json")


@dataclass(frozen=True)
class AuditEvent:
    event_type: str
    entity_type: str
    entity_id: str
    actor_id: str = "system"
    details: dict[str, str] | None = None
    event_id: str = ""
    created_at: str = ""

    def finalized(self) -> "AuditEvent":
        if not self.event_type or not self.entity_type or not self.entity_id:
            raise ValueError("audit_event_requires_type_and_entity")
        return AuditEvent(
            event_type=self.event_type,
            entity_type=self.entity_type,
            entity_id=self.entity_id,
            actor_id=self.actor_id or "system",
            details=self.details or {},
            event_id=self.event_id or str(uuid4()),
            created_at=self.created_at or datetime.now(timezone.utc).isoformat(),
        )


def append_audit_event(csv_path: Path, event: AuditEvent) -> AuditEvent:
    record = event.finalized()
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    new_file = not csv_path.exists()
    row = asdict(record)
    row["details_json"] = json.dumps(row.pop("details"), sort_keys=True)
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerow(row)
    return record


def read_audit_events(csv_path: Path) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    with csv_path.open(newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != FIELDS:
            raise ValueError("corrupt_audit_registry_header")
        return list(reader)
