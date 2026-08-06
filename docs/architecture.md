# Architecture — Research Tool v0.1

## Design principles
- Core measurement code is independent of GUI, database, and ML.
- Raw images and expert annotations are immutable inputs; derived features/reports are replaceable outputs.
- Every result carries sample identity, capture view, quality state, feature-schema version, and provenance.
- A failed quality/view/feature precondition produces `not_assessable`, never a guessed numerical value.
- ML is absent until P4 exit criteria are met.

## Target module layout
```text
src/posture_ai/
  domain/        # views, quality, feature/assessment contracts
  storage/       # P0 CSV registry; P2 SQLite repositories
  pose/          # later: MediaPipe adapter only
  features/      # later: registry-backed geometric proxies
  screening/     # later: transparent, non-diagnostic baseline
  reporting/     # later: research reports and overlays
  ui/            # later: Tkinter interface
```

## Data flow
```text
image bytes -> sample_id -> capture metadata -> pose extraction
-> quality gate -> feature values (status + reason) -> screening assessment
-> optional expert annotation -> P4 evaluation dataset
```

## Persistence boundaries
| Entity | Authority | Mutability |
|---|---|---|
| Original image | capture registry | immutable by hash |
| Expert annotation | annotation registry/database | append-only |
| Feature run | processing pipeline | versioned/rebuildable |
| Screening output | processing pipeline | versioned/rebuildable |
| ML prediction | P5 only | versioned/rebuildable |
