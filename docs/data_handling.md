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
