# P1 Capture Protocol Evidence Review

**Research date:** 2026-08-06  
**Scope:** a repeatable photo-capture protocol for a research tool that produces geometric proxies, not clinical determinations.

## Evidence reviewed

1. A posture-photogrammetry literature review concludes that methods need standardisation of camera height, participant-to-camera distance and measurement software before normative data can be compared. It also notes that nonuniform methods limit comparability of reported values.
   - Singla & Veqar, *Photogrammetric Assessment of Upper Body Posture Using Postural Angles*: https://pmc.ncbi.nlm.nih.gov/articles/PMC5446097/

2. A recent CVA study illustrates one marker-based lateral protocol: markers at C7/tragus, a tripod-mounted and levelled camera orthogonal to the sagittal plane, at 3 m distance and at C7 height. This is evidence for the importance of a specified protocol; it does **not** validate the app's MediaPipe ear-to-shoulder proxy as CVA.
   - *Evaluation of the Craniovertebral Angle in Standing versus Sitting Positions*: https://pmc.ncbi.nlm.nih.gov/articles/PMC11042887/

3. MediaPipe Pose coordinates are normalized by image dimensions and visibility expresses likelihood of being visible. Their coordinate definitions do not establish anatomical equivalence or clinical validity. The project therefore records capture geometry and treats all current outputs as geometric proxies.
   - Google MediaPipe Pose Landmarker: https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker/web_js

4. Camera lens distortion and camera/subject position can influence photogrammetric measurements. In a research-grade protocol, fixed camera configuration and a calibration/quality procedure are preferable to uncontrolled phone capture.
   - Smartphone photogrammetry comparison: https://www.mdpi.com/1424-8220/24/22/7311

## P1 decisions

- P1 will create a **candidate research protocol**, not a clinically validated protocol.
- All captures must declare one of: `front`, `back`, `side_left`, `side_right`.
- Side-view capture supports both left and right; the visible side must not be guessed from filename alone.
- The protocol will record camera make/model where available, lens selection, image dimensions, distance, lens-centre height, capture operator, protocol version and retake number.
- Ultrawide lens, digital zoom, mirrored image, portrait-mode retouching and unrecorded crop are disallowed in the candidate protocol.
- At least two captures per view are required for the P1 repeatability pilot. No threshold/measurement claim will be enabled in P1.

## Candidate settings requiring pilot confirmation

| Parameter | Candidate | Status |
|---|---|---|
| Camera distance | 3.0 m | candidate; must be tested in pilot |
| Camera support | tripod | required |
| Camera level | bubble/app level + recorded check | required |
| Lens height | approximate target landmark height for the view | candidate; operator records actual value |
| Focal length | standard/non-ultrawide native lens | required |
| Subject pose | natural standing, arms relaxed, feet protocolled | candidate; exact placement to be tested |
| Captures per view | 2 minimum | required for pilot |

## P1 exit evidence required

1. A versioned written capture checklist.
2. A machine-readable capture metadata schema.
3. A small feasibility pilot that reports rejection/retake reasons and repeated-capture variability.
4. Clinician/researcher review of the protocol before any feature is enabled.
