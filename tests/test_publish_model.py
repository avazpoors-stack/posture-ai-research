"""انتشار مدل روی گوشی باید یک دستور باشد — و همین دستور هم تست دارد.

اگر این ابزار خراب شود، کاربر فایل `.task` را می‌گذارد و اپ همچنان دکمهٔ دانلود
غیرفعال نشان می‌دهد؛ پس رفتارش اینجا قفل می‌شود.
"""
from __future__ import annotations

import json
import zipfile
from pathlib import Path

import importlib.util

TOOL = Path(__file__).resolve().parents[1] / "tools" / "publish_model.py"


def _load():
    spec = importlib.util.spec_from_file_location("_publish", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _good_task(path: Path) -> Path:
    """بستهٔ حداقلی با همان ورودی‌هایی که MediaPipe لازم دارد."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("TF_LITE_PREFILL_DECODE", b"\x00" * 32)
        archive.writestr("TOKENIZER_MODEL", b"tokenizer")
        archive.writestr("METADATA", b"{}")
    return path


def test_publishing_a_valid_task_makes_it_downloadable(tmp_path):
    module = _load()
    task = _good_task(tmp_path / "src" / "narrator.task")
    models_dir = tmp_path / "models"

    assert module.main(["--models-dir", str(models_dir), "--file", str(task),
                        "--name-fa", "مدل روایت", "--license", "Apache-2.0"]) == 0

    entries = json.loads((models_dir / "manifest.json").read_text(encoding="utf-8"))
    assert len(entries) == 1
    entry = entries[0]
    assert entry["id"] == "narrator"
    assert entry["name_fa"] == "مدل روایت"
    assert entry["license"] == "Apache-2.0"
    assert entry["kind"] == "llm"
    # فایل باید کنار manifest باشد، وگرنه سرور «در دسترس نیست» می‌گوید.
    assert (models_dir / entry["file"]).is_file()


def test_a_non_zip_file_is_refused_without_force(tmp_path):
    module = _load()
    bad = tmp_path / "broken.task"
    bad.write_bytes(b"not a zip at all")
    models_dir = tmp_path / "models"

    assert module.main(["--models-dir", str(models_dir), "--file", str(bad)]) == 1
    assert not (models_dir / "manifest.json").exists()


def test_a_non_task_extension_is_refused(tmp_path):
    module = _load()
    gguf = _good_task(tmp_path / "model.gguf")
    models_dir = tmp_path / "models"

    assert module.main(["--models-dir", str(models_dir), "--file", str(gguf)]) == 1


def test_republishing_the_same_id_replaces_instead_of_duplicating(tmp_path):
    module = _load()
    task = _good_task(tmp_path / "src" / "narrator.task")
    models_dir = tmp_path / "models"
    module.main(["--models-dir", str(models_dir), "--file", str(task), "--name-fa", "اول"])
    module.main(["--models-dir", str(models_dir), "--file", str(task),
                 "--id", "narrator", "--name-fa", "دوم"])

    entries = json.loads((models_dir / "manifest.json").read_text(encoding="utf-8"))
    assert len(entries) == 1 and entries[0]["name_fa"] == "دوم"


def test_list_reports_whether_the_file_is_actually_on_the_server(tmp_path):
    module = _load()
    task = _good_task(tmp_path / "src" / "narrator.task")
    models_dir = tmp_path / "models"
    module.main(["--models-dir", str(models_dir), "--file", str(task)])
    (models_dir / "narrator.task").unlink()

    assert module.show(models_dir) == 0
    assert module.remove(models_dir, "narrator") == 0
    assert json.loads((models_dir / "manifest.json").read_text(encoding="utf-8")) == []
