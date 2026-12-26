"""SQLite repository for lab analyses.

The repository is intentionally boring: explicit SQL, explicit transactions and
no ORM. It stores derived data and provenance only — never image bytes.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator, Optional

from posture_ai.lab.contracts import LabReport
from posture_ai.lab.database.migrations import SCHEMA_VERSION, migrate
from posture_ai.lab.database.models import (
    DatasetSampleRecord,
    RunRecord,
    StoredLandmark,
    StoredMeasurement,
    StoredObservation,
    StoredRun,
)

# Anchored at the repository root, not the process cwd: the lab must behave the
# same no matter which folder the server is started from. ``POSTURE_AI_LAB_DB``
# still wins when set (Docker points it at /data).
_REPO_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_DB_PATH = Path(
    os.environ.get("POSTURE_AI_LAB_DB") or _REPO_ROOT / "data" / "lab" / "posture_lab.sqlite"
)


def _now() -> str:
    """Microsecond resolution: history rows written in the same second stay ordered."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class LabRepository:
    """Thin, testable wrapper around a SQLite file."""

    #: How long a writer waits for another writer before giving up. The lab UI
    #: runs one small server per browser tab session, but two of them can point at
    #: the same file; a busy timeout turns "database is locked" into a short wait.
    BUSY_TIMEOUT_MS = 5000

    def __init__(self, path: Optional[str | Path] = None) -> None:
        self.path = Path(path) if path is not None else DEFAULT_DB_PATH
        self.is_memory = str(self.path) == ":memory:"
        if not self.is_memory:
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(self.path), timeout=self.BUSY_TIMEOUT_MS / 1000)
        self.connection.row_factory = sqlite3.Row
        self.connection.execute("PRAGMA foreign_keys = ON")
        self.connection.execute(f"PRAGMA busy_timeout = {self.BUSY_TIMEOUT_MS}")
        if not self.is_memory:
            # WAL lets a reader (a second tab, a CLI export) run while a writer
            # commits; NORMAL is the safe durability pairing for WAL. Memory
            # databases cannot switch journal modes and do not need to.
            self.connection.execute("PRAGMA journal_mode = WAL")
            self.connection.execute("PRAGMA synchronous = NORMAL")
        migrate(self.connection)

    # -- lifecycle ---------------------------------------------------------
    def close(self) -> None:
        self.connection.close()

    def __enter__(self) -> "LabRepository":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        try:
            yield self.connection
            self.connection.commit()
        except Exception:
            self.connection.rollback()
            raise

    # -- writes ------------------------------------------------------------
    def save_report(
        self,
        report: LabReport,
        *,
        run_id: Optional[str] = None,
        dataset_sample_id: Optional[str] = None,
        notes: Optional[str] = None,
    ) -> str:
        run_id = run_id or f"run_{uuid.uuid4().hex[:16]}"
        created_at = report.generated_at or _now()
        image_sha = str(report.image_meta.get("sha256") or report.provenance.get("image_sha256") or "unknown")
        quality = {
            "status": report.quality.status.value,
            "width": report.quality.width,
            "height": report.quality.height,
            "sharpness": report.quality.sharpness,
            "brightness": report.quality.brightness,
            "contrast": report.quality.contrast,
            "reasons": list(report.quality.reasons),
        }
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO analysis_runs(run_id, created_at, lab_version, status, quality_status, quality_json,"
                " pose_backend, pose_status, vision_model, vision_status, image_sha256, dataset_sample_id, notes,"
                " silhouette_backend, silhouette_status, stage_quality_json, occlusion_json)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    created_at,
                    report.version,
                    report.status.value,
                    report.quality.status.value,
                    json.dumps(quality, ensure_ascii=False),
                    report.pose.backend if report.pose else None,
                    report.pose.status if report.pose else None,
                    report.vision.model if report.vision else None,
                    report.vision.status if report.vision else None,
                    image_sha,
                    dataset_sample_id,
                    notes,
                    report.silhouette.backend if report.silhouette else None,
                    report.silhouette.status if report.silhouette else None,
                    json.dumps(
                        [
                            {
                                "stage": item.stage,
                                "status": item.status,
                                "confidence": item.confidence,
                                "score": item.score,
                                "reasons": list(item.reasons),
                            }
                            for item in report.stage_quality
                        ],
                        ensure_ascii=False,
                    ),
                    json.dumps(report.occlusion or {}, ensure_ascii=False, sort_keys=True),
                ),
            )
            connection.execute(
                "INSERT INTO image_metadata(run_id, width, height, image_format, sharpness, brightness, contrast,"
                " exif_orientation_applied, stored) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    run_id,
                    report.quality.width,
                    report.quality.height,
                    str(report.image_meta.get("format", "unknown")),
                    report.quality.sharpness,
                    report.quality.brightness,
                    report.quality.contrast,
                    1 if report.image_meta.get("exif_orientation_applied") else 0,
                    0,
                ),
            )
            if report.pose is not None and report.pose.landmarks is not None:
                connection.executemany(
                    "INSERT INTO pose_landmarks(run_id, name, x, y, z, visibility, presence) VALUES(?,?,?,?,?,?,?)",
                    [
                        (run_id, item.name, item.x, item.y, item.z, item.visibility, item.presence)
                        for item in report.pose.landmarks.landmarks
                    ],
                )
            connection.executemany(
                "INSERT INTO measurements(run_id, measurement_id, name_fa, unit, status, value, reason,"
                " registry_id, registry_status, provenance) VALUES(?,?,?,?,?,?,?,?,?,?)",
                [
                    (
                        run_id,
                        item.measurement_id,
                        item.name_fa,
                        item.unit,
                        item.status.value,
                        item.value,
                        item.reason,
                        item.registry_id,
                        item.registry_status,
                        item.provenance.value,
                    )
                    for item in report.measurements
                ],
            )

            rows: list[tuple] = []
            for sequence, observation in enumerate(report.observations):
                rows.append((run_id, sequence, "observation", observation.source.value, observation.region,
                             observation.text, observation.confidence))
            if report.vision is not None:
                for claim in report.vision.rejected_claims:
                    rows.append((run_id, 0, "rejected_claim", "vision_model", None, claim, None))
                for text in report.vision.not_visible:
                    rows.append((run_id, 0, "not_visible", "vision_model", None, text, None))
                for text in report.vision.limits:
                    rows.append((run_id, 0, "limit", "vision_model", None, text, None))
                for text in report.vision.capture_issues:
                    rows.append((run_id, 0, "capture_issue", "vision_model", None, text, None))
            if rows:
                connection.executemany(
                    "INSERT INTO vision_observations(run_id, seq, kind, source, region, text, confidence)"
                    " VALUES(?,?,?,?,?,?,?)",
                    rows,
                )

            for component, name, version in (
                ("quality_policy", "lab_quality_policy", str(report.provenance.get("quality_policy_version", ""))),
                ("pose", str(report.provenance.get("pose_backend", "")), str(report.provenance.get("pose_status", ""))),
                ("vision", str(report.provenance.get("vision_model", "")), str(report.provenance.get("vision_status", ""))),
                ("vision_prompt", "lab-vision-prompt", str(report.provenance.get("vision_prompt_version", ""))),
                ("lab", "posture_ai_lab", report.version),
            ):
                connection.execute(
                    "INSERT INTO model_versions(component, name, version, run_id, created_at) VALUES(?,?,?,?,?)",
                    (component, name, version, run_id, created_at),
                )

            connection.execute(
                "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                (
                    created_at,
                    "analysis_recorded",
                    "analysis_run",
                    run_id,
                    json.dumps(
                        {
                            "status": report.status.value,
                            "quality": report.quality.status.value,
                            "image_sha256": image_sha,
                            "image_stored": False,
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
        return run_id

    def save_unified_report(
        self,
        fusion,
        document,
        views,
        *,
        session_id: Optional[str] = None,
        lab_version: Optional[str] = None,
    ) -> str:
        """Store a session exactly as the printed document presents it.

        The statuses are the fused five (``ASSESSED`` … ``UNSUPPORTED_VIEW``), the
        same words the reader sees, so a row read back later cannot tell a
        different story from the document. Image bytes are never written; the raw
        reason code, the confidence and any conflicting candidates stay for audit.
        """
        session_id = session_id or f"mv_{uuid.uuid4().hex[:16]}"
        created_at = _now()
        findings = {finding.metric_id: finding for finding in fusion.findings}
        coverage = {
            "evaluated": len(document.assessed),
            "not_evaluated": len(document.not_assessed),
            "total": len(document.metrics),
            "counts": dict(fusion.counts),
        }
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO multiview_sessions(session_id, created_at, lab_version, summary_json, coverage_json)"
                " VALUES(?,?,?,?,?)",
                (
                    session_id,
                    created_at,
                    lab_version or "unknown",
                    json.dumps(str(document.summary_fa), ensure_ascii=False),
                    json.dumps(coverage, ensure_ascii=False, sort_keys=True),
                ),
            )
            for view, item in views.items():
                connection.execute(
                    "INSERT INTO multiview_views(session_id, view, state, quality_status, run_id, messages_json)"
                    " VALUES(?,?,?,?,?,?)",
                    (
                        session_id,
                        view.value,
                        item.state.value,
                        item.quality.status.value if item.quality is not None else None,
                        None,
                        json.dumps(list(item.messages_fa), ensure_ascii=False),
                    ),
                )
            for metric in document.metrics:
                finding = findings.get(metric.metric_id)
                connection.execute(
                    "INSERT INTO multiview_metrics(session_id, metric_id, status, value, unit,"
                    " source_views_json, reason, confidence, candidates_json, why_fa)"
                    " VALUES(?,?,?,?,?,?,?,?,?,?)",
                    (
                        session_id,
                        metric.metric_id,
                        metric.status.value,
                        finding.value if finding is not None else None,
                        finding.unit if finding is not None else None,
                        json.dumps(list(finding.source_views) if finding is not None else [], ensure_ascii=False),
                        finding.reason if finding is not None else None,
                        finding.confidence.value if finding is not None and finding.confidence else None,
                        json.dumps(
                            [
                                {"view": view.value, "value": value}
                                for view, value in (finding.candidates if finding is not None else ())
                            ],
                            ensure_ascii=False,
                        ),
                        metric.why_fa or None,
                    ),
                )
            connection.execute(
                "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                (
                    created_at,
                    "multiview_saved",
                    "multiview_session",
                    session_id,
                    json.dumps(
                        {
                            "views": [view.value for view in views],
                            "metrics": len(document.metrics),
                            "statuses": dict(fusion.counts),
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
        return session_id

    def load_multiview_report(self, session_id: str) -> Optional[dict]:
        """Read back a stored session as plain data (no interpretation)."""
        session = self.connection.execute(
            "SELECT session_id, created_at, lab_version, summary_json, coverage_json"
            " FROM multiview_sessions WHERE session_id = ?",
            (session_id,),
        ).fetchone()
        if session is None:
            return None
        views = self.connection.execute(
            "SELECT view, state, quality_status, messages_json FROM multiview_views WHERE session_id = ?",
            (session_id,),
        ).fetchall()
        metrics = self.connection.execute(
            "SELECT metric_id, status, value, unit, source_views_json, reason,"
            " confidence, candidates_json, why_fa"
            " FROM multiview_metrics WHERE session_id = ?",
            (session_id,),
        ).fetchall()
        return {
            "session_id": session["session_id"],
            "created_at": session["created_at"],
            "lab_version": session["lab_version"],
            "summary_fa": json.loads(session["summary_json"] or '""'),
            "coverage": json.loads(session["coverage_json"] or "{}"),
            "views": [
                {
                    "view": row["view"],
                    "state": row["state"],
                    "quality_status": row["quality_status"],
                    "messages_fa": json.loads(row["messages_json"] or "[]"),
                }
                for row in views
            ],
            "metrics": [
                {
                    "metric_id": row["metric_id"],
                    "status": row["status"],
                    "value": row["value"],
                    "unit": row["unit"],
                    "source_views": json.loads(row["source_views_json"] or "[]"),
                    "reason": row["reason"],
                    "confidence": row["confidence"],
                    "candidates": json.loads(row["candidates_json"] or "[]"),
                    "why_fa": row["why_fa"],
                }
                for row in metrics
            ],
        }

    def record_dataset_sample(
        self,
        sample_id: str,
        source: str,
        *,
        source_url: Optional[str] = None,
        license: Optional[str] = None,
        image_sha256: Optional[str] = None,
        split: Optional[str] = None,
        notes: Optional[str] = None,
        annotation_sha256: Optional[str] = None,
        status: Optional[str] = None,
        provenance: Optional[dict | str] = None,
    ) -> None:
        provenance_json = (
            provenance
            if isinstance(provenance, str) or provenance is None
            else json.dumps(provenance, ensure_ascii=False, sort_keys=True)
        )
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO dataset_samples(sample_id, source, source_url, license, image_sha256, split, created_at,"
                " notes, annotation_sha256, status, provenance_json)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?)"
                " ON CONFLICT(sample_id) DO UPDATE SET source=excluded.source, license=excluded.license,"
                " image_sha256=excluded.image_sha256, split=excluded.split, notes=excluded.notes,"
                " annotation_sha256=excluded.annotation_sha256, status=excluded.status,"
                " provenance_json=excluded.provenance_json",
                (
                    sample_id,
                    source,
                    source_url,
                    license,
                    image_sha256,
                    split,
                    _now(),
                    notes,
                    annotation_sha256,
                    status,
                    provenance_json,
                ),
            )

    def list_dataset_samples(self, limit: int = 50) -> list[DatasetSampleRecord]:
        rows = self.connection.execute(
            "SELECT * FROM dataset_samples ORDER BY sample_id LIMIT ?", (limit,)
        ).fetchall()
        return [
            DatasetSampleRecord(
                sample_id=row["sample_id"],
                source=row["source"],
                source_url=row["source_url"],
                license=row["license"],
                image_sha256=row["image_sha256"],
                split=row["split"],
                created_at=row["created_at"],
                notes=row["notes"],
                annotation_sha256=row["annotation_sha256"] if "annotation_sha256" in row.keys() else None,
                status=row["status"] if "status" in row.keys() else None,
                provenance=json.loads(row["provenance_json"] or "{}")
                if "provenance_json" in row.keys()
                else {},
            )
            for row in rows
        ]

    def count_dataset_samples(self) -> int:
        return int(self.connection.execute("SELECT COUNT(*) FROM dataset_samples").fetchone()[0])

    def record_test_result(
        self,
        test_name: str,
        *,
        passed: bool,
        expected: object = None,
        observed: object = None,
        sample_id: Optional[str] = None,
        run_id: Optional[str] = None,
    ) -> None:
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO test_results(created_at, test_name, sample_id, run_id, expected_json, observed_json, passed)"
                " VALUES(?,?,?,?,?,?,?)",
                (
                    _now(),
                    test_name,
                    sample_id,
                    run_id,
                    json.dumps(expected, ensure_ascii=False) if expected is not None else None,
                    json.dumps(observed, ensure_ascii=False) if observed is not None else None,
                    1 if passed else 0,
                ),
            )

    # -- dossiers and programs (v7) ---------------------------------------
    def save_person(self, person_key: str, *, name: Optional[str] = None, notes: Optional[str] = None) -> str:
        """Create or update one person row. The name stays local, by design."""
        key = str(person_key or "").strip()
        if not key:
            raise ValueError("person_key is required")
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO people(person_key, name, created_at, notes) VALUES(?,?,?,?) "
                "ON CONFLICT(person_key) DO UPDATE SET "
                "name = COALESCE(excluded.name, people.name), "
                "notes = COALESCE(excluded.notes, people.notes)",
                (key, name, _now(), notes),
            )
        return key

    def get_person(self, person_key: str) -> Optional[dict]:
        row = self.connection.execute("SELECT * FROM people WHERE person_key = ?", (person_key,)).fetchone()
        return dict(row) if row is not None else None

    def save_dossier(self, dossier) -> str:  # noqa: ANN001 - posture_ai.lab.dossier.Dossier
        """Insert or update one dossier, with its captures, in one transaction."""
        payload = dossier.as_dict()
        content = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        digest = dossier.content_sha256()
        person = dossier.person
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO people(person_key, name, created_at) VALUES(?,?,?) "
                "ON CONFLICT(person_key) DO UPDATE SET name = COALESCE(excluded.name, people.name)",
                (person.person_key, person.name or None, _now()),
            )
            connection.execute(
                "INSERT INTO dossiers(dossier_id, person_key, created_at, updated_at, schema_version,"
                " content_json, content_sha256) VALUES(?,?,?,?,?,?,?) "
                "ON CONFLICT(dossier_id) DO UPDATE SET "
                "person_key = excluded.person_key, updated_at = excluded.updated_at, "
                "schema_version = excluded.schema_version, content_json = excluded.content_json, "
                "content_sha256 = excluded.content_sha256",
                (
                    dossier.dossier_id,
                    person.person_key,
                    dossier.created_at or _now(),
                    dossier.updated_at or _now(),
                    dossier.schema_version,
                    content,
                    digest,
                ),
            )
            connection.execute("DELETE FROM dossier_captures WHERE dossier_id = ?", (dossier.dossier_id,))
            for capture in dossier.captures:
                connection.execute(
                    "INSERT INTO dossier_captures(dossier_id, capture_id, view, view_source, run_id, state,"
                    " quality_status, is_representative, sha256) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        dossier.dossier_id,
                        capture.capture_id,
                        capture.view,
                        capture.view_source,
                        capture.run_id,
                        capture.state,
                        capture.quality_status,
                        1 if capture.is_representative else 0,
                        capture.sha256,
                    ),
                )
            connection.execute(
                "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                (_now(), "dossier_saved", "dossier", dossier.dossier_id, json.dumps({"sha256": digest})),
            )
        return dossier.dossier_id

    def get_dossier(self, dossier_id: str):  # noqa: ANN201 - Dossier | None
        from posture_ai.lab.dossier import Dossier

        row = self.connection.execute("SELECT * FROM dossiers WHERE dossier_id = ?", (dossier_id,)).fetchone()
        if row is None:
            return None
        return Dossier.from_dict(json.loads(row["content_json"]))

    def find_dossier_by_hash(self, content_sha256: str) -> Optional[str]:
        row = self.connection.execute(
            "SELECT dossier_id FROM dossiers WHERE content_sha256 = ?", (content_sha256,)
        ).fetchone()
        return row[0] if row else None

    def list_dossiers(self, limit: int = 50) -> list[dict]:
        """Reader-facing index: ids, timestamps, the anonymous key, never the name."""
        rows = self.connection.execute(
            "SELECT d.dossier_id, d.person_key, d.created_at, d.updated_at, d.content_sha256,"
            " (SELECT COUNT(*) FROM dossier_captures c WHERE c.dossier_id = d.dossier_id) AS captures,"
            " (SELECT COUNT(*) FROM program_runs p WHERE p.dossier_id = d.dossier_id) AS programs"
            " FROM dossiers d ORDER BY d.updated_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [dict(row) for row in rows]

    def delete_dossier(self, dossier_id: str) -> bool:
        """Cascades to captures and programs, and takes its coaching rows with it.

        The person keeps the rest of their history: decisions and goal records that
        belong to *this* dossier are removed, everything else stays.
        """
        with self.transaction() as connection:
            row = connection.execute(
                "SELECT person_key FROM dossiers WHERE dossier_id = ?", (dossier_id,)
            ).fetchone()
            person_key = row[0] if row else None
            program_ids = {
                item[0]
                for item in connection.execute(
                    "SELECT program_id FROM program_runs WHERE dossier_id = ?", (dossier_id,)
                ).fetchall()
            }
            cursor = connection.execute("DELETE FROM dossiers WHERE dossier_id = ?", (dossier_id,))
            deleted = cursor.rowcount > 0
            if deleted:
                connection.execute(
                    "DELETE FROM coach_decisions WHERE dossier_id = ?", (dossier_id,)
                )
                for program_id in program_ids:
                    connection.execute(
                        "DELETE FROM coach_decisions WHERE program_id = ?", (program_id,)
                    )
                if person_key:
                    self._prune_profile_goals(connection, person_key)
                connection.execute(
                    "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                    (
                        _now(),
                        "dossier_deleted",
                        "dossier",
                        dossier_id,
                        json.dumps({"programs": len(program_ids)}, ensure_ascii=False),
                    ),
                )
        return deleted

    def _prune_profile_goals(self, connection, person_key: str) -> None:  # noqa: ANN001
        """Drop goal records whose program is gone; keep every other fact."""
        row = connection.execute(
            "SELECT profile_json FROM coach_profiles WHERE person_key = ?", (person_key,)
        ).fetchone()
        if row is None:
            return
        profile = json.loads(row[0])
        alive = {
            item[0]
            for item in connection.execute(
                "SELECT p.program_id FROM program_runs p JOIN dossiers d ON d.dossier_id = p.dossier_id"
                " WHERE d.person_key = ?",
                (person_key,),
            ).fetchall()
        }
        goals = [goal for goal in (profile.get("goals") or []) if goal.get("program_id") in alive]
        profile["goals"] = goals
        connection.execute(
            "UPDATE coach_profiles SET profile_json = ? WHERE person_key = ?",
            (json.dumps(profile, ensure_ascii=False, sort_keys=True), person_key),
        )

    def delete_person(self, person_key: str) -> dict:
        """Erase one person: dossiers, programs, decisions, profile and the row.

        This is the "forget me" operation. It is explicit and complete — there is no
        copy of the profile or the explanations left behind.
        """
        person_key = str(person_key or "").strip()
        if not person_key:
            raise ValueError("person_key is required")
        with self.transaction() as connection:
            dossiers = [
                item[0]
                for item in connection.execute(
                    "SELECT dossier_id FROM dossiers WHERE person_key = ?", (person_key,)
                ).fetchall()
            ]
            programs = connection.execute(
                "SELECT COUNT(*) FROM program_runs p JOIN dossiers d ON d.dossier_id = p.dossier_id"
                " WHERE d.person_key = ?",
                (person_key,),
            ).fetchone()[0]
            for dossier_id in dossiers:
                connection.execute("DELETE FROM dossiers WHERE dossier_id = ?", (dossier_id,))
            feedback = connection.execute(
                "DELETE FROM session_feedback WHERE person_key = ?", (person_key,)
            ).rowcount
            decisions = connection.execute(
                "DELETE FROM coach_decisions WHERE person_key = ?", (person_key,)
            ).rowcount
            profiles = connection.execute(
                "DELETE FROM coach_profiles WHERE person_key = ?", (person_key,)
            ).rowcount
            people = connection.execute(
                "DELETE FROM people WHERE person_key = ?", (person_key,)
            ).rowcount
            connection.execute(
                "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                (
                    _now(),
                    "person_deleted",
                    "person",
                    # The audit row records that an erasure happened, not who: the
                    # identifier itself must not survive the erasure.
                    "sha256:" + hashlib.sha256(person_key.encode("utf-8")).hexdigest()[:16],
                    json.dumps(
                        {
                            "dossiers": len(dossiers),
                            "programs": int(programs or 0),
                            "decisions": max(0, decisions),
                            "feedback": max(0, feedback),
                            "profiles": max(0, profiles),
                        },
                        ensure_ascii=False,
                    ),
                ),
            )
        return {
            "person_key": person_key,
            "dossiers": len(dossiers),
            "programs": int(programs or 0),
            "decisions": max(0, decisions),
            "feedback": max(0, feedback),
            "profiles": max(0, profiles),
            "people": max(0, people),
        }


    # -- operations: rate limits, retention, backup -------------------------
    def rate_limit_hit(self, bucket: str, *, window_start: int, limit: int) -> tuple[bool, int]:
        """Count one hit in a fixed window; return ``(allowed, hits)``.

        The counter lives in the database on purpose: an in-memory dict refills on
        every restart, and a restart is exactly what a scripted abuser does. The
        bucket is a hash supplied by the caller — this table never holds an identity.
        """
        bucket = str(bucket or "").strip()
        if not bucket:
            raise ValueError("bucket is required")
        limit = int(limit)
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO rate_limit_events(bucket, window_start, hits) VALUES(?,?,1)"
                " ON CONFLICT(bucket, window_start) DO UPDATE SET hits = hits + 1",
                (bucket, int(window_start)),
            )
            row = connection.execute(
                "SELECT hits FROM rate_limit_events WHERE bucket = ? AND window_start = ?",
                (bucket, int(window_start)),
            ).fetchone()
        hits = int(row[0]) if row else 1
        return hits <= limit, hits

    def rate_limit_count(self, bucket: str, *, window_start: int) -> int:
        row = self.connection.execute(
            "SELECT hits FROM rate_limit_events WHERE bucket = ? AND window_start = ?",
            (str(bucket), int(window_start)),
        ).fetchone()
        return int(row[0]) if row else 0

    def purge_rate_limits(self, *, older_than: int) -> int:
        """Drop windows that started before ``older_than`` (a unix timestamp)."""
        with self.transaction() as connection:
            cursor = connection.execute(
                "DELETE FROM rate_limit_events WHERE window_start < ?", (int(older_than),)
            )
        return max(0, cursor.rowcount)

    def purge_older_than(self, days: int) -> dict:
        """Forget finished sessions older than ``days``; never touch a person row.

        What is removed: analysis runs (their landmarks, measurements, observations
        and images' metadata cascade with them), multi-view sessions and their views
        and metrics, dataset samples and test results. What is kept: people,
        dossiers, programs and feedback — those are the person's own record and are
        removed by ``delete_person`` when they ask, not by a clock.
        """
        days = max(1, int(days))
        cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
        counts: dict[str, int] = {}
        with self.transaction() as connection:
            counts["analysis_runs"] = max(
                0,
                connection.execute(
                    "DELETE FROM analysis_runs WHERE created_at < ?", (cutoff,)
                ).rowcount,
            )
            counts["multiview_sessions"] = max(
                0,
                connection.execute(
                    "DELETE FROM multiview_sessions WHERE created_at < ?", (cutoff,)
                ).rowcount,
            )
            counts["dataset_samples"] = max(
                0,
                connection.execute(
                    "DELETE FROM dataset_samples WHERE created_at < ?", (cutoff,)
                ).rowcount,
            )
            counts["test_results"] = max(
                0,
                connection.execute(
                    "DELETE FROM test_results WHERE created_at < ?", (cutoff,)
                ).rowcount,
            )
            connection.execute(
                "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                (_now(), "purge", "database", "", json.dumps(counts, ensure_ascii=False)),
            )
        return counts

    def backup_to(self, target: str | Path) -> Path:
        """Write a consistent copy with SQLite's own backup API.

        Copying the file with ``cp`` can catch a half-written WAL; this cannot.
        """
        target_path = Path(target)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        destination = sqlite3.connect(str(target_path))
        try:
            with destination:
                self.connection.backup(destination)
        finally:
            destination.close()
        return target_path

    def link_session_to_dossier(self, session_id: str, dossier_id: str) -> bool:
        with self.transaction() as connection:
            cursor = connection.execute(
                "UPDATE multiview_sessions SET dossier_id = ? WHERE session_id = ?", (dossier_id, session_id)
            )
        return cursor.rowcount > 0

    def save_program(
        self,
        dossier_id: str,
        program,  # noqa: ANN001
        *,
        inputs_sha256: str = "",
        goal: str = "",
        strategy: str = "",
        decision_id: str = "",
        cycle_id: str = "",
        week_index: int = 1,
    ) -> str:
        """Store one program run; the same dossier always yields the same id."""
        payload = program.as_dict()
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO program_runs(program_id, dossier_id, created_at, seed, status, inputs_sha256,"
                " program_json, goal, strategy, decision_id, cycle_id, week_index)"
                " VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(program_id) DO UPDATE SET "
                "status = excluded.status, program_json = excluded.program_json, "
                "inputs_sha256 = excluded.inputs_sha256, "
                "goal = COALESCE(NULLIF(excluded.goal, ''), program_runs.goal), "
                "strategy = COALESCE(NULLIF(excluded.strategy, ''), program_runs.strategy), "
                "decision_id = COALESCE(NULLIF(excluded.decision_id, ''), program_runs.decision_id), "
                "cycle_id = COALESCE(NULLIF(excluded.cycle_id, ''), program_runs.cycle_id), "
                "week_index = excluded.week_index",
                (
                    program.program_id,
                    dossier_id,
                    _now(),
                    int(program.seed),
                    program.status.value,
                    inputs_sha256,
                    json.dumps(payload, ensure_ascii=False, sort_keys=True),
                    goal or program.goal,
                    strategy,
                    decision_id,
                    cycle_id,
                    int(week_index),
                ),
            )
        return program.program_id

    # -- central coaching (v8) ---------------------------------------------
    def save_coach_profile(self, payload: dict) -> str:
        """Upsert the canonical profile; created_at is kept from the first write."""
        person_key = str(payload.get("person_key") or "").strip()
        if not person_key:
            raise ValueError("person_key is required")
        now = _now()
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        fingerprint = str(payload.get("fingerprint") or "")
        if not fingerprint:
            from posture_ai.lab.coach.profile import CoachProfile

            fingerprint = CoachProfile.from_dict(payload).fingerprint()
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO coach_profiles(person_key, created_at, updated_at, schema_version,"
                " profile_json, fingerprint) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(person_key) DO UPDATE SET updated_at = excluded.updated_at, "
                "schema_version = excluded.schema_version, profile_json = excluded.profile_json",
                (
                    person_key,
                    str(payload.get("created_at") or now),
                    str(payload.get("updated_at") or now),
                    str(payload.get("schema_version") or "1"),
                    body,
                    fingerprint,
                ),
            )
        return person_key

    def get_coach_profile(self, person_key: str) -> Optional[dict]:
        row = self.connection.execute(
            "SELECT profile_json FROM coach_profiles WHERE person_key = ?", (person_key,)
        ).fetchone()
        return json.loads(row[0]) if row is not None else None

    def list_coach_profiles(self, limit: int = 50) -> list[dict]:
        rows = self.connection.execute(
            "SELECT person_key, created_at, updated_at, schema_version, profile_json"
            " FROM coach_profiles ORDER BY updated_at DESC LIMIT ?",
            (int(limit),),
        ).fetchall()
        return [
            {
                "person_key": row[0],
                "created_at": row[1],
                "updated_at": row[2],
                "schema_version": row[3],
                "profile": json.loads(row[4]),
            }
            for row in rows
        ]

    # ------------------------------------------------------------------
    # session feedback: what the person says actually happened
    # ------------------------------------------------------------------
    def save_feedback(
        self,
        person_key: str,
        felt: str,
        *,
        program_id: str = "",
        week_index: int = 1,
        note_fa: str = "",
        occurred_at: Optional[str] = None,
    ) -> dict:
        """Store one report of how a session (or a week) actually went.

        ``felt`` is one of four fixed words — the vocabulary is the schema, so a
        free-text feeling can never become an input the engine misreads. The note
        is the person's own sentence, kept as text and never parsed for numbers.
        """
        from posture_ai.lab.coach.feedback import FEELINGS, normalize_felt

        person_key = str(person_key or "").strip()
        if not person_key:
            raise ValueError("person_key is required")
        felt_value = normalize_felt(felt)
        if felt_value not in FEELINGS:
            raise ValueError("felt must be one of: " + ", ".join(FEELINGS))
        note = str(note_fa or "").strip()
        if len(note) > 500:
            raise ValueError("note_fa is too long")
        occurred = str(occurred_at or _now())
        created = _now()
        feedback_id = "fb_" + hashlib.sha256(
            f"{person_key}|{program_id}|{week_index}|{occurred}|{felt_value}".encode("utf-8")
        ).hexdigest()[:12]
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO session_feedback(feedback_id, person_key, program_id, week_index,"
                " occurred_at, felt, note_fa, created_at) VALUES(?,?,?,?,?,?,?,?) "
                "ON CONFLICT(feedback_id) DO UPDATE SET note_fa = excluded.note_fa,"
                " felt = excluded.felt",
                (
                    feedback_id,
                    person_key,
                    program_id or None,
                    int(week_index or 1),
                    occurred,
                    felt_value,
                    note,
                    created,
                ),
            )
        return {
            "feedback_id": feedback_id,
            "person_key": person_key,
            "program_id": program_id or None,
            "week_index": int(week_index or 1),
            "occurred_at": occurred,
            "felt": felt_value,
            "note_fa": note,
            "created_at": created,
        }

    def feedback_for_person(self, person_key: str, limit: int = 20) -> list[dict]:
        rows = self.connection.execute(
            "SELECT feedback_id, person_key, program_id, week_index, occurred_at, felt,"
            " note_fa, created_at FROM session_feedback WHERE person_key = ?"
            " ORDER BY occurred_at DESC, rowid DESC LIMIT ?",
            (person_key, int(limit)),
        ).fetchall()
        return [dict(row) for row in rows]

    def latest_feedback(self, person_key: str) -> Optional[dict]:
        rows = self.feedback_for_person(person_key, limit=1)
        return rows[0] if rows else None

    def save_coach_decision(self, payload: dict) -> str:
        """One row per delivery: the verdict, the validation and the explanation."""
        decision_id = str(payload.get("decision_id") or "").strip()
        if not decision_id:
            raise ValueError("decision_id is required")
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO coach_decisions(decision_id, person_key, dossier_id, program_id, goal,"
                " strategy, created_at, previous_program_id, version, safety_json, validation_json,"
                " explanation_json) VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(decision_id) DO UPDATE SET "
                "goal = excluded.goal, strategy = excluded.strategy, "
                "previous_program_id = excluded.previous_program_id, "
                "safety_json = excluded.safety_json, validation_json = excluded.validation_json, "
                "explanation_json = excluded.explanation_json",
                (
                    decision_id,
                    str(payload.get("person_key") or ""),
                    payload.get("dossier_id"),
                    str(payload.get("program_id") or ""),
                    str(payload.get("goal") or ""),
                    str(payload.get("strategy") or ""),
                    str(payload.get("created_at") or _now()),
                    payload.get("previous_program_id"),
                    str(payload.get("version") or ""),
                    str(payload.get("safety_json") or "{}"),
                    str(payload.get("validation_json") or "{}"),
                    str(payload.get("explanation_json") or "{}"),
                ),
            )
        return decision_id

    def get_coach_decision(self, decision_id: str) -> Optional[dict]:
        row = self.connection.execute(
            "SELECT * FROM coach_decisions WHERE decision_id = ?", (decision_id,)
        ).fetchone()
        if row is None:
            return None
        payload = dict(row)
        for key in ("safety_json", "validation_json", "explanation_json"):
            payload[key.replace("_json", "")] = json.loads(payload.pop(key) or "{}")
        return payload

    def decisions_for_person(self, person_key: str, limit: int = 20) -> list[dict]:
        rows = self.connection.execute(
            "SELECT decision_id, person_key, dossier_id, program_id, goal, strategy, created_at,"
            " previous_program_id FROM coach_decisions WHERE person_key = ?"
            " ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (person_key, int(limit)),
        ).fetchall()
        return [dict(row) for row in rows]

    def programs_for_person(
        self, person_key: str, limit: int = 50, *, include_weeks: bool = False
    ) -> list[dict]:
        """Delivered programs of one person, newest first, with their stored payload.

        By default one row per **delivery** (week 1 of each cycle): that is the unit
        history and continuity speak about. ``include_weeks=True`` returns every
        week of every cycle, for a calendar-style view.
        """
        weeks_filter = "" if include_weeks else " AND (p.week_index IS NULL OR p.week_index = 1)"
        rows = self.connection.execute(
            "SELECT p.program_id, p.dossier_id, p.created_at, p.status, p.goal, p.strategy,"
            " p.decision_id, p.program_json, p.cycle_id, p.week_index FROM program_runs p"
            " JOIN dossiers d ON d.dossier_id = p.dossier_id"
            " WHERE d.person_key = ?" + weeks_filter +
            " ORDER BY p.created_at DESC, p.rowid DESC LIMIT ?",
            (person_key, int(limit)),
        ).fetchall()
        out = []
        for row in rows:
            payload = dict(row)
            program = json.loads(payload.pop("program_json") or "{}")
            payload["program"] = program
            payload["weekly_sets"] = program.get("total_weekly_sets") or 0
            payload["goal"] = payload.get("goal") or program.get("goal") or ""
            out.append(payload)
        return out

    def get_program(self, program_id: str) -> Optional[dict]:
        row = self.connection.execute(
            "SELECT * FROM program_runs WHERE program_id = ?", (program_id,)
        ).fetchone()
        if row is None:
            return None
        payload = dict(row)
        payload["program"] = json.loads(payload.pop("program_json"))
        return payload

    def list_programs(self, dossier_id: str) -> list[dict]:
        """Deliveries of one dossier, newest first, with the length of their cycle.

        A cycle is one delivery with several week rows; this listing speaks about
        deliveries, so the later weeks of a cycle are counted, not listed.
        """
        rows = self.connection.execute(
            "SELECT p.program_id, p.created_at, p.status, p.seed, p.cycle_id, p.week_index,"
            " (SELECT COUNT(*) FROM program_runs w WHERE w.cycle_id = p.cycle_id"
            "  AND p.cycle_id IS NOT NULL AND p.cycle_id <> '') AS cycle_weeks"
            " FROM program_runs p WHERE p.dossier_id = ?"
            "  AND (p.week_index IS NULL OR p.week_index = 1)"
            " ORDER BY p.created_at DESC, p.rowid DESC",
            (dossier_id,),
        ).fetchall()
        return [dict(row) for row in rows]

    def dossier_capture_hashes(self, dossier_id: str) -> tuple[str, ...]:
        rows = self.connection.execute(
            "SELECT sha256 FROM dossier_captures WHERE dossier_id = ? ORDER BY capture_id", (dossier_id,)
        ).fetchall()
        return tuple(row[0] for row in rows)

    def audit(self, event: str, entity: str = "", entity_id: str = "", details: Optional[dict] = None) -> None:
        with self.transaction() as connection:
            connection.execute(
                "INSERT INTO audit_events(created_at, event, entity, entity_id, details) VALUES(?,?,?,?,?)",
                (_now(), event, entity, entity_id, json.dumps(details or {}, ensure_ascii=False)),
            )

    # -- reads -------------------------------------------------------------
    def get_run(self, run_id: str) -> Optional[StoredRun]:
        run_row = self.connection.execute(
            "SELECT * FROM analysis_runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if run_row is None:
            return None
        metadata_row = self.connection.execute(
            "SELECT * FROM image_metadata WHERE run_id = ?", (run_id,)
        ).fetchone()
        landmark_rows = self.connection.execute(
            "SELECT * FROM pose_landmarks WHERE run_id = ? ORDER BY name", (run_id,)
        ).fetchall()
        measurement_rows = self.connection.execute(
            "SELECT * FROM measurements WHERE run_id = ? ORDER BY measurement_id", (run_id,)
        ).fetchall()
        observation_rows = self.connection.execute(
            "SELECT * FROM vision_observations WHERE run_id = ? ORDER BY id", (run_id,)
        ).fetchall()

        run = RunRecord(
            run_id=run_row["run_id"],
            created_at=run_row["created_at"],
            lab_version=run_row["lab_version"],
            status=run_row["status"],
            quality_status=run_row["quality_status"],
            image_sha256=run_row["image_sha256"],
            pose_backend=run_row["pose_backend"],
            pose_status=run_row["pose_status"],
            vision_model=run_row["vision_model"],
            vision_status=run_row["vision_status"],
            dataset_sample_id=run_row["dataset_sample_id"],
            notes=run_row["notes"],
            quality=json.loads(run_row["quality_json"]),
        )
        return StoredRun(
            run=run,
            image_metadata=dict(metadata_row) if metadata_row is not None else {},
            landmarks=tuple(
                StoredLandmark(row["name"], row["x"], row["y"], row["z"], row["visibility"], row["presence"])
                for row in landmark_rows
            ),
            measurements=tuple(
                StoredMeasurement(
                    row["measurement_id"], row["name_fa"], row["unit"], row["status"], row["value"],
                    row["reason"], row["registry_id"], row["registry_status"], row["provenance"],
                )
                for row in measurement_rows
            ),
            observations=tuple(
                StoredObservation(row["kind"], row["source"], row["region"], row["text"], row["confidence"])
                for row in observation_rows
            ),
        )

    def list_runs(self, limit: int = 20) -> list[RunRecord]:
        rows = self.connection.execute(
            "SELECT * FROM analysis_runs ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
        return [
            RunRecord(
                run_id=row["run_id"],
                created_at=row["created_at"],
                lab_version=row["lab_version"],
                status=row["status"],
                quality_status=row["quality_status"],
                image_sha256=row["image_sha256"],
                pose_backend=row["pose_backend"],
                pose_status=row["pose_status"],
                vision_model=row["vision_model"],
                vision_status=row["vision_status"],
                dataset_sample_id=row["dataset_sample_id"],
                notes=row["notes"],
                quality=json.loads(row["quality_json"] or "{}"),
                silhouette_backend=row["silhouette_backend"] if "silhouette_backend" in row.keys() else None,
                silhouette_status=row["silhouette_status"] if "silhouette_status" in row.keys() else None,
                stage_quality=tuple(
                    json.loads(row["stage_quality_json"] or "[]")
                    if "stage_quality_json" in row.keys()
                    else []
                ),
            )
            for row in rows
        ]

    def find_run_by_image_sha(self, image_sha256: str) -> Optional[str]:
        row = self.connection.execute(
            "SELECT run_id FROM analysis_runs WHERE image_sha256 = ? ORDER BY created_at DESC LIMIT 1",
            (image_sha256,),
        ).fetchone()
        return row["run_id"] if row else None

    def count(self, table: str) -> int:
        if table not in {
            "analysis_runs", "image_metadata", "pose_landmarks", "measurements",
            "vision_observations", "model_versions", "dataset_samples", "test_results", "audit_events",
            "people", "dossiers", "dossier_captures", "program_runs", "multiview_sessions",
            "coach_profiles", "coach_decisions", "session_feedback",
            "multiview_views", "multiview_metrics",
        }:
            raise ValueError(f"unknown table: {table}")
        return int(self.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

    def schema_version(self) -> str:
        row = self.connection.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
        return row[0] if row else "unknown"


__all__ = [
    "LabRepository",
    "DEFAULT_DB_PATH",
    "SCHEMA_VERSION",
    "DatasetSampleRecord",
    "StoredRun",
    "RunRecord",
]
