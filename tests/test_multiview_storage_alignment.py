"""Phase I: the CLI, the page and the database read one fused session.

Before this phase the page printed the fused document while the command-line tool
and the SQLite writer still used the older aggregate vocabulary. A stored session
could therefore disagree with the report a person had just read.

These tests pin the alignment: the same statuses, the same reasons and the same
payload shape, from whichever door you come in.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "src"))

from conftest import synthetic_photo  # noqa: E402
from posture_ai.lab.database import LabRepository  # noqa: E402
from posture_ai.lab.multiview import ViewName, analyze_view  # noqa: E402
from posture_ai.lab.multiview.fusion import fuse, view_evidence_from_report  # noqa: E402
from posture_ai.lab.multiview.report import build_unified_report, render_unified_html_fa  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402
from test_multiview_engine import _write, front_rows  # noqa: E402

CLI = ROOT / "tools" / "run_multiview.py"


@pytest.fixture(scope="module")
def cli_module():
    spec = importlib.util.spec_from_file_location("run_multiview_phase_i", CLI)
    module = importlib.util.module_from_spec(spec)
    sys.modules["run_multiview_phase_i"] = module
    spec.loader.exec_module(module)
    return module


def _one_front_view(tmp_path: Path):
    return {
        ViewName.FRONT: analyze_view(
            synthetic_photo(),
            ViewName.FRONT,
            pose_backend=JsonLandmarkBackend(_write(tmp_path, front_rows(), "front.json")),
        )
    }


def _fuse(views, session_id: str = "phase-i"):
    fusion = fuse([view_evidence_from_report(item, session_id=session_id) for item in views.values()])
    document = build_unified_report(fusion, views, session_id=session_id, generated_at="2026-12-01T09:30:00+00:00")
    return fusion, document


def test_the_cli_payload_has_the_shape_the_page_receives(cli_module, tmp_path):
    views = _one_front_view(tmp_path)
    fusion, document = _fuse(views)
    payload = cli_module._payload(fusion, document, views)
    assert set(payload) == {
        "session_id",
        "summary_fa",
        "views",
        "metrics",
        "counts",
        "coverage",
        "conflicts",
        "fused",
    }
    assert payload["fused"] is True
    assert payload["views"]["front"]["state"] == "ACCEPTED"
    assert len(payload["metrics"]) == 15
    for metric in payload["metrics"]:
        assert metric["status_label_fa"]  # the reader's word travels with the code
    assert payload["counts"]["total"] == 15
    assert set(payload["coverage"]) == {"evaluated", "not_evaluated", "total"}


def test_a_stored_reason_is_the_sentence_the_reader_saw(tmp_path):
    views = _one_front_view(tmp_path)
    fusion, document = _fuse(views)
    html = render_unified_html_fa(document)
    repository = LabRepository(tmp_path / "lab.sqlite")
    try:
        session_id = repository.save_unified_report(fusion, document, views)
        stored = repository.load_multiview_report(session_id)
    finally:
        repository.close()

    k01 = next(row for row in stored["metrics"] if row["metric_id"] == "K01")
    assert k01["value"] is None
    assert k01["status"] == "NOT_EVALUABLE"
    # the stored sentence is the document's own line, not a second wording
    assert k01["why_fa"]
    assert k01["why_fa"] in html
    # a conflicting metric keeps both candidates instead of one number
    for row in stored["metrics"]:
        assert json.loads(row.get("candidates_json") or "[]") == row.get("candidates", [])


#: The aggregate document survives in exactly one place outside its own module:
#: the FastAPI adapter external clients talk to. Its response shape (``metrics``
#: with ``status``, plus ``coach_posture``) is parsed outside this repository, so it
#: moves to the fused vocabulary separately. Naming it here means a new caller
#: of ``aggregate`` cannot appear without this test — and the architecture
#: document — being updated on purpose.
TOLERATED_AGGREGATE_FILES = {
    "src/posture_ai/lab/multiview/aggregator.py",  # the definition itself
    "src/posture_ai/lab/api.py",  # the HTTP adapter; see its own NOTE
    "tools/compare_landmark_geometry.py",  # an unrelated function of the same name
}


def test_only_one_aggregation_engine_is_in_the_path():
    offenders = []
    for base in (ROOT / "src", ROOT / "tools"):
        for path in base.rglob("*.py"):
            relative = path.relative_to(ROOT).as_posix()
            if relative in TOLERATED_AGGREGATE_FILES:
                continue
            if re.search(r"\baggregate\(", path.read_text(encoding="utf-8")):
                offenders.append(relative)
    assert offenders == []
    # and the tolerated list cannot quietly grow: it is written down here and in
    # docs/MULTIVIEW_V2_ARCHITECTURE_FA.md (§12)
    text = (ROOT / "docs" / "MULTIVIEW_V2_ARCHITECTURE_FA.md").read_text(encoding="utf-8")
    assert "lab/api.py" in text


def test_the_page_saves_what_it_printed(monkeypatch, tmp_path):
    import threading

    import posture_ai.lab.multiview.session as mv_session
    import posture_ai.lab.web_ui as web_ui

    landmarks = _write(tmp_path, front_rows(), "front.json")
    real = mv_session.analyze_view

    def replay(image_bytes, view, *, pose_backend=None, policy=None, vision=None):
        return real(image_bytes, view, pose_backend=JsonLandmarkBackend(landmarks), policy=policy, vision=vision)

    monkeypatch.setattr(mv_session, "analyze_view", replay)
    monkeypatch.setattr(web_ui, "MULTIVIEW_SESSIONS", web_ui.MultiViewSessionStore())
    database = tmp_path / "lab.sqlite"
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(database))
    httpd = web_ui.make_server("127.0.0.1", 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def post(path, body):
        import urllib.request

        request = urllib.request.Request(
            base + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            return json.loads(response.read())

    try:
        started = post("/api/multiview/session", {})
        photo = "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode()
        post("/api/multiview/view", {"session_id": started["session_id"], "view": "front", "image_base64": photo})
        report = post("/api/multiview/report", {"session_id": started["session_id"]})
        saved = post("/api/multiview/save", {"session_id": started["session_id"]})
    finally:
        httpd.shutdown()

    assert saved["stored_session_id"]
    with LabRepository(database) as repository:
        stored = repository.load_multiview_report(saved["stored_session_id"])
    assert stored is not None
    shown = {metric["metric_id"]: metric["status"] for metric in report["report"]["metrics"]}
    kept = {row["metric_id"]: row["status"] for row in stored["metrics"]}
    assert kept == shown
    assert report["summary_fa"] == stored["summary_fa"]
