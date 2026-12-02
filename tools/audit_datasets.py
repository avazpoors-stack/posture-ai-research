#!/usr/bin/env python3
"""Audit the candidate datasets: what exists, what is licensed, what fits this lab.

The audit answers three separate questions, because collapsing them is how
projects end up training on data they may not legally use:

1. **Availability** — is the payload actually reachable, or only in a repository
   that holds documentation and asks for an email?
2. **Licence** — is there a licence file whose terms we can read, or only a claim
   in a README (or a GitHub API answer of ``null``/``NOASSERTION``)?
3. **Fit** — does the content match this lab's scope (front-view standing photos,
   landmark geometry, motion, or exercise knowledge)?

Only a payload that is reachable *and* licensed *and* in scope becomes
``usable_now``. Everything else keeps the label that matches the evidence.

    python tools/audit_datasets.py                       # writes datasets/audit_report.json
    python tools/audit_datasets.py --offline             # reuse the committed report
    python tools/audit_datasets.py --json-only | --markdown

Network access is limited to GitHub in this sandbox; every other host is recorded
as ``external_manual_check`` instead of being guessed.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANDIDATES = ROOT / "datasets" / "candidates.json"
REPORT = ROOT / "datasets" / "audit_report.json"

PAYLOAD_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".mp4", ".avi", ".mov", ".zip", ".csv", ".npy", ".npz", ".h5"}
ANNOTATION_HINTS = ("annot", "keypoint", "label", "landmark", "csv", "json", "coco")
GITHUB_API = "https://api.github.com"
UNVERIFIED_LICENCES = {None, "", "NOASSERTION", "OTHER"}

# Reading the licence file beats trusting the repository metadata: GitHub answers
# NOASSERTION when it cannot match a template, even for a valid CC BY statement.
LICENCE_SIGNATURES = (
    ("CC BY 4.0", ("creative commons attribution 4.0", "cc by 4.0")),
    ("CC BY-SA 4.0", ("creative commons attribution-sharealike 4.0", "cc by-sa 4.0")),
    ("CC BY-NC 4.0", ("noncommercial", "cc by-nc")),
    ("MIT", ("mit license", "permission is hereby granted, free of charge")),
    ("Apache-2.0", ("apache license", "version 2.0")),
    ("GPL-3.0", ("gnu general public license", "version 3")),
)
RESTRICTIVE_SIGNATURES = (
    ("research_only", ("research only", "research purposes only", "non-commercial research")),
    ("all_rights_reserved", ("all rights reserved",)),
)

DECISION_LABELS_FA = {
    "usable_now": "قابل استفادهٔ فوری",
    "usable_after_licence_check": "محتوا هست، مجوز تأیید نشده",
    "usable_after_request": "نیازمند درخواست/قرارداد",
    "external_manual_check": "خارج از دسترس این محیط — بازبینی دستی",
    "reference_only": "فقط مرجع مفهومی",
    "rejected": "کنار گذاشته شد",
}


def _get_json(url: str, *, timeout: float = 15.0) -> dict:
    request = urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "posture-ai-lab-audit"})
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - fixed API host
        return json.loads(response.read().decode("utf-8"))


def _read_licence_file(repo: str, entries: list[dict]) -> dict:
    """Fetch and classify the licence text itself (first 800 bytes)."""
    path = next(
        (item["path"] for item in entries if Path(item["path"]).name.upper().startswith("LICENSE")),
        None,
    )
    if path is None:
        return {"licence_path": None, "licence_text_head": None, "licence_declared": "no_licence_file"}
    try:
        payload = _get_json(f"{GITHUB_API}/repos/{repo}/contents/{path}")
        import base64

        text = base64.b64decode(payload.get("content", "")).decode("utf-8", "replace")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, ValueError) as exc:
        return {"licence_path": path, "licence_error": type(exc).__name__, "licence_declared": "unreadable"}

    lowered = " ".join(text.lower().split())
    declared = "unrecognised"
    for name, needles in LICENCE_SIGNATURES:
        if any(needle in lowered for needle in needles):
            declared = name
            break
    else:
        for name, needles in RESTRICTIVE_SIGNATURES:
            if any(needle in lowered for needle in needles):
                declared = name
                break
    return {"licence_path": path, "licence_text_head": text[:800], "licence_declared": declared}


def snapshot_github(repo: str, branch: str) -> dict:
    """Collect metadata, licence state and file inventory for a GitHub repository."""
    data: dict = {"reachable": False, "error": None, "host": "github", "repo": repo}
    try:
        meta = _get_json(f"{GITHUB_API}/repos/{repo}")
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        data["error"] = f"{type(exc).__name__}: {exc}"
        return data

    data.update(
        {
            "reachable": True,
            "size_kb": meta.get("size"),
            "default_branch": meta.get("default_branch", branch),
            "license_spdx": (meta.get("license") or {}).get("spdx_id"),
            "archived": bool(meta.get("archived")),
            "updated_at": (meta.get("updated_at") or "")[:10],
            "stars": meta.get("stargazers_count"),
            "description": (meta.get("description") or "")[:200],
        }
    )

    try:
        tree = _get_json(f"{GITHUB_API}/repos/{repo}/git/trees/{data['default_branch']}?recursive=1")
        entries = tree.get("tree", [])
        data["file_count"] = len(entries)
        data["truncated"] = bool(tree.get("truncated"))
        payload = [
            item["path"]
            for item in entries
            if item.get("type") == "blob" and Path(item["path"]).suffix.lower() in PAYLOAD_SUFFIXES
        ]
        data["payload_files"] = len(payload)
        data["payload_examples"] = payload[:5]
        data["annotation_files"] = [
            item["path"]
            for item in entries
            if item.get("type") == "blob"
            and any(hint in Path(item["path"]).name.lower() for hint in ANNOTATION_HINTS)
        ][:5]
        data["has_license_file"] = any(
            Path(item["path"]).name.upper().startswith("LICENSE") for item in entries
        )
        data["has_readme"] = any(Path(item["path"]).name.lower().startswith("readme") for item in entries)
        if data["has_license_file"]:
            data.update(_read_licence_file(repo, entries))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as exc:
        data["file_error"] = f"{type(exc).__name__}: {exc}"
    return data


def snapshot(candidate: dict) -> dict:
    host = candidate.get("host", {})
    if host.get("type") == "github":
        return snapshot_github(host["repo"], host.get("branch", "main"))
    return {
        "reachable": False,
        "host": host.get("type", "external"),
        "url": host.get("url"),
        "error": "external_host_not_allowed_in_this_environment",
    }


def evidence_gaps(candidate: dict, snap: dict) -> list[str]:
    """What we could not verify, in words, so nobody reads a guess as a fact."""
    gaps: list[str] = []
    if not snap.get("reachable"):
        gaps.append("دسترسی به میزبان از این محیط ممکن نیست؛ وجود و حجم داده تأیید نشد.")
    if snap.get("host") == "github":
        declared = snap.get("licence_declared")
        if declared in {"no_licence_file", "unreadable", "unrecognised", None}:
            gaps.append(
                "فایل مجوز قابل‌خواندن پیدا نشد یا متن آن مجوز شناخته‌شده‌ای نیست؛ ادعای README مجوز نیست."
            )
        elif declared in {"research_only", "all_rights_reserved"}:
            gaps.append("متن مجوز استفاده را محدود می‌کند؛ اجازهٔ کتبی لازم است.")
        if snap.get("payload_files") == 0 and candidate.get("access") == "open":
            gaps.append("در مخزن هیچ فایل داده‌ای نیست؛ داده جای دیگری میزبانی می‌شود.")
        elif snap.get("payload_files") == 0 and snap.get("licence_declared") in {"MIT", "Apache-2.0", "GPL-3.0"}:
            gaps.append("این مجوز متنِ مخزن کد است؛ مجوز دادهٔ میزبانی‌شده جداگانه باید بررسی شود.")
    if candidate.get("access") in {"request_by_email", "request_form", "request_contract"}:
        gaps.append("داده فقط با درخواست/قرارداد در اختیار قرار می‌گیرد؛ شرایط استفاده باید کتبی روشن شود.")
    if "future" in " ".join(candidate.get("fit_for", [])):
        gaps.append("برای این مرحله از پروژه استفاده نمی‌شود؛ فقط برای مرحلهٔ آینده ثبت شده است.")
    return gaps


def decide(candidate: dict, snap: dict) -> dict:
    """Availability × licence × fit → one explicit decision."""
    fit = candidate.get("fit_for", [])
    unavailable_scope = fit == ["seated_only"]
    declared = snap.get("licence_declared")
    licence_ok = declared in {name for name, _ in LICENCE_SIGNATURES}
    current_phase_fit = [
        item
        for item in fit
        if not item.endswith("_future")
        and item not in {"radiology_reference_only", "biomechanical_reference_values", "seated_only"}
    ]

    if unavailable_scope:
        decision = "rejected"
        reason = "خارج از دامنه: دادهٔ نشسته/طبقه‌بندی است، نه پوشش تمام‌قد ایستاده."
    elif candidate.get("access") in {"request_by_email", "request_form", "request_contract"}:
        decision = "usable_after_request"
        reason = "محتوا در مخزن نیست؛ پس از دریافت کتبی و تأیید مجوز، قابل بررسی است."
    elif not snap.get("reachable"):
        decision = "external_manual_check"
        reason = "از این محیط قابل بازبینی نیست؛ باید دستی بررسی شود."
    elif snap.get("payload_files", 0) == 0:
        decision = "reference_only"
        reason = "مخزن فقط مستندات دارد؛ دادهٔ واقعی در دسترس نیست."
    elif not current_phase_fit:
        decision = "reference_only"
        reason = "محتوا هست، ولی برای این مرحله از پروژه نیست؛ فقط برای مرحلهٔ آینده ثبت شده."
    elif licence_ok:
        decision = "usable_now"
        reason = "محتوا در دسترس و مجوز قابل‌خواندن است."
    else:
        decision = "usable_after_licence_check"
        reason = "محتوا هست ولی مجوز تأیید نشده؛ تا تأیید، در آموزش استفاده نمی‌شود."

    return {
        "decision": decision,
        "label_fa": DECISION_LABELS_FA[decision],
        "reason_fa": reason,
        "availability": "payload_in_repo"
        if snap.get("payload_files", 0)
        else ("documentation_only" if snap.get("reachable") else "unknown"),
        "licence_state": "verified"
        if licence_ok
        else ("declared_only" if declared else ("unverified" if snap.get("reachable") else "unknown")),
        "licence_declared": declared,
        "fit_for": fit,
        "evidence_gaps_fa": evidence_gaps(candidate, snap),
    }


def build_report(candidates: dict, *, offline: bool = False) -> dict:
    audited = []
    for candidate in candidates["candidates"]:
        if offline:
            snap = {"reachable": False, "host": candidate.get("host", {}).get("type"), "error": "offline_mode"}
        else:
            snap = snapshot(candidate)
        audited.append({**candidate, "snapshot": snap, "audit": decide(candidate, snap)})
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": str(CANDIDATES.relative_to(ROOT)),
        "offline": offline,
        "environment_note_fa": (
            "دسترسی شبکه در این محیط فقط به GitHub است؛ Mendeley، Zenodo، Roboflow و mskdatabase "
            "بررسی نشده‌اند و به‌عنوان تأییدنشده ثبت شده‌اند."
        ),
        "candidates": audited,
    }


def as_markdown(report: dict) -> str:
    lines = [
        "| دیتاست | تصمیم | محتوا در مخزن | مجوز | دامنهٔ استفاده |",
        "|---|---|---|---|---|",
    ]
    for item in report["candidates"]:
        snap, audit = item["snapshot"], item["audit"]
        payload = (
            f"{snap.get('payload_files')} فایل"
            if snap.get("payload_files") is not None
            else "—"
        )
        licence = snap.get("licence_declared") or ("ندارد/تأییدنشده" if snap.get("reachable") else "—")
        lines.append(
            f"| {item['title']} | {audit['label_fa']} | {payload} | {licence} | "
            f"{'، '.join(audit['fit_for'])} |"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit candidate datasets")
    parser.add_argument("--offline", action="store_true", help="do not touch the network")
    parser.add_argument("--json-only", action="store_true")
    parser.add_argument("--markdown", action="store_true")
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args(argv)

    candidates = json.loads(CANDIDATES.read_text(encoding="utf-8"))
    report = build_report(candidates, offline=args.offline)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.json_only:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    if args.markdown:
        print(as_markdown(report))
        return 0

    for item in report["candidates"]:
        print(f"- {item['title']}: {item['audit']['label_fa']} — {item['audit']['reason_fa']}")
        for gap in item["audit"]["evidence_gaps_fa"]:
            print(f"    · {gap}")
    print(f"\nwrote {args.out.relative_to(ROOT) if args.out.is_relative_to(ROOT) else args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
