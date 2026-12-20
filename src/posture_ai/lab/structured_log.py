"""Structured log lines that cannot carry a person.

Every line is one JSON object with a fixed small vocabulary. Two rules are enforced
in code, not by discipline:

* a key outside :data:`ALLOWED_KEYS` is dropped (so ``person_key``, ``name`` or
  ``note_fa`` never leave the process even by accident);
* an identifier is replaced by a short salted hash before it is written, so an
  operator can correlate two events without learning who they were about.

The module writes through the standard :mod:`logging` tree, so a host can point it
wherever it likes; nothing here opens files or prints to stdout.
"""
from __future__ import annotations

import hashlib
import json
import logging
from typing import Any, Mapping, Optional

LOGGER_NAME = "posture_ai.lab"

#: The only keys a log line may carry. Anything else is dropped silently — a
#: dropped field is a smaller problem than a leaked name.
ALLOWED_KEYS = frozenset(
    {
        "event",
        "route",
        "method",
        "status",
        "code",
        "duration_ms",
        "count",
        "limit",
        "window",
        "schema_version",
        "artifact",
        "mode",
        "person_ref",
        "session_ref",
        "detail",
    }
)

#: Keys that look like an identifier and must be hashed rather than copied.
_IDENTIFIER_KEYS = frozenset({"person_ref", "session_ref", "detail"})

_SALT = "posture-ai-lab-log"


def reference(value: str) -> str:
    """A short, stable, non-reversible reference for an identifier."""
    if not value:
        return ""
    return "ref_" + hashlib.sha256(f"{_SALT}:{value}".encode("utf-8")).hexdigest()[:12]


def _clean(fields: Mapping[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, value in fields.items():
        if key not in ALLOWED_KEYS:
            continue
        if key in _IDENTIFIER_KEYS:
            cleaned[key] = reference(str(value))
        elif isinstance(value, (int, float, bool)) or value is None:
            cleaned[key] = value
        else:
            cleaned[key] = str(value)[:200]
    return cleaned


def event(event_name: str, /, *, logger: Optional[logging.Logger] = None, **fields: Any) -> str:
    """Write one line and return it (returning it makes the test trivial)."""
    payload = {"event": str(event_name)}
    payload.update(_clean(fields))
    line = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    (logger or logging.getLogger(LOGGER_NAME)).info(line)
    return line


def configure(level: int = logging.INFO) -> logging.Logger:
    """Attach one plain handler, once, so a script shows the lines."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        logger.addHandler(handler)
    return logger


__all__ = ["ALLOWED_KEYS", "LOGGER_NAME", "configure", "event", "reference"]
