from pathlib import Path
import importlib.util


def load_initializer():
    path = Path("tools/init_pilot_workspace.py")
    spec = importlib.util.spec_from_file_location("pilot_initializer", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module.initialize


def test_initializer_creates_empty_local_workspace(tmp_path: Path):
    initialize = load_initializer()
    metadata, outputs = initialize(tmp_path / "pilot_workspace")
    assert metadata.is_dir()
    assert outputs.is_dir()
    text = (metadata.parent / "README.md").read_text(encoding="utf-8")
    assert "intentionally local" in text
