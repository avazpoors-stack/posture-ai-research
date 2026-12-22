"""Private photo archive: consent, no originals on disk, resumable, honest manifest."""
from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import private_dataset as tool  # noqa: E402
from conftest import synthetic_photo  # noqa: E402

LANDMARKS = str(ROOT / "tests/fixtures/lab/landmarks_front_symmetric.json")


def segmenter(data: bytes):
    image = Image.open(io.BytesIO(data))
    mask = Image.new("L", image.size, 0)
    width, height = image.size
    ImageDraw.Draw(mask).rectangle([width * 0.35, height * 0.1, width * 0.65, height * 0.9], fill=255)
    return mask, "test", None


def make_zip(path: Path, names: list[str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for position, name in enumerate(names):
            archive.writestr(name, synthetic_photo() + bytes([position]))
    return path


def convert(archive: Path, out: Path, *extra: str) -> int:
    argv = ["convert", "--zip", str(archive), "--out", str(out), "--landmarks", LANDMARKS, *extra]
    return tool.main(argv, segmenter=segmenter)


@pytest.fixture
def dataset(tmp_path: Path) -> tuple[Path, Path]:
    names = [f"tahlil/person {who}/{shot}.jpg" for who in range(8) for shot in range(2)]
    archive, out = make_zip(tmp_path / "photos.zip", names), tmp_path / "out"
    assert tool.main(["inspect", "--zip", str(archive), "--out", str(out)]) == 0
    return archive, out


def test_convert_writes_only_black_and_white_and_no_original(dataset) -> None:
    archive, out = dataset
    assert convert(archive, out, "--consent-all") == 0
    pictures = [path for path in out.rglob("*") if path.suffix in tool.PHOTO_SUFFIXES]
    assert len(pictures) == 16
    for path in pictures:
        image = Image.open(path)
        assert path.parent.name == "silhouettes" and image.mode == "1" and max(image.size) == 1024
        assert image.getpixel((0, 0)) == 255 and image.getpixel((image.width // 2, image.height // 2)) == 0
    assert "person 0" not in (out / "samples.jsonl").read_text() + (out / "labels.csv").read_text()


def test_without_consent_nothing_is_converted(dataset) -> None:
    archive, out = dataset
    assert convert(archive, out) == 4
    assert not (out / "silhouettes").exists()
    path = out / "private/index.csv"
    rows = tool.read_csv(path)
    rows[0]["consent"] = "no"
    tool.write_csv(path, tool.INDEX_FIELDS, rows)
    assert convert(archive, out, "--consent-all") == 0
    assert "s0001" not in {item["sample_id"] for item in tool.read_samples(out)}


def test_interrupted_run_resumes_and_keeps_labels(dataset) -> None:
    archive, out = dataset
    convert(archive, out, "--consent-all")
    labels = tool.read_csv(out / "labels.csv")
    labels[0]["label"] = "balanced"
    tool.write_csv(out / "labels.csv", tool.LABEL_FIELDS, labels)
    whole = (out / "samples.jsonl").read_text()
    (out / "samples.jsonl").write_text(whole[:-40])
    convert(archive, out, "--consent-all")
    assert (out / "samples.jsonl").read_text() == whole
    assert tool.read_csv(out / "labels.csv")[0]["label"] == "balanced"


def test_manifest_uses_labelled_rows_and_needs_approval(dataset) -> None:
    archive, out = dataset
    convert(archive, out, "--consent-all")
    argv = ["manifest", "--out", str(out), "--labels", "balanced,shoulder_offset"]
    assert tool.main(argv) == 4
    labels = tool.read_csv(out / "labels.csv")
    for position, row in enumerate(labels[:-1]):
        row["label"] = "balanced" if position % 4 < 2 else "shoulder_offset"
    tool.write_csv(out / "labels.csv", tool.LABEL_FIELDS, labels)
    assert tool.main(argv) == 0
    manifest = json.loads((out / "manifest.json").read_text())
    assert sum(len(item["samples"]) for item in manifest["subjects"]) == 15
    assert not tool.audit(manifest).trainable
    assert tool.main([*argv, "--approve"]) == 0
    assert tool.audit(json.loads((out / "manifest.json").read_text())).trainable


def test_other_views_do_not_feed_front_features(dataset, monkeypatch) -> None:
    archive, out = dataset
    monkeypatch.setattr(tool, "assign_view", lambda _points: type("V", (), {"view": "back"}))
    convert(archive, out, "--consent-all")
    assert all(item["features"] == {} and item["silhouette"] for item in tool.read_samples(out))


def test_mixed_photos_are_grouped_by_clicks_then_split(tmp_path: Path, capsys, monkeypatch) -> None:
    """Both cells of the grouping notebook, run for real with the buttons clicked."""
    pytest.importorskip("ipywidgets")
    for name in ("google", "google.colab"):
        monkeypatch.setitem(sys.modules, name, MagicMock())
    names = [f"گروه/IMG_{number}.jpg" for number in range(7)]
    whole = make_zip(tmp_path / "photos.zip", [*names, "گروه/clip.mp4"])
    cells = json.loads((ROOT / "notebooks/colab_split_zip.ipynb").read_text(encoding="utf-8"))["cells"]
    first, second = ("".join(cell["source"]) for cell in cells[1:])
    first = first.replace("!pip", "# pip").replace("/content/drive/MyDrive/tahlil.zip", str(whole))
    first = first.replace("/content/drive/MyDrive/tahlil-parts", str(tmp_path / "parts"))
    second = second.replace("90 * 1000 * 1000", str(len(synthetic_photo()) * 3 + 5000))
    state: dict = {}
    exec(compile(first, "group", "exec"), state)

    def click(text: str) -> None:
        def walk(widget):
            yield widget
            for child in getattr(widget, "children", ()):
                yield from walk(child)

        next(item for item in walk(state["screen"]) if getattr(item, "description", "") == text).click()

    for text in ("نفر جدید", "نفر جدید", "همین نفر: 2", "↩ برگشت", "همین نفر: 1", "کنار بگذار"):
        click(text)
    with pytest.raises(AssertionError):
        exec(compile(second, "split", "exec"), state)
    exec(compile(first, "group", "exec"), state)  # a disconnect: the clicks are remembered
    for text in ("همین نفر: 2", "نفر جدید", "همین نفر: 3"):
        click(text)
    exec(compile(second, "split", "exec"), state)
    assert "نفر: 3 · عکس: 6" in capsys.readouterr().out

    parts = [str(path) for path in sorted((tmp_path / "parts").glob("*.zip"))]
    assert len(parts) >= 2
    with zipfile.ZipFile(whole) as source, tool.PhotoArchive(parts) as split:
        expected = {"p001/001": 0, "p001/002": 2, "p002/001": 1, "p002/002": 4, "p003/001": 5, "p003/002": 6}
        assert {info.filename for info in split.infolist()} == {f"photos/{key}.jpg" for key in expected}
        for key, number in expected.items():
            assert split.read(f"photos/{key}.jpg") == source.read(names[number])
    assert tool.main(["inspect", "--zip", *parts, "--out", str(tmp_path / "out")]) == 0
    assert {row["person"] for row in tool.read_csv(tmp_path / "out/private/index.csv")} == {"p001", "p002", "p003"}


def test_folders_that_are_not_people_are_not_guessed() -> None:
    assert tool.person_codes(["all/a.jpg", "all/b.jpg"]) == {}
    assert tool.person_codes(["x/front/a.jpg", "x/back/b.jpg"]) == {}
    assert tool.person_codes(["x/ali/a.jpg", "x/sara/b.jpg"]) == {"x/ali/a.jpg": "p001", "x/sara/b.jpg": "p002"}


def test_output_inside_the_repository_and_bad_archives_are_refused(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        tool.main(["manifest", "--out", str(ROOT / "x"), "--labels", "a,b"])
    assert error.value.code == 3
    (tmp_path / "bad.zip").write_bytes(b"no")
    assert tool.main(["inspect", "--zip", str(tmp_path / "bad.zip"), "--out", str(tmp_path / "o")]) == 2
