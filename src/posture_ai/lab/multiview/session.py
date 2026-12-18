"""In-memory session for the three-step upload flow.

A session holds *results*, never images: each capture is analysed immediately and
the bytes are dropped. Nothing is written to disk here — persistence only happens
when the caller explicitly asks the repository to store the report.

Sessions expire so a long-running local server does not keep participant-linked
results forever.
"""
from __future__ import annotations

import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Mapping, Optional

from .engine import analyze_view
from .fusion import FusionReport, fuse, view_evidence_from_report
from .report import UnifiedReport, build_unified_report
from .views import CaptureState, ViewName, ViewReport

__all__ = ["MultiViewSession", "MultiViewSessionStore", "SessionNotFound"]

DEFAULT_TTL_SECONDS = 1800  # 30 minutes


class SessionNotFound(KeyError):
    """Raised when a session id is unknown or has expired."""


@dataclass
class MultiViewSession:
    """One user's three captures, identified by an opaque id."""

    session_id: str
    created_at: str
    views: dict[ViewName, ViewReport] = field(default_factory=dict)
    last_used: float = field(default_factory=time.monotonic)

    @property
    def complete(self) -> bool:
        return all(view in self.views for view in ViewName)

    def states(self) -> dict[ViewName, CaptureState]:
        return {view: report.state for view, report in self.views.items()}


class MultiViewSessionStore:
    """Small, explicit store: create, analyse one view, build the report."""

    def __init__(self, ttl_seconds: int = DEFAULT_TTL_SECONDS) -> None:
        self._sessions: dict[str, MultiViewSession] = {}
        self.ttl_seconds = ttl_seconds

    # -- lifecycle ---------------------------------------------------------
    def create(self) -> MultiViewSession:
        self._drop_expired()
        session = MultiViewSession(
            session_id=f"mv_{secrets.token_urlsafe(12)}",
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        )
        self._sessions[session.session_id] = session
        return session

    def get(self, session_id: str) -> MultiViewSession:
        self._drop_expired()
        session = self._sessions.get(str(session_id))
        if session is None:
            raise SessionNotFound(session_id)
        session.last_used = time.monotonic()
        return session

    def replace_view(
        self,
        session_id: str,
        view: ViewName,
        image_bytes: bytes,
        *,
        pose_backend=None,
        policy: Optional[dict] = None,
        vision=None,
    ) -> ViewReport:
        """Analyse one capture and store only its result.

        Re-uploading the same view replaces it, so a bad photo never forces the
        user to redo the other two.
        """
        session = self.get(session_id)
        report = analyze_view(image_bytes, view, pose_backend=pose_backend, policy=policy, vision=vision)
        session.views[view] = report
        return report

    def fused(self, session_id: str) -> tuple[FusionReport, UnifiedReport]:
        """Fuse the session into findings and the printable document.

        This is the only way a session becomes a report: the page, the CLI and
        the database all read the same pair, so none of them can drift into a
        vocabulary of its own.
        """
        views = self.views(session_id)
        evidences = [view_evidence_from_report(report, session_id=session_id) for report in views.values()]
        fusion = fuse(evidences)
        document = build_unified_report(fusion, views, session_id=session_id)
        return fusion, document

    def views(self, session_id: str) -> Mapping[ViewName, ViewReport]:
        return dict(self.get(session_id).views)

    def drop(self, session_id: str) -> None:
        self._sessions.pop(str(session_id), None)

    def count(self) -> int:
        self._drop_expired()
        return len(self._sessions)

    # -- internals ---------------------------------------------------------
    def _drop_expired(self) -> None:
        now = time.monotonic()
        expired = [
            key
            for key, session in self._sessions.items()
            if now - session.last_used > self.ttl_seconds
        ]
        for key in expired:
            self._sessions.pop(key, None)
