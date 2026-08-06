# GitHub Workflow

## Branches
- `main`: reviewed, passing P0/P1/P2 gate work only.
- `phase/p0-integrity`: P0 implementation work.
- Later: one branch per scoped issue, e.g. `phase/p1-capture-protocol`.

## Pull-request checks
1. `pytest -q`
2. No user-facing diagnostic terminology except in historical audit/disclaimer documentation.
3. No image, health record, annotation export, database, model artifact, or credential committed.
4. New enabled feature must include a registry record and tests.

## Suggested GitHub Project items
- P0.1 Intended-use and terminology policy
- P0.2 Stable sample identity and append-only annotation store
- P0.3 Missing-data and view guards
- P0.4 P0 regression tests and gate review
- P1.1 Capture protocol research and draft
- P1.2 Feature registry review

## Labels
`phase:P0`, `phase:P1`, `research-required`, `safety`, `privacy`, `data-integrity`, `blocked`, `needs-clinician-review`
