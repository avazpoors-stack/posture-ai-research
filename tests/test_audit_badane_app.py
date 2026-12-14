"""بازرسی یکپارچگی اپ هم خودش باید تست داشته باشد، وگرنه مُهر بی‌خطر است.

اینجا یک پروژهٔ کوچک Flutter در پوشهٔ موقت ساخته می‌شود، هر ایراد عمداً
کاشته می‌شود و انتظار داریم ابزار بگیردشان.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "tools" / "audit_badane_app.py"


def _load():
    spec = importlib.util.spec_from_file_location("_audit", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _project(tmp_path: Path) -> Path:
    app = tmp_path / "app"
    _write(
        app / "pubspec.yaml",
        "name: badane\n"
        "dependencies:\n"
        "  flutter:\n"
        "    sdk: flutter\n"
        "flutter:\n"
        "  assets:\n"
        "    - assets/content/\n",
    )
    (app / "assets" / "content").mkdir(parents=True)
    _write(
        app / "lib" / "core" / "models.dart",
        "class Widget0 {\n  const Widget0();\n}\n",
    )
    _write(
        app / "lib" / "main.dart",
        "import 'core/models.dart';\n\n"
        "void main() {\n  const Widget0();\n}\n",
    )
    return app


def test_clean_project_is_green(tmp_path):
    module = _load()
    app = _project(tmp_path)
    assert module.check_imports(app) == []
    assert module.check_packages(app) == []
    assert module.check_assets(app) == []
    assert module.check_unimported_symbols(app) == []


def test_broken_import_is_reported(tmp_path):
    module = _load()
    app = _project(tmp_path)
    _write(app / "lib" / "broken.dart", "import 'core/does_not_exist.dart';\n")
    problems = module.check_imports(app)
    assert len(problems) == 1 and "does_not_exist" in problems[0]


def test_symbol_used_without_import_is_reported(tmp_path):
    """همان دسته خطایی که کامپایلر Dart می‌گیرد و بازرسی دستی از دستش می‌دهد."""
    module = _load()
    app = _project(tmp_path)
    _write(
        app / "lib" / "other.dart",
        "import 'main.dart';\n\nvoid build() {\n  const Widget0();\n}\n",
    )
    problems = module.check_unimported_symbols(app)
    assert any("Widget0" in problem for problem in problems)


def test_comment_and_string_mentions_are_not_false_positives(tmp_path):
    module = _load()
    app = _project(tmp_path)
    _write(
        app / "lib" / "doc_only.dart",
        "/// از `Widget0.method` استفاده می‌کند.\n"
        "const label = 'Widget0 در متن';\n",
    )
    assert module.check_unimported_symbols(app) == []


def test_undeclared_package_is_reported(tmp_path):
    module = _load()
    app = _project(tmp_path)
    _write(app / "lib" / "uses_http.dart", "import 'package:http/http.dart';\n")
    problems = module.check_packages(app)
    assert len(problems) == 1 and "http" in problems[0]


def test_self_package_import_is_not_reported(tmp_path):
    module = _load()
    app = _project(tmp_path)
    _write(app / "test" / "a_test.dart", "import 'package:badane/main.dart';\n")
    assert module.check_packages(app) == []


def test_missing_asset_is_reported(tmp_path):
    module = _load()
    app = _project(tmp_path)
    _write(app / "pubspec.yaml", (app / "pubspec.yaml").read_text(encoding="utf-8") + "    - assets/missing/\n")
    problems = module.check_assets(app)
    assert len(problems) == 1 and "assets/missing" in problems[0]


def test_server_routes_include_the_router_prefix(tmp_path):
    module = _load()
    server = tmp_path / "server" / "app"
    _write(
        server / "mentors.py",
        "from fastapi import APIRouter\n"
        "router = APIRouter(prefix='/mentors')\n\n"
        "@router.get('/me/profile')\n"
        "def profile():\n    return {}\n",
    )
    _write(server / "trainee_shares.py", "from fastapi import APIRouter\nrouter = APIRouter()\n\n@router.get('/mentor/trainees')\ndef trainees():\n    return []\n")
    routes = module._server_routes(tmp_path / "server")
    assert "GET /mentors/me/profile" in routes
    assert "GET /mentor/trainees" in routes


def test_unknown_api_path_is_reported_but_dynamic_paths_are_skipped(tmp_path):
    module = _load()
    app = _project(tmp_path)
    server = tmp_path / "server" / "app"
    _write(
        server / "mentors.py",
        "from fastapi import APIRouter\n"
        "router = APIRouter(prefix='/mentors')\n\n"
        "@router.get('/me/profile')\n"
        "def profile():\n    return {}\n",
    )
    _write(
        app / "lib" / "svc.dart",
        "Future<void> a() async {\n"
        "  await api.request('GET', '/mentors/me/profile');\n"
        "  await api.request('POST', '/mentors/me/nope');\n"
        "  await api.request('GET', '/mentors/$id/dynamic');\n"
        "}\n",
    )
    problems = module.check_api_paths(app, tmp_path / "server")
    assert len(problems) == 1
    assert "/mentors/me/nope" in problems[0]


def test_constructor_param_without_a_field_is_reported(tmp_path):
    """خطای واقعیِ کامپایل: `required this.remote` بدون `final RemoteApi remote;`.

    این ایراد در بازبینی چشمی رد می‌شود و فقط کامپایلر می‌گیردش؛ همین ابزار در
    همین دور پیدایش کرد و باید همیشه پیدایش کند.
    """
    module = _load()
    app = _project(tmp_path)
    _write(
        app / "lib" / "services.dart",
        "class Services {\n"
        "  Services({required this.remote, required this.models});\n\n"
        "  final Object models;\n"
        "}\n",
    )
    problems = module.check_constructor_fields(app)
    assert len(problems) == 1
    assert "remote" in problems[0] and "Services" in problems[0]


def test_constructor_params_with_fields_are_green(tmp_path):
    module = _load()
    app = _project(tmp_path)
    _write(
        app / "lib" / "services.dart",
        "class Services {\n"
        "  Services({required this.remote, this.models = 1});\n\n"
        "  final Object remote;\n"
        "  final Object models;\n"
        "}\n",
    )
    assert module.check_constructor_fields(app) == []
