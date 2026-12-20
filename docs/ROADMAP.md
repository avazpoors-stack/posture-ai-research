# Roadmap and Stage Gates

> **Update rule:** Every implementation commit updates this concise file with phase, status, next gate and blocker. GitHub `main` is the source of truth. Long working notes and raw research remain local-only.

> **Repository scope note (2026-12-19):** this branch keeps only the Python posture lab
> (`src/posture_ai/lab`). The mobile app, the capture/pilot tooling and the dataset-evaluation track
> described below were removed from the branch to leave one current posture codebase; their code and
> documents remain retrievable from git history.
>
> **Update (2026-12-01): the rule-based training-program engine is back — inside the lab.** It lives in
> `src/posture_ai/lab/program` and is fed only by a person dossier (`lab/dossier.py`), never by a second
> form: photos → per-photo analysis → one dossier → SQLite v7 → weekly program. Phase gates P0–P6 are
> unchanged in meaning: nothing below is claimed as passed because of this.

## Current Position

| Phase | Status | Evidence / branch | Next gate | Blocker |
|---|---|---|---|---|
| P0 — safety and data integrity | ✅ Complete | merged to `main` at `0b0ce6f` | none | none |
| P1 — capture protocol and feature registry | 🟡 In progress | `main`; Windows run recorded as verified | feasibility pilot + researcher review | real protocolled captures and review required |
| P2 — SQLite and annotation lab | ⛔ Blocked as an official phase | not claimed; an isolated experimental lab has its own SQLite schema | P1 exit review | P1 pilot must be reviewed; lab work is not P2 exit evidence |
| P3 — quality gate and transparent baseline | ⛔ Blocked | not started | P2 complete | durable storage/UI required |
| P4 — reliability and evaluation | ⛔ Blocked | not started | P3 complete | quality-gated data required |
| P5 — limited ML and API | ⛔ Blocked | not started | P4 evidence | independent evaluation required |
| P6 — professional-use readiness | ⛔ Blocked | not started | P5 evidence | risk/privacy/usability work required |
| Experimental track — posture lab (single-image + multi-view) | 🧪 Active | `main` (lab v0.4 + multi-view v2) | protocolled captures and researcher review | the lab is evidence for no phase gate; dataset evaluation was removed from this branch |

> **Status snapshot (2026-12-03):** the lab track is at v0.4 for the single-image MVP, and the
> evaluation-data track has completed its tooling through step 6: audit → importer → geometry
> agreement → COCO import tooling → uncertainty → expert-dataset protocol. The real five-pair
> geometry run remains `insufficient_n`; COCO has only fixture-tested tooling; expert data is
> designed but not collected. Nothing in the experimental track passes a phase gate. The Feature
> Registry is unchanged (`enabled: false`). The landing README was rebuilt around the three actual
> repository tracks (capture/pilot, isolated lab, evaluation/data), with live CI status instead of a
> hard-coded passing-test badge.

## P0 — Safety, terminology, and data integrity

**Status:** ✅ Complete on 2026-08-06.

**Completed deliverables**
1. Research-only intended use and terminology policy.
2. Expert annotations separate from derived data, with append-only history.
3. Stable `sample_id` based on SHA-256 image bytes.
4. `not_assessable` for missing/invalid features; no silent zero fallback.
5. Explicit capture-view contracts.
6. Audit events, history-preserving exports and regression tests.
7. Terminology and P0 automated gate checks.

**Exit evidence**
- `docs/P0_EXIT_REVIEW.md`
- `tools/check_p0_gate.py`
- merged commit `0b0ce6f`

## P1 — Scientific Capture Protocol and Feature Registry

**Status:** 🟡 In progress.

### P1.1 Research and candidate protocol — ✅ Complete
- Evidence: `docs/research/P1_capture_protocol_evidence.md`
- Candidate protocol: `docs/capture_protocol.md`
- Metadata schema: `schemas/capture_metadata.schema.json`
- Capture metadata validator and tests are in place.

### P1.2 Feature registry research — ✅ Complete
- Evidence: `docs/research/P1_feature_registry_evidence.md`
- Registry: `configs/feature_registry.yaml`
- Four geometric-proxy candidates are registered and **all remain disabled**.

### P1.3 Feasibility pilot design and toolkit — ✅ Complete

### P1.4 Local Capture Intake App — ✅ Complete

### P1.5 Windows one-click local EXE packaging — ✅ Complete

### P1.6 Group feedback intake — ✅ Ready
- Evidence: `docs/research/P1_feasibility_pilot_evidence.md`
- Pilot plan: `docs/feasibility_pilot_plan.md`
- Pilot summary schema: `schemas/pilot_capture_summary.schema.json`
- Operator runbook, local workspace initializer, non-real JSON template and inclusion/clothing/privacy protocol are ready.
- Local Capture Intake App lets the operator select images inside the app; it stores private files outside the repository.
- Required next action: collect protocolled pilot captures and run the local summary tool.

### P1 exit gate — not yet passed
P1 may be completed only when:
- [ ] 12–20 consenting adults are captured under protocol v0.1;
- [ ] every capture attempt has valid metadata;
- [ ] retake reasons are recorded;
- [ ] aggregated pilot summary is reviewed by project owner and qualified researcher/physiotherapist;
- [ ] protocol amendments, if any, are versioned;
- [ ] no feature is enabled before the P3 quality-gate decision.

## P2 — SQLite and real annotation lab

**Status:** ⛔ Blocked by P1 exit gate.

Planned deliverables: durable annotation history, annotator identity/timestamp/schema version, image/overlay review, save/next/previous, audit events.

## P3 — Quality gate and transparent rule baseline

**Status:** ⛔ Blocked by P2.

Planned deliverables: Q0–Q3 quality state, retake reasons, threshold configuration outside code, no assessment when quality is insufficient.

## P4 — Reliability and evaluation

**Status:** ⛔ Blocked by P3.

Planned deliverables: subject-level split, independent test set, inter-rater/test–retest report, uncertainty and agreement metrics where applicable.

## P5 — Limited ML and API

**Status:** ⛔ Blocked by P4 evidence.

Only after P4. Planned deliverables: model card, view-aware serialized pipeline, independent evaluation and versioned screening API.

## P6 — Professional-use readiness

**Status:** ⛔ Blocked by P5 evidence.

Planned deliverables: privacy/DPIA work, security controls, risk management, usability study and regulatory assessment before any clinical-use claim.

## Experimental track — single-image lab (outside phase gates)

**Status:** 🧪 Built (v0.4) plus evaluation-data track steps 1–6, not part of P1 evidence or official P2 exit evidence.

A dependency-light MVP analyses one full-body front-view photo end to end: sanitization → quality gate → MediaPipe landmarks → deterministic 2D geometry → silhouette metrics → optional Qwen3-VL description via Ollama → Persian report (JSON/Markdown/HTML, PDF via browser print) → optional SQLite persistence.

Version 0.2 adds: metadata-free sanitized image path, loopback-by-default server, exact model-tag matching, global model-text filter, q0 short-circuit, synthetic data generator with an independent reference implementation, public-dataset evaluation tooling with licence manifest, silhouette engine with its own reliability gate, and the SQLite repository.

Version 0.4 adds: the two segmentation candidates stay independent and clearly labelled (selfie model vs landmark hull, `not_assessable` when landmarks are insufficient), an explicit save-artifacts action with per-method folders and `run_metadata.json`, SQLite schema v3 records the silhouette backend/status and the per-stage confidence, as well as dataset-sample provenance, and a ready-to-run comparison protocol for our own photos (failure rate, landmark-anchored boundary deviation, manual-outline IoU, limb coverage, clothing stability). No default backend is declared and no threshold was tuned.

Evaluation-data track (2026-12-01 through 2026-12-03, six steps): dataset audit of 11
candidates (`datasets/audit_report.json`); a licence-checked importer for SelfMadeHumanPose that
feeds the evaluation path only (`tools/import_dataset.py`, `docs/LAB_DATASET_IMPORT_FA.md`); an
acquisition plan for COCO/MPII/Mendeley with licence splits and a subject-safe split rule
(`docs/LAB_DATA_ACQUISITION_FA.md`); a geometry-agreement measurement of reference vs extracted
landmarks with bbox person matching (`tools/compare_landmark_geometry.py`,
`docs/LAB_GEOMETRY_AGREEMENT_FA.md`); a COCO importer with per-image licence filtering and a
geometry-only view heuristic, built and fixture-tested but not run on real COCO
(`tools/import_coco.py`, `docs/LAB_COCO_IMPORT_FA.md`); a data-sufficiency layer with seeded
bootstrap confidence intervals and an explicit `insufficient_n` verdict below 30 pairs
(`tools/geometry_uncertainty.py`, `docs/LAB_GEOMETRY_UNCERTAINTY_FA.md`); and a front-view expert
protocol that is designed but not collected (`datasets/expert/protocol.json`,
`docs/LAB_EXPERT_PROTOCOL_FA.md`). The real five-pair run gives F01 median 9.89° with a 95%
interval of [1.62°, 75.43°] — an observation, not an estimate. No threshold was tuned and no
model was trained.

Version 0.3 adds: the silhouette is actually visible (server returns the mask for that one analysis, UI has photo/skeleton and silhouette views, PDF prints both), q1 captures are no longer sent to the vision model, every stage reports status and confidence in JSON/Markdown/HTML and the DB, run history is readable from the web UI, segmentation backends are compared against pixel-exact synthetic masks and dataset bounding boxes (`tools/benchmark_segmentation.py`), and `tools/verify_qwen.py` documents that a real 4B/8B run must happen on the operator's machine.

Guardrails:
- `configs/feature_registry.yaml` stays untouched; all four candidates remain `enabled: false`;
- no P0/P1 module imports `posture_ai.lab` (enforced by `tools/check_lab_isolation.py` in CI);
- every number comes from `geometry_engine`; model output is allow-listed and numeric/disease claims are dropped and recorded;
- images are processed in memory and never written to disk by the app.

Documentation: `docs/LAB_MVP_FA.md`.

## Engineering quality pass (A–G)

A seven-phase engineering pass on the lab, recorded here because it changes how the
lab is built and operated — **not** because it moves any scientific gate.

| Phase | What it delivered | Tests after | Gate effect |
|---|---|---|---|
| A | ruff/mypy extended, CI with ruff + mypy + `pytest --cov` (90% floor), numpy 1/2 × Python 3.10–3.12 matrix, Dockerfile, Makefile | 891 | none |
| B | `web_ui.py` split into `web/server.py`, `web/*_routes.py`, `web/static/*`; Origin and body-size guards; no `web` file over 600 lines | 891 (behaviour unchanged) | none |
| C | repeatability (ICC/SEM) and agreement (Bland–Altman) tools; `docs/EVALUATION.md` with n and CIs; verdict `insufficient_n` below 30 pairs | 912 | none — no accuracy claim |
| D | multi-photo median of landmarks with dispersion, camera-tilt warning before any number, explicitly labelled 2D side proxy | 934 | registry rows stay `enabled: false` |
| E | reported loads with 1RM estimate and conservative start, weekday schedule with the 48-hour rule, posture confidence, readiness and end-of-cycle loop, exercise bank 116 → 124 | 1002 | none |
| F | persistent rate limit (schema v11), bearer token on a network bind (fail closed), full person erasure, `tools/lab_admin.py`, structured logs without personal data | 1032 | none |
| G | illustrated photo guide, two-session comparison with measurement noise, inline trend chart; server-side Persian PDF deliberately not built (see `PRINTING_FA.md`) | 1044 | none |

P1 remains in progress and P2–P6 remain blocked: none of the work above is exit
evidence for a scientific phase, and no gate is announced as passed.
Full report: [`UPGRADE_REPORT_FA.md`](UPGRADE_REPORT_FA.md).

## Change Log
- **2026-12-01:** Phase 4 of the multi-view upgrade: the six-page flow lives in the existing single-file lab UI (guide → front → side → back → quality review → results) and talks to `POST /api/multiview/session|view|report|save`. A session keeps each view's result in memory and never the image; re-uploading one view leaves the other two untouched, and a rejected capture only blocks its own metrics. The printable report starts with a summary card, lists the three captures with Persian quality states, evaluated and not-evaluated metrics with reasons, cross-view conflicts, retake suggestions, limitations and a Jalali timestamp; printing injects the three images and observed points, and skips the skeleton for a capture that needs a retake. Documents added: image-quality guide, scientific-integrity contract and an upgrade changelog. 18 tests; no clinical validation, no video, no training, no exercise prescription.
- **2026-12-01:** Phase 3 of the multi-view upgrade: the aggregator (`multiview/aggregator.py`) combines the three view reports under the mission's six rules — each metric stays attached to its view, a missing view is `UNSUPPORTED_VIEW` instead of being borrowed, a broken view blocks only its own metrics, `F01↔B01` and `F02↔B02` disagreements above 5° are recorded as conflicts with **no averaging**, and K01–K06 stay `NOT_EVALUABLE` no matter how many photos exist. `MultiViewReport.as_dict()` plus a Persian summary built from real states, SQLite storage through `save_multiview_report()` with an audit event, and a CLI (`tools/run_multiview.py`) that refuses to write reports inside the repository. 25 tests; the six-step UI and the PDF summary card are still absent.
- **2026-12-01:** Phase 2 of the multi-view upgrade: `analyze_view()` processes each capture on its own (decode → quality → pose → observed-point count → framing → view check → per-view geometry) and always returns a `ViewReport` with a state and Persian messages, never an exception. Back-view metrics B01/B02 undo the left/right mirror explicitly; side-view S01/S02 are image-plane ratios, not sagittal angles. The catalogue now validates all three engines at import time. `framing_reasons` uses the nose and falls back to the ears so a back view is not always rejected as "head not visible". 16 tests in `tests/test_multiview_engine.py`; the aggregator and the six-step UI are still absent.
- **2026-12-01:** Report/PDF presentation fixed against real printed output and a real UI screenshot: internal codes (`candidate_proxy_display_only`, `q3_protocol_compliant`, `ollama_unreachable`) no longer appear in reader-facing sections, units are Persian, every number is wrapped in `unicode-bidi: isolate` so a minus sign cannot flip in RTL, the timestamp is a readable Jalali date (`۱۴۰۵/۰۹/۱۴ · ۱۸:۴۲`), the skeleton figure can no longer be split from its heading, and sections are numbered ۱–۷ with the technical appendix last. JSON keeps machine values unchanged. 34 tests in `tests/test_report_presentation.py`.
- **2026-12-01:** Phase 1 of the multi-view upgrade: `posture_ai.lab.multiview` adds `ViewName`, `CaptureState` (six states), `MetricStatus` (six statuses), `ViewReport`, and a 15-entry metric catalogue validated against `geometry_engine` at import time. F01–F03/L01–L02 are marked implemented, B01/B02 and S01/S02 are declared but `implemented=False`, and K01–K06 (kyphosis, lordosis, scoliosis, pelvic rotation, leg length discrepancy, spinal curvature) are permanently `evaluable=False` with a fixed reason. SQLite schema v5 is additive (`view` column + three `multiview_*` tables); v4 rows keep `view = NULL`. 26 tests, including a frozen fingerprint proving the single-image pipeline is unchanged.
- **2026-12-01:** Phase 0 of the multi-view upgrade: an audit of the whole lab (baseline 367 tests, 7 gates) and a technical design (`docs/MULTIVIEW_AUDIT_FA.md`, `docs/MULTIVIEW_ARCHITECTURE_FA.md`). The design keeps the existing single-image core untouched, adds `ViewName`/`CaptureState`/`MetricStatus`, a metric catalogue where kyphosis/lordosis/scoliosis/pelvic rotation/LLD/spinal curvature are permanently `NOT_EVALUABLE`, and an aggregator that never averages views. No multi-view code is written yet and nothing is claimed as complete.
- **2026-12-01:** The pipeline gets a code-generated demo clip (`tools/make_demo_animation.py` → `docs/assets/lab-demo.gif`, six scenes, ~540 KB, 12.8 s). Every number in the frames is read from `geometry_engine.compute_measurements`; the garment scene shows the hips turning estimated (amber rings) and F02/F03/L02 becoming `not_assessable` with no value. The figure comes from `synthetic.render_schematic`, never a photo. 16 tests in `tests/test_demo_animation.py`; the MediaPipe pin moves to `0.10.15` because `0.10.14` was removed from PyPI.
- **2026-12-03:** Clothing occlusion is first-class (lab + exhibition): a landmark is `observed` only at visibility ≥ 0.70; between the 0.6 floor and 0.70 the model is guessing, so dependent metrics (F01–F03/L01/L02) become `not_assessable` with `landmark_estimated_not_observed`. The report gains an `occlusion` block (observed/estimated/missing, `clothing_occlusion_suspected`, Persian note), the SVG overlay draws estimated points as amber rings with a legend, SQLite schema v4 stores `occlusion_json`, and the exhibition keeps normal clothing allowed (no sportswear/compression requirement). 26 independent tests in `tests/test_clothing_occlusion.py` assert no interpolation, no zero-fill, no mutation and no invented value; total suite 348.
- **2026-12-03:** Training-readiness gate (step 7): `tools/prepare_training_export.py` classifies each sample's licence for training use (NC/ND/research-only excluded), requires 500/100/100 usable samples, and detects zero-filled coordinates, duplicate ids and image leakage across splits. Export is refused while any blocker remains. Real run on SelfMadeHumanPose: 26 usable of 450 (17/2/7) → `training_ready: false`. No model was trained and no training framework is imported.
- **2026-12-03:** Landing README rebuilt from scratch around the three actual repository tracks (capture/pilot, isolated single-image lab, evaluation/data), with a dated component-status table, separate experimental-vs-official gate status, corrected usage commands, and a live CI badge instead of a hard-coded passing-test count. `docs/README_FA.md` and this roadmap were aligned with the same status; no code behaviour changed.
- **2026-12-03:** Repository surface: complete GitHub landing README (status, quick start, five usage paths, FAQ, docs index), `CONTRIBUTING.md`, `SECURITY.md`, `CHANGELOG.md`, `CODE_OF_CONDUCT.md`, PR template, issue-template config and `docs/INDEX_FA.md`. No code behaviour changed.
- **2026-12-03:** Expert dataset protocol (step 6): machine-readable `datasets/expert/protocol.json` (front-only phase 1, 12–20 subjects, two outfits, two shots, two raters with 8 px agreement tolerance and third-rater adjudication, eight QC checks), a Persian operator protocol, and `tools/check_expert_protocol.py` wired into CI so protocol, schema and quality policy cannot drift. Dataset status stays `designed_not_collected`.
- **2026-12-01:** Evaluation-data track steps 1–5: dataset audit, evaluation-only importer, acquisition plan, geometry agreement (5 comparable pairs, 20 `no_pose_detected` of 26), COCO importer with per-image licence + view filters, and the uncertainty/sufficiency layer. Verdict: measurement pipeline works; no accuracy claim is supported by five pairs.
- **2026-12-01:** Lab v0.2–v0.4: sanitized-image path, independent segmentation backends with named outputs, explicit artifact export, DB schema v3, segmentation benchmark and the comparison protocol for our own photos.
- **2026-08-06:** P0 completed and merged to `main`.
- **2026-08-06:** P1 protocol, metadata schema, feature registry candidates and feasibility-pilot specification created on `phase/p1-capture-research`.
- **2026-08-06:** CI and dependency-review workflows added; no release/SLSA publishing workflow is enabled.
- **2026-08-06:** نقشه راه گرافیکی فارسی با وضعیت زندهٔ P0 تا P6 به repository اضافه شد.
- **2026-08-06:** CI runtime upgraded to `checkout@v6`; dependency review is capability-gated pending GitHub Dependency graph enablement.
- **2026-08-06:** صفحهٔ اول repository با نقشهٔ راه گرافیکی فارسی، مشخصات پروژه و وضعیت واقعی فازها به‌روزرسانی شد.
- **2026-08-06:** Pilot operator runbook و metadata example اضافه شد؛ P1 اکنون فقط منتظر اجرای capture واقعی و review است.
- **2026-08-06:** Local pilot workspace initializer و راهنمای شروع pilot اضافه شد؛ هیچ دادهٔ واقعی یا نتیجهٔ ساختگی تولید نشده است.
- **2026-08-07:** حافظهٔ تفصیلی دستیار به فضای محلی خارج از Git منتقل شد؛ GitHub فقط roadmap و progress خلاصه را نگه می‌دارد.
- **2026-08-07:** پوشش و privacy به P1 اضافه شد: قواعد خنثی از نظر جنسیت، بدون اجبار به برداشتن پوشش، و فقط metadata فنیِ حداقلی.
- **2026-08-07:** P1 local Capture Intake App added so operators can select photos in an app instead of manually arranging repository folders; no pose/AI/assessment feature is enabled.
- **2026-08-07:** Windows local EXE build/launch scripts added; generated EXE remains local and ignored by Git.
- **2026-08-07:** Windows EXE builder updated to explicitly bundle Tcl/Tk data; Python-mode fallback added for packaging/runtime troubleshooting.
- **2026-12-01:** Single-image lab MVP added as an isolated experimental track (`src/posture_ai/lab`, CLI, local web UI, lab isolation gate). No registry feature was enabled and the P1 exit gate is unchanged.
- **2026-12-01:** Uncertainty layer (step 5): seeded percentile bootstrap of the median per metric, per-metric pair counts separate from "n total", indicative required-pair estimates, extraction-failure and person-mismatch rates, explicit `insufficient_n` verdict below 30 pairs. Real run on the five step-3 pairs: F01 CI [1.62, 75.43] — the 9.89 median is an observation, not an estimate. No threshold tuned.
- **2026-12-01:** COCO importer (step 4): per-image licence filtering (NonCommercial and NoDerivatives excluded, ShareAlike flagged), geometry-only view heuristic, single-person filtering, deterministic JSONL output with manifest, shared conversion module `lab/dataset_format.py`. Built and tested against fixtures; not yet run on real COCO because the host is unreachable from this environment.
- **2026-12-01:** Geometry agreement (step 3): `tools/compare_landmark_geometry.py` compares F01–F03/L01/L02 from dataset reference landmarks with MediaPipe extraction, matches people by bbox overlap, reports keypoint error normalised by image diagonal, and never zero-fills a missing side. Real run: 26 complete samples → 20 no-pose, 1 person mismatch, 5 compared; keypoint error median 0.0042, F01 median delta 9.9°. Five pairs prove the measurement works, not that the geometry is accurate; no threshold was tuned.
- **2026-12-01:** Dataset import (step 2): `tools/import_dataset.py` converts SelfMadeHumanPose COCO keypoints to the internal evaluation format with explicit missing/occluded/invalid states, image/annotation/licence hashes, provenance, deterministic image-level splits and idempotent SQLite rows (schema v3). Real run: 450 annotations → 26 complete, 413 partial, 11 rejected over 391 images. Data is technically imported; it is *not* a postural or clinical reference. Also added COCO/MPII/Mendeley acquisition plan, download checker and the expert-dataset skeleton.
- **2026-12-01:** Dataset audit (step 1 of the training path): eleven candidates checked for payload, licence text and scope fit with `tools/audit_datasets.py`; only SelfMadeHumanPose is usable now and only for evaluation. No dataset was downloaded, no model trained, no registry feature enabled.
- **2026-12-01:** Lab MVP v0.4: independent segmentation backends with method labels, explicit artifact export with per-method folders, protocol comparison experiment (designed, awaiting our own photos). No registry feature enabled; P1 exit gate unchanged.
- **2026-12-01:** Lab MVP v0.3: silhouette returned to the UI/report and printable, q1 blocked from the vision model, per-stage status/confidence, run history endpoint, measured segmentation-backend comparison, real-Ollama verification tool. No registry feature enabled; P1 exit gate unchanged.
- **2026-12-01:** Lab MVP v0.2: security/privacy hardening (sanitized-only transmission, loopback default, exact model tags, global text filter, q0 short-circuit), synthetic corpus with independent reference geometry, licensed-dataset evaluation, silhouette engine, SQLite persistence, HTML/PDF reports. No registry feature enabled; P1 exit gate unchanged.
- **2026-12-01:** Multi-view v2 phases F–H: the session has one printable document (`build_unified_report` / `render_unified_html_fa`) fed by `fusion.view_evidence_from_report` → `fuse`, with the five mission statuses, no zero for unmeasured data, conflicts kept as two named candidates, and a vision appendix that accounts for every view. `view_mismatch` is `NOT_EVALUABLE` (a provided picture is not a missing view). The page mounts the same document it prints and drops a stale report on every new capture. **Estimated landmarks are no longer drawn anywhere** — not in the SVG overlay, not in the report caption, not in the demo clip; the legend and the scene text say so, and a capture with no observed point shows a sentence instead of a skeleton. 703 tests, 7 gates.
- **2026-12-01:** Phase I of the multi-view v2 work: the page, the CLI (`tools/run_multiview.py`) and the SQLite writer now read one `(FusionReport, UnifiedReport)` pair through `MultiViewSessionStore.fused()`. The CLI's `--json` mirrors the API payload, `--out` writes `summary.json`, `summary.md` and the printable `report.html`, and `save_unified_report` stores the five fused statuses plus `confidence`, both conflict candidates and the Persian reason (schema v6, additive). A guard test refuses any `aggregate()` call left in `src/` or `tools/`. 707 tests, 7 gates.
