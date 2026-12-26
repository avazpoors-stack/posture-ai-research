"""The process-wide stores and the database handle the routes share.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


import os
from pathlib import Path
from typing import Optional


from posture_ai.lab.multiview import (
    MultiViewSessionStore,
)
from posture_ai.lab.capture_set import (
    CaptureSetStore,
)


MULTIVIEW_SESSIONS = MultiViewSessionStore()


CAPTURE_SETS = CaptureSetStore()


# Same anchor as database.repository.DEFAULT_DB_PATH: repo root, never the cwd.
DEFAULT_DOSSIER_DB = str(
    Path(__file__).resolve().parents[4] / "data" / "lab" / "posture_lab.sqlite"
)


def _dossier_db_path(payload: Optional[dict] = None) -> str:
    requested = (payload or {}).get("db_path")
    if isinstance(requested, str) and requested.strip():
        return requested.strip()
    return os.environ.get("POSTURE_AI_LAB_DB") or DEFAULT_DOSSIER_DB


def _repository(payload: Optional[dict] = None):  # noqa: ANN201 - LabRepository
    from posture_ai.lab.database import LabRepository

    return LabRepository(_dossier_db_path(payload))
