# P0 Annotation-Integrity Design Review

**Research date:** 2026-08-06  
**Scope:** durable research annotations before the P2 SQLite migration.

## Evidence and design implications

FDA electronic-source-data guidance describes an audit trail in terms of who entered data, when, and what changed; modifications must not obscure prior entries. The same principles are appropriate safeguards for this research prototype, although this tool is not represented as a regulated clinical-investigation system.

- FDA, *Electronic Source Data in Clinical Investigations*: https://www.fda.gov/media/87933/download

A clinical-research electronic-systems guide similarly describes time-stamped trails that preserve initial and changed values, the actor, and—where relevant—the reason. It also calls out the importance of preserving computational methods during system migration.

- NIAID, *Requirements for using Electronic Information Systems in Clinical Research*: https://www.niaid.nih.gov/sites/default/files/electronic-info-systems-clinical-research.pdf

## P0 decisions

1. Original image identity is the SHA-256 of its bytes. A registry stores the hash only once; duplicate registration returns the existing sample record.
2. An expert label is an append-only event. A later annotation is a new record, not an overwrite.
3. Each event carries an actor, UTC timestamp, label-schema version, assessment type, and optional rationale.
4. Labels are validated against the current research label vocabulary. Invalid or empty actor/sample/type values are rejected.
5. The P0 CSV implementation is a transitional repository. P2 will move the same contracts to SQLite with transaction, foreign-key and audit-event controls.

## Out of scope

Cryptographic chained audit logs, role-based access control, encryption at rest, retention policy, and database-level immutability are deferred to P2/P6. This is deliberate: P0 prevents accidental overwrite in the prototype; it does not claim regulated-record compliance.
