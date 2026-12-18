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
    coverage_json TEXT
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
