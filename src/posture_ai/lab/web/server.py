"""The handler: routing, JSON, and the guard rails around both.

Split out of the single-file module; behaviour is unchanged.
"""
from __future__ import annotations


import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional


from urllib.parse import urlsplit

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.image_service import ImageRejected
from posture_ai.lab.silhouette_engine import describe_backends
from posture_ai.lab.dossier import DossierError

from .assets import PAGE
from .errors import (
    MAX_UPLOAD_BYTES,
    _COACH_ERRORS_FA,
    _image_error_fa,
    _query_value,
    _status_for,
    _weeks_param,
)
from .media_routes import (
    _health,
    _policy_backend,
    analyze_payload,
    history,
    store_artifacts,
    vision_backends_payload,
)
from .multiview_routes import (
    multiview_report_payload,
    multiview_save_payload,
    multiview_start_payload,
    multiview_view_payload,
)
from .capture_routes import (
    capture_add_payload,
    capture_analyze_payload,
    capture_remove_payload,
    capture_median_payload,
    capture_start_payload,
    capture_view_payload,
)
from .dossier_routes import (
    dossier_build_payload,
    dossier_delete_payload,
    dossier_get_payload,
    dossier_list_payload,
    dossier_program_for,
    dossier_program_payload,
    person_delete_payload,
)
from .coach_routes import coach_feedback_save, coach_next_cycle, coach_profile_payload
from . import deps


def default_host() -> str:
    """Loopback unless the operator explicitly opts into a network binding."""
    return os.environ.get("POSTURE_AI_LAB_HOST", "127.0.0.1")


def make_server(host: Optional[str] = None, port: Optional[int] = None) -> ThreadingHTTPServer:
    host = host or default_host()
    resolved_port = port if port is not None else int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, resolved_port), LabRequestHandler)
    server.daemon_threads = True
    return server


def main() -> int:
    host = default_host()
    server = make_server(host)
    actual_port = server.server_address[1]
    print(f"Posture AI lab listening on http://{host}:{actual_port}")
    if host not in {"127.0.0.1", "localhost", "::1"}:
        print("warning: bound to a non-loopback address; the analysis endpoint is reachable from the network.")
    print(LAB_NOTICE_FA)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("stopped")
    return 0


#: Content types a browser can send from another site without a preflight. The API
#: only speaks JSON, so anything in this set is either a mistake or a cross-site
#: attempt dressed as a form post.
_SIMPLE_REQUEST_TYPES = {
    "application/x-www-form-urlencoded",
    "multipart/form-data",
    "text/plain",
}


def _origin_allowed(origin: str | None, host: str | None) -> bool:
    """A browser POST must come from this same origin.

    Servers cannot see intent, but they can see where a request claims to come
    from: a browser always sends ``Origin`` on a cross-site write, and a
    non-browser client (curl, the test client, a desktop shell) sends none. So the
    rule is narrow on purpose — an absent header is allowed, a foreign origin is
    not, and ``null`` (a sandboxed frame or a ``file://`` page) is treated as
    foreign because it cannot be verified.
    """
    if not origin:
        return True
    if origin == "null":
        return False
    parsed = urlsplit(origin)
    if not parsed.netloc or not host:
        return False
    return parsed.netloc.lower() == host.lower()


def _content_type_refused(content_type: str | None) -> bool:
    """True for the two shapes a cross-site form can send without a preflight."""
    if not content_type:
        return False
    return content_type.split(";", 1)[0].strip().lower() in _SIMPLE_REQUEST_TYPES


class LabRequestHandler(BaseHTTPRequestHandler):
    server_version = "PostureAILab/0.1"

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict) -> None:
        self._send(status, json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def do_GET(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        if path in {"/", "/index.html"}:
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/api/health":
            self._json(200, _health())
        elif path == "/api/vision_backends":
            self._json(200, vision_backends_payload())
        elif path == "/api/segmentation_backends":
            self._json(
                200,
                {
                    "backends": describe_backends(),
                    "fallback_backend": _policy_backend(),
                    "policy_status": "undecided_pending_protocol_comparison",
                },
            )
        elif path == "/api/history":
            limit = 10
            query = self.path.split("?", 1)[1] if "?" in self.path else ""
            for part in query.split("&"):
                if part.startswith("limit="):
                    try:
                        limit = max(1, min(50, int(part.split("=", 1)[1])))
                    except ValueError:
                        limit = 10
            self._json(200, history(limit))
        elif path == "/api/options":
            from posture_ai.lab.options import lab_form_options

            self._json(200, lab_form_options())
        elif path == "/api/notice":
            self._json(200, {"notice_fa": LAB_NOTICE_FA, "version": LAB_VERSION})
        elif path == "/api/dossier":
            limit = 20
            query = self.path.split("?", 1)[1] if "?" in self.path else ""
            for part in query.split("&"):
                if part.startswith("limit="):
                    try:
                        limit = int(part.split("=", 1)[1])
                    except ValueError:
                        limit = 20
            try:
                self._json(200, dossier_list_payload(limit))
            except Exception as exc:
                self._json(500, {"error": "dossier_list_failed", "message_fa": f"خواندن فهرست پرونده‌ها انجام نشد ({type(exc).__name__})."})
        elif path.startswith("/api/coach/") and not path.startswith("/api/coach/program"):
            person_key = path[len("/api/coach/") :].strip("/")
            try:
                self._json(200, coach_profile_payload(person_key))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:
                self._json(500, {"error": "coach_profile_failed", "message_fa": f"خواندن پروندهٔ مربی انجام نشد ({type(exc).__name__})."})
        elif path.startswith("/api/dossier/") and path.rstrip("/").endswith("/program"):
            dossier_id = path[len("/api/dossier/") :].rstrip("/")[: -len("/program")].strip("/")
            goal = _query_value(self.path, "goal")
            weeks = _weeks_param(_query_value(self.path, "weeks"))
            try:
                self._json(200, dossier_program_for(dossier_id, save=False, goal=goal, weeks=weeks))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:
                self._json(500, {"error": "program_failed", "message_fa": f"ساخت برنامه انجام نشد ({type(exc).__name__})."})
        elif path.startswith("/api/dossier/"):
            dossier_id = path[len("/api/dossier/") :].strip("/")
            try:
                self._json(200, dossier_get_payload(dossier_id))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:  # a storage bug must not leak a stack trace
                self._json(500, {"error": "dossier_read_failed", "message_fa": f"خواندن پرونده انجام نشد ({type(exc).__name__})."})
        elif path == "/api/capture/policy":
            policy = deps.load_capture_policy()
            self._json(
                200,
                {
                    "policy": policy,
                    "caps": {
                        "soft_cap_total": policy.get("soft_cap_total"),
                        "soft_cap_per_view": policy.get("soft_cap_per_view"),
                    },
                },
            )
        else:
            self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        templated = (
            path.startswith("/api/dossier/") and path.rstrip("/").endswith("/program")
        ) or (
            path.startswith("/api/coach/")
            and path.rstrip("/").endswith(("/feedback", "/next-cycle"))
        )
        if path not in {
            "/api/analyze",
            "/api/artifacts",
            "/api/multiview/session",
            "/api/multiview/view",
            "/api/multiview/report",
            "/api/multiview/save",
            "/api/capture/set",
            "/api/capture/add",
            "/api/capture/analyze",
            "/api/capture/view",
            "/api/capture/remove",
            "/api/capture/median",
            "/api/dossier",
            "/api/dossier/program",
            "/api/coach/program",
        } and not templated:
            self._json(404, {"error": "not_found"})
            return
        if not _origin_allowed(self.headers.get("Origin"), self.headers.get("Host")):
            self._json(
                403,
                {
                    "error": "cross_origin",
                    "message_fa": "این درخواست از یک مبدأ دیگر آمده و پذیرفته نمی‌شود.",
                },
            )
            return
        if _content_type_refused(self.headers.get("Content-Type")):
            self._json(
                415,
                {
                    "error": "unsupported_content_type",
                    "message_fa": "بدنهٔ درخواست باید JSON باشد.",
                },
            )
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._json(400, {"error": "invalid_content_length"})
            return
        if length <= 0 or length > MAX_UPLOAD_BYTES * 2:
            self._json(413, {"error": "payload_too_large", "message_fa": "حجم درخواست بیش از حد مجاز است."})
            return
        try:
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"error": "invalid_json"})
            return
        try:
            if path == "/api/artifacts":
                self._json(200, store_artifacts(payload))
            elif path == "/api/multiview/session":
                self._json(200, multiview_start_payload())
            elif path == "/api/multiview/view":
                self._json(200, multiview_view_payload(payload))
            elif path == "/api/multiview/report":
                self._json(200, multiview_report_payload(payload))
            elif path == "/api/multiview/save":
                self._json(200, multiview_save_payload(payload))
            elif path == "/api/capture/set":
                self._json(200, capture_start_payload(payload))
            elif path == "/api/capture/add":
                self._json(200, capture_add_payload(payload))
            elif path == "/api/capture/analyze":
                self._json(200, capture_analyze_payload(payload))
            elif path == "/api/capture/view":
                self._json(200, capture_view_payload(payload))
            elif path == "/api/capture/remove":
                self._json(200, capture_remove_payload(payload))
            elif path == "/api/capture/median":
                self._json(200, capture_median_payload(payload))
            elif path == "/api/dossier":
                self._json(200, dossier_build_payload(payload))
            elif path == "/api/dossier/program":
                self._json(200, dossier_program_payload(payload))
            elif path == "/api/coach/program":
                self._json(200, dossier_program_payload(payload))
            elif path.startswith("/api/coach/") and path.rstrip("/").endswith("/next-cycle"):
                person_key = path[len("/api/coach/") :].rstrip("/")[: -len("/next-cycle")].strip("/")
                try:
                    self._json(200, coach_next_cycle(person_key, payload or {}))
                except (ImageRejected, ValueError) as exc:
                    code = str(exc.args[0]) if exc.args else "invalid_cycle"
                    self._json(
                        _status_for(code),
                        {"error": code, "message_fa": _COACH_ERRORS_FA.get(code) or "پاسخ‌های چرخه کامل نیست."},
                    )
            elif path.startswith("/api/coach/") and path.rstrip("/").endswith("/feedback"):
                person_key = path[len("/api/coach/") :].rstrip("/")[: -len("/feedback")].strip("/")
                try:
                    self._json(200, coach_feedback_save(person_key, payload or {}))
                except (ImageRejected, ValueError) as exc:
                    code = str(exc.args[0]) if exc.args else "invalid_feedback"
                    self._json(
                        _status_for(code),
                        {
                            "error": code,
                            "message_fa": _COACH_ERRORS_FA.get(code)
                            or _image_error_fa(code),
                        },
                    )
            elif path.startswith("/api/dossier/") and path.rstrip("/").endswith("/program"):
                dossier_id = path[len("/api/dossier/") :].rstrip("/")[: -len("/program")].strip("/")
                self._json(
                    200,
                    dossier_program_for(
                        dossier_id,
                        payload=payload,
                        save=True,
                        goal=(payload or {}).get("goal") or None,
                        weeks=_weeks_param((payload or {}).get("weeks")),
                    ),
                )
            else:
                self._json(200, analyze_payload(payload))
        except DossierError as exc:
            # The message is Persian and names only the value the person typed, so it
            # is safe to show as-is. A 500 here would hide an input mistake.
            self._json(400, {"error": "invalid_dossier", "message_fa": str(exc)})
        except ImageRejected as exc:
            self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
        except Exception as exc:  # keep the UI alive; never echo image data
            self._json(500, {"error": "analysis_failed", "message_fa": f"تحلیل انجام نشد ({type(exc).__name__})."})

    def do_DELETE(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        if not _origin_allowed(self.headers.get("Origin"), self.headers.get("Host")):
            self._json(
                403,
                {
                    "error": "cross_origin",
                    "message_fa": "این درخواست از یک مبدأ دیگر آمده و پذیرفته نمی‌شود.",
                },
            )
            return
        if not path.startswith(("/api/dossier/", "/api/coach/")):
            self._json(404, {"error": "not_found"})
            return
        if path.startswith("/api/coach/"):
            person_key = path[len("/api/coach/") :].strip("/")
            try:
                self._json(200, person_delete_payload(person_key))
            except ImageRejected as exc:
                self._json(_status_for(str(exc)), {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
            except Exception as exc:
                self._json(500, {"error": "person_delete_failed", "message_fa": f"حذف پروندهٔ شخص انجام نشد ({type(exc).__name__})."})
            return
        dossier_id = path[len("/api/dossier/") :].strip("/")
        try:
            self._json(200, dossier_delete_payload(dossier_id))
        except ImageRejected as exc:
            self._json(400, {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
        except Exception as exc:
            self._json(500, {"error": "dossier_delete_failed", "message_fa": f"حذف پرونده انجام نشد ({type(exc).__name__})."})

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        # Deliberately minimal: no query strings, no image content, no identifiers.
        print(f"[lab] {self.command} {self.path.split('?', 1)[0]} -> {args[1] if len(args) > 1 else ''}")
