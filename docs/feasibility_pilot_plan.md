# P1 Feasibility Pilot Plan v0.1

## Purpose
Test whether the candidate capture protocol can be performed consistently and documented completely. This pilot does not assess disease status, clinical thresholds, treatment effects, model performance or any medical outcome.

## Participants
- Target: 12–20 consenting adults aged 18–60.
- Include only people who can independently complete the approved standing capture procedure.
- Apply the study owner’s ethics/consent process before collection.
- Assign pseudonymous participant and session IDs.

## Capture schedule
For each participant in one capture session:

```text
front       × 2
back        × 2
side_left   × 2
side_right  × 2
```

Target output: 8 capture attempts per participant, plus documented retakes. Capture metadata must be recorded for every attempt, including rejected attempts.

## Operational outcomes

| Outcome | Definition |
|---|---|
| Metadata completeness | required metadata fields present / all capture attempts |
| Protocol adherence | attempts with tripod, level check and permitted lens mode / all attempts |
| Retake rate | attempts marked `retake_required` / all attempts |
| Retake reasons | frequency of each documented reason |
| View completeness | participant sessions with two usable attempts per requested view |
| Operator burden | median capture time per participant and operator notes |
| Participant burden | voluntary qualitative feedback; no health inference |

## Provisional operational progression criteria
These are project-management criteria, not clinical thresholds:

```text
metadata completeness >= 95%
protocol adherence >= 90%
all retake reasons recorded when a retake occurs
no unapproved lens mode or mirrored image accepted
operator can complete a session without manual data repair
```

If a criterion fails, revise the capture protocol and repeat the pilot rather than activating a feature.

## Analysis plan
- Report counts, percentages and reasons for failed/retaken captures.
- Describe all deviations from the written protocol.
- For repeated candidate measurements in a later P1/P4 analysis, pre-specify the ICC model, SEM/SDC formula and agreement plot before calculating results.
- Do not use this small feasibility pilot to set reference ranges, screening thresholds or ML training targets.

## Records and exports
- Store only pseudonymous study IDs in pilot logs.
- Keep raw images/registries outside Git.
- Export append-only annotations/events with their snapshot manifest when review is required.

## Exit decision
A clinician/researcher and project owner must review the operational summary, deviations and proposed protocol amendments. Only then can P1 be marked complete and a separate P2 SQLite/UI branch begin.
