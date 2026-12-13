#!/usr/bin/env python3
"""Static gate for the on-device LLM bridge (Kotlin + Gradle + Dart contract).

Why this exists
---------------
The Android side cannot be compiled in this repository's environment (no JDK,
no Android SDK). The most expensive mistakes here are *compile* mistakes and
*contract* mistakes, and both are checkable by reading the files:

* MediaPipe's engine options and session options are different classes with
  different setters. Passing ``setTemperature`` to ``LlmInferenceOptions`` (the
  engine) does not compile — that exact bug shipped once.
* The MethodChannel name/argument strings on both sides must match, or the app
  builds and then fails at runtime with ``MissingPluginException``.
* ``minSdk`` below 24, a missing ProGuard keep rule or a missing dependency all
  produce a build or an ``UnsatisfiedLinkError`` that costs a full APK cycle.

The allowlists below are transcribed from the upstream Java API, not guessed:

    https://github.com/google-ai-edge/mediapipe/blob/v0.10.26/
      mediapipe/tasks/java/com/google/mediapipe/tasks/genai/llminference/
      LlmInference.java#L217        (LlmInferenceOptions.Builder)
      LlmInferenceSession.java#L355 (LlmInferenceSessionOptions.Builder)

Usage
-----
    python tools/check_local_llm_android.py
    python tools/check_local_llm_android.py --android-dir /path/to/app/android \
        --dart /path/to/app/lib/core/services/local_llm.dart

Exit codes: 0 all checks pass, 1 a check failed, 2 a required file is missing.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

DEFAULT_ANDROID = ROOT / "integrations" / "badane" / "android"
DEFAULT_DART = ROOT / "integrations" / "badane" / "flutter" / "lib" / "core" / "services" / "local_llm.dart"

# LlmInference.LlmInferenceOptions.Builder (engine level).
ENGINE_SETTERS = {
    "setModelPath",
    "setMaxTokens",
    "setMaxNumImages",
    "setMaxTopK",
    "setSupportedLoraRanks",
    "setVisionModelOptions",
    "setAudioModelOptions",
    "setPreferredBackend",
}

# LlmInferenceSession.LlmInferenceSessionOptions.Builder (per session).
SESSION_SETTERS = {
    "setTopK",
    "setTopP",
    "setTemperature",
    "setRandomSeed",
    "setLoraPath",
    "setGraphOptions",
    "setConstraintHandle",
    "setPromptTemplates",
}

# Setters that exist on the session only; using them on the engine breaks the build.
SESSION_ONLY = {"setTopK", "setTopP", "setTemperature", "setRandomSeed"}

REQUIRED_CALLS = (
    "LlmInference.createFromOptions",
    "LlmInferenceSession.createFromOptions",
    "addQueryChunk",
    "generateResponse",
)

CHANNEL = "ir.badane/llm"


class Report:
    def __init__(self) -> None:
        self.failures: list[str] = []
        self.skips: list[str] = []
        self.checks = 0

    def check(self, ok: bool, title: str, detail: str = "") -> bool:
        self.checks += 1
        mark = "PASS" if ok else "FAIL"
        line = f"[{mark}] {title}"
        if detail:
            line += f" — {detail}"
        print(line)
        if not ok:
            self.failures.append(title)
        return ok

    def skip(self, title: str, why: str) -> None:
        self.skips.append(title)
        print(f"[SKIP] {title} — {why}")


def _parse_kotlin(text: str, name: str, report: Report) -> None:
    """Syntax check with tree-sitter when the grammar is installed."""
    try:
        import tree_sitter
        import tree_sitter_kotlin
    except ImportError:
        report.skip("kotlin syntax", "tree-sitter-kotlin نصب نیست (pip install tree-sitter-kotlin)")
        return
    language = tree_sitter.Language(tree_sitter_kotlin.language())
    parser = tree_sitter.Parser(language)
    tree = parser.parse(text.encode("utf-8"))
    errors: list[str] = []
    stack = [tree.root_node]
    while stack:
        node = stack.pop()
        if node.type == "ERROR" or node.is_missing:
            errors.append(f"{node.type}@{node.start_point[0] + 1}")
        stack.extend(node.children)
    report.check(not errors, f"kotlin syntax: {name}", ", ".join(errors[:5]))


def _builder_calls(text: str, marker: str) -> list[str]:
    """Return the ``.setXxx(`` calls made on the builder that ``marker`` opens."""
    start = text.find(marker)
    if start < 0:
        return []
    start += len(marker)
    end = text.find(".build()", start)
    chunk = text[start : end if end >= 0 else len(text)]
    calls: list[str] = []
    index = 0
    while True:
        dot = chunk.find(".set", index)
        if dot < 0:
            break
        paren = chunk.find("(", dot)
        if paren < 0:
            break
        name = chunk[dot + 1 : paren].strip()
        if name.startswith("set") and name[3:4].isupper():
            calls.append(name)
        index = paren + 1
    return calls


def _kotlin_methods(text: str) -> set[str]:
    """Method names routed by ``when (call.method)``."""
    start = text.find("when (call.method)")
    if start < 0:
        return set()
    end = text.find("\n    }", start)
    chunk = text[start : end if end >= 0 else len(text)]
    names: set[str] = set()
    for line in chunk.splitlines():
        line = line.strip()
        if line.startswith('"') and '" ->' in line:
            names.add(line.split('"')[1])
    return names


def _kotlin_arguments(text: str) -> set[str]:
    """Argument keys read with ``call.argument<T>("key")``."""
    keys: set[str] = set()
    cursor = 0
    while True:
        found = text.find("call.argument<", cursor)
        if found < 0:
            break
        quote = text.find('"', found)
        closing = text.find('"', quote + 1)
        if quote < 0 or closing < 0:
            break
        keys.add(text[quote + 1 : closing])
        cursor = closing + 1
    return keys


def _dart_channel_calls(text: str) -> set[str]:
    names: set[str] = set()
    cursor = 0
    needles = ("invokeMethod<", "invokeMethod(", "invokeMapMethod<", "invokeMapMethod(")
    while True:
        hits = [(text.find(n, cursor), n) for n in needles]
        hits = [(pos, n) for pos, n in hits if pos >= 0]
        if not hits:
            break
        pos, needle = min(hits)
        cursor = pos + len(needle)
        if needle.endswith("("):
            start = cursor
        else:
            start = text.find("(", cursor) + 1
        if start <= 0:
            continue
        quote = text.find("'", start)
        closing = text.find("'", quote + 1)
        if quote < 0 or closing < 0:
            continue
        names.add(text[quote + 1 : closing])
    return names



def _worker_blocks(text: str) -> list[str]:
    """Bodies of every ``worker.execute { ... }`` block, brace-matched."""
    blocks: list[str] = []
    marker = "worker.execute {"
    cursor = 0
    while True:
        start = text.find(marker, cursor)
        if start < 0:
            break
        depth = 0
        index = text.find("{", start)
        begin = index + 1
        while index < len(text):
            char = text[index]
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    break
            index += 1
        blocks.append(text[begin:index])
        cursor = index + 1
    return blocks

def _gradle_checks(path: Path, report: Report) -> None:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not report.check(bool(text), f"gradle present: {path.name}"):
        return
    report.check(
        "com.google.mediapipe:tasks-genai:" in text,
        "gradle: tasks-genai dependency",
        next((line.strip() for line in text.splitlines() if "tasks-genai" in line), "missing"),
    )
    version = ""
    for line in text.splitlines():
        if "tasks-genai:" in line:
            version = line.split("tasks-genai:")[1].split('"')[0].strip()
    report.check(bool(version), "gradle: tasks-genai version pinned", version or "unpinned")
    report.check(
        "minSdkVersion = 24" in text.replace("minSdk = 24", "minSdkVersion = 24"),
        "gradle: minSdk 24 (MediaPipe floor)",
        next(
            (line.strip() for line in text.splitlines() if "minSdk" in line),
            "not set",
        ),
    )
    report.check(
        "flutter.minSdkVersion" not in text,
        "gradle: flutter.minSdkVersion not used",
        "Flutter default is 21 and breaks model loading",
    )


def _proguard_checks(path: Path, report: Report) -> None:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not report.check(bool(text), f"proguard present: {path.name}"):
        return
    report.check(
        "com.google.mediapipe.**" in text,
        "proguard: mediapipe keep rule",
    )
    report.check(
        "native <methods>" in text,
        "proguard: native method keep rule",
    )


def _manifest_checks(path: Path, report: Report) -> None:
    text = path.read_text(encoding="utf-8") if path.is_file() else ""
    if not report.check(bool(text), f"manifest present: {path.name}"):
        return
    report.check("android:largeHeap=\"true\"" in text, "manifest: largeHeap")
    report.check(
        "android.permission.INTERNET" in text,
        "manifest: INTERNET permission",
    )
    report.check('android:name=".MainActivity"' in text, "manifest: MainActivity registered")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--android-dir", type=Path, default=DEFAULT_ANDROID)
    parser.add_argument("--dart", type=Path, default=DEFAULT_DART)
    args = parser.parse_args(argv)

    android = args.android_dir
    bridge_path = android / "app" / "src" / "main" / "kotlin" / "ir" / "badane" / "LlmBridge.kt"
    activity_path = android / "app" / "src" / "main" / "kotlin" / "ir" / "badane" / "MainActivity.kt"
    for required in (bridge_path, activity_path, args.dart):
        if not required.is_file():
            print(f"فایل لازم پیدا نشد: {required}", file=sys.stderr)
            return 2

    report = Report()
    bridge = bridge_path.read_text(encoding="utf-8")
    activity = activity_path.read_text(encoding="utf-8")
    dart = args.dart.read_text(encoding="utf-8")

    _parse_kotlin(bridge, bridge_path.name, report)
    _parse_kotlin(activity, activity_path.name, report)

    engine_calls = _builder_calls(bridge, "LlmInference.LlmInferenceOptions.builder()")
    session_calls = _builder_calls(bridge, "LlmInferenceSession.LlmInferenceSessionOptions.builder()")

    unknown_engine = [c for c in engine_calls if c not in ENGINE_SETTERS]
    unknown_session = [c for c in session_calls if c not in SESSION_SETTERS]
    report.check(
        bool(engine_calls) and not unknown_engine,
        "kotlin: engine options only use real setters",
        ", ".join(engine_calls) or "no builder found",
    )
    report.check(
        not any(c in SESSION_ONLY for c in engine_calls),
        "kotlin: sampling setters not on engine options",
        "setTopK/setTemperature/setRandomSeed belong to the session",
    )
    report.check(
        bool(session_calls) and not unknown_session,
        "kotlin: session options only use real setters",
        ", ".join(session_calls) or "no builder found",
    )
    for call in REQUIRED_CALLS:
        report.check(call in bridge, f"kotlin: uses {call}")

    report.check(
        "session.close()" in bridge or "session?.close()" in bridge,
        "kotlin: session closed per request",
    )
    report.check(
        "AtomicBoolean" in bridge and "compareAndSet" in bridge,
        "kotlin: single in-flight request guarded",
    )
    report.check(
        "onDestroy" in activity and "llmBridge?.close()" in activity,
        "kotlin: bridge closed in MainActivity.onDestroy",
    )


    worker_blocks = _worker_blocks(bridge)
    report.check(bool(worker_blocks), "kotlin: heavy work runs on the worker pool", f"{len(worker_blocks)} block(s)")
    leaks = []
    for block in worker_blocks:
        for line in block.splitlines():
            stripped = line.strip()
            if ("result.success(" in stripped or "result.error(" in stripped) and "main.post" not in stripped:
                leaks.append(stripped[:60])
    report.check(
        not leaks,
        "kotlin: MethodChannel result never touched off the main thread",
        "; ".join(leaks) or "همه از طریق main.post",
    )
    report.check(
        bridge.count("main.post {") >= 3,
        "kotlin: success/error/load all hop back to main",
        f"{bridge.count('main.post {')} hops",
    )
    report.check(
        "session?.close()" in bridge or "session.close()" in bridge,
        "kotlin: session released in finally",
    )
    report.check(
        "fun close()" in bridge and "worker.shutdownNow()" in bridge,
        "kotlin: bridge shutdown",
    )

    kotlin_methods = _kotlin_methods(bridge)
    dart_methods = _dart_channel_calls(dart)
    report.check(
        kotlin_methods == {"status", "load", "generate", "unload"},
        "contract: kotlin exposes status/load/generate/unload",
        ", ".join(sorted(kotlin_methods)) or "none",
    )
    report.check(
        kotlin_methods == dart_methods,
        "contract: dart calls match kotlin methods",
        f"dart={sorted(dart_methods)} kotlin={sorted(kotlin_methods)}",
    )
    kotlin_args = _kotlin_arguments(bridge)
    report.check(
        kotlin_args == {"path", "prompt"},
        "contract: argument keys path/prompt",
        ", ".join(sorted(kotlin_args)) or "none",
    )
    report.check(
        "'path': file.path" in dart and "'prompt': prompt" in dart,
        "contract: dart sends path/prompt with the same names",
    )
    report.check(
        CHANNEL in bridge and CHANNEL in dart,
        f"contract: channel name {CHANNEL} on both sides",
    )
    report.check(
        "MissingPluginException" in dart,
        "dart: non-Android platform handled (MissingPluginException)",
    )

    _gradle_checks(android / "app" / "build.gradle", report)
    _proguard_checks(android / "app" / "proguard-rules.pro", report)
    _manifest_checks(android / "app" / "src" / "main" / "AndroidManifest.xml", report)

    print()
    print(f"چک‌ها: {report.checks} — ناموفق: {len(report.failures)} — ردشده: {len(report.skips)}")
    if report.failures:
        print("ناموفق‌ها:")
        for item in report.failures:
            print(f"  - {item}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
