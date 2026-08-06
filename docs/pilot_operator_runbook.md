# P1 Pilot Operator Runbook — Capture Protocol v0.1

> Use this runbook only after the study owner has completed the required consent/ethics process. This runbook is for research operations, not clinical assessment.

## 1. Prepare the session

- Create pseudonymous IDs only: `subject_id` and `capture_session_id`.
- Confirm the participant can stop the session at any time.
- Use the approved rear standard lens, tripod and level check.
- Confirm that no mirror mode, portrait filter, beauty filter, digital zoom or crop is active.
- Confirm even lighting, uncluttered background and full-body framing area.

## 2. Capture sequence

For each view, capture two attempts before moving to the next view:

```text
front → back → side_left → side_right
```

For every attempt, create one metadata JSON file. Use `examples/capture_metadata.example.json` only as a structure template; do not copy its IDs into real records.

## 3. Retake process

If an image fails protocol conditions:

1. Mark `retake_required: true`.
2. Add one or more reasons in `retake_reasons`.
3. Preserve metadata for the failed attempt.
4. Increase `retake_index` for the replacement attempt.
5. Do not delete the failed attempt to improve the apparent retake rate.

Suggested controlled reasons:

```text
blur
feet_out_of_frame
head_out_of_frame
camera_not_level
body_rotation
landmark_occlusion
unapproved_lens_mode
lighting_problem
multiple_people
```

## 4. After session

- Run metadata validation locally for every file.
- Store images and real metadata outside Git.
- Run the aggregate summary tool only on the approved pilot metadata folder.
- Give the aggregate summary and operator notes to the project owner/researcher for P1 review.

## 5. Commands

Validate one metadata record:

```bash
python -c "import json; from posture_ai.domain.capture_metadata import CaptureMetadata; CaptureMetadata.from_dict(json.load(open('capture.json'))); print('valid')"
```

Create aggregate summary:

```bash
python tools/summarize_pilot_captures.py \
  --input-dir /secure/path/pilot_capture_metadata \
  --output /secure/path/pilot_summary.json \
  --pilot-id pilot_001
```
