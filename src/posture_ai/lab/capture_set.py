"""An N-photo capture session: any number of photos, no fixed three-view form.

The old multi-view session demanded exactly ``front``/``side``/``back``. This
module keeps every photo the person uploads, labels it by itself, and only then
decides which photo represents each view.

What it guarantees:

* **no photo is lost**: every accepted upload stays in the set with its hash;
* **no photo is analysed twice**: a repeated ``sha256`` becomes a ``duplicate``
  entry that points at the first one;
* **one representative per view**: the ranking is deterministic (quality, stage
  confidence, mean stage score, sharpness), and the other photos are kept as
  repeats so their spread can be reported;
* **the caps are configurable**: ``configs/lab_capture_policy.json`` holds the
  soft caps (12 photos, 4 per view) and what happens at the cap.

The image bytes live in this object only, for the duration of the analysis. They
are never serialised into a dossier, a database row or a report.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

from posture_ai.lab.contracts import PoseEstimate
from posture_ai.lab.multiview.engine import analyze_view
from posture_ai.lab.multiview.views import CaptureState, ViewName, ViewReport
from posture_ai.lab.view_assignment import assign_view

__all__ = [
    "CAPTURE_POLICY_PATH",
    "CaptureEntry",
    "CaptureLimitReached",
    "CaptureSet",
    "CaptureSetStore",
    "DEFAULT_CAPTURE_POLICY",
    "load_capture_policy",
]

CAPTURE_POLICY_PATH = Path(__file__).resolve().parents[3] / "configs" / "lab_capture_policy.json"

DEFAULT_CAPTURE_POLICY: dict = {
    "policy_version": "capture-policy/1",
    "soft_cap_total": 12,
    "soft_cap_per_view": 4,
    "on_cap": "reject",
    "view_assignment": {"min_visibility": 0.6, "back_symmetry_tolerance": 0.12, "manual_always_wins": True},
    "representative": {"rule": "quality_then_confidence_then_mean_stage_score_then_sharpness"},
    "vision": {"auto_call": True},
}

STATES = ("queued", "analyzing", "accepted", "needs_retake", "failed", "duplicate", "unassigned")
QUALITY_RANK = {"pass": 3, "warn": 2, "fail": 1, "": 0}
CONFIDENCE_RANK = {"high": 3, "medium": 2, "low": 1, None: 0}

STATE_FA = {
    "queued": "در انتظار تحلیل",
    "analyzing": "در حال تحلیل",
    "accepted": "مناسب",
    "needs_retake": "نیازمند اصلاح",
    "failed": "پردازش ناموفق",
    "duplicate": "تکراری",
    "unassigned": "نمای نامشخص",
}


class CaptureLimitReached(ValueError):
    """The configured soft cap would be exceeded (the code is machine-readable)."""


def load_capture_policy(path: Optional[Path] = None) -> dict:
    """Policy from JSON, merged over the built-in defaults.

    A missing or half-written file never disables the caps silently: the defaults
    stay in force and the file only overrides what it actually contains.
    """
    policy = json.loads(json.dumps(DEFAULT_CAPTURE_POLICY))  # deep copy
    target = path or CAPTURE_POLICY_PATH
    try:
        incoming = json.loads(Path(target).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return policy
    if isinstance(incoming, dict):
        for key, value in incoming.items():
            if isinstance(value, dict) and isinstance(policy.get(key), dict):
                policy[key].update(value)
            else:
                policy[key] = value
    return policy


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class CaptureEntry:
    """One photo in the session: its hash, its view, and what the analysis said."""

    capture_id: str
    sha256: str
    added_at: str
    view: str = "unknown"
    view_source: str = "auto"
    view_confidence: Optional[float] = None
    likelihood: str = "not_determinable"
    state: str = "queued"
    quality_status: str = ""
    stage_status: dict = field(default_factory=dict)
    messages_fa: tuple[str, ...] = ()
    duplicate_of: Optional[str] = None
    run_id: Optional[str] = None
    is_representative: bool = False
    #: Runtime only — never serialised, never stored.
    image: Optional[bytes] = field(default=None, repr=False, compare=False)
    report: Optional[ViewReport] = field(default=None, repr=False, compare=False)
    manual_view: Optional[str] = field(default=None, repr=False, compare=False)

    @property
    def usable_for_metrics(self) -> bool:
        return self.view in {"front", "side", "back"} and self.state == "accepted"

    @property
    def state_fa(self) -> str:
        return STATE_FA.get(self.state, self.state)

    def as_dict(self) -> dict:
        """Serialisable copy: hash and outcome only, never pixels."""
        return {
            "capture_id": self.capture_id,
            "sha256": self.sha256,
            "added_at": self.added_at,
            "view": self.view,
            "view_source": self.view_source,
            "view_confidence": self.view_confidence,
            "likelihood": self.likelihood,
            "state": self.state,
            "state_fa": self.state_fa,
            "quality_status": self.quality_status,
            "stage_status": dict(self.stage_status),
            "messages_fa": list(self.messages_fa),
            "duplicate_of": self.duplicate_of,
            "run_id": self.run_id,
            "is_representative": self.is_representative,
        }


def _rank(entry: CaptureEntry) -> tuple:
    """Deterministic representative ranking; higher is better."""
    report = entry.report
    confidence = 0
    scores: list[float] = []
    if report is not None:
        for stage in report.stages:
            confidence = max(confidence, CONFIDENCE_RANK.get(stage.confidence, 0))
            if stage.score is not None:
                scores.append(float(stage.score))
    sharpness = 0.0
    if report is not None and report.quality is not None:
        sharpness = float(getattr(report.quality, "sharpness", 0.0) or 0.0)
    mean_score = sum(scores) / len(scores) if scores else 0.0
    return (QUALITY_RANK.get(entry.quality_status, 0), confidence, round(mean_score, 4), round(sharpness, 4))


class CaptureSet:
    """One session of 1..N photos, with the analysis results attached."""

    def __init__(self, *, set_id: Optional[str] = None, policy: Optional[dict] = None) -> None:
        self.set_id = set_id or f"cs_{uuid.uuid4().hex[:10]}"
        self.created_at = _now()
        self.policy = policy or load_capture_policy()
        self._entries: dict[str, CaptureEntry] = {}
        self._order: list[str] = []

    # ---------- policy ----------
    @property
    def soft_cap_total(self) -> int:
        return int(self.policy.get("soft_cap_total", 12))

    @property
    def soft_cap_per_view(self) -> int:
        return int(self.policy.get("soft_cap_per_view", 4))

    @property
    def rejects_at_cap(self) -> bool:
        return str(self.policy.get("on_cap", "reject")).lower() != "warn"

    # ---------- reading ----------
    @property
    def entries(self) -> tuple[CaptureEntry, ...]:
        return tuple(self._entries[capture_id] for capture_id in self._order)

    def get(self, capture_id: str) -> Optional[CaptureEntry]:
        return self._entries.get(capture_id)

    def by_sha256(self, digest: str) -> Optional[CaptureEntry]:
        for entry in self.entries:
            if entry.sha256 == digest and entry.state != "duplicate":
                return entry
        return None

    def counts(self) -> dict:
        total = len([entry for entry in self.entries if entry.state != "duplicate"])
        per_view = {view.value: 0 for view in ViewName}
        for entry in self.entries:
            if entry.view in per_view and entry.state != "duplicate":
                per_view[entry.view] += 1
        return {"total": total, "per_view": per_view}

    # ---------- writing ----------
    def add(self, image_bytes: bytes, *, view: Optional[str] = None) -> tuple[CaptureEntry, tuple[str, ...]]:
        """Add one photo. Returns the entry and any user-facing warnings.

        A duplicate never becomes a second analysis: it is stored as a pointer to
        the first capture with the same hash.
        """
        warnings: list[str] = []
        digest = _sha256(image_bytes)
        existing = self.by_sha256(digest)
        if existing is not None:
            entry = CaptureEntry(
                capture_id=f"cap_{uuid.uuid4().hex[:8]}",
                sha256=digest,
                added_at=_now(),
                view=existing.view,
                view_source=existing.view_source,
                view_confidence=existing.view_confidence,
                state="duplicate",
                duplicate_of=existing.capture_id,
                messages_fa=("این عکس قبلاً در همین جلسه اضافه شده است؛ دوباره تحلیل نمی‌شود.",),
            )
            self._entries[entry.capture_id] = entry
            self._order.append(entry.capture_id)
            return entry, tuple(entry.messages_fa)

        live_total = len([item for item in self.entries if item.state != "duplicate"])
        if self.rejects_at_cap and live_total >= self.soft_cap_total:
            raise CaptureLimitReached(
                f"soft_cap_total: این جلسه به سقف نرم {self.soft_cap_total} عکس رسیده است؛ "
                "سقف در configs/lab_capture_policy.json قابل تغییر است."
            )
        if live_total >= self.soft_cap_total:
            warnings.append(
                f"این جلسه از سقف نرم {self.soft_cap_total} عکس گذشت؛ تحلیل زمان بیشتری می‌برد."
            )
        if view is not None and view not in {item.value for item in ViewName}:
            raise ValueError(f"unknown_view:{view}")

        entry = CaptureEntry(
            capture_id=f"cap_{uuid.uuid4().hex[:8]}",
            sha256=digest,
            added_at=_now(),
            view=view or "unknown",
            view_source="manual" if view else "auto",
            view_confidence=1.0 if view else None,
            state="queued",
            image=image_bytes,
            manual_view=view,
        )
        self._entries[entry.capture_id] = entry
        self._order.append(entry.capture_id)
        if view is None:
            warnings.append("نمای این عکس بعد از استخراج نقاط بدن خودکار تعیین می‌شود.")
        return entry, tuple(warnings)

    def set_view(self, capture_id: str, view: str) -> CaptureEntry:
        """Manual override; always wins over the automatic guess."""
        entry = self._entries.get(capture_id)
        if entry is None:
            raise KeyError(capture_id)
        if view not in {item.value for item in ViewName}:
            raise ValueError(f"unknown_view:{view}")
        others = [
            item
            for item in self.entries
            if item.capture_id != capture_id and item.view == view and item.state != "duplicate"
        ]
        if self.rejects_at_cap and len(others) >= self.soft_cap_per_view:
            raise CaptureLimitReached(
                f"soft_cap_view: نمای {view} به سقف نرم {self.soft_cap_per_view} عکس رسیده است."
            )
        updated = replace(entry, view=view, view_source="manual", view_confidence=1.0, manual_view=view)
        # A view change invalidates the previous analysis of this photo only.
        if entry.report is not None and entry.report.view.value != view:
            updated = replace(
                updated,
                state="queued",
                quality_status="",
                stage_status={},
                report=None,
                messages_fa=entry.messages_fa + ("نما عوض شد؛ این عکس دوباره تحلیل می‌شود.",),
            )
        self._entries[capture_id] = updated
        return updated

    def remove(self, capture_id: str) -> bool:
        if capture_id not in self._entries:
            return False
        del self._entries[capture_id]
        self._order.remove(capture_id)
        return True

    # ---------- analysis ----------
    def analyze(
        self,
        *,
        pose_backend=None,  # noqa: ANN001 - injected backend
        vision_factory: Optional[Callable[[ViewName], object]] = None,
        analyzer: Optional[Callable[..., ViewReport]] = None,
        force: bool = False,
    ) -> dict:
        """Analyse every queued photo, then pick one representative per view.

        ``vision_factory(view)`` returns the vision stage for that view (the web
        layer passes ``functools.partial(vision_stage, client)``); ``None`` keeps
        the analysis geometry-only.
        """
        run = analyzer or analyze_view
        backend = pose_backend
        for capture_id in list(self._order):
            entry = self._entries[capture_id]
            if entry.state == "duplicate":
                continue
            if entry.state != "queued" and not force:
                continue
            if entry.image is None:
                continue
            self._entries[capture_id] = replace(entry, state="analyzing")
            pose: Optional[PoseEstimate] = None
            pose_error = ""
            if backend is not None:
                try:
                    pose = backend.extract(entry.image)  # type: ignore[union-attr]
                except Exception as exc:  # a backend bug is a state, not a crash
                    pose_error = f"pose_backend_error:{type(exc).__name__}"
            assignment = assign_view(
                pose.landmarks if pose is not None and pose.available else None,
                manual=entry.manual_view,
            )
            view = assignment.view
            stage = None
            if view in {item.value for item in ViewName} and vision_factory is not None:
                stage = vision_factory(ViewName(view))
            report = run(
                entry.image,
                ViewName(view) if view in {item.value for item in ViewName} else ViewName.FRONT,
                pose_backend=backend,
                pose_estimate=pose if pose is not None else None,
                vision=stage,
            )
            state = {
                CaptureState.ACCEPTED: "accepted",
                CaptureState.NEEDS_RETAKE: "needs_retake",
                CaptureState.PROCESSING_FAILED: "failed",
            }.get(report.state, "failed")
            messages = list(report.messages_fa)
            if view == "unknown":
                messages.insert(0, "نمای این عکس خودکار تعیین نشد؛ با یک کلیک انتخابش کن.")
                if state == "accepted":
                    state = "unassigned"
            if pose_error:
                messages.append("موتور نقاط بدن خطا داد؛ این عکس پردازش نشد.")
            quality_status = ""
            if report.quality is not None:
                quality_status = {
                    "Q3_GOOD": "pass",
                    "Q2_ACCEPTABLE": "pass",
                    "Q1_RETAKE_REQUIRED": "warn",
                    "Q0_UNUSABLE": "fail",
                }.get(report.quality.status.value, "")
            self._entries[capture_id] = replace(
                entry,
                view=view,
                view_source=assignment.source,
                view_confidence=assignment.confidence,
                likelihood=assignment.likelihood,
                state=state,
                quality_status=quality_status,
                stage_status={item.stage: item.status for item in report.stages},
                messages_fa=tuple(dict.fromkeys(messages)),
                report=report,
            )
        self._choose_representatives()
        return self.summary()

    def _choose_representatives(self) -> None:
        best: dict[str, CaptureEntry] = {}
        for entry in self.entries:
            if not entry.usable_for_metrics:
                continue
            current = best.get(entry.view)
            if current is None or _rank(entry) > _rank(current):
                best[entry.view] = entry
        for capture_id, entry in list(self._entries.items()):
            flag = best.get(entry.view) is not None and best[entry.view].capture_id == capture_id
            if entry.is_representative != flag:
                self._entries[capture_id] = replace(entry, is_representative=flag)

    def representatives(self) -> dict[str, CaptureEntry]:
        return {view: entry for view, entry in ((item.view, item) for item in self.entries) if entry.is_representative}

    def repeats(self) -> dict[str, tuple[CaptureEntry, ...]]:
        """Accepted photos that are not the representative, per view."""
        grouped: dict[str, list[CaptureEntry]] = {}
        for entry in self.entries:
            if entry.usable_for_metrics and not entry.is_representative:
                grouped.setdefault(entry.view, []).append(entry)
        return {view: tuple(items) for view, items in grouped.items()}

    # ---------- payloads ----------
    def summary(self) -> dict:
        counts = self.counts()
        return {
            "set_id": self.set_id,
            "created_at": self.created_at,
            "policy_version": self.policy.get("policy_version"),
            "caps": {"soft_cap_total": self.soft_cap_total, "soft_cap_per_view": self.soft_cap_per_view},
            "counts": counts,
            "remaining": max(0, self.soft_cap_total - counts["total"]),
            "captures": [entry.as_dict() for entry in self.entries],
            "representatives": {
                view: entry.capture_id for view, entry in self.representatives().items()
            },
            "views_ready": sorted(self.representatives()),
            "views_missing": sorted(
                view.value for view in ViewName if view.value not in self.representatives()
            ),
            "state_counts": {
                state: len([entry for entry in self.entries if entry.state == state]) for state in STATES
            },
        }

    def dossier_captures(self) -> tuple[dict, ...]:
        """Capture rows for the dossier — hashes and outcomes, never pixels."""
        return tuple(entry.as_dict() for entry in self.entries)

    def reports_by_view(self) -> dict[ViewName, ViewReport]:
        """One report per view: the representative's."""
        reports: dict[ViewName, ViewReport] = {}
        for view, entry in self.representatives().items():
            if entry.report is not None:
                reports[ViewName(view)] = entry.report
        return reports


class CaptureSetStore:
    """In-memory sessions for the web layer; nothing is written to disk here."""

    def __init__(self, *, max_sets: int = 32) -> None:
        self._sets: dict[str, CaptureSet] = {}
        self._max_sets = max_sets

    def create(self, *, policy: Optional[dict] = None) -> CaptureSet:
        if len(self._sets) >= self._max_sets:
            oldest = next(iter(self._sets))
            del self._sets[oldest]
        capture_set = CaptureSet(policy=policy or load_capture_policy())
        self._sets[capture_set.set_id] = capture_set
        return capture_set

    def get(self, set_id: str) -> Optional[CaptureSet]:
        return self._sets.get(set_id)

    def require(self, set_id: str) -> CaptureSet:
        capture_set = self._sets.get(set_id)
        if capture_set is None:
            raise KeyError(set_id)
        return capture_set

    def delete(self, set_id: str) -> bool:
        return self._sets.pop(set_id, None) is not None

    def ids(self) -> Iterable[str]:
        return tuple(self._sets)
