"""Dependency-free local web UI for the single-image lab.

Design constraints:
- standard library only (``http.server``), so the app installs with Pillow;
- binds ``0.0.0.0`` and honours ``PORT`` so it works behind a proxy preview;
- uploads stay in memory: no image, report or landmark file is written to disk;
- the page never calls ``localhost`` from the browser; every request is relative.

Run: ``python -m posture_ai.lab.web_ui``
"""
from __future__ import annotations

import base64
import binascii
import io
import json
import uuid
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Optional

from PIL import Image

from posture_ai.lab import LAB_NOTICE_FA, LAB_VERSION
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.image_service import ImageRejected, load_image, sanitize_image
from posture_ai.lab.overlay import render_overlay_svg
from posture_ai.lab.pose_engine import create_pose_engine, export_landmarks
from posture_ai.lab.qwen_service import QwenVisionClient
from posture_ai.lab.silhouette_engine import (
    SEGMENTATION_BACKENDS,
    binarize,
    describe_backends,
    save_artifacts,
    silhouette_image,
)
from posture_ai.lab.report_generator import render_html_fa, render_markdown_fa, report_to_dict

MAX_UPLOAD_BYTES = 12 * 1024 * 1024
PAGE = ""  # assigned below


def _health() -> dict:
    engine = create_pose_engine()
    pose_ok, pose_reason = engine.available()
    client = QwenVisionClient()
    vision_ok, vision_reason = client.available()
    return {
        "version": LAB_VERSION,
        "pose_backend": engine.name,
        "pose_available": pose_ok,
        "pose_reason": pose_reason,
        "vision_model": client.model,
        "vision_available": vision_ok,
        "vision_reason": vision_reason,
        "notice_fa": LAB_NOTICE_FA,
    }


def _mask_to_data_uri(image, max_size: int = 720) -> Optional[str]:  # noqa: ANN001 - PIL image
    """Render the silhouette as a compact data URI (in-memory only)."""
    if image is None:
        return None
    working = image
    if max(working.size) > max_size:
        ratio = max_size / max(working.size)
        working = working.resize(
            (max(1, int(working.width * ratio)), max(1, int(working.height * ratio))),
            Image.Resampling.LANCZOS,
        )
    buffer = io.BytesIO()
    working.convert("RGB").save(buffer, format="PNG", optimize=True)
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


ARTIFACT_ERRORS_FA = {
    "unknown_segmentation_backend": "روش جداسازی انتخاب‌شده شناخته نمی‌شود.",
}


def store_artifacts(payload: dict, *, pose_backend=None, root: Optional[Path] = None) -> dict:  # noqa: ANN001
    """Write the four research artefacts for one explicit operator request.

    Nothing is written during a normal analysis; this runs only when the operator
    presses the save button or calls the endpoint directly.
    """
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    data_url = payload.get("image_base64")
    if not isinstance(data_url, str) or not data_url:
        raise ImageRejected("missing_image")
    encoded = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageRejected("invalid_base64") from exc
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageRejected("image_too_large")

    backend = payload.get("segmentation_backend")
    if backend is not None and backend not in SEGMENTATION_BACKENDS:
        raise ImageRejected("unknown_segmentation_backend")

    report = analyze_image(
        raw, pose_backend=pose_backend, use_vision=False, segmentation_backend=backend
    )
    run_id = f"run_{uuid.uuid4().hex[:16]}"
    backend_name = report.silhouette.backend if report.silhouette else "none"
    base = root or Path(os.environ.get("POSTURE_AI_LAB_ARTIFACTS", "lab_artifacts"))
    folder = base / f"{run_id}__{backend_name}"
    written = save_artifacts(
        folder,
        original_clean=sanitize_image(load_image(raw).image),
        mask=report.silhouette_mask,
        landmarks_json=(
            json.dumps(export_landmarks(report.pose.landmarks), ensure_ascii=False, indent=2)
            if report.pose.landmarks
            else None
        ),
        backend=backend_name,
        run_id=run_id,
        extra_metadata={
            "lab_version": LAB_VERSION,
            "status": report.status.value,
            "quality_status": report.quality.status.value,
            "pose_backend": report.pose.backend,
            "silhouette_status": report.silhouette.status if report.silhouette else "disabled",
        },
    )
    return {
        "run_id": run_id,
        "segmentation_backend": backend_name if report.silhouette else None,
        "folder": str(folder),
        "files": written,
        "silhouette_status": report.silhouette.status if report.silhouette else "disabled",
    }


def history(limit: int = 10) -> dict:
    """Recent runs from the local database, when persistence is configured."""
    if not os.environ.get("POSTURE_AI_LAB_DB"):
        return {"enabled": False, "runs": []}
    from posture_ai.lab.database import LabRepository

    try:
        with LabRepository(os.environ["POSTURE_AI_LAB_DB"]) as repository:
            runs = repository.list_runs(limit=limit)
            return {
                "enabled": True,
                "runs": [
                    {
                        "run_id": item.run_id,
                        "created_at": item.created_at,
                        "status": item.status,
                        "quality": item.quality_status,
                        "pose_backend": item.pose_backend,
                        "vision_model": item.vision_model,
                        "silhouette_backend": item.silhouette_backend,
                        "silhouette_status": item.silhouette_status,
                    }
                    for item in runs
                ],
            }
    except Exception as exc:  # history must never break the UI
        return {"enabled": True, "runs": [], "error": type(exc).__name__}


def analyze_payload(payload: dict, *, pose_backend=None, vision_client=None) -> dict:  # noqa: ANN001
    """Validate a JSON request body, run the pipeline and shape the response.

    The backend arguments exist so tests and tools can replay fixtures; the HTTP
    handler always uses the default MediaPipe backend.
    """
    if not isinstance(payload, dict):
        raise ImageRejected("invalid_body")
    data_url = payload.get("image_base64")
    if not isinstance(data_url, str) or not data_url:
        raise ImageRejected("missing_image")
    encoded = data_url.split(",", 1)[1] if data_url.startswith("data:") else data_url
    try:
        raw = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageRejected("invalid_base64") from exc
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ImageRejected("image_too_large")

    use_vision = bool(payload.get("use_vision", True))
    requested_backend = payload.get("segmentation_backend")
    if requested_backend is not None and requested_backend not in SEGMENTATION_BACKENDS:
        raise ImageRejected("unknown_segmentation_backend")
    report = analyze_image(
        raw,
        pose_backend=pose_backend,
        vision_client=vision_client,
        use_vision=use_vision,
        segmentation_backend=requested_backend,
    )
    landmarks = report.pose.landmarks if report.pose is not None else None
    overlay = render_overlay_svg(landmarks)
    silhouette_png = _mask_to_data_uri(
        silhouette_image(binarize(report.silhouette_mask)) if report.silhouette_mask is not None else None
    )
    response = {
        "report": report_to_dict(report),
        "silhouette_png": silhouette_png,
        "segmentation_backend": report.silhouette.backend if report.silhouette is not None else None,
        "markdown": render_markdown_fa(report),
        "html": render_html_fa(report, render_overlay_svg(landmarks, transparent=False)),
        "overlay_svg": overlay,
        "landmarks": export_landmarks(landmarks) if landmarks is not None else None,
        "run_id": None,
    }

    # Persistence is opt-in: the DB is used only when the operator configured it.
    if os.environ.get("POSTURE_AI_LAB_DB"):
        from posture_ai.lab.database import LabRepository

        with LabRepository(os.environ["POSTURE_AI_LAB_DB"]) as repository:
            response["run_id"] = repository.save_report(report)
    return response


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
        elif path == "/api/notice":
            self._json(200, {"notice_fa": LAB_NOTICE_FA, "version": LAB_VERSION})
        else:
            self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802 - stdlib naming
        path = self.path.split("?", 1)[0]
        if path not in {"/api/analyze", "/api/artifacts"}:
            self._json(404, {"error": "not_found"})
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
            else:
                self._json(200, analyze_payload(payload))
        except ImageRejected as exc:
            self._json(400, {"error": str(exc), "message_fa": _image_error_fa(str(exc))})
        except Exception as exc:  # keep the UI alive; never echo image data
            self._json(500, {"error": "analysis_failed", "message_fa": f"تحلیل انجام نشد ({type(exc).__name__})."})

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        # Deliberately minimal: no query strings, no image content, no identifiers.
        print(f"[lab] {self.command} {self.path.split('?', 1)[0]} -> {args[1] if len(args) > 1 else ''}")


_IMAGE_ERRORS_FA = {
    "empty_file": "فایل خالی است.",
    "unreadable_image": "فایل قابل خواندن به‌عنوان تصویر نیست.",
    "missing_image": "تصویری ارسال نشده است.",
    "invalid_base64": "دادهٔ تصویر معتبر نیست.",
    "image_too_large": "حجم تصویر بیش از حد مجاز است.",
}


def _image_error_fa(code: str) -> str:
    if code.startswith("unsupported_format:"):
        return "قالب تصویر پشتیبانی نمی‌شود؛ JPEG، PNG یا WEBP بفرست."
    return _IMAGE_ERRORS_FA.get(code, "تصویر پذیرفته نشد.")


def _policy_backend() -> str:
    """The fallback used when a request names no backend; not a decision."""
    from posture_ai.lab.image_service import load_policy

    try:
        segmentation = load_policy().get("segmentation", {})
        return str(
            segmentation.get("fallback_backend")
            or segmentation.get("backend")
            or "mediapipe_selfie_segmentation"
        )
    except Exception:  # a broken policy must not break the selector
        return "mediapipe_selfie_segmentation"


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


PAGE = r"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Posture AI — آزمایشگاه تک‌عکس</title>
<style>
  :root { color-scheme: dark; --bg:#0b1120; --card:#131c31; --line:#24314d; --ink:#e6edf7; --muted:#93a4c3;
          --accent:#38bdf8; --good:#22c55e; --warn:#f59e0b; --bad:#ef4444; }
  * { box-sizing: border-box; }
  body { margin:0; background:radial-gradient(1200px 600px at 80% -10%, #16233d, var(--bg));
         color:var(--ink); font-family:"Vazirmatn","Segoe UI",Tahoma,sans-serif; line-height:1.85; }
  .wrap { max-width:1180px; margin:0 auto; padding:28px 18px 80px; }
  header h1 { font-size:26px; margin:0 0 8px; }
  header p { color:var(--muted); margin:0; max-width:820px; }
  .notice { margin-top:14px; padding:12px 16px; border:1px solid #3b2f10; background:#2a2109;
            color:#f8d17a; border-radius:12px; font-size:14px; }
  .grid { display:grid; grid-template-columns:1fr 1.15fr; gap:18px; margin-top:22px; align-items:start; }
  @media (max-width: 900px) { .grid { grid-template-columns:1fr; } }
  .card { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:18px; }
  .card h2 { font-size:17px; margin:0 0 12px; }
  .drop { border:2px dashed #2f4062; border-radius:14px; padding:26px 16px; text-align:center;
          color:var(--muted); cursor:pointer; transition:.15s; }
  .drop.hot { border-color:var(--accent); color:var(--ink); background:#0f1b31; }
  .drop strong { color:var(--ink); display:block; margin-bottom:6px; }
  input[type=file] { display:none; }
  .row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:14px; }
  button { font:inherit; border-radius:10px; border:1px solid var(--line); background:#1b2740; color:var(--ink);
           padding:10px 18px; cursor:pointer; }
  button.primary { background:linear-gradient(180deg,#38bdf8,#0ea5e9); color:#04121f; border:0; font-weight:700; }
  button:disabled { opacity:.5; cursor:progress; }
  label.switch { display:inline-flex; align-items:center; gap:8px; color:var(--muted); font-size:14px; }
  .preview img { max-width:100%; border-radius:12px; display:block; }
  .composite { position:relative; }
  .composite .skel { position:absolute; inset:0; pointer-events:none; }
  .composite .skel svg { border-radius:12px; }
  .tabs { display:flex; gap:8px; flex-wrap:wrap; margin-bottom:10px; }
  .tab { padding:6px 12px; font-size:13px; border-radius:999px; background:#16233a; border:1px solid var(--line); color:var(--muted); }
  .tab.active { background:#0c2130; border-color:#1d4b63; color:var(--accent); }
  select { background:#16233a; color:var(--text); border:1px solid var(--line); border-radius:8px; padding:6px 10px; font: inherit; }
  .stages { display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:8px; margin:10px 0 4px; }
  .stage { border:1px solid var(--line); border-radius:12px; padding:8px 10px; background:#0f1a2d; font-size:12.5px; }
  .stage b { display:block; font-size:13px; margin-bottom:2px; }
  .stage .c { color:var(--muted); }
  .hint { color:var(--muted); font-size:13px; }
  .n { direction:ltr; unicode-bidi:isolate; display:inline-block; }
  .badge { display:inline-block; padding:3px 10px; border-radius:999px; font-size:13px; border:1px solid; }
  .b-good { color:var(--good); border-color:#1c6b3a; background:#0e2418; }
  .b-warn { color:var(--warn); border-color:#6b4a10; background:#2a2009; }
  .b-bad  { color:var(--bad);  border-color:#6b1c1c; background:#2a0f0f; }
  .b-info { color:var(--accent); border-color:#1d4b63; background:#0c2130; }
  table { width:100%; border-collapse:collapse; font-size:14px; }
  th, td { text-align:right; padding:8px 6px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { color:var(--muted); font-weight:600; font-size:13px; }
  ul { margin:8px 0; padding-inline-start:20px; }
  li { margin:4px 0; }
  .muted { color:var(--muted); }
  .stack > * + * { margin-top:10px; }
  code { background:#0e1729; padding:1px 6px; border-radius:6px; font-size:13px; }
  details summary { cursor:pointer; color:var(--muted); }
  .empty { color:var(--muted); text-align:center; padding:36px 10px; }
  .spin { width:16px; height:16px; border:2px solid #1e3a5f; border-top-color:var(--accent);
          border-radius:50%; display:inline-block; animation:sp .8s linear infinite; }
  @keyframes sp { to { transform:rotate(360deg); } }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Posture AI — آزمایشگاه تک‌عکس (نمای روبه‌رو)</h1>
    <p>یک عکس تمام‌قد ← کنترل کیفیت ← استخراج نقاط بدن ← شاخص‌های هندسی ← توصیف تصویری اختیاری ← گزارش.</p>
    <div class="notice" id="notice">این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است و تشخیص یا توصیهٔ درمانی نمی‌دهد.</div>
  </header>

  <div class="grid">
    <section class="card stack">
      <h2>۱. بارگذاری عکس</h2>
      <div class="drop" id="drop">
        <strong>عکس را اینجا رها کن یا کلیک کن</strong>
        عکس تمام‌قد، نمای روبه‌رو، پس‌زمینهٔ ساده، بدون فیلتر و بدون برش
        <br><span class="hint">لباس معمولی کافی است؛ لباس ورزشی یا چسبان اجباری نیست. اگر لباس گشاد، مانتو یا پالتو نقطه‌ای از بدن را بپوشاند، نقاط تخمینی با حلقهٔ کهربایی نشان داده می‌شوند و شاخص وابسته «ارزیابی نشد» می‌شود.</span>
        <input type="file" id="file" accept="image/jpeg,image/png,image/webp">
      </div>
      <div class="row">
        <label class="switch"><input type="checkbox" id="useVision" checked> استفاده از مدل بینایی محلی (در صورت نصب)</label>
      </div>
      <div class="row">
        <label class="switch" style="gap:8px">روش جداسازی بدن:
          <select id="backend"><option value="">پیش‌فرض تنظیمات</option></select>
        </label>
      </div>
      <div class="row">
        <button class="primary" id="run" disabled>تحلیل عکس</button>
        <button id="saveArtifacts" disabled>ذخیرهٔ فایل‌ها روی سرور</button>
        <span class="hint" id="state"></span>
      </div>
      <div class="hint" id="artifactResult"></div>
      <div class="tabs" id="tabs" hidden>
        <button class="tab active" data-view="photo">عکس + اسکلت</button>
        <button class="tab" data-view="silhouette">سیلوئت</button>
        <button class="tab" data-view="clean">عکس انتخاب‌شده</button>
      </div>
      <div class="preview" id="preview"></div>
      <div class="hint">تحلیل عادی عکس را ذخیره نمی‌کند؛ چاپ PDF، دانلود یا ذخیرهٔ صریح می‌تواند اطلاعات حساس را روی دیسک ثبت کند.</div>
      <details>
        <summary>وضعیت موتورها</summary>
        <div id="health" class="hint stack">در حال بررسی…</div>
      </details>
    </section>


    <section class="card" id="result">
      <h2>۲. گزارش</h2>
      <div class="empty" id="empty">هنوز عکسی تحلیل نشده است.</div>
    </section>
  </div>

  <section class="card" style="margin-top:18px" id="historyCard" hidden>
    <h2>۳. تاریخچهٔ تحلیل‌ها (SQLite)</h2>
    <div id="history" class="hint">در حال خواندن…</div>
  </section>
</div>

<script>
const state = { file: null, dataUrl: null, view: 'photo', result: null, backends: {}, revision: 0 };
const $ = (id) => document.getElementById(id);

function setState(text, spinning) {
  $('state').textContent = (spinning ? '⏳ ' : '') + text;
}

function renderStage() {
  if (!state.dataUrl) return;
  const view = state.view;
  const result = state.result || {};
  if (view === 'silhouette') {
    if (result.silhouette_png) {
      $('preview').innerHTML = '<img src="' + result.silhouette_png + '" alt="سیلوئت بدن: سیاه روی سفید">' +
        '<div class="hint">بدن سیاه، زمینه سفید؛ نسبت ابعاد و جهت تصویر حفظ شده است.</div>';
    } else {
      $('preview').innerHTML = '<div class="empty">سیلوئت برای این عکس تولید نشد.</div>';
    }
    return;
  }
  const composite = document.createElement('div');
  composite.className = 'composite';
  const img = document.createElement('img');
  img.src = state.dataUrl;
  img.alt = 'عکس تحلیل‌شده';
  composite.appendChild(img);
  if (view === 'photo' && result.overlay_svg) {
    const skel = document.createElement('div');
    skel.className = 'skel';
    skel.innerHTML = result.overlay_svg;
    composite.appendChild(skel);
  }
  $('preview').innerHTML = '';
  $('preview').appendChild(composite);
}

document.querySelectorAll('.tab').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((other) => other.classList.remove('active'));
    button.classList.add('active');
    state.view = button.dataset.view;
    renderStage();
  });
});

$('drop').addEventListener('click', (e) => { if (e.target !== $('file')) $('file').click(); });
$('drop').addEventListener('dragover', (e) => { e.preventDefault(); $('drop').classList.add('hot'); });
$('drop').addEventListener('dragleave', () => $('drop').classList.remove('hot'));
$('drop').addEventListener('drop', (e) => {
  e.preventDefault();
  $('drop').classList.remove('hot');
  if (e.dataTransfer.files && e.dataTransfer.files[0]) readFile(e.dataTransfer.files[0]);
});
$('file').addEventListener('change', (e) => { if (e.target.files[0]) readFile(e.target.files[0]); });

function readFile(file) {
  const revision = ++state.revision;
  state.file = file;
  state.dataUrl = null;
  state.result = null;
  state.view = 'photo';
  $('run').disabled = true;
  $('saveArtifacts').disabled = true;
  $('artifactResult').textContent = '';
  $('preview').innerHTML = '';
  $('tabs').hidden = true;
  $('result').innerHTML = '<h2>۲. گزارش</h2><div class="empty">هنوز عکسی تحلیل نشده است.</div>';
  if (file.size > 12 * 1024 * 1024) { setState('حجم عکس بیش از ۱۲ مگابایت است.'); return; }
  const reader = new FileReader();
  reader.onload = () => {
    if (revision !== state.revision) return;
    state.dataUrl = reader.result;
    $('preview').innerHTML = '<img src="' + state.dataUrl + '" alt="پیش‌نمایش عکس">';
    $('run').disabled = false;
    setState('آمادهٔ تحلیل: ' + file.name);
  };
  reader.onerror = () => { if (revision === state.revision) setState('خواندن عکس انجام نشد.'); };
  reader.readAsDataURL(file);
}

$('run').addEventListener('click', async () => {
  if (!state.dataUrl) return;
  const revision = state.revision;
  state.result = null;
  $('tabs').hidden = true;
  $('result').innerHTML = '<h2>۲. گزارش</h2><div class="empty">در حال تحلیل…</div>';
  $('run').disabled = true;
  $('saveArtifacts').disabled = true;
  setState('در حال تحلیل…', true);
  try {
    const response = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_base64: state.dataUrl,
        use_vision: $('useVision').checked,
        segmentation_backend: $('backend').value || null
      })
    });
    const data = await response.json();
    if (revision !== state.revision) return;
    if (!response.ok) { setState(data.message_fa || data.error || 'خطا در تحلیل'); return; }
    render(data);
    loadHistory();
    setState('تحلیل تمام شد.');
  } catch (err) {
    if (revision === state.revision) setState('ارتباط با سرور برقرار نشد.');
  } finally {
    if (revision === state.revision) $('run').disabled = false;
  }
});

function badge(text, kind) { return '<span class="badge b-' + kind + '">' + text + '</span>'; }
function qualityKind(status) {
  if (status === 'q0_unusable') return 'bad';
  if (status === 'q1_retake_required') return 'warn';
  return 'good';
}
function esc(text) {
  return String(text == null ? '' : text).replace(/[&<>"]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function render(data) {
  const r = data.report;
  const q = r.quality;
  let html = '';
  html += '<div class="stack">';
  html += badge(r.status_label_fa, r.status.indexOf('not_assessable') >= 0 ? 'bad' : (r.status.indexOf('retake') >= 0 ? 'warn' : 'good'));
  if (r.stage_quality && r.stage_quality.length) {
    html += '<div class="stages">';
    for (const s of r.stage_quality) {
      const kind = s.status === 'ok' ? 'good' : (s.status === 'degraded' ? 'warn' : 'bad');
      const confidence = s.confidence_label_fa ? ('اطمینان: ' + s.confidence_label_fa) : '—';
      const score = (s.score == null) ? '' : (' · امتیاز ' + s.score);
      html += '<div class="stage"><b>' + esc(s.label_fa) + '</b>' +
              badge(s.status_label_fa, kind) + '<div class="c">' + esc(confidence + score) + '</div></div>';
    }
    html += '</div>';
  }
  html += '<div><b>کیفیت تصویر:</b> ' + badge(q.label_fa, qualityKind(q.status)) + '</div>';
  html += '<div class="hint">وضوح: <span class="n">' + esc(q.sharpness) + '</span>' +
          ' · روشنایی: <span class="n">' + esc(q.brightness) + '</span>' +
          ' · تضاد: <span class="n">' + esc(q.contrast) + '</span>' +
          ' · <span class="n">' + esc(q.width) + '×' + esc(q.height) + '</span>' +
          ' · نما: ' + esc(q.view_label_fa || 'قابل تعیین نیست') + '</div>';
  if (r.silhouette) {
    const backendInfo = state.backends[r.silhouette.backend] || {};
    html += '<div class="hint">روش جداسازی این اجرا: <b>' +
            esc(backendInfo.label_fa || r.silhouette.backend_label_fa || 'روش نامشخص') + '</b>' +
            ' · وضعیت: ' + esc(r.silhouette.status_label_fa || 'نامشخص') + '</div>';
  }
  if (q.reasons.length) {
    html += '<div class="hint">دلایل کیفیت: ' + q.reasons.map((x) => esc(x.label_fa)).join(' · ') + '</div>';
  }

  html += '<div style="margin-top:6px">';
  html += '<table><thead><tr><th>شاخص</th><th>مقدار</th><th>وضعیت</th></tr></thead><tbody>';
  for (const m of r.measurements) {
    const unit = m.unit_label_fa || m.unit;
    const value = (m.status === 'valid')
      ? ('<span class="n">' + esc(m.value) + '</span> ' + esc(unit))
      : '—';
    html += '<tr><td>' + esc(m.name_fa) + '<div class="muted" style="font-size:12px">' +
            esc(m.registry_label_fa || 'شاخص نمایشی') + '</div></td><td>' + value + '</td><td>' +
            (m.status === 'valid' ? badge('محاسبه شد — پراکسی غیرتشخیصی', 'good') : badge('ارزیابی نشد', 'warn')) + '</td></tr>';
  }
  html += '</tbody></table></div>';

  html += '<h3 style="font-size:15px;margin:14px 0 4px">مشاهدات</h3><ul>';
  for (const o of r.observations) {
    html += '<li><span class="muted">[' + esc(o.source_label_fa || 'منبع نامشخص') + ']</span> ' + esc(o.text) + '</li>';
  }
  html += '</ul>';

  if (r.vision && r.vision.status !== 'ok') {
    html += '<div class="hint">مدل بینایی: ' + esc(r.vision.status_label_fa || 'در دسترس نیست') +
            ' — شاخص‌های هندسی مستقل از آن اجرا شدند.</div>';
  }
  if (r.vision && r.vision.image_description) {
    html += '<div class="hint">توصیف مدل: ' + esc(r.vision.image_description) + '</div>';
  }
  if (r.vision && r.vision.rejected_claims && r.vision.rejected_claims.length) {
    html += '<div class="hint">موارد ردشده از مدل: ' + r.vision.rejected_claims.map(esc).join(' · ') + '</div>';
  }

  html += '<h3 style="font-size:15px;margin:14px 0 4px">موارد غیرقابل ارزیابی</h3><ul>';
  for (const item of r.not_assessable) html += '<li>' + esc(item) + '</li>';
  html += '</ul>';

  html += '<h3 style="font-size:15px;margin:14px 0 4px">محدودیت‌ها</h3><ul>';
  for (const item of r.limitations) html += '<li>' + esc(item) + '</li>';
  html += '</ul>';

  html += '<details><summary>ردیابی فنی و خروجی خام</summary><ul>';
  for (const [k, v] of Object.entries(r.provenance)) html += '<li><code>' + esc(k) + '</code>: ' + esc(v) + '</li>';
  html += '</ul></details>';

  html += '<div class="row">' +
          '<button id="dlJson">دانلود JSON</button>' +
          '<button id="dlMd">دانلود Markdown</button>' +
          '<button id="dlHtml">دانلود HTML</button>' +
          '<button id="printPdf">چاپ / ذخیره PDF</button>' +
          '<button id="dlLandmarks">دانلود نقاط بدن</button></div>';
  if (data.run_id) { html += '<div class="hint">این تحلیل در دیتابیس محلی ثبت شد: <code>' + esc(data.run_id) + '</code></div>'; }
  html += '<div class="notice">' + esc(r.disclaimer_fa) + '</div>';
  html += '</div>';

  $('result').innerHTML = '<h2>۲. گزارش</h2>' + html;

  // The photo and the silhouette stay local: views are drawn from data already in
  // the browser plus the mask returned by the server for this single response.
  state.result = data;
  $('tabs').hidden = false;
  renderStage();

  const download = (name, text, type) => {
    const blob = new Blob([text], { type: type });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  $('saveArtifacts').disabled = false;
  $('saveArtifacts').onclick = async () => {
    $('saveArtifacts').disabled = true;
    $('artifactResult').textContent = 'در حال نوشتن فایل‌ها…';
    try {
      const response = await fetch('/api/artifacts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_base64: state.dataUrl, segmentation_backend: data.segmentation_backend || null })
      });
      const saved = await response.json();
      if (state.result !== data) return;
      if (!response.ok) { $('artifactResult').textContent = saved.message_fa || 'ذخیره انجام نشد.'; return; }
      $('artifactResult').innerHTML = 'ذخیره شد در <code>' + esc(saved.folder) + '</code><br>روش: ' +
        esc(saved.segmentation_backend || '—') + ' · فایل‌ها: ' + saved.files.map(esc).join('، ');
    } catch (err) {
      if (state.result === data) $('artifactResult').textContent = 'ارتباط با سرور برقرار نشد.';
    } finally {
      if (state.result === data) $('saveArtifacts').disabled = false;
    }
  };

  $('dlJson').onclick = () => download('posture-lab-report.json', JSON.stringify(r, null, 2), 'application/json');
  $('dlMd').onclick = () => download('posture-lab-report.md', data.markdown, 'text/markdown');
  $('dlLandmarks').onclick = () => download('posture-lab-landmarks.json',
    JSON.stringify(data.landmarks || { note: 'no landmarks' }, null, 2), 'application/json');
  $('dlHtml').onclick = () => download('posture-lab-report.html', data.html, 'text/html');
  $('printPdf').onclick = () => {
    // PDF is produced by the browser print engine, which shapes Persian correctly.
    // Images are injected client-side so the server-side HTML stays text-only.
    const visuals =
      '<h2>تصاویر تحلیل</h2>' +
      '<div style="display:flex;gap:12px;flex-wrap:wrap;align-items:flex-start">' +
      '<figure style="margin:0"><img src="' + state.dataUrl + '" alt="عکس انتخاب‌شده" style="max-width:200px;border-radius:8px">' +
      '<figcaption class="muted">عکس انتخاب‌شده (گزارش شامل تصویر شخص است)</figcaption></figure>' +
      (data.silhouette_png ? '<figure style="margin:0"><img src="' + data.silhouette_png + '" alt="سیلوئت" style="max-width:180px;border:1px solid #d1d5db">' +
        '<figcaption class="muted">سیلوئت: سیاه روی سفید</figcaption></figure>' : '') +
      (data.overlay_svg ? '<figure style="margin:0"><div style="width:180px">' + data.overlay_svg + '</div>' +
        '<figcaption class="muted">اسکلت نقاط بدن</figcaption></figure>' : '') +
      '</div>';
    const frame = document.createElement('iframe');
    frame.style.position = 'fixed';
    frame.style.width = '0';
    frame.style.height = '0';
    frame.style.border = '0';
    frame.srcdoc = data.html.replace('</body>', visuals + '</body>');
    frame.onload = async () => {
      try {
        const doc = frame.contentDocument;
        await Promise.all(Array.from(doc.images, (img) => img.decode().catch(() => {})));
        if (doc.fonts && doc.fonts.ready) await doc.fonts.ready;
        frame.contentWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) { frame.remove(); setState('چاپ گزارش انجام نشد؛ تنظیمات چاپ مرورگر را بررسی کنید.'); }
    };
    document.body.appendChild(frame);
  };
}

function loadBackends() {
  fetch('/api/segmentation_backends').then((r) => r.json()).then((data) => {
    state.backends = data.backends || {};
    const select = $('backend');
    for (const [name, info] of Object.entries(state.backends)) {
      const option = document.createElement('option');
      option.value = name;
      option.textContent = info.label_fa + (info.requires_landmarks === 'yes' ? ' (نیازمند نقاط بدن)' : '');
      select.appendChild(option);
    }
  }).catch(() => {});
}
loadBackends();

function loadHistory() {
  fetch('/api/history?limit=8').then((r) => r.json()).then((h) => {
    if (!h.enabled) return;
    $('historyCard').hidden = false;
    if (!h.runs.length) { $('history').textContent = h.error ? ('خطا در خواندن تاریخچه: ' + h.error) : 'هنوز اجرایی ثبت نشده است.'; return; }
    let table = '<table><thead><tr><th>زمان</th><th>وضعیت</th><th>کیفیت</th><th>نقاط بدن</th><th>مدل</th><th>شناسه</th></tr></thead><tbody>';
    for (const run of h.runs) {
      table += '<tr><td>' + esc(run.created_at) + '</td><td>' + esc(run.status) + '</td><td>' + esc(run.quality) + '</td><td>' +
               esc(run.pose_backend || '—') + '</td><td>' + esc(run.vision_model || '—') + '</td><td><code>' + esc(run.run_id) + '</code></td></tr>';
    }
    $('history').innerHTML = table + '</tbody></table>';
  }).catch(() => {});
}
loadHistory();

fetch('/api/health').then((r) => r.json()).then((h) => {
  const rows = [
    ['موتور نقاط بدن', h.pose_backend + (h.pose_available ? ' ✅' : ' ⛔')],
    ['دلیل نبود موتور', h.pose_reason || '—'],
    ['مدل بینایی', h.vision_model + (h.vision_available ? ' ✅' : ' ⛔')],
    ['دلیل نبود مدل', h.vision_reason || '—'],
    ['نسخه', h.version]
  ];
  $('health').innerHTML = '<table><tbody>' + rows.map(([k, v]) =>
    '<tr><th>' + esc(k) + '</th><td>' + esc(v) + '</td></tr>').join('') + '</tbody></table>';
  if (!h.pose_available) {
    document.getElementById('notice').textContent =
      'این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است. موتور نقاط بدن در این محیط فعال نیست (' + (h.pose_reason || 'unknown') + '). ' +
      'برای فعال‌سازی: pip install "mediapipe==0.10.15" یا مسیر مدل .task را در POSTURE_AI_POSE_MODEL بگذار.';
  } else if (!h.vision_available) {
    document.getElementById('notice').textContent =
      'این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است. مدل بینایی محلی در دسترس نیست (' + (h.vision_reason || 'unknown') + '); تحلیل هندسی به‌تنهایی اجرا می‌شود.';
  }
}).catch(() => { $('health').textContent = 'وضعیت موتورها قابل خواندن نیست.'; });
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
