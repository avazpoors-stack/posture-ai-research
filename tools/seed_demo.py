#!/usr/bin/env python3
"""Build a demo database for the lab UI — synthetic people, real code paths.

There is no fixture data inside the repository: this script *runs the product*
(synthetic photo → capture set → dossier → coach → cycle → feedback) and writes
the result to a SQLite file outside the repository. Nothing here is a real
person, a real measurement or a claim: the photos are generated, the posture is
the symmetric fixture, and the names are codes.

    PYTHONPATH=src python tools/seed_demo.py --out /tmp/lab-demo.sqlite

Then point the UI at it:

    POSTURE_AI_LAB_DB=/tmp/lab-demo.sqlite PORT=8123 \\
      PYTHONPATH=src python -m posture_ai.lab.web_ui
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

#: One row per demo person: the facts the form would have collected.
PEOPLE: tuple[dict[str, Any], ...] = (
    {
        "person_key": "demo_sara",
        "age_band": "adult_18_39",
        "height_cm": 168,
        "weight_kg": 61,
        "goal": "health",
        "experience": "beginner",
        "equipment": "bodyweight",
        "days_per_week": 3,
        "session_minutes": 30,
        "weeks": 4,
        "feedback": ("right", "تمیز اجرا شد"),
        "red_flags": (),
        "posture": "symmetric",
    },
    {
        "person_key": "demo_reza",
        "age_band": "adult_40_59",
        "height_cm": 179,
        "weight_kg": 84,
        "goal": "strength",
        "experience": "intermediate",
        "equipment": "full_gym",
        "days_per_week": 4,
        "session_minutes": 60,
        "weeks": 6,
        "feedback": ("hard", "دو شب کم‌خوابی"),
        "red_flags": (),
        "posture": "asymmetry",
    },
    {
        "person_key": "demo_mina",
        "age_band": "adult_18_39",
        "height_cm": 172,
        "weight_kg": 70,
        "goal": "fat_loss",
        "experience": "beginner",
        "equipment": "dumbbells",
        "days_per_week": 3,
        "session_minutes": 45,
        "weeks": 1,
        "feedback": ("pain", "زانوی راست بعد از پله"),
        "red_flags": (),
        "posture": "symmetric",
    },
    {
        "person_key": "demo_flag",
        "age_band": "adult_18_39",
        "height_cm": 175,
        "weight_kg": 78,
        "goal": "hypertrophy",
        "experience": "beginner",
        "equipment": "dumbbells",
        "days_per_week": 3,
        "session_minutes": 45,
        "weeks": 1,
        "feedback": None,
        "red_flags": ("chest_pain",),
        "posture": "symmetric",
    },
)

FIXTURES = ROOT / "tests" / "fixtures" / "lab"


def _capture_set(posture: str):  # noqa: ANN202 - demo helper
    from conftest import FixturePoseBackend, synthetic_photo

    from posture_ai.lab.capture_set import CaptureSet

    name = (
        "landmarks_front_shoulder_asymmetry.json"
        if posture == "asymmetry"
        else "landmarks_front_symmetric.json"
    )
    capture_set = CaptureSet()
    entry, _ = capture_set.add(synthetic_photo())
    capture_set.set_view(entry.capture_id, "front")
    capture_set.analyze(pose_backend=FixturePoseBackend(FIXTURES / name))
    return capture_set


def _seed_person(repository, spec: dict[str, Any]) -> str:  # noqa: ANN001
    from posture_ai.lab.dossier import dossier_from_capture_set

    dossier = dossier_from_capture_set(
        _capture_set(spec["posture"]),
        person={
            "person_key": spec["person_key"],
            "age_band": spec["age_band"],
            "height_cm": spec["height_cm"],
            "weight_kg": spec["weight_kg"],
        },
        goals={
            "goal": spec["goal"],
            "experience": spec["experience"],
            "equipment": spec["equipment"],
            "days_per_week": spec["days_per_week"],
            "session_minutes": spec["session_minutes"],
        },
        safety={"red_flags": list(spec["red_flags"])},
    )
    repository.save_dossier(dossier)
    from posture_ai.lab.coach import plan_program

    result = plan_program(
        dossier,
        weeks=spec["weeks"],
        repository=repository,
        persist=True,
    )
    if spec["feedback"]:
        felt, note = spec["feedback"]
        repository.save_feedback(
            spec["person_key"],
            felt,
            program_id=result.program.program_id,
            week_index=1,
            note_fa=note,
        )
    return result.program.program_id


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        default="",
        help="SQLite path (default: a temporary file printed at the end)",
    )
    parser.add_argument("--force", action="store_true", help="replace an existing file")
    args = parser.parse_args(argv)

    from posture_ai.lab.database import LabRepository

    if args.out:
        target = Path(args.out).expanduser().resolve()
        if target.is_dir():
            print(f"seed_demo: not a file: {target}", file=sys.stderr)
            return 2
        if target.exists() and not args.force:
            print(f"seed_demo: already exists (use --force): {target}", file=sys.stderr)
            return 2
        if target.exists():
            for suffix in ("", "-wal", "-shm"):
                candidate = Path(str(target) + suffix)
                if candidate.exists():
                    candidate.unlink()
        target.parent.mkdir(parents=True, exist_ok=True)
    else:
        import tempfile

        target = Path(tempfile.mkdtemp(prefix="posture-lab-demo-")) / "lab-demo.sqlite"

    repository = LabRepository(target)
    try:
        for spec in PEOPLE:
            program_id = _seed_person(repository, spec)
            print(f"[demo] {spec['person_key']}: {spec['goal']} · {program_id}")
        for table in ("people", "dossiers", "program_runs", "coach_decisions", "session_feedback"):
            print(f"[demo] {table}: {repository.count(table)}")
    finally:
        repository.close()
    print(f"[demo] database: {target}")
    print("[demo] POSTURE_AI_LAB_DB=<that path> PORT=8123 PYTHONPATH=src .venv/bin/python -m posture_ai.lab.web_ui")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
