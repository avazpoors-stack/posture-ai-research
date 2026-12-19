"""Compatibility facade for the split web layer.

The implementation now lives in :mod:`posture_ai.lab.web`:

    web/server.py            routing, JSON, the guard rails
    web/media_routes.py      health, vision, artifacts, single-image pipeline
    web/multiview_routes.py  the three-view session
    web/capture_routes.py    a capture set
    web/dossier_routes.py    dossier, program, cycle, erasure
    web/coach_routes.py      session feedback and the person card
    web/state.py             the process-wide stores
    web/deps.py              the three replaceable factories
    web/assets.py            the page, assembled from web/static/

This module keeps two promises that are worth more than the tidier import graph:
``python -m posture_ai.lab.web_ui`` still starts the server, and every name that
existing tests import from here still exists and still refers to *one* object.

The second promise is why the module swaps its own class: the stores and the
factories are read and written through this module by tests (and by anyone who
pinned the old API), while the routes read them from their owner module. Without
the forwarding below, ``web_ui.MULTIVIEW_SESSIONS = store`` would silently change
nothing. With it, a write here *is* a write there — one object, two doors.

New code should import the submodules directly and ignore this file.
"""
from __future__ import annotations

import sys
import types

from posture_ai.lab.multiview import MultiViewSessionStore, ViewName
from posture_ai.lab.web import assets, deps, errors, server, state
from posture_ai.lab.web.assets import PAGE, STATIC_DIR, page_with_options
from posture_ai.lab.web.capture_routes import (
    capture_add_payload,
    capture_analyze_payload,
    capture_median_payload,
    capture_remove_payload,
    capture_start_payload,
    capture_view_payload,
)
from posture_ai.lab.web.coach_routes import coach_feedback_save, coach_profile_payload
from posture_ai.lab.web.dossier_routes import (
    _coach_response,
    _cycle_response,
    _program_response,
    dossier_build_payload,
    dossier_delete_payload,
    dossier_get_payload,
    dossier_list_payload,
    dossier_program_for,
    dossier_program_payload,
    person_delete_payload,
)
from posture_ai.lab.web.errors import (
    MAX_UPLOAD_BYTES,
    _COACH_ERRORS_FA,
    _IMAGE_ERRORS_FA,
    _image_error_fa,
    _query_value,
    _status_for,
    _weeks_param,
)
from posture_ai.lab.web.media_routes import (
    ARTIFACT_ERRORS_FA,
    VISION_BACKEND_LABEL_FA,
    VISION_BACKENDS,
    VISION_REASON_FA,
    _health,
    _policy_backend,
    analyze_payload,
    history,
    store_artifacts,
    vision_backends_payload,
    vision_reason_fa,
)
from posture_ai.lab.web.multiview_routes import (
    LANDMARK_STATE_FA,
    multiview_report_payload,
    multiview_save_payload,
    multiview_start_payload,
    multiview_view_payload,
)
from posture_ai.lab.web.multiview_routes import (
    _decode_image as _decode_image,
)
from posture_ai.lab.web.multiview_routes import (
    _view_response as _view_response,
)
from posture_ai.lab.web.server import LabRequestHandler, default_host, main, make_server
from posture_ai.lab.web.state import (
    CAPTURE_SETS,
    DEFAULT_DOSSIER_DB,
    MULTIVIEW_SESSIONS,
    _dossier_db_path,
    _repository,
)

#: Names whose value must be shared with the module that owns it.
_OWNERS: dict[str, types.ModuleType] = {
    "MULTIVIEW_SESSIONS": state,
    "CAPTURE_SETS": state,
    "create_pose_engine": deps,
    "create_vision_client": deps,
    "load_capture_policy": deps,
}


# Seed the module dict with the current values of the forwarded names. Reading them
# still goes through the proxy below, but a caller that records "the old value"
# (pytest's monkeypatch does exactly this, from ``__dict__``) now finds the real one
# and can restore it through ``__setattr__``.
globals().update({name: getattr(owner, name) for name, owner in _OWNERS.items()})


class _Facade(types.ModuleType):
    """Forward the injected names to their owner, so there is only one object."""

    def __getattribute__(self, name: str):
        owner = _OWNERS.get(name)
        if owner is not None:
            return getattr(owner, name)
        return super().__getattribute__(name)

    def __setattr__(self, name: str, value) -> None:
        owner = _OWNERS.get(name)
        if owner is not None:
            setattr(owner, name, value)
            return
        super().__setattr__(name, value)


sys.modules[__name__].__class__ = _Facade

__all__ = [
    "ARTIFACT_ERRORS_FA",
    "CAPTURE_SETS",
    "DEFAULT_DOSSIER_DB",
    "LANDMARK_STATE_FA",
    "LabRequestHandler",
    "MAX_UPLOAD_BYTES",
    "MULTIVIEW_SESSIONS",
    "MultiViewSessionStore",
    "ViewName",
    "PAGE",
    "STATIC_DIR",
    "VISION_BACKENDS",
    "VISION_BACKEND_LABEL_FA",
    "VISION_REASON_FA",
    "analyze_payload",
    "assets",
    "capture_add_payload",
    "capture_analyze_payload",
    "capture_remove_payload",
    "capture_start_payload",
    "capture_view_payload",
    "coach_feedback_save",
    "coach_profile_payload",
    "default_host",
    "deps",
    "dossier_build_payload",
    "dossier_delete_payload",
    "dossier_get_payload",
    "dossier_list_payload",
    "dossier_program_for",
    "dossier_program_payload",
    "errors",
    "history",
    "main",
    "make_server",
    "multiview_report_payload",
    "multiview_save_payload",
    "multiview_start_payload",
    "multiview_view_payload",
    "page_with_options",
    "person_delete_payload",
    "server",
    "state",
    "store_artifacts",
    "vision_backends_payload",
    "vision_reason_fa",
]

if __name__ == "__main__":
    raise SystemExit(main())
