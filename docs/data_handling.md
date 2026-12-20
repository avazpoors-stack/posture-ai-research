# Research Data Handling — P0

## Never commit to Git
- participant images or overlays;
- registry CSV files and annotation exports;
- SQLite databases;
- generated reports/logs;
- trained/pretrained model files;
- credentials, API tokens or private keys.

`.gitignore` enforces the main project paths. Before every commit, inspect staged files with:

```bash
git status
git diff --cached --name-only
```

## Current prototype storage
- `data/registry/samples.csv`: image hash identity and source filename.
- `data/registry/expert_annotations.csv`: append-only research annotations.
- `data/registry/audit_events.csv`: append-only prototype event trail.

These CSV files are transitional P0 artifacts. They are not encrypted, access-controlled, or appropriate for production clinical deployment. P2 moves the same contracts to SQLite; P6 addresses security, retention, roles and privacy controls.

## Exports
Annotation exports are snapshots, not replacements for the source registry. Each snapshot includes a manifest with the source registry SHA-256, record count and export timestamp.

## Retention and erasure in the lab database (v11)

The lab SQLite file is a local prototype store, not an archive. It holds one row
per person (`people`), their dossiers (`dossiers`, `dossier_captures`), the
delivered programs (`program_runs`), the coaching decisions (`coach_decisions`),
the canonical coach profile (`coach_profiles`) and the person's own session
reports (`session_feedback`). Images are never written to the database; the
capture set lives in memory and only the measurements and the dossier are saved.

Two explicit operations exist, both reachable from the UI and the API:

| Operation | Endpoint | Removes | Keeps |
|---|---|---|---|
| Delete one dossier | `DELETE /api/dossier/{dossier_id}` | that dossier, its program weeks, and the decisions of those programs; goal records whose program is gone are pruned | every other dossier, every other goal, the shared profile |
| Delete one person | `DELETE /api/coach/{person_key}` | all dossiers, all program weeks, all decisions, all feedback, the profile row and the `people` row | one audit row that records *that* an erasure happened |

The audit row never stores the identifier: it keeps only
`sha256:<16 hex>` of the person key plus the counts that were removed. That is a
deliberate trade-off — the operation must be auditable, the subject must not be
re-identifiable from the audit trail.

What erasure does **not** do: it does not touch files written outside the
database by `tools/run_pipeline.py --save`/`--out` (dossier.json, program.md,
cycle.md, …). Those are the operator's copies and must be deleted by the
operator. `git status` stays the final check before any commit (see the top of
this document).

Retention: the default is still "keep until erased" — a coaching history that
silently forgets a red flag would be a safety regression — but the operator can
now run an explicit, logged window:

```bash
# forget finished sessions older than 90 days; people, dossiers, programs and
# feedback stay (they are the person's own record, removed by erasure, not a clock)
PYTHONPATH=src .venv/bin/python tools/lab_admin.py purge --db data/lab/posture_lab.sqlite --days 90
# or: make purge DB=data/lab/posture_lab.sqlite DAYS=90
```

What `purge` removes: `analysis_runs` (their landmarks, measurements and
observations cascade), `multiview_sessions` (with views and metrics),
`dataset_samples` and `test_results` older than the window. It writes one audit
row with the counts. Nothing about a *person* is deleted by time.

Erasure from the command line, for an operator who is not using the UI:

```bash
PYTHONPATH=src .venv/bin/python tools/lab_admin.py delete-person --db <file> --person <key>
```

Backups: use the built-in snapshot rather than a file copy. It goes through
SQLite's own backup API, so an active writer cannot produce a half-written copy:

```bash
PYTHONPATH=src .venv/bin/python tools/lab_admin.py backup --db <file> --out backups/lab-2026-12-01.sqlite
# or: make backup DB=<file> OUT=backups/lab.sqlite
```

A raw `cp` of the `.sqlite` file while a writer is active can miss the last
transactions because WAL keeps them in `-wal`; the backup command does not have
that problem. The WAL side files are ignored by `.gitignore` with the rest of
`data/`.

## Rate-limit table (schema v11)

`rate_limit_events(bucket, window_start, hits)` holds the request budget so that a
restart cannot refill it. The bucket is `rl_` + `sha256(salt + caller)` truncated;
the table therefore cannot be read back as an address or a person. Rows are meant
to age out with `purge` (they are not personal data, but they are also not
useful for long). An old database (v8/v10) upgrades additively: one empty table,
no row touched — the migration test builds a v8 file and asserts that.

## What the logs may contain

Every HTTP response writes one JSON line through `lab/structured_log.py`:
`event`, `route`, `method`, `status` and a hashed `person_ref`. The allowed key
set is enforced in code — a caller cannot add `name`, `note_fa` or `person_key`
to a line, because keys outside the allow-list are dropped and identifiers are
replaced by `ref_<12 hex>` before the line is written. Log lines are not a
record of who used the lab.

## Network exposure

Loopback is unchanged: no token, no setup. Binding to any other address requires
`POSTURE_AI_LAB_TOKEN` (checked with `hmac.compare_digest`); without it the server
refuses to start, unless the operator explicitly sets
`POSTURE_AI_LAB_ALLOW_NO_AUTH=1`, which opens the API and says so at start-up.
`/api/health` stays open either way so a monitor can tell a live server from a
refusing one. `make run` (local demo on a network address) sets the opt-in
explicitly in the recipe; `make serve TOKEN=<secret>` is the guarded path.
