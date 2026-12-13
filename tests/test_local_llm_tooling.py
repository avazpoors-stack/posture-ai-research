"""Tests for the on-device LLM tooling: the static gate and the harness.

These tests exercise the *checkers*, not Android. They exist so that:

* the Kotlin/Gradle gate keeps catching the class of bug it was written for
  (sampling setters on the wrong MediaPipe options object);
* the harness's ``.task`` inspector rejects a GGUF renamed to ``.task`` and a
  truncated download;
* the shared guard corpus stays well-formed, so the Dart test and the Python
  mirror cannot drift apart silently.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
TOOLS = ROOT / "tools"
ANDROID_REF = ROOT / "integrations" / "badane" / "android"
CORPUS = ROOT / "integrations" / "badane" / "flutter" / "test" / "fixtures" / "local_llm_cases.json"


def _run(tool: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(TOOLS / tool), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_android_gate_passes_on_reference_files() -> None:
    result = _run("check_local_llm_android.py")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "FAIL" not in result.stdout


def test_android_gate_rejects_sampling_setters_on_engine(tmp_path: Path) -> None:
    """The bug this gate exists for: setTemperature on LlmInferenceOptions."""
    target = tmp_path / "android"
    shutil.copytree(ANDROID_REF, target)
    bridge = target / "app" / "src" / "main" / "kotlin" / "ir" / "badane" / "LlmBridge.kt"
    text = bridge.read_text(encoding="utf-8")
    text = text.replace(
        "                    .setMaxTokens(MAX_TOKENS)\n",
        "                    .setMaxTokens(MAX_TOKENS)\n                    .setTemperature(0.7f)\n",
        1,
    )
    bridge.write_text(text, encoding="utf-8")

    result = _run("check_local_llm_android.py", "--android-dir", str(target))
    assert result.returncode == 1
    assert "engine options only use real setters" in result.stdout
    assert "sampling setters not on engine options" in result.stdout


def test_android_gate_catches_missing_minsdk(tmp_path: Path) -> None:
    target = tmp_path / "android"
    shutil.copytree(ANDROID_REF, target)
    gradle = target / "app" / "build.gradle"
    gradle.write_text(
        gradle.read_text(encoding="utf-8").replace("minSdkVersion = 24", "minSdkVersion = flutter.minSdkVersion"),
        encoding="utf-8",
    )
    result = _run("check_local_llm_android.py", "--android-dir", str(target))
    assert result.returncode == 1
    assert "minSdk 24" in result.stdout


def _write_bundle(path: Path, *, entries: dict[str, bytes] | None = None) -> None:
    if entries is None:
        entries = {
            "TF_LITE_PREFILL_DECODE": b"\x00" * 8 + b"TFL3" + b"\x00" * 1_100_000,
            "TOKENIZER_MODEL": b"\x0a\x0b" + b"\x00" * 2048,
            "METADATA": b"\x0a\x03abc",
        }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as bundle:
        for name, payload in entries.items():
            bundle.writestr(name, payload)


def test_inspect_accepts_well_formed_task(tmp_path: Path) -> None:
    model = tmp_path / "good.task"
    _write_bundle(model)
    result = _run("local_llm_harness.py", "inspect", "--model", str(model))
    assert result.returncode == 0, result.stdout + result.stderr


def test_inspect_rejects_gguf_renamed_to_task(tmp_path: Path) -> None:
    model = tmp_path / "renamed.task"
    model.write_bytes(b"GGUF" + b"\x00" * 4096)
    result = _run("local_llm_harness.py", "inspect", "--model", str(model))
    assert result.returncode == 1
    assert "ZIP" in result.stdout


def test_inspect_rejects_truncated_download(tmp_path: Path) -> None:
    model = tmp_path / "truncated.task"
    _write_bundle(model)
    data = model.read_bytes()
    model.write_bytes(data[: len(data) // 2])
    result = _run("local_llm_harness.py", "inspect", "--model", str(model))
    assert result.returncode == 1


def test_inspect_rejects_zip_without_mediapipe_entries(tmp_path: Path) -> None:
    model = tmp_path / "wrong.task"
    _write_bundle(model, entries={"model.tflite": b"\x00" * 2048})
    result = _run("local_llm_harness.py", "inspect", "--model", str(model))
    assert result.returncode == 1
    assert "سه بخش استاندارد" in result.stdout


@pytest.mark.parametrize("command", ["guard", "contract", "fallback"])
def test_harness_commands_pass(command: str) -> None:
    result = _run("local_llm_harness.py", command)
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_regex_parity_with_ecmascript() -> None:
    result = _run("local_llm_harness.py", "node")
    assert result.returncode == 0, result.stdout + result.stderr


def test_run_reports_unavailable_instead_of_pretending(tmp_path: Path) -> None:
    model = tmp_path / "good.task"
    _write_bundle(model)
    result = _run("local_llm_harness.py", "run", "--model", str(model))
    # 3 = no usable inference runtime here; 0 would mean a model actually ran.
    assert result.returncode == 3, result.stdout + result.stderr
    assert "استنتاج" in result.stdout or "mediapipe" in result.stdout


def test_corpus_is_shared_and_well_formed() -> None:
    data = json.loads(CORPUS.read_text(encoding="utf-8"))
    guard = data["guard"]
    assert len(guard) >= 15
    ids = [case["id"] for case in guard]
    assert len(ids) == len(set(ids))
    assert {case["expect"] for case in guard} == {"ok", "reject"}
    assert any(case["expect"] == "ok" for case in guard)
    dart_test = CORPUS.parents[1] / "local_llm_test.dart"
    assert dart_test.is_file(), "تست Dart کنار fixture لازم است"
    text = dart_test.read_text(encoding="utf-8")
    assert "test/fixtures/local_llm_cases.json" in text


def test_android_gate_rejects_result_call_on_worker_thread(tmp_path: Path) -> None:
    """MethodChannel results must hop back to the platform thread."""
    target = tmp_path / "android"
    shutil.copytree(ANDROID_REF, target)
    bridge = target / "app" / "src" / "main" / "kotlin" / "ir" / "badane" / "LlmBridge.kt"
    text = bridge.read_text(encoding="utf-8")
    text = text.replace(
        "                val text = session.generateResponse()\n",
        "                val text = session.generateResponse()\n                result.success(text)\n",
        1,
    )
    bridge.write_text(text, encoding="utf-8")

    result = _run("check_local_llm_android.py", "--android-dir", str(target))
    assert result.returncode == 1
    assert "never touched off the main thread" in result.stdout
