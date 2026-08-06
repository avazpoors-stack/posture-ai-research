# P1 Feature Registry Evidence Review

**Research date:** 2026-08-06  
**Scope:** selecting candidate *geometric proxies* suitable for later repeatability testing, not selecting medical thresholds.

## Evidence reviewed

- Google documents that Pose Landmarker produces 33 approximate body landmarks, including ears, shoulders and hips, in normalized image coordinates. Landmark availability/visibility is model output, not an anatomical-marker guarantee.
  - https://ai.google.dev/edge/mediapipe/solutions/vision/pose_landmarker

- Photographic shoulder-balance measurements can be repeatable, yet reported correlation with radiological balance is only moderate/weak and front/back measures are not interchangeable. This supports retaining explicit view contracts and avoiding disease/angle equivalence claims.
  - Matamalas et al. (2014): https://link.springer.com/article/10.1186/s13013-014-0023-6

- A 2D-photogrammetry feasibility study found that postural indices such as shoulder alignment and trunk-related indices may aid research screening/monitoring, but it used a dedicated clinical protocol and its conclusions cannot validate a markerless MediaPipe implementation.
  - Scientific Reports (2023): https://www.nature.com/articles/s41598-023-41267-2

## Registry decisions

1. The first candidate set uses ratios/angles only from visible Pose Landmarker points.
2. No candidate is an anatomical CVA, radiographic measurement, disease label or severity score.
3. Front and back values are stored with their own view; they must not be pooled as interchangeable values.
4. Every candidate stays `enabled: false` until protocol-pilot review and P3 quality-gate work.
5. The later extractor must record `missing`, `low_quality`, or `not_applicable`, instead of calculating with unavailable landmarks.
