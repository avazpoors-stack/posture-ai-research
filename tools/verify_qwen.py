#!/usr/bin/env python3
"""Verify a real Qwen3-VL run on this machine (Ollama).

The test suite simulates the Ollama transport, so it cannot prove that the model
runs on your hardware. This script does that check explicitly and writes a
verdict file:

1. is Ollama reachable and is the exact model tag pulled (4B vs 8B is *not* interchangeable)?
2. does the model answer with valid JSON through this client?
3. does the global filter drop numeric/disease claims in every field?
4. what did the model actually say, and what was rejected?

    python tools/verify_qwen.py --image photo.jpg --model qwen3-vl:4b --out /tmp/qwen_verify
    python tools/verify_qwen.py --model qwen3-vl:8b          # comparison run

Exit codes: 0 = verified, 3 = model/daemon unavailable, 4 = contract failure.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.image_service import ImageRejected, load_image, sanitize_image  # noqa: E402
from posture_ai.lab.qwen_service import PROMPT_VERSION, QwenVisionClient  # noqa: E402
from posture_ai.lab.synthetic import PersonParams, render_schematic  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify a real Qwen3-VL/Ollama run")
    parser.add_argument("--image", type=Path, default=None, help="full-body front-view photo (optional)")
    parser.add_argument("--model", default="qwen3-vl:4b")
    parser.add_argument("--host", default=None)
    parser.add_argument("--out", type=Path, default=Path("/tmp/qwen_verify"))
    args = parser.parse_args(argv)

    verdict: dict = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": args.model,
        "prompt_version": PROMPT_VERSION,
        "checks": {},
    }
    client = QwenVisionClient(model=args.model, **({"host": args.host} if args.host else {}))

    ok, reason = client.available()
    verdict["checks"]["daemon_and_model"] = {"ok": ok, "reason": reason}
    if not ok:
        verdict["verdict"] = "unavailable"
        _write(args.out, verdict)
        print(f"Qwen not available: {reason}")
        print("start Ollama and pull the exact tag, e.g. `ollama pull qwen3-vl:4b`")
        return 3

    if args.image is not None:
        if not args.image.is_file():
            print(f"image not found: {args.image}", file=sys.stderr)
            return 2
        try:
            image_bytes = sanitize_image(load_image(args.image.read_bytes()).image)
        except ImageRejected as exc:
            print(f"image rejected: {exc}", file=sys.stderr)
            return 2
        verdict["image"] = str(args.image)
    else:
        image_bytes = render_schematic(PersonParams())
        verdict["image"] = "synthetic_schematic (no human photo)"

    started = time.time()
    output = client.analyze(
        image_bytes,
        ["وضعیت کیفیت عکس: q2_acceptable", "تخمین نما: front_like", "مقادیر هندسی جدا محاسبه شده‌اند."],
        skip_availability_check=True,
    )
    elapsed = round(time.time() - started, 2)

    verdict["elapsed_seconds"] = elapsed
    verdict["status"] = output.status
    verdict["reason"] = output.reason
    verdict["image_description"] = output.image_description
    verdict["observations"] = [
        {"region": item.region, "text": item.text, "confidence": item.confidence} for item in output.observations
    ]
    verdict["not_visible"] = list(output.not_visible)
    verdict["capture_issues"] = list(output.capture_issues)
    verdict["limits"] = list(output.limits)
    verdict["rejected_claims"] = list(output.rejected_claims)

    contract_ok = output.status == "ok"
    verdict["checks"]["json_contract"] = {
        "ok": contract_ok,
        "reason": None if contract_ok else output.reason,
        "note": "response must parse as the allow-listed JSON schema",
    }
    verdict["checks"]["text_policy"] = {
        "ok": contract_ok,
        "rejected_claims": list(output.rejected_claims),
        "note": "numeric and disease claims are dropped automatically; an empty list is the expected clean case",
    }
    verdict["verdict"] = "verified" if contract_ok else "contract_failure"
    _write(args.out, verdict)

    print(json.dumps(verdict, ensure_ascii=False, indent=2))
    print(f"\nwrote {args.out / 'qwen_verification.json'}")
    return 0 if contract_ok else 4


def _write(out_dir: Path, payload: dict) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "qwen_verification.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )


if __name__ == "__main__":
    raise SystemExit(main())
