"""Aggregate P1 capture metadata without emitting participant identifiers."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from posture_ai.domain.capture_metadata import CaptureMetadata, CaptureMetadataError


def summarize(input_dir: Path, output_path: Path, pilot_id: str) -> dict:
    files = sorted(input_dir.glob("*.json"))
    if not files:
        raise ValueError("no_capture_metadata_files")
    subject_ids: set[str] = set()
    retake_count = 0
    adherent_count = 0
    reasons: Counter[str] = Counter()
    errors: list[str] = []
    for path in files:
        raw = json.loads(path.read_text(encoding="utf-8"))
        try:
            metadata = CaptureMetadata.from_dict(raw)
        except CaptureMetadataError as exc:
            errors.append(f"{path.name}:{exc}")
            continue
        subject_ids.add(metadata.subject_id)
        adherent_count += 1
        if raw.get("retake_required", False):
            retake_count += 1
            for reason in raw.get("retake_reasons", []):
                reasons[str(reason)] += 1
    if errors:
        raise ValueError("invalid_capture_metadata:" + ";".join(errors))
    summary = {
        "pilot_id": pilot_id,
        "protocol_version": "0.1",
        "participant_count": len(subject_ids),
        "capture_attempt_count": len(files),
        "retake_count": retake_count,
        "metadata_complete_count": len(files),
        "protocol_adherent_count": adherent_count,
        "retake_reason_counts": dict(sorted(reasons.items())),
        "operator_notes": [],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
