# Roadmap and Stage Gates

## P0 — Safety, terminology, and data integrity (weeks 1–2)
**Research before implementation:** complete and recorded in `docs/research/P0_evidence_review.md`.

Deliverables:
1. Intended-use and terminology policy.
2. Expert annotations stored separately from derived feature datasets.
3. Stable `sample_id` based on SHA-256 image bytes.
4. Missing feature is represented as `not_assessable`; it must never silently become zero.
5. Every model/assessment declares allowed views.
6. Regression tests for the above guarantees.

**P0 exit gate**
- Re-running feature extraction cannot erase annotations.
- Missing data cannot become a valid zero measurement.
- Unsupported views yield `not_assessable`.
- User-facing results contain no diagnostic claims.

## P1 — Scientific capture protocol and feature registry (weeks 3–4)
Deliverables: `capture_protocol.md`, versioned `feature_registry.yaml`, quality requirements, references and documented limitations for every enabled feature.

## P2 — SQLite and real annotation lab (weeks 5–7)
Deliverables: durable annotation history, annotator identity/timestamp/schema version, image/overlay review, save/next/previous, audit events.

## P3 — Quality gate and transparent rule baseline (weeks 8–9)
Deliverables: Q0–Q3 quality state, retake reasons, threshold configuration outside code, no assessment when quality is insufficient.

## P4 — Reliability and evaluation (weeks 10–11+)
Deliverables: subject-level split, independent test set, inter-rater and test–retest report, uncertainty/confusion matrices where labels permit.

## P5 — Limited ML and API (week 12+)
Only after P4. Deliverables: model card, view-aware serialized pipeline, independent evaluation and versioned screening API.

## P6 — Professional-use readiness
Privacy/DPIA work, security controls, risk management, usability study, and a regulatory assessment before any clinical-use claim.

## P0 implementation log
- **2026-08-06:** Research review, intended-use policy, terminology policy, stable image hash, append-only annotation CSV, and baseline regression tests added.
- **2026-08-06:** Explicit capture-view and quality domain contracts added; automated terminology guard added for product code/configuration.
- **Next P0 work:** annotation repository interface and tests for duplicate image hashes, repeated annotations, and derived-dataset isolation. SQLite migration remains P2.

## P0 completion
- **2026-08-06:** P0 automated exit gate passed and `phase/p0-integrity` merged to `main`. P1 is now limited to protocol/registry research and specification; no measurement feature is enabled.
