# P0 Export, History, and Repository-Hygiene Review

**Research date:** 2026-08-06  
**Scope:** preserving research-label history during export and preventing accidental repository commits of image/annotation data.

## Findings

The FDA electronic source-data guidance describes the original record, metadata, corrections and audit trail as material to reconstructing data history; corrections should not obscure earlier entries. The project therefore exports annotation history as a snapshot rather than overwriting a "current label" file.

- FDA, *Electronic Source Data in Clinical Investigations*: https://www.fda.gov/media/87933/download

GDPR Article 9 gives additional protection to data concerning health. The project’s Git repository must not be used as a data store for participant images, annotation exports, databases, models, or logs. This hygiene control reduces accidental disclosure but does not itself establish a lawful processing basis or full GDPR compliance.

- GDPR Article 9 reference: https://gdprhub.eu/Article_9_GDPR

## P0 decisions

1. Annotation exports retain all events and record a SHA-256 of the source registry in a JSON manifest.
2. An explicit duplicate annotation ID is rejected before a new row is written.
3. Participant images, registry CSVs, database files, generated reports, logs and model artefacts are ignored by Git.
4. The P2 SQLite migration must import existing events without rewriting their IDs or timestamps and must produce a reconciliation report.
