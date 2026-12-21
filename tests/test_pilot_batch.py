"""The pilot batch: consent gate, per-person folders, and one rows file for the stats."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))

import pilot_batch  # noqa: E402
import run_pipeline  # noqa: E402
from conftest import synthetic_photo  # noqa: E402
from evaluate_repeatability import read_rows  # noqa: E402

LANDMARKS = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"


def _photo(seed: int) -> bytes:
    """A distinct synthetic photo per call (identical bytes are deduplicated)."""
    return synthetic_photo() + bytes([(seed % 200) + 1]) * (seed % 7 + 1)


def _person(root: Path, key: str, sessions: int = 2, photos: int = 2, *, consent: bool | None = True) -> None:
    for session in range(1, sessions + 1):
        folder = root / "raw" / key / f"s{session}"
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(photos):
            (folder / f"r{index + 1}.jpg").write_bytes(_photo(session * 100 + index + len(key)))
    meta = {"person_key": key, "age_band": "adult_18_39"}
    if consent is not None:
        meta["consent"] = consent
    (root / "meta").mkdir(parents=True, exist_ok=True)
    (root / "meta" / f"{key}.json").write_text(json.dumps(meta), encoding="utf-8")


def _run(root: Path, *extra: str) -> int:
    return pilot_batch.main(["--root", str(root), "--landmarks", str(LANDMARKS), *extra])


@pytest.fixture
def root(tmp_path: Path) -> Path:
    return tmp_path / "pilot"


def test_two_people_two_sessions_produce_rows_and_outputs(root: Path) -> None:
    _person(root, "p01")
    _person(root, "p02")
    assert _run(root, "--no-save") == 0

    rows = [json.loads(line) for line in (root / "derived" / "rows.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows, "the batch must produce scored rows"
    assert {row["session"] for row in rows} == {"p01_s1", "p01_s2", "p02_s1", "p02_s2"}
    assert {row["repeat"] for row in rows} == {1, 2}
    assert all(isinstance(row["value"], (int, float)) for row in rows)
    # 4 photos x 5 metrics per person
    assert len(rows) == 2 * 4 * len({row["metric"] for row in rows})

    points = [json.loads(line) for line in (root / "derived" / "landmarks.jsonl").read_text(encoding="utf-8").splitlines()]
    assert len(points) == 8, "one line per accepted photo"
    assert all(len(item["points"]) >= 15 for item in points)
    assert {item["session"] for item in points} == {"p01_s1", "p01_s2", "p02_s1", "p02_s2"}

    summary = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    assert summary["skipped"] == 0
    assert {item["person_key"] for item in summary["people"]} == {"p01", "p02"}
    assert all(item["status"] == "ok" for item in summary["people"])
    assert all(item["sessions"] == 2 for item in summary["people"])

    out = root / "out" / "p01"
    for name in ("program.md", "program.html", "measurements.jsonl", "pipeline.log"):
        assert (out / name).is_file(), name


def test_rows_feed_the_repeatability_tool(root: Path) -> None:
    _person(root, "p01", sessions=2)
    assert _run(root, "--no-save") == 0
    rows = read_rows(root / "derived" / "rows.jsonl")
    assert rows
    assert {session for session, _metric, _repeat, _value in rows} == {"p01_s1", "p01_s2"}
    assert all(isinstance(value, float) for *_rest, value in rows)


def test_person_without_consent_is_refused_and_nothing_is_built(root: Path) -> None:
    _person(root, "p01", consent=False)
    assert _run(root, "--no-save") == 4
    skipped = [json.loads(line) for line in (root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()]
    assert skipped[0]["person_key"] == "p01"
    assert skipped[0]["status"] == "no_consent"
    assert not (root / "out" / "p01").exists()
    assert (root / "derived" / "rows.jsonl").read_text(encoding="utf-8") == ""


def test_missing_consent_key_is_not_consent(root: Path) -> None:
    _person(root, "p01", consent=None)
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "no_consent"


def test_missing_metadata_is_refused(root: Path) -> None:
    _person(root, "p01")
    (root / "meta" / "p01.json").unlink()
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "meta_missing"


def test_broken_metadata_is_refused(root: Path) -> None:
    _person(root, "p01")
    (root / "meta" / "p01.json").write_text("{not json", encoding="utf-8")
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "meta_invalid_json"


def test_metadata_must_be_an_object(root: Path) -> None:
    _person(root, "p01")
    (root / "meta" / "p01.json").write_text("[1, 2]", encoding="utf-8")
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "meta_not_object"


def test_person_key_must_match_the_folder(root: Path) -> None:
    _person(root, "p01")
    meta = json.loads((root / "meta" / "p01.json").read_text(encoding="utf-8"))
    meta["person_key"] = "p02"
    (root / "meta" / "p01.json").write_text(json.dumps(meta), encoding="utf-8")
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "person_key_mismatch"


def test_bad_person_key_is_refused(root: Path) -> None:
    _person(root, "p01")
    meta = json.loads((root / "meta" / "p01.json").read_text(encoding="utf-8"))
    meta["person_key"] = "P01"
    (root / "meta" / "p01.json").write_text(json.dumps(meta), encoding="utf-8")
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "bad_person_key"


def test_person_without_photos_is_refused(root: Path) -> None:
    (root / "raw" / "p01" / "s1").mkdir(parents=True)
    (root / "meta").mkdir(parents=True)
    (root / "meta" / "p01.json").write_text(
        json.dumps({"person_key": "p01", "consent": True}), encoding="utf-8"
    )
    assert _run(root, "--no-save") == 4
    skipped = json.loads((root / "skipped.jsonl").read_text(encoding="utf-8").splitlines()[0])
    assert skipped["status"] == "no_photos"


def test_single_photo_session_is_flagged_but_still_processed(root: Path) -> None:
    _person(root, "p01", sessions=1, photos=1)
    assert _run(root, "--no-save") == 0
    summary = json.loads((root / "summary.json").read_text(encoding="utf-8"))
    person = summary["people"][0]
    assert person["single_photo_sessions"] == ["s1"]
    assert person["status"] == "ok"


def test_dry_run_writes_nothing(root: Path) -> None:
    _person(root, "p01")
    assert _run(root, "--dry-run") == 0
    assert not (root / "out").exists()
    assert not (root / "derived").exists()


def test_root_inside_the_repository_is_refused() -> None:
    with pytest.raises(SystemExit) as excinfo:
        pilot_batch.guard_root(ROOT / "data" / "pilot")
    assert excinfo.value.code == 3


def test_root_without_raw_is_a_layout_error(root: Path) -> None:
    root.mkdir(parents=True)
    assert _run(root) == 2


def test_measurements_without_a_known_photo_are_ignored(tmp_path: Path) -> None:
    source = tmp_path / "measurements.jsonl"
    lines = [
        {"photo": "/nowhere/r1.jpg", "metric": "F01", "status": "valid", "value": 1.0},
        {"photo": "/tmp/r1.jpg", "metric": "F01", "status": "not_assessable", "value": None},
        {"photo": "/tmp/r1.jpg", "metric": "F02", "status": "valid", "value": 2.0},
        {"photo": "/tmp/r1.jpg", "metric": "F03", "status": "valid", "value": None},
    ]
    source.write_text("\n".join(json.dumps(line) for line in lines) + "\n", encoding="utf-8")
    rows, missing = pilot_batch._rows_from_measurements(source, "p01", {"/tmp/r1.jpg": ("s1", 1)})
    assert [row["metric"] for row in rows] == ["F02"]
    assert [row["metric"] for row in missing] == ["F01", "F03"]


def test_run_pipeline_writes_measurement_rows(tmp_path: Path) -> None:
    photo = tmp_path / "front.jpg"
    photo.write_bytes(_photo(3))
    target = tmp_path / "rows.jsonl"
    code = run_pipeline.main(
        [
            str(photo),
            "--person-key",
            "p_cli",
            "--landmarks",
            str(LANDMARKS),
            "--no-vision",
            "--measurements",
            str(target),
        ]
    )
    assert code == 0
    rows = [json.loads(line) for line in target.read_text(encoding="utf-8").splitlines()]
    assert rows
    assert rows[0]["photo"] == str(photo)
    assert rows[0]["schema"] == run_pipeline.MEASUREMENT_LOG_SCHEMA
    assert {row["metric"] for row in rows} <= {"F01", "F02", "F03", "L01", "L02"}
    assert all(row["status"] in {"valid", "not_assessable"} for row in rows)
