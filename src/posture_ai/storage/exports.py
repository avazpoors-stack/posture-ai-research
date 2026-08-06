"""History-preserving registry snapshots for research review."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from posture_ai.storage.annotations import read_annotations


def export_annotation_snapshot(source_path: Path, output_path: Path) -> Path:
    """Export all annotation events plus source-integrity metadata.

    The source registry remains authoritative; this function never updates it.
    """
    if not source_path.exists():
        raise FileNotFoundError(source_path)
    raw = source_path.read_bytes()
    payload = {
        "schema_version": "0.1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "source_filename": source_path.name,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "record_count": len(read_annotations(source_path)),
        "annotations": read_annotations(source_path),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return output_path
