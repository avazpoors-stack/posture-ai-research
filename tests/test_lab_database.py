import sqlite3

import pytest

from conftest import synthetic_photo
from posture_ai.lab.assessment_engine import analyze_image
from posture_ai.lab.database import LabRepository
from posture_ai.lab.database.migrations import SCHEMA_VERSION, migrate


@pytest.fixture
def repository(tmp_path):
    repo = LabRepository(tmp_path / "lab.sqlite")
    yield repo
    repo.close()


@pytest.fixture
def report(fixture_pose_backend):
    return analyze_image(synthetic_photo(), pose_backend=fixture_pose_backend, use_vision=False)


def test_schema_is_created_and_versioned(repository):
    assert repository.schema_version() == SCHEMA_VERSION
    tables = {
        row[0]
        for row in repository.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    }
    for expected in (
        "analysis_runs", "image_metadata", "pose_landmarks", "measurements",
        "vision_observations", "model_versions", "dataset_samples", "test_results", "audit_events",
    ):
        assert expected in tables


def test_migration_is_idempotent(tmp_path):
    path = tmp_path / "again.sqlite"
    for _ in range(3):
        connection = sqlite3.connect(path)
        assert migrate(connection) == SCHEMA_VERSION
        connection.close()


def test_save_and_reload_roundtrip(repository, report):
    run_id = repository.save_report(report)
    stored = repository.get_run(run_id)
    assert stored is not None
    assert stored.run.status == report.status.value
    assert stored.run.quality_status == report.quality.status.value
    assert stored.run.image_sha256 == report.image_meta["sha256"]
    assert len(stored.landmarks) == len(report.pose.landmarks.landmarks)
    assert stored.measurement("F01") is not None
    assert stored.measurement("F01").value == pytest.approx(
        next(item.value for item in report.measurements if item.measurement_id == "F01")
    )
    assert stored.image_metadata["width"] == 1200
    assert stored.image_metadata["stored"] == 0
    assert any(item.kind == "observation" for item in stored.observations)


def test_no_image_bytes_are_stored(repository, report):
    repository.save_report(report)
    tables = [
        row[0]
        for row in repository.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
    ]
    forbidden = {"image_bytes", "image_data", "image_blob", "raw_image", "photo"}
    for table in tables:
        for row in repository.connection.execute(f"PRAGMA table_info({table})"):
            column = row[1].lower()
            column_type = (row[2] or "").upper()
            assert column_type != "BLOB", f"{table}.{column} is a BLOB column"
            assert column not in forbidden, f"{table}.{column} would store image content"
    # Identity is a hash only, and it is the hash of the original bytes.
    row = repository.connection.execute("SELECT image_sha256 FROM analysis_runs").fetchone()
    assert len(row["image_sha256"]) == 64


def test_audit_event_written_on_save(repository, report):
    run_id = repository.save_report(report)
    rows = repository.connection.execute(
        "SELECT event, entity_id FROM audit_events WHERE entity_id = ?", (run_id,)
    ).fetchall()
    assert rows and rows[0]["event"] == "analysis_recorded"
    assert repository.count("audit_events") == 1


def test_model_versions_are_recorded(repository, report):
    repository.save_report(report)
    versions = repository.connection.execute(
        "SELECT component, name, version FROM model_versions"
    ).fetchall()
    components = {row["component"] for row in versions}
    assert {"quality_policy", "pose", "vision", "lab"} <= components
    assert repository.count("model_versions") >= 5


def test_find_run_by_image_sha_and_listing(repository, report):
    run_id = repository.save_report(report)
    assert repository.find_run_by_image_sha(report.image_meta["sha256"]) == run_id
    assert [item.run_id for item in repository.list_runs()] == [run_id]


def test_dataset_sample_and_test_result_records(repository):
    repository.record_dataset_sample(
        "selfmade:0001", "SelfMadeHumanPose", license="CC BY 4.0", image_sha256="abc", split="test"
    )
    repository.record_dataset_sample(
        "selfmade:0001", "SelfMadeHumanPose", license="CC BY 4.0", image_sha256="abc", split="test"
    )
    assert repository.count("dataset_samples") == 1

    repository.record_test_result("F01_reference", passed=True, expected={"F01": 5.0}, observed={"F01": 5.0})
    row = repository.connection.execute("SELECT passed, observed_json FROM test_results").fetchone()
    assert row["passed"] == 1
    assert "5.0" in row["observed_json"]


def test_rejected_claims_are_persisted(repository, fixture_pose_backend, ok_vision_transport):
    from posture_ai.lab.qwen_service import QwenVisionClient

    transport = ok_vision_transport
    transport.payload = {
        "image_description": "فرد ایستاده است.",
        "posture_observations": [{"region": "shoulder", "observation": "اختلاف ۷ درجه دیده می‌شود."}],
    }
    report = analyze_image(
        synthetic_photo(), pose_backend=fixture_pose_backend, vision_client=QwenVisionClient(transport=transport)
    )
    run_id = repository.save_report(report)
    stored = repository.get_run(run_id)
    assert any(item.kind == "rejected_claim" for item in stored.observations)
    assert any("numeric_claim_rejected" in item.text for item in stored.observations)
