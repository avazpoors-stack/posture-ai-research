#!/usr/bin/env python3
"""Prepare a local Qwen3-VL-4B folder for the lab, outside the repository.

The weights are never committed: this tool downloads what the operator names,
records SHA-256 digests in ``posture_model_manifest.json`` and prints the exact
``llama-server`` command that serves the folder. Without ``--allow-download`` it
only verifies an existing folder, so a fresh checkout touches the network only
when a human asks for it.

Exit codes: 0 ok, 2 usage, 3 destination inside the repository, 4 model unusable.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.qwen_local import (  # noqa: E402
    DEFAULT_MODEL_ID,
    MANIFEST_NAME,
    ModelManifest,
    verify_model_dir,
)

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_IN_REPO = 3
EXIT_UNUSABLE = 4

LICENCE_NOTE = (
    "Qwen3-VL-4B-Instruct با پروانهٔ Apache-2.0 منتشر شده است؛ پیش از استفاده، "
    "متن پروانهٔ همان نسخهٔ دانلودشده را بخوانید."
)


def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT)
        return True
    except ValueError:
        return False


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024 * 4), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_pair(value: str) -> tuple[str, str]:
    name, separator, url = value.partition("=")
    if not separator or not name.strip() or not url.strip():
        raise argparse.ArgumentTypeError("expected NAME=URL")
    if "/" in name or "\\" in name:
        raise argparse.ArgumentTypeError("file name must be a bare name")
    if not url.startswith(("https://", "http://")):
        raise argparse.ArgumentTypeError("only http(s) URLs are accepted")
    return name.strip(), url.strip()


def _download(name: str, url: str, folder: Path) -> int:
    target = folder / name
    temporary = target.with_suffix(target.suffix + ".part")
    with urllib.request.urlopen(url, timeout=60) as response:  # noqa: S310 - operator-provided URL
        with temporary.open("wb") as handle:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                handle.write(chunk)
    temporary.replace(target)
    return target.stat().st_size


def _server_command(folder: Path, manifest: ModelManifest | None, names: list[str]) -> str:
    main = next((name for name in names if name.endswith(".gguf") and "mmproj" not in name), None)
    projector = next((name for name in names if "mmproj" in name), None)
    if main is None:
        return ""
    command = f"llama-server -m {folder / main}"
    if projector:
        command += f" --mmproj {folder / projector}"
    command += " --host 127.0.0.1 --port 8080 --ctx-size 8192 --jinja"
    return command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Prepare a local Qwen3-VL model folder")
    parser.add_argument("--dest", required=True, help="model folder, outside the repository")
    parser.add_argument("--model-id", default=DEFAULT_MODEL_ID)
    parser.add_argument("--revision", default="")
    parser.add_argument("--quantisation", default="unknown")
    parser.add_argument("--licence", default="Apache-2.0")
    parser.add_argument(
        "--url",
        action="append",
        default=[],
        type=_parse_pair,
        metavar="NAME=URL",
        help="file to fetch (repeatable); requires --allow-download",
    )
    parser.add_argument("--allow-download", action="store_true")
    parser.add_argument("--check", action="store_true", help="verify an existing folder and stop")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    folder = Path(args.dest).expanduser()
    if _inside_repo(folder):
        print("destination is inside the repository; choose a folder outside it", file=sys.stderr)
        return EXIT_IN_REPO

    summary: dict = {"dest": str(folder), "model_id": args.model_id, "licence": args.licence}

    if args.url and not args.allow_download:
        print("refusing to download without --allow-download", file=sys.stderr)
        return EXIT_USAGE

    if args.url and args.allow_download:
        folder.mkdir(parents=True, exist_ok=True)
        files: dict[str, str] = {}
        total = 0
        for name, url in args.url:
            try:
                total += _download(name, url, folder)
            except Exception as exc:
                print(f"download failed for {name}: {type(exc).__name__}", file=sys.stderr)
                return EXIT_UNUSABLE
            files[name] = _sha256(folder / name)
        manifest = ModelManifest(
            model_id=args.model_id,
            revision=args.revision,
            quantisation=args.quantisation,
            licence=args.licence,
            files=files,
            total_bytes=total,
            runtime="llama_server",
        )
        (folder / MANIFEST_NAME).write_text(
            json.dumps(manifest.as_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        summary.update(files=files, total_bytes=total, manifest=str(folder / MANIFEST_NAME))
        summary["command"] = _server_command(folder, manifest, list(files))
        summary["licence_note"] = LICENCE_NOTE
        summary["status"] = "prepared"
    else:
        ok, reason = verify_model_dir(folder, check_hashes=True)
        if not ok:
            summary.update(status="unusable", reason=reason)
            if args.json:
                print(json.dumps(summary, ensure_ascii=False, indent=2))
            else:
                print(f"model folder is not usable: {reason}", file=sys.stderr)
            return EXIT_UNUSABLE
        names = sorted(path.name for path in folder.iterdir() if path.is_file())
        summary.update(status="ready", files=names)
        summary["command"] = _server_command(folder, None, names)
        summary["licence_note"] = LICENCE_NOTE

    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(f"model folder: {folder}")
        print(f"status: {summary['status']}")
        if summary.get("command"):
            print(f"serve with: {summary['command']}")
        print(LICENCE_NOTE)
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
