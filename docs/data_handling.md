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

## Retention and erasure in the lab database (v10)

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

Retention: there is no automatic expiry. The prototype keeps rows until the
person (or the operator acting for them) deletes them, because a coaching
history that silently forgets a red flag would be a safety regression. P6 owns
real retention policy, roles and encryption.

Backups: SQLite in WAL mode writes `-wal` and `-shm` side files next to the
database. Copying only the `.sqlite` file while a writer is active can lose the
last transactions — copy all three, or run `VACUUM INTO '<target>'` for a
consistent snapshot. The WAL side files are ignored by `.gitignore` with the
rest of `data/`.
