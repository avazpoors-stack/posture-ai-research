# Candidate Capture Protocol v0.1 — Research Pilot

> This is a candidate protocol for a repeatability/feasibility pilot. It is not a clinical protocol and does not validate any anatomical or medical measurement.

## 1. Before capture

- Obtain the research consent/approval required by the study owner.
- Assign a pseudonymous `subject_id` and `capture_session_id`; do not place names in filenames or metadata.
- Use the same device and native **standard/non-ultrawide** rear camera mode throughout a session.
- Mount the camera on a tripod. Disable digital zoom, portrait retouching/beauty filters, mirrored orientation and post-capture crop.
- Use even lighting and a non-patterned background. Avoid strong backlighting.
- Record camera model, selected lens mode, camera distance and lens-centre height in metadata.

## 2. Participant setup

- Stand naturally, independently and comfortably; do not force a corrective posture.
- Be barefoot or use the same footwear for all captures in a session; record the choice.
- Use fitted, non-reflective clothing that permits general body outline visibility. Do not ask a participant to expose more than is necessary for the approved study.
- Keep arms relaxed with sufficient separation from the trunk for landmarks to remain observable.
- Use a repeatable foot-placement guide in the pilot and record the protocol version.

## 3. Camera geometry

| Requirement | Candidate setting |
|---|---|
| Distance | 3.0 m target; record measured value in metres |
| Support | tripod required |
| Lens mode | native standard/non-ultrawide only |
| Level | level camera before each view; record completion |
| Framing | full head through feet, with margin around feet and hands |
| Lens height | record actual lens-centre height; target is relevant body-region height for the view |

No physical-unit distance/angle result is enabled by this protocol. A calibration marker and lens-calibration process are research questions for later work.

## 4. Required views and naming

Capture each requested view twice at minimum:

```text
front
back
side_left
side_right
```

For a side view, the named side faces the camera. Do not infer the side from landmarks or filename after capture.

## 5. Retake conditions

Assign `retake_required` and repeat capture when one or more applies:

- head, feet, or essential body region is outside the frame;
- camera is visibly tilted or not at recorded geometry;
- blurred/poorly lit image;
- person is substantially rotated away from requested view;
- loose clothing, hair, objects or another person obscure essential regions;
- non-approved lens mode/filter/mirroring/crop is used.

Store the reason(s); do not turn a failed image into a measurement.

## 6. Pilot data collection

For each capture retain only the approved metadata and pseudonymous identifiers. The P1 pilot evaluates protocol adherence, retake frequency and repeated-capture variability; it does not establish clinical thresholds or diagnostic performance.
