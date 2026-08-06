# P0 Audit-Event Design Review

**Research date:** 2026-08-06  
**Scope:** prototype-level traceability of sample registration and expert annotations.

## Review finding

FDA source-data guidance describes an audit trail as preserving who entered/transmitted a record, when it occurred, and what changed; earlier entries must not be obscured. The NIAID electronic-systems guide likewise calls for time-stamped records of the actor, change, and, where relevant, reason.

- FDA, *Electronic Source Data in Clinical Investigations*: https://www.fda.gov/media/87933/download
- NIAID, *Requirements for using Electronic Information Systems in Clinical Research*: https://www.niaid.nih.gov/sites/default/files/electronic-info-systems-clinical-research.pdf

## P0 scope decision

The prototype will emit append-only CSV audit events for sample registration and annotation creation. Each event has an ID, UTC timestamp, actor identifier where available, entity type/ID, event type, and JSON details. The audit CSV is not claimed to be tamper-proof or sufficient for regulated use. P2/P6 must introduce database transaction controls, access control, encrypted storage, retention and a formal security/risk assessment.

## Failure behaviour

A missing or malformed CSV header is treated as registry corruption, not as an empty registry. This prevents silently appending incompatible records after manual editing or an interrupted migration.
