#!/usr/bin/env python3
"""بازرسی یکپارچگی اپ بدنه — چیزهایی که بدون Flutter هم قابل اثبات‌اند.

این ابزار جای `flutter analyze` را نمی‌گیرد، ولی چهار دسته خطای واقعی را
می‌گیرد که فقط با اجرای کامپایلر پیدا می‌شدند:

1. **import شکسته:** مسیر نسبی‌ای که فایلش وجود ندارد.
2. **نماد تعریف‌شده ولی import‌نشده:** کلاسی که در پروژه هست، در این فایل
   استفاده شده، ولی در گراف importهای همین فایل نیست (خطای کامپایل).
3. **پکیج import‌شدهٔ بدون اعلان:** `package:x/...` که در pubspec نیست.
4. **مسیر API ناموجود:** سرویس اپ مسیری را صدا می‌زند که در بک‌اند تعریف نشده.

همچنین: پوشهٔ asset اعلان‌شده در pubspec باید وجود داشته باشد.

نمادهای مربوط به Flutter/Dart/پکیج‌ها از SDK نمی‌آیند، پس فقط نمادهایی بررسی
می‌شوند که در خودِ پروژه تعریف شده‌اند (کمترین مثبت کاذب).

اجرا:
    python tools/audit_badane_app.py --app /path/to/Badane/app [--server /path/to/server]
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

EXIT_OK = 0
EXIT_PROBLEMS = 1

_CLASS_RE = re.compile(r"^\s*(?:abstract\s+|final\s+|sealed\s+|base\s+)*(?:class|mixin|enum)\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
_TYPEDEF_RE = re.compile(r"^\s*typedef\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
_EXT_RE = re.compile(r"^\s*extension\s+([A-Za-z_][A-Za-z0-9_]*)", re.M)
_IMPORT_RE = re.compile(r"^\s*import\s+'([^']+)'", re.M)
_EXPORT_RE = re.compile(r"^\s*export\s+'([^']+)'", re.M)
_PART_RE = re.compile(r"^\s*part\s+'([^']+)'", re.M)
_PACKAGE_RE = re.compile(r"^\s*package:([A-Za-z0-9_]+)/")
_ASSET_RE = re.compile(r"^\s*-\s+(assets/[^\s#]+)\s*$", re.M)

#: نمادهای زبان و کتابخانهٔ استاندارد که تعریفشان در SDK است.
_DART_BUILTINS = {
    "String", "int", "double", "num", "bool", "List", "Map", "Set", "Iterable",
    "Future", "Stream", "Object", "dynamic", "void", "Never", "Null", "Type",
    "Duration", "DateTime", "Uri", "RegExp", "Error", "Exception", "StateError",
    "ArgumentError", "FormatException", "UnsupportedError", "RangeError",
    "Comparable", "Pattern", "Match", "Function", "Symbol", "Record", "Enum",
    "ValueNotifier", "ChangeNotifier", "TextEditingController", "FocusNode",
}


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def _dart_files(root: Path) -> list[Path]:
    return sorted(
        path
        for path in root.rglob("*.dart")
        if ".dart_tool" not in path.parts and "build" not in path.parts
    )


_TRIPLE_SINGLE = "'" * 3
_TRIPLE_DOUBLE = '"' * 3
_SINGLE_STRING = re.compile(r"'(?:\\.|[^'\\\n])*'")
_DOUBLE_STRING = re.compile(r'"(?:\\.|[^"\\\n])*"')


def _strip_noise(text: str) -> str:
    """کامنت‌ها و رشته‌ها را حذف می‌کند تا نام‌های داخل متن، کد شمرده نشوند."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    text = re.sub(r"//[^\n]*", " ", text)
    text = re.sub(_TRIPLE_SINGLE + r".*?" + _TRIPLE_SINGLE, '""', text, flags=re.S)
    text = re.sub(_TRIPLE_DOUBLE + r".*?" + _TRIPLE_DOUBLE, '""', text, flags=re.S)
    text = _SINGLE_STRING.sub('""', text)
    text = _DOUBLE_STRING.sub('""', text)
    return text


def _declared_symbols(text: str) -> set[str]:
    names: set[str] = set()
    for regex in (_CLASS_RE, _TYPEDEF_RE, _EXT_RE):
        names.update(regex.findall(text))
    return names


def _package_name(app: Path) -> str:
    match = re.search(r"^name:\s*([a-z_][a-z0-9_]*)", _read(app / "pubspec.yaml"), re.M)
    return match.group(1) if match else ""


def _resolve_import(from_file: Path, target: str, lib_root: Path, package: str = "") -> Path | None:
    """import را به فایل واقعی نگاشت می‌کند؛ None یعنی از SDK/پکیج بیرونی است.

    importهای ``package:<خود پروژه>/...`` هم به lib/ نگاشت می‌شوند، وگرنه نمادهای
    آن‌ها «import‌نشده» گزارش می‌شدند.
    """
    if target.startswith("dart:"):
        return None
    if target.startswith("package:"):
        if package and target.startswith(f"package:{package}/"):
            base = (lib_root / target[len(f"package:{package}/"):]).resolve()
            return base if base.suffix == ".dart" else base.with_suffix(".dart")
        return None
    base = (from_file.parent / target).resolve()
    if base.suffix != ".dart":
        base = base.with_suffix(".dart")
    return base


def check_imports(app: Path) -> list[str]:
    problems: list[str] = []
    lib_root = app / "lib"
    package = _package_name(app)
    for file in _dart_files(app):
        text = _read(file)
        for target in _IMPORT_RE.findall(text) + _EXPORT_RE.findall(text) + _PART_RE.findall(text):
            resolved = _resolve_import(file, target, lib_root, package)
            if resolved is None:
                continue
            if not resolved.exists():
                problems.append(
                    f"{file.relative_to(app)}: مسیر import وجود ندارد → {target}"
                )
    return problems


def check_packages(app: Path) -> list[str]:
    problems: list[str] = []
    pubspec = _read(app / "pubspec.yaml")
    if not pubspec:
        return [f"{app}/pubspec.yaml خوانده نشد"]
    declared = set(re.findall(r"^\s{2}([a-z_][a-z0-9_]*):", pubspec, re.M))
    declared.add(_package_name(app))  # importهای package:<خود پروژه> اعلان نمی‌خواهند
    used: dict[str, set[str]] = {}
    for file in _dart_files(app):
        for target in _IMPORT_RE.findall(_read(file)):
            match = _PACKAGE_RE.match(target)
            if match:
                package = match.group(1)
                if package in {"flutter", "flutter_test", "flutter_localizations"}:
                    continue
                used.setdefault(package, set()).add(str(file.relative_to(app)))
    for package, files in sorted(used.items()):
        if package not in declared:
            problems.append(
                f"pubspec.yaml: پکیج «{package}» اعلان نشده ولی import می‌شود (مثلاً {sorted(files)[0]})"
            )
    return problems


def check_assets(app: Path) -> list[str]:
    problems: list[str] = []
    pubspec = _read(app / "pubspec.yaml")
    for asset in _ASSET_RE.findall(pubspec):
        path = app / asset
        if not path.exists():
            problems.append(f"pubspec.yaml: asset وجود ندارد → {asset}")
    for font in re.findall(r"asset:\s+(assets/[^\s#]+\.ttf)", pubspec):
        if not (app / font).exists():
            problems.append(f"pubspec.yaml: فونت وجود ندارد → {font}")
    return problems


_CLASS_RE = re.compile(r"\bclass\s+([A-Za-z0-9_]+)")
_NEXT_CLASS_RE = re.compile(r"\nclass\s+[A-Za-z0-9_]+")
_THIS_PARAM_RE = re.compile(r"(?:required\s+)?this\.([A-Za-z_][A-Za-z0-9_]*)\s*[,)]")


def check_constructor_fields(app: Path) -> list[str]:
    """پارامتر `this.x` بدون فیلد `x` — خطای کامپایل، نه سلیقه.

    Dart اجازه نمی‌دهد سازنده `required this.remote` داشته باشد ولی فیلد `remote`
    تعریف نشده باشد. این خطا در بازبینی چشمی به‌راحتی رد می‌شود (کد «به‌نظر»
    درست است) و فقط کامپایلر/`flutter analyze` می‌گیردش.
    """
    problems: list[str] = []
    for file in _dart_files(app / "lib"):
        code = _strip_noise(_read(file))
        for match in _CLASS_RE.finditer(code):
            nxt = _NEXT_CLASS_RE.search(code[match.end():])
            end = match.end() + nxt.start() if nxt else len(code)
            body = code[match.start():end]
            for param in _THIS_PARAM_RE.finditer(body):
                field = param.group(1)
                if re.search(r"\b" + re.escape(field) + r"\b\s*(?:;|=)", body):
                    continue
                problems.append(
                    f"{file.relative_to(app)}: کلاس «{match.group(1)}» پارامتر "
                    f"«this.{field}» دارد ولی فیلدش تعریف نشده"
                )
    return problems


def check_unimported_symbols(app: Path) -> list[str]:
    """نمادی که در فایل استفاده شده و در پروژه تعریف شده، ولی import نشده."""
    problems: list[str] = []
    files = _dart_files(app)
    package = _package_name(app)
    declared_in: dict[str, set[Path]] = {}
    for file in files:
        for name in _declared_symbols(_read(file)):
            declared_in.setdefault(name, set()).add(file)

    for file in files:
        text = _read(file)
        code = _strip_noise(text)
        visible = set(_declared_symbols(text))
        for target in _IMPORT_RE.findall(text) + _EXPORT_RE.findall(text) + _PART_RE.findall(text):
            resolved = _resolve_import(file, target, app / "lib", package)
            if resolved is not None and resolved.exists():
                visible |= _declared_symbols(_read(resolved))
        # نام‌هایی که در همین فایل به‌صورت سازنده استفاده شده‌اند.
        used = set(re.findall(r"(?<![A-Za-z0-9_.])([A-Z][A-Za-z0-9_]*)\.?[A-Za-z0-9_]*\s*\(", code))
        used |= set(re.findall(r"(?<![A-Za-z0-9_.])([A-Z][A-Za-z0-9_]*)\.", code))
        for name in sorted(used):
            if name in visible or name in _DART_BUILTINS:
                continue
            owners = declared_in.get(name)
            if not owners:
                continue  # نماد SDK/پکیج — بدون SDK قابل داوری نیست
            if file in owners:
                continue
            problems.append(
                f"{file.relative_to(app)}: «{name}» در پروژه هست ولی در این فایل import نشده"
                f" (تعریف در {sorted(o.relative_to(app) for o in owners)[0]})"
            )
    return problems


def _server_routes(server: Path) -> set[str]:
    """مسیرهای کاملِ بک‌اند از روی AST: prefix روتر + مسیر دکوراتور.

    بدون اجرای سرور کار می‌کند، پس در هر محیطی (حتی بدون fastapi) قابل اجراست.
    """
    routes: set[str] = set()
    app_dir = server / "app"
    for file in sorted(app_dir.glob("*.py")):
        text = _read(file)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue

        # نام متغیر → prefix روتر (ex: router = APIRouter(prefix="/mentors"))
        prefixes: dict[str, str] = {}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Assign) or not isinstance(node.value, ast.Call):
                continue
            call = node.value
            if not (isinstance(call.func, ast.Name) and call.func.id == "APIRouter"):
                continue
            prefix = ""
            for keyword in call.keywords:
                if keyword.arg == "prefix" and isinstance(keyword.value, ast.Constant):
                    prefix = str(keyword.value.value)
            for target in node.targets:
                if isinstance(target, ast.Name):
                    prefixes[target.id] = prefix

        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for decorator in node.decorator_list:
                if not isinstance(decorator, ast.Call):
                    continue
                func = decorator.func
                if not isinstance(func, ast.Attribute) or not isinstance(func.value, ast.Name):
                    continue
                attribute = func.attr
                if attribute not in {"get", "post", "put", "patch", "delete"}:
                    continue
                if func.value.id not in prefixes or not decorator.args:
                    continue
                first = decorator.args[0]
                if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                    continue
                routes.add(f"{attribute.upper()} {prefixes[func.value.id]}{first.value}")
    return routes


def _normalise(path: str) -> str:
    path = path.split("?")[0]
    path = re.sub(r"\$\{[^}]*\}", "{}", path)
    path = re.sub(r"\{[^}]*\}", "{}", path)
    path = re.sub(r"\$[A-Za-z0-9_]+", "{}", path)
    return path.rstrip("/") or "/"


def _path_regex(path: str) -> re.Pattern[str]:
    """مسیر با پارامتر به الگو تبدیل می‌شود تا «{}» و «{venue_id}» یکی باشند."""
    parts = [re.escape(part) for part in path.split("{}")]
    return re.compile("^" + "[^/]+".join(parts) + "$")


def _engine_routes(server: Path) -> set[str]:
    """مسیرهای پکیج موتور (coach/posture) که روترشان از بیرون می‌آید."""
    routes: set[str] = set()
    engine = server / "posture_ai"
    if not engine.is_dir():
        return routes
    pattern = re.compile(r"@router\.(get|post|put|patch|delete)\(\s*[\"']([^\"']+)[\"']")
    for file in engine.rglob("*.py"):
        for method, path in pattern.findall(_read(file)):
            routes.add(f"{method.upper()} {path}")
    return routes


def check_api_paths(app: Path, server: Path) -> list[str]:
    problems: list[str] = []
    routes = _server_routes(server)
    if not routes:
        return [f"{server}: هیچ مسیری پیدا نشد؛ بک‌اند را بررسی کن"]
    routes |= _engine_routes(server)
    known_by_method: dict[str, set[str]] = {}
    for item in routes:
        method, _, path = item.partition(" ")
        known_by_method.setdefault(method.upper(), set()).add(_normalise(path))
    pattern = re.compile(r"['\"](GET|POST|PUT|PATCH|DELETE)['\"]\s*,\s*\n?\s*[f]?['\"](/[^'\"]*)['\"]")
    for file in _dart_files(app / "lib"):
        text = _read(file)
        for method, raw in pattern.findall(text):
            # مسیر ساخته‌شده با رشته‌سازی (`$path`, `${...}`) داوری ایستا ندارد؛
            # عمداً رد می‌شود تا گزارش ادعای الکی نکند.
            if "$" in raw:
                continue
            path = _normalise(raw)
            same_method = known_by_method.get(method, set())
            if path in same_method or any(_path_regex(path).match(item) for item in same_method):
                continue
            problems.append(
                f"{file.relative_to(app)}: مسیر «{method} {raw}» در بک‌اند تعریف نشده"
            )
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--app", required=True, help="ریشهٔ پروژهٔ Flutter (پوشهٔ pubspec.yaml)")
    parser.add_argument("--server", help="ریشهٔ بک‌اند (پوشهٔ app/ با روترها)")
    args = parser.parse_args(argv)

    app = Path(args.app).resolve()
    if not (app / "pubspec.yaml").is_file():
        print(f"pubspec.yaml در {app} پیدا نشد", file=sys.stderr)
        return 2

    results: list[tuple[str, list[str]]] = [
        ("import ها", check_imports(app)),
        ("پکیج‌های pubspec", check_packages(app)),
        ("asset ها", check_assets(app)),
        ("نمادهای import‌نشده", check_unimported_symbols(app)),
        ("فیلدهای سازنده", check_constructor_fields(app)),
    ]
    if args.server:
        results.append(("مسیرهای API", check_api_paths(app, Path(args.server).resolve())))

    total = 0
    for title, problems in results:
        print(f"— {title}: {'سبز' if not problems else f'{len(problems)} ایراد'}")
        for problem in problems:
            total += 1
            print(f"    • {problem}")
    print(("همه‌چیز سالم است." if total == 0 else f"جمع: {total} ایراد"))
    return EXIT_OK if total == 0 else EXIT_PROBLEMS


if __name__ == "__main__":
    raise SystemExit(main())
