# P1 Research Plan — Capture Protocol and Feature Registry

## Scope
P1 is research and specification only. It does not activate any MediaPipe-derived measurement, clinical threshold, AI model or GUI claim.

## Work packages

### P1.1 Capture checklist
Define setup, subject positioning, view naming, lighting, framing, retake instructions and image exclusions.

### P1.2 Capture metadata schema
Specify mandatory and optional fields:

```text
sample_id, subject_id (pseudonymous), capture_session_id, view,
protocol_version, camera_make_model, lens_mode, image_width, image_height,
camera_distance_m, lens_height_m, operator_id, retake_index, captured_at
```

### P1.3 Feature Registry review
For each candidate proxy, document ID, inputs, view contract, unit, formula, quality prerequisites, known limitations and evidence status. A clinician/researcher must approve an entry before it becomes eligible for later implementation.

### P1.4 Feasibility pilot design
Use repeated protocolled photographs, not public pose datasets, to estimate retake frequency and repeatability. Public pose data may help test software robustness but cannot establish a clinical/proxy reference standard for this project.

## P1 gate
P1 passes only when checklist, metadata schema, registry review and pilot plan are reviewed. P3—not P1—decides whether a rule-based measurement/screening output can be enabled.
