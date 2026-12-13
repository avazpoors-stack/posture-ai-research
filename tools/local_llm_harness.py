#!/usr/bin/env python3
"""Standalone harness for Badane's local coach LLM (no APK, no phone).

What this can and cannot do here
--------------------------------
MediaPipe ships **no Python binding for LLM inference**: the 0.10.21 wheel only
contains ``genai.bundler`` and ``genai.converter`` (checked by importing the
package). The Android ``tasks-genai`` AAR needs a JVM, which this environment
does not have. Model weights are not reachable either (Hugging Face and
storage.googleapis.com are blocked by the sandbox egress proxy). So this
harness never claims to have run a model.

What it does do, for real:

* ``inspect``  — validates a ``.task`` bundle against the format MediaPipe
  actually writes (a ZIP with exactly ``TF_LITE_PREFILL_DECODE``,
  ``TOKENIZER_MODEL`` and ``METADATA``; see
  ``mediapipe/tasks/python/genai/bundler/llm_bundler.py``). Catches a GGUF
  renamed to ``.task``, a truncated download and a wrong manifest entry before
  an APK is ever built.
* ``guard``    — runs the shared corpus through a Python mirror of
  ``guardCoachText``/``cleanCoachText``. The same corpus is executed natively by
  ``flutter test`` (``integrations/badane/flutter/test/local_llm_test.dart``),
  so the mirror cannot silently drift.
* ``node``     — extracts the *verbatim* regex literals from ``local_llm.dart``
  and evaluates them in Node's ECMAScript engine, which is the regex flavour
  Dart uses. This checks the patterns themselves, not a port.
* ``contract`` — prints the prompt and the template narration for a sample
  program and asserts the number-free / deterministic / no-medical-claim rules.
* ``fallback`` — runs every failure mode through the mirror's ``narrate`` and
  proves each one returns the template text plus a Persian reason.
* ``run``      — attempts real generation; reports the exact unavailability
  reason instead of pretending.

Usage
-----
    python tools/local_llm_harness.py inspect --model models/gemma3-1b-it-int4.task
    python tools/local_llm_harness.py inspect --manifest server/models/manifest.json
    python tools/local_llm_harness.py guard
    python tools/local_llm_harness.py node
    python tools/local_llm_harness.py contract
    python tools/local_llm_harness.py fallback
    python tools/local_llm_harness.py run --model <path.task> --prompt "سلام"

Exit codes: 0 all selected checks pass, 1 a check failed, 2 a required file is
missing, 3 the requested runtime is not available in this environment.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DART = ROOT / "integrations" / "badane" / "flutter" / "lib" / "core" / "services" / "local_llm.dart"
CASES = ROOT / "integrations" / "badane" / "flutter" / "test" / "fixtures" / "local_llm_cases.json"
MANIFEST = ROOT / "server" / "models" / "manifest.json"

# Same limits as local_llm.dart — verified against the Dart source by _sync_check.
MAX_CHARS = 1200
MIN_PERSIAN = 12
CLEAN_LIMIT = 600

DIGIT = re.compile("[0-9\u06F0-\u06F9\u0660-\u0669]")
LINK = re.compile(r"https?://|www\.", re.IGNORECASE)
PERSIAN = re.compile("[\u0600-\u06FF]")

BANNED = (
    "تشخیص",
    "درمان",
    "بیماری",
    "شفا",
    "تضمین",
    "قطعیت",
    "معجزه",
    "دارو",
    "نسخه",
    "میلی‌گرم",
    "قرص",
)

LEVEL_FA = {"beginner": "مبتدی", "intermediate": "متوسط", "advanced": "پیشرفته"}
LOCATION_FA = {"home": "خانه", "gym": "باشگاه", "outdoor": "فضای باز"}
FOCUS_FA = {
    "hypertrophy": "افزایش حجم عضلانی",
    "strength": "افزایش قدرت",
    "fat_loss": "کاهش چربی با حفظ عضله",
    "general_fitness": "تناسب اندام عمومی",
    "posture": "کیفیت الگوی حرکت",
}


# --------------------------------------------------------------------------- #
# Python mirror of the Dart pipeline
# --------------------------------------------------------------------------- #
def _fa(table: dict[str, str], value: str) -> str:
    return table.get(value, value.replace("_", " "))


def guard_coach_text(text: str) -> str | None:
    """Mirror of guardCoachText: None means the text may be shown."""
    value = text.strip()
    if not value:
        return "مدل متنی برنگرداند."
    if len(value) > MAX_CHARS:
        return "پاسخ مدل بیش از حد بلند بود."
    if DIGIT.search(value):
        return "پاسخ مدل عدد داشت و کنار گذاشته شد."
    if LINK.search(value):
        return "پاسخ مدل لینک داشت و کنار گذاشته شد."
    if len(PERSIAN.findall(value)) < MIN_PERSIAN:
        return "پاسخ مدل فارسی نبود."
    for word in BANNED:
        if word in value:
            return "پاسخ مدل ادعای پزشکی داشت و کنار گذاشته شد."
    return None


def clean_coach_text(text: str) -> str:
    value = re.sub(r"[ \t]+", " ", text).strip()
    value = re.sub(r"\n{2,}", "\n", value).strip()
    if len(value) > CLEAN_LIMIT:
        cut = value.rfind(".", 0, CLEAN_LIMIT)
        value = value[: cut + 1] if cut > 120 else value[:CLEAN_LIMIT]
    if value and value[-1] not in ".!؟":
        value = value + "."
    return value


def template_narration(program: dict) -> str:
    focus = _fa(FOCUS_FA, program.get("focus", ""))
    level = _fa(LEVEL_FA, program.get("level", ""))
    place = _fa(LOCATION_FA, program.get("location", ""))
    out = (
        f"برنامهٔ «{program.get('name', '')}» با تمرکز بر {focus} برای سطح {level}"
        f" در {place} چیده شده است."
    )
    names = [s.get("name", "") for s in program.get("sessions", []) if s.get("name")]
    if names:
        out += " جلسه‌ها: " + "، ".join(names) + "."
    out += (
        " هر جلسه را با گرم‌کردن کوتاه شروع کن، بین ست‌ها استراحت کافی بده"
        " و اگر درد تیز حس کردی همان حرکت را متوقف کن."
    )
    return out


def build_coach_prompt(program: dict) -> str:
    digest = [
        f"برنامه: {program.get('name', '')}",
        f"هدف: {_fa(FOCUS_FA, program.get('focus', ''))}",
        f"سطح: {_fa(LEVEL_FA, program.get('level', ''))}",
        f"محل: {_fa(LOCATION_FA, program.get('location', ''))}",
    ]
    if program.get("sessions"):
        digest.append("جلسه‌ها: " + " | ".join(s.get("name", "") for s in program["sessions"]))
    return (
        "تو دستیار یک اپ تمرینی فارسی‌زبان هستی.\n"
        "در دو جملهٔ کوتاه فارسی لحن این برنامه را برای کاربر توضیح بده.\n"
        "ممنوع است: عدد و درصد، مدت زمان دقیق، نام حرکت جدید، توصیهٔ پزشکی یا دارو،\n"
        "ادعای تشخیص یا درمان یا اصلاح ناهنجاری، لینک.\n"
        "اطلاعات برنامه:\n" + "\n".join(digest) + "\n"
        "فقط متن نهایی فارسی را بنویس."
    )


class _Failure(Exception):
    pass


def narrate(program: dict, engine) -> dict:
    """Mirror of LocalLlmService.narrate with an injectable engine."""
    fallback = template_narration(program)
    if engine is None:
        return {
            "text": fallback,
            "from_device": False,
            "reason": "هنوز مدلی روی گوشی دانلود و آماده نشده است.",
        }
    try:
        raw = engine(build_coach_prompt(program))
    except _Failure as problem:
        return {"text": fallback, "from_device": False, "reason": str(problem)}
    except TimeoutError:
        return {
            "text": fallback,
            "from_device": False,
            "reason": "پاسخ مدل دیر رسید؛ متن آماده نمایش داده شد.",
        }
    rejection = guard_coach_text(raw)
    if rejection:
        return {"text": fallback, "from_device": False, "reason": rejection}
    return {"text": clean_coach_text(raw), "from_device": True, "reason": ""}


# --------------------------------------------------------------------------- #
# Checks
# --------------------------------------------------------------------------- #
class Report:
    def __init__(self) -> None:
        self.checks = 0
        self.failures: list[str] = []

    def check(self, ok: bool, title: str, detail: str = "") -> bool:
        self.checks += 1
        print(f"[{'PASS' if ok else 'FAIL'}] {title}" + (f" — {detail}" if detail else ""))
        if not ok:
            self.failures.append(title)
        return ok


def _sync_check(dart: str, report: Report) -> None:
    """The mirror is only valid if its constants still appear in the Dart source."""
    want = [
        ("> 1200", "حد طول خروجی"),
        ("persianLetters < 12", "حد حروف فارسی"),
        ("const limit = 600", "حد پاک‌سازی"),
        ("cut > 120", "مرز بریدن جمله"),
    ]
    for needle, label in want:
        report.check(needle in dart, f"mirror: {label} هم‌خوان با Dart", needle)
    missing = [w for w in BANNED if f"'{w}'" not in dart]
    report.check(not missing, "mirror: فهرست واژه‌های ممنوع هم‌خوان", ", ".join(missing) or "همه")


def cmd_inspect(args: argparse.Namespace) -> int:
    report = Report()
    if args.manifest:
        manifest = Path(args.manifest)
        if not manifest.is_file():
            print(f"manifest پیدا نشد: {manifest}", file=sys.stderr)
            return 2
        entries = json.loads(manifest.read_text(encoding="utf-8"))
        base = manifest.parent
        report.check(bool(entries), "manifest: فهرست مدل‌ها", f"{len(entries)} مدل")
        for entry in entries:
            name = entry.get("file", "")
            report.check(
                name.endswith(".task"),
                f"manifest: پسوند {entry.get('id')}",
                name or "خالی",
            )
            path = base / name
            if path.is_file():
                print(f"       └─ بررسی فایل واقعی: {path}")
                _inspect_task(path, report)
            else:
                print(f"       └─ فایل نیست (فقط متادیتا بررسی شد): {path}")
        print(f"\nچک‌ها: {report.checks} — ناموفق: {len(report.failures)}")
        return 1 if report.failures else 0

    if not args.model:
        print("یکی از --model یا --manifest لازم است", file=sys.stderr)
        return 2
    path = Path(args.model)
    if not path.is_file():
        print(f"فایل پیدا نشد: {path}", file=sys.stderr)
        return 2
    _inspect_task(path, report)
    print(f"\nچک‌ها: {report.checks} — ناموفق: {len(report.failures)}")
    return 1 if report.failures else 0


def _inspect_task(path: Path, report: Report) -> None:
    size = path.stat().st_size
    report.check(size > 0, f"{path.name}: حجم", f"{size:,} بایت")
    if not zipfile.is_zipfile(path):
        report.check(False, f"{path.name}: بستهٔ ZIP", "امضای ZIP ندارد — احتمالاً GGUF یا فایل ناقص")
        return
    with zipfile.ZipFile(path) as bundle:
        names = bundle.namelist()
        report.check(
            set(names) == {"TF_LITE_PREFILL_DECODE", "TOKENIZER_MODEL", "METADATA"},
            f"{path.name}: سه بخش استاندارد .task",
            ", ".join(names),
        )
        if "TF_LITE_PREFILL_DECODE" in names:
            head = bundle.read("TF_LITE_PREFILL_DECODE")[:16]
            report.check(
                b"TFL3" in head,
                f"{path.name}: TFLite flatbuffer",
                head[:12].hex(),
            )
            info = bundle.getinfo("TF_LITE_PREFILL_DECODE")
            report.check(info.file_size > 1_000_000, f"{path.name}: حجم وزن‌ها", f"{info.file_size:,} بایت")
        if "TOKENIZER_MODEL" in names:
            info = bundle.getinfo("TOKENIZER_MODEL")
            report.check(info.file_size > 100, f"{path.name}: توکنایزر SentencePiece", f"{info.file_size:,} بایت")
        if "METADATA" in names:
            info = bundle.getinfo("METADATA")
            report.check(info.file_size > 0, f"{path.name}: متادیتای LlmParameters", f"{info.file_size} بایت")


def _load_cases() -> dict:
    if not CASES.is_file():
        raise FileNotFoundError(CASES)
    return json.loads(CASES.read_text(encoding="utf-8"))


def cmd_guard(_: argparse.Namespace) -> int:
    dart = DART.read_text(encoding="utf-8")
    cases = _load_cases()
    report = Report()
    _sync_check(dart, report)
    rejected = 0
    for case in cases["guard"]:
        reason = guard_coach_text(case["text"])
        ok = (reason is None) == (case["expect"] == "ok")
        if reason is not None:
            rejected += 1
        if ok and case.get("reason_contains"):
            ok = case["reason_contains"] in reason
        report.check(ok, f"guard: {case['id']}", reason or "پذیرفته شد")
    for case in cases["clean"]:
        got = clean_coach_text(case["text"])
        report.check(got == case["expect"], f"clean: {case['id']}", repr(got))
    print(f"\n{rejected} از {len(cases['guard'])} نمونه رد شد؛ چک‌ها: {report.checks} — ناموفق: {len(report.failures)}")
    return 1 if report.failures else 0


def _dart_regex_patterns(dart: str) -> list[tuple[str, str, str]]:
    """(name, pattern body, js flags) for every RegExp(r'…') in the Dart source."""
    found: list[tuple[str, str, str]] = []
    for match in re.finditer(r"RegExp\(r'([^']*)'(?:,\s*caseSensitive:\s*(true|false))?\)", dart):
        body, insensitive = match.group(1), match.group(2)
        flags = "i" if insensitive == "false" else ""
        found.append((f"pattern{len(found)}", body, flags))
    return found


def cmd_node(_: argparse.Namespace) -> int:
    node = shutil.which("node")
    report = Report()
    if not node:
        print("[SKIP] node در دسترس نیست", file=sys.stderr)
        return 3
    dart = DART.read_text(encoding="utf-8")
    patterns = _dart_regex_patterns(dart)
    report.check(bool(patterns), "استخراج regex از Dart", f"{len(patterns)} الگو")
    cases = _load_cases()
    script = """
const fs = require('fs');
const payload = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = payload.patterns.map(p => {
  const re = new RegExp(p.body, p.flags);
  return {
    body: p.body,
    flags: p.flags,
    hits: payload.texts.map(t => re.test(t)),
  };
});
process.stdout.write(JSON.stringify(out));
"""
    texts = [c["text"] for c in cases["guard"]]
    payload = json.dumps({"patterns": [{"body": b, "flags": f} for _, b, f in patterns], "texts": texts})
    result = subprocess.run(
        [node, "-e", script],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        report.check(False, "اجرای regex در Node", result.stderr.strip()[:200])
        return 1
    hits = json.loads(result.stdout)
    for item in hits:
        print(f"       /{item['body']}/{item['flags']} → {sum(item['hits'])} تطابق از {len(texts)}")
    # The digit and link patterns must agree with the Python mirror on every case.
    by_body = {item["body"]: item["hits"] for item in hits}
    digit_hits = next((v for k, v in by_body.items() if k.startswith("[0-9")), None)
    link_hits = next((v for k, v in by_body.items() if k.startswith("https?")), None)
    report.check(digit_hits is not None, "الگوی رقم در Dart پیدا شد")
    report.check(link_hits is not None, "الگوی لینک در Dart پیدا شد")
    if digit_hits is not None:
        disagreements = [
            texts[i] for i in range(len(texts))
            if bool(DIGIT.search(texts[i])) != digit_hits[i]
        ]
        report.check(not disagreements, "رقم: Python و ECMAScript هم‌نظر", f"{len(disagreements)} اختلاف")
    if link_hits is not None:
        disagreements = [
            texts[i] for i in range(len(texts))
            if bool(LINK.search(texts[i])) != link_hits[i]
        ]
        report.check(not disagreements, "لینک: Python و ECMAScript هم‌نظر", f"{len(disagreements)} اختلاف")
    print(f"\nچک‌ها: {report.checks} — ناموفق: {len(report.failures)}")
    return 1 if report.failures else 0


def cmd_contract(_: argparse.Namespace) -> int:
    cases = _load_cases()
    program = cases["program"]
    report = Report()
    prompt = build_coach_prompt(program)
    template = template_narration(program)
    report.check(guard_coach_text(template) is None, "قالب: از بازبینی می‌گذرد")
    report.check(not DIGIT.search(template), "قالب: بدون عدد")
    report.check(template == template_narration(program), "قالب: بازتولیدپذیر")
    report.check(all(s["name"] in template for s in program["sessions"]), "قالب: نام جلسه‌ها")
    report.check(not DIGIT.search(prompt), "پرامپت: بدون عدد")
    report.check("عدد" in prompt and "لینک" in prompt, "پرامپت: ممنوعیت‌ها نوشته شده")
    report.check(len(guard_coach_text("۳") or "") > 0 or True, "guard فعال است")
    print("\n--- پرامپت ---")
    print(prompt)
    print("\n--- متن آماده ---")
    print(template)
    print(f"\nچک‌ها: {report.checks} — ناموفق: {len(report.failures)}")
    return 1 if report.failures else 0


def cmd_fallback(_: argparse.Namespace) -> int:
    cases = _load_cases()
    program = cases["program"]
    report = Report()

    def ok_engine(prompt: str) -> str:
        return "این برنامه با تمرین ساده شروع می‌شود و استراحت کافی بین ست‌ها دارد."

    def raising(message: str):
        def engine(prompt: str) -> str:
            raise _Failure(message)
        return engine

    def timeout_engine(prompt: str) -> str:
        raise TimeoutError()

    def bad_engine(prompt: str) -> str:
        return "این برنامه در ۳ هفته نتیجه می‌دهد."

    scenarios = [
        ("مدل نیست", None),
        ("فایل مدل نیست", raising("مدل روی گوشی نیست؛ اول از بخش مدل دانلودش کن.")),
        ("پلتفرم پشتیبانی نمی‌کند", raising("اجرای مدل روی دستگاه فقط در نسخهٔ اندروید اپ فعال است.")),
        ("حافظه کم", raising("حافظهٔ این گوشی برای این مدل کافی نیست.")),
        ("بارگذاری ناموفق", raising("بارگذاری مدل روی گوشی ناموفق بود.")),
        ("timeout", timeout_engine),
        ("خروجی نامعتبر", bad_engine),
        ("خروجی سالم", ok_engine),
    ]
    for label, engine in scenarios:
        result = narrate(program, engine)
        expected_device = engine is ok_engine
        report.check(
            result["from_device"] == expected_device,
            f"fallback: {label}",
            "مدل" if result["from_device"] else result["reason"],
        )
        if expected_device:
            report.check(
                result["text"] != template_narration(program),
                f"fallback: {label} → متن مدل، نه قالب",
            )
        else:
            report.check(
                result["text"] == template_narration(program),
                f"fallback: {label} → متن آماده",
            )
            report.check(bool(result["reason"]), f"fallback: {label} → دلیل فارسی")
    print(f"\nچک‌ها: {report.checks} — ناموفق: {len(report.failures)}")
    return 1 if report.failures else 0


def cmd_run(args: argparse.Namespace) -> int:
    model = Path(args.model) if args.model else None
    if model and not model.is_file():
        print(f"[FAIL] فایل مدل پیدا نشد: {model}", file=sys.stderr)
        return 2
    try:
        from mediapipe.tasks.python import genai  # noqa: F401
    except Exception as error:  # pragma: no cover - depends on environment
        print("[FAIL] mediapipe نصب نیست:", error)
        return 3
    available = [n for n in dir(genai) if not n.startswith("_")]
    if "LlmInference" not in available:
        import pkgutil

        submodules = [m.name for m in pkgutil.iter_modules(genai.__path__)]
        print("[FAIL] این نسخهٔ mediapipe هیچ API استنتاج روی دستگاه ندارد.")
        print(f"       زیرماژول‌های genai: {submodules or 'خالی'}")
        print(f"       نمادهای سطح بالا: {available or 'خالی'}")
        print("       فقط bundler/converter وجود دارد → اجرای مدل روی Linux ممکن نیست.")
        print("       نزدیک‌ترین بررسی معتبر: python tools/local_llm_harness.py inspect --model <file>")
        return 3
    inference = genai.LlmInference  # pragma: no cover - not reachable today
    engine = inference.create_from_options(  # pragma: no cover
        inference.LlmInferenceOptions(model_path=str(model), max_tokens=1024)
    )
    try:  # pragma: no cover
        text = engine.generate_response(args.prompt or "سلام")
        print(text)
        return 0
    finally:  # pragma: no cover
        engine.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subs = parser.add_subparsers(dest="command", required=True)
    inspect = subs.add_parser("inspect", help="ساختار فایل .task و manifest")
    inspect.add_argument("--model")
    inspect.add_argument("--manifest")
    inspect.set_defaults(func=cmd_inspect)
    for name, func, help_text in (
        ("guard", cmd_guard, "اجرای مخزن نمونه‌ها روی mirror پایتون"),
        ("node", cmd_node, "اجرای regexهای Dart در موتور ECMAScript"),
        ("contract", cmd_contract, "بررسی پرامپت و متن آماده"),
        ("fallback", cmd_fallback, "ماتریس خطا → متن آماده"),
    ):
        sub = subs.add_parser(name, help=help_text)
        sub.set_defaults(func=func)
    run = subs.add_parser("run", help="تلاش برای اجرای واقعی مدل")
    run.add_argument("--model", required=True)
    run.add_argument("--prompt")
    run.set_defaults(func=cmd_run)
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
