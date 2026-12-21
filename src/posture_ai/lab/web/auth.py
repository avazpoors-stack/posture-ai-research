"""Who may call the API, and how often.

Two decisions live here, both fail-closed:

* **Binding to a real network interface means a token.** On loopback the lab behaves
  exactly as before — no token, no setup, one person at one keyboard. On ``0.0.0.0``
  (or any non-loopback host) a token is required; if none is configured the server
  refuses to start rather than serving a stranger. The refusal is a sentence, not a
  stack trace, and the escape hatch is explicit (``POSTURE_AI_LAB_ALLOW_NO_AUTH=1``).
* **Rate limits are counted in the database.** The bucket is a SHA-256 of the caller
  plus a salt, so the table cannot be used to reconstruct who called.

The token is compared with :func:`hmac.compare_digest`, so a wrong token costs the
same time as a right one.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import time
from dataclasses import dataclass
from typing import Mapping, Optional

TOKEN_ENV = "POSTURE_AI_LAB_TOKEN"
ALLOW_NO_AUTH_ENV = "POSTURE_AI_LAB_ALLOW_NO_AUTH"
RATE_LIMIT_ENV = "POSTURE_AI_LAB_RATE_LIMIT"

#: Default requests per window, per caller. Generous for one person, useless for a
#: scraper: 120 requests in five minutes is more than the UI ever sends.
DEFAULT_RATE_LIMIT = 120
DEFAULT_RATE_WINDOW_SECONDS = 300

AUTH_REQUIRED_FA = "این سرور روی شبکه باز است و توکن دسترسی لازم دارد."
TOKEN_MISSING_FA = (
    "سرور روی آدرس شبکه راه نمی‌افتد مگر توکن تعیین شود: "
    f"متغیر {TOKEN_ENV} را تنظیم کن یا عمداً {ALLOW_NO_AUTH_ENV}=1 بگذار."
)
RATE_LIMIT_FA = "تعداد درخواست‌ها در این بازه زیاد بود؛ کمی بعد دوباره تلاش کن."

_LOOPBACK_HOSTS = {"127.0.0.1", "::1", "localhost", ""}


class AuthConfigError(RuntimeError):
    """A refusal to start; the message is shown to the operator as written."""


def is_loopback(host: str) -> bool:
    return str(host or "").strip().lower() in _LOOPBACK_HOSTS


def require_auth(host: str) -> bool:
    """Server mode means a token; local mode is unchanged."""
    return not is_loopback(host)


def configured_token(environ: Optional[Mapping[str, str]] = None) -> str:
    env = os.environ if environ is None else environ
    return str(env.get(TOKEN_ENV) or "").strip()


def check_startup(host: str, environ: Optional[dict] = None) -> None:
    """Refuse to serve a network interface without a token."""
    env = os.environ if environ is None else environ
    if not require_auth(host):
        return
    if configured_token(env):
        return
    if str(env.get(ALLOW_NO_AUTH_ENV) or "").strip() in {"1", "true", "yes"}:
        return
    raise AuthConfigError(TOKEN_MISSING_FA)


def enforce_token(host: str, environ: Optional[Mapping[str, str]] = None) -> bool:
    """Whether a caller must present the token.

    A network bind with a configured token enforces it. A network bind the operator
    explicitly opened (``ALLOW_NO_AUTH``) does not — otherwise that opt-in only
    silenced the startup refusal and left a server nobody could use. Loopback never
    enforces, which is what the tests and a local session rely on.
    """
    if not require_auth(host):
        return False
    return bool(configured_token(environ))


def token_matches(supplied: str, expected: str) -> bool:
    if not expected:
        return False
    return hmac.compare_digest(str(supplied or ""), str(expected))


def bearer_from_header(value: str) -> str:
    """Pull the token out of ``Authorization: Bearer <token>``; ``""`` otherwise."""
    text = str(value or "").strip()
    if not text.lower().startswith("bearer "):
        return ""
    return text[7:].strip()


def rate_limit_config(environ: Optional[Mapping[str, str]] = None) -> tuple[int, int]:
    env = os.environ if environ is None else environ
    try:
        limit = int(env.get(RATE_LIMIT_ENV) or DEFAULT_RATE_LIMIT)
    except (TypeError, ValueError):
        limit = DEFAULT_RATE_LIMIT
    return max(1, limit), DEFAULT_RATE_WINDOW_SECONDS


def caller_bucket(caller: str, *, salt: str = "posture-ai-lab") -> str:
    """A stable bucket for a caller, with no way back to the caller."""
    digest = hashlib.sha256(f"{salt}:{caller}".encode("utf-8")).hexdigest()
    return "rl_" + digest[:32]


@dataclass(frozen=True)
class RateDecision:
    allowed: bool
    hits: int
    limit: int

    def as_dict(self) -> dict[str, int | bool]:
        return {"allowed": self.allowed, "hits": self.hits, "limit": self.limit}


def current_window(now: Optional[float] = None, *, window: int = DEFAULT_RATE_WINDOW_SECONDS) -> int:
    stamp = int(now if now is not None else time.time())
    return stamp - (stamp % max(1, window))


def hit_limit(repository, caller: str, *, limit: int, window: int) -> RateDecision:  # noqa: ANN001
    """Count one request for ``caller`` in the current fixed window."""
    allowed, hits = repository.rate_limit_hit(
        caller_bucket(caller), window_start=current_window(window=window), limit=limit
    )
    return RateDecision(allowed=allowed, hits=hits, limit=limit)


class PersistentRateLimiter:
    """A limiter backed by the lab database, opened on first use.

    Opened lazily so a loopback session never creates a file it does not need, and
    closed by :meth:`close` from the server's shutdown path.
    """

    def __init__(
        self, path: Optional[str] = None, *, environ: Optional[Mapping[str, str]] = None
    ) -> None:
        env = os.environ if environ is None else environ
        self.path = path or env.get("POSTURE_AI_LAB_DB")
        self.limit, self.window = rate_limit_config(env)
        self._repository = None

    def _open(self):  # noqa: ANN202
        if self._repository is None:
            from posture_ai.lab.database.repository import LabRepository

            self._repository = LabRepository(self.path)
        return self._repository

    def check(self, caller: str) -> RateDecision:
        return hit_limit(self._open(), caller, limit=self.limit, window=self.window)

    def close(self) -> None:
        if self._repository is not None:
            self._repository.close()
            self._repository = None


__all__ = [
    "ALLOW_NO_AUTH_ENV",
    "AUTH_REQUIRED_FA",
    "AuthConfigError",
    "DEFAULT_RATE_LIMIT",
    "DEFAULT_RATE_WINDOW_SECONDS",
    "RATE_LIMIT_FA",
    "TOKEN_ENV",
    "TOKEN_MISSING_FA",
    "PersistentRateLimiter",
    "RateDecision",
    "bearer_from_header",
    "caller_bucket",
    "check_startup",
    "configured_token",
    "enforce_token",
    "current_window",
    "hit_limit",
    "is_loopback",
    "rate_limit_config",
    "require_auth",
    "token_matches",
]
