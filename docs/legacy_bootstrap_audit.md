# Legacy Bootstrap Audit and Migration Decision

## Status
The v5/v6 bootstrap text supplied in the project discussion is treated as a **functional reference**, not as a source file to execute or copy verbatim.

## Why it is not imported verbatim
1. The pasted form has been altered by rich-text/Markdown conversion (`[config.py](...)`, `*method*`, `**name**`, HTML entities). In that form it is not valid Python and cannot be integrity-verified.
2. The legacy nomenclature and outputs make unsupported diagnostic claims (`CVA`, `kyphosis`, `lordosis`, `scoliosis`, `diagnosis`, `health score`). These conflict with the research intended-use policy.
3. The v5/v6 implementations persist expert labels in derived CSV datasets, allowing rebuild operations to overwrite or mis-associate labels.
4. The v6 model manager explicitly creates missing values as `0.0` and calls `np.nan_to_num(..., nan=0.0)`, despite its report claiming the opposite.
5. The proposed anatomical interpretations are unsupported by the available landmarks: shoulder is substituted for C7, and ear/shoulder/hip/knee geometry is labelled as thoracic/lumbar curvature.
6. UI controls presented as AI Lab do not complete the required durable annotation workflow in the v6 sample.
7. Package, security, and deployment assumptions in the legacy scripts have not been independently pinned or tested.

## Reusable ideas
- Batch pose-landmark extraction with MediaPipe.
- Separate front/back/side capture concepts, to be replaced by explicit `side_left` and `side_right`.
- Skeleton overlay as a review aid, not clinical evidence.
- Rule-based transparent baseline, after P1 feature registry and P3 quality gate.
- Expert review workflow, rebuilt in P2 with append-only annotations.

## Explicit non-migration items
- `DiagnosisResult`, `ClinicalRulesEngine`, disease labels, health scores, treatment recommendations, and radiographic threshold claims.
- Training a model on AUTO labels as if it were a clinical model.
- Missing-feature-to-zero logic.
- CSV as the source of truth for expert annotations.

## Migration sequence
1. P0: terminology, data contracts, sample identity, annotation durability, missing/view guards.
2. P1: capture protocol and feature registry. No new measurement is enabled without a registry entry.
3. P2: SQLite repository and operational annotation UI.
4. P3: quality gate and only then transparent research thresholds.
5. P4: reliability/evaluation before any ML claim.
