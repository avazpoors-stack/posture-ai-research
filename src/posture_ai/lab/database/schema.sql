-- Posture AI lab database (SQLite).
-- Privacy rule: raw images are never stored. Only a SHA-256 identity, metrics,
-- landmarks and provenance are kept; the image itself stays on the operator's
-- machine (or is never written at all in the web app).

PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

-- v2 adds silhouette/stage columns to analysis_runs; v4 adds occlusion_json
-- (see migrations.migrate). The column records which landmarks were observed,
-- estimated or missing, and whether clothing occlusion was suspected.
CREATE TABLE IF NOT EXISTS analysis_runs (
    run_id          TEXT PRIMARY KEY,
    created_at      TEXT NOT NULL,
    lab_version     TEXT NOT NULL,
    status          TEXT NOT NULL,
    quality_status  TEXT NOT NULL,
    quality_json    TEXT NOT NULL,
    pose_backend    TEXT,
    pose_status     TEXT,
    vision_model    TEXT,
    vision_status   TEXT,
    image_sha256    TEXT NOT NULL,
    dataset_sample_id TEXT,
    notes           TEXT,
    occlusion_json  TEXT
);

CREATE TABLE IF NOT EXISTS image_metadata (
    run_id                   TEXT PRIMARY KEY REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    width                    INTEGER NOT NULL,
    height                   INTEGER NOT NULL,
    image_format             TEXT NOT NULL,
    sharpness                REAL,
    brightness                REAL,
    contrast                 REAL,
    exif_orientation_applied INTEGER NOT NULL DEFAULT 0,
    stored                   INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS pose_landmarks (
    run_id     TEXT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    name       TEXT NOT NULL,
    x          REAL NOT NULL,
    y          REAL NOT NULL,
    z          REAL,
    visibility REAL,
    presence   REAL,
    PRIMARY KEY (run_id, name)
);

CREATE TABLE IF NOT EXISTS measurements (
    run_id          TEXT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    measurement_id  TEXT NOT NULL,
    name_fa         TEXT NOT NULL,
    unit            TEXT NOT NULL,
    status          TEXT NOT NULL,
    value           REAL,
    reason          TEXT,
    registry_id     TEXT,
    registry_status TEXT,
    provenance      TEXT NOT NULL,
    PRIMARY KEY (run_id, measurement_id)
);

CREATE TABLE IF NOT EXISTS vision_observations (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id    TEXT NOT NULL REFERENCES analysis_runs(run_id) ON DELETE CASCADE,
    seq       INTEGER NOT NULL,
    kind      TEXT NOT NULL,          -- observation | rejected_claim | limit | not_visible
    source    TEXT NOT NULL,          -- vision_model | geometry_engine | protocol
    region    TEXT,
    text      TEXT NOT NULL,
    confidence TEXT
);

CREATE TABLE IF NOT EXISTS model_versions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    component  TEXT NOT NULL,
    name       TEXT NOT NULL,
    version    TEXT,
    run_id     TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dataset_samples (
    sample_id     TEXT PRIMARY KEY,
    source        TEXT NOT NULL,
    source_url    TEXT,
    license       TEXT,
    image_sha256  TEXT,
    split         TEXT,
    created_at    TEXT NOT NULL,
    notes         TEXT
);

CREATE TABLE IF NOT EXISTS test_results (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at   TEXT NOT NULL,
    test_name    TEXT NOT NULL,
    sample_id    TEXT,
    run_id       TEXT,
    expected_json TEXT,
    observed_json TEXT,
    passed       INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    event      TEXT NOT NULL,
    entity     TEXT,
    entity_id  TEXT,
    details    TEXT
);

-- v5 (multi-view, additive): a run may belong to one of three captures.
-- Rows written before v5 keep view = NULL and stay valid.
CREATE TABLE IF NOT EXISTS multiview_sessions (
    session_id    TEXT PRIMARY KEY,
    created_at    TEXT NOT NULL,
    lab_version   TEXT NOT NULL,
    summary_json  TEXT,
    coverage_json TEXT,
    dossier_id    TEXT   -- v7: which dossier this session fed (NULL until saved)
);

CREATE TABLE IF NOT EXISTS multiview_views (
    session_id      TEXT NOT NULL REFERENCES multiview_sessions(session_id) ON DELETE CASCADE,
    view            TEXT NOT NULL,
    state           TEXT NOT NULL,
    quality_status  TEXT,
    run_id          TEXT REFERENCES analysis_runs(run_id),
    messages_json   TEXT,
    PRIMARY KEY (session_id, view)
);

CREATE TABLE IF NOT EXISTS multiview_metrics (
    session_id        TEXT NOT NULL REFERENCES multiview_sessions(session_id) ON DELETE CASCADE,
    metric_id         TEXT NOT NULL,
    status            TEXT NOT NULL,
    value             REAL,
    unit              TEXT,
    source_views_json TEXT,
    reason            TEXT,
    confidence        TEXT,
    candidates_json   TEXT,
    why_fa            TEXT,
    PRIMARY KEY (session_id, metric_id)
);

CREATE INDEX IF NOT EXISTS idx_runs_created ON analysis_runs(created_at);
CREATE INDEX IF NOT EXISTS idx_vision_run ON vision_observations(run_id);
CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_events(created_at);

-- ---------------------------------------------------------------------------
-- v7 (one-path pipeline, additive): person -> dossier -> program.
-- A dossier stores its own canonical JSON and hash; a capture row keeps only the
-- image hash, never the image. Deleting a dossier cascades to its captures and
-- its programs.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS people (
    person_key TEXT PRIMARY KEY,
    name       TEXT,
    created_at TEXT NOT NULL,
    notes      TEXT
);

CREATE TABLE IF NOT EXISTS dossiers (
    dossier_id     TEXT PRIMARY KEY,
    person_key     TEXT REFERENCES people(person_key),
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    content_json   TEXT NOT NULL,
    content_sha256 TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS dossier_captures (
    dossier_id        TEXT NOT NULL REFERENCES dossiers(dossier_id) ON DELETE CASCADE,
    capture_id        TEXT NOT NULL,
    view              TEXT NOT NULL,
    view_source       TEXT,
    run_id            TEXT REFERENCES analysis_runs(run_id),
    state             TEXT,
    quality_status    TEXT,
    is_representative INTEGER NOT NULL DEFAULT 0,
    sha256            TEXT NOT NULL,
    PRIMARY KEY (dossier_id, capture_id)
);

CREATE TABLE IF NOT EXISTS program_runs (
    program_id    TEXT PRIMARY KEY,
    dossier_id    TEXT NOT NULL REFERENCES dossiers(dossier_id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL,
    seed          INTEGER NOT NULL,
    status        TEXT NOT NULL,
    inputs_sha256 TEXT NOT NULL,
    program_json  TEXT NOT NULL,
    narrative_json TEXT,
    llm_model     TEXT,
    goal          TEXT,
    strategy      TEXT,
    decision_id   TEXT,
    cycle_id      TEXT,
    week_index    INTEGER NOT NULL DEFAULT 1
);

CREATE INDEX IF NOT EXISTS idx_dossiers_person ON dossiers(person_key);
CREATE INDEX IF NOT EXISTS idx_dossier_captures_hash ON dossier_captures(sha256);
CREATE INDEX IF NOT EXISTS idx_program_runs_dossier ON program_runs(dossier_id);

-- ---------------------------------------------------------------------------
-- v8 (central coaching): one canonical profile per person and one decision row
-- per delivered program. The profile keeps identity and goal history; the
-- decision keeps the safety verdict, the validation report and the explanation
-- exactly as they were shown to the person.
-- ---------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS coach_profiles (
    person_key     TEXT PRIMARY KEY,
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    schema_version TEXT NOT NULL,
    profile_json   TEXT NOT NULL,
    fingerprint    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS session_feedback (
    feedback_id TEXT PRIMARY KEY,
    person_key  TEXT NOT NULL,
    program_id  TEXT,
    week_index  INTEGER NOT NULL DEFAULT 1,
    occurred_at TEXT NOT NULL,
    felt        TEXT NOT NULL,
    note_fa     TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_feedback_person
    ON session_feedback(person_key, created_at);

CREATE TABLE IF NOT EXISTS coach_decisions (
    decision_id         TEXT PRIMARY KEY,
    person_key          TEXT NOT NULL,
    dossier_id          TEXT,
    program_id          TEXT NOT NULL,
    goal                TEXT NOT NULL,
    strategy            TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    previous_program_id TEXT,
    version             TEXT NOT NULL,
    safety_json         TEXT NOT NULL,
    validation_json     TEXT NOT NULL,
    explanation_json    TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_coach_decisions_person ON coach_decisions(person_key);
CREATE INDEX IF NOT EXISTS idx_coach_decisions_program ON coach_decisions(program_id);
