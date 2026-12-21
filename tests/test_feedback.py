"""The feedback loop: the person speaks, the coach listens, the safety rule stays.

Four words and one sentence are stored; the next plan reads them; a report of
"hard" or "pain" holds the volume instead of adding a set; and nothing in this
loop can raise an effort cap, skip a red flag or turn a report into a diagnosis.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FixturePoseBackend, synthetic_photo  # noqa: E402

from posture_ai.lab.capture_set import CaptureSet  # noqa: E402
from posture_ai.lab.coach import CentralCoach, plan_program  # noqa: E402
from posture_ai.lab.coach.feedback import (  # noqa: E402
    FEELINGS,
    SessionFeedback,
    feedback_advice_fa,
    hold_ramp,
    normalize_felt,
)
from posture_ai.lab.database import LabRepository  # noqa: E402
from posture_ai.lab.dossier import dossier_from_capture_set  # noqa: E402

FRONT = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_shoulder_asymmetry.json"


def make_dossier(*, person_key: str = "p_feedback", red_flags: tuple[str, ...] = ()):  # noqa: ANN001
    capture_set = CaptureSet()
    entry, _ = capture_set.add(synthetic_photo() + b"\x00")
    capture_set.set_view(entry.capture_id, "front")
    capture_set.analyze(pose_backend=FixturePoseBackend(FRONT))
    return dossier_from_capture_set(
        capture_set,
        person={"person_key": person_key, "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
        goals={
            "goal": "hypertrophy",
            "experience": "beginner",
            "days_per_week": 3,
            "session_minutes": 45,
            "equipment": "dumbbells",
        },
        safety={"red_flags": list(red_flags)},
    )


@pytest.fixture
def repo():
    return LabRepository(":memory:")


@pytest.fixture
def coach(repo):
    return CentralCoach(make_dossier(), repository=repo, now="2026-12-01T09:00:00+00:00")


# ---------------------------------------------------------------------------
# the vocabulary
# ---------------------------------------------------------------------------
def test_the_vocabulary_is_four_words_and_nothing_else():
    assert FEELINGS == ("easy", "right", "hard", "pain")
    assert normalize_felt(" too hard ") == "hard"
    assert normalize_felt("PAIN") == "pain"
    assert normalize_felt("heavy") == "hard"
    assert SessionFeedback.from_row({"felt": "easy"}).label_fa == "سبک بود"


def test_a_free_text_feeling_cannot_be_stored(repo):
    repo.save_dossier(make_dossier())
    with pytest.raises(ValueError):
        repo.save_feedback("p_feedback", "I feel amazing")
    with pytest.raises(ValueError):
        repo.save_feedback("", "easy")
    with pytest.raises(ValueError):
        repo.save_feedback("p_feedback", "easy", note_fa="x" * 501)


def test_feedback_is_stored_with_its_program_and_week(repo, coach):
    result = coach.plan(weeks=4)
    row = repo.save_feedback(
        "p_feedback",
        "hard",
        program_id=result.program.program_id,
        week_index=2,
        note_fa="  خواب کم بود  ",
        occurred_at="2026-12-02T18:00:00+00:00",
    )
    assert row["felt"] == "hard" and row["week_index"] == 2
    assert row["note_fa"] == "خواب کم بود", "the sentence is trimmed, not parsed"
    latest = repo.latest_feedback("p_feedback")
    assert latest["feedback_id"] == row["feedback_id"]
    assert repo.feedback_for_person("p_feedback")[0]["felt"] == "hard"


def test_feedback_is_erased_with_the_person(repo, coach):
    coach.plan(weeks=1)
    repo.save_feedback("p_feedback", "pain", note_fa="زانو صدا می‌داد")
    assert repo.latest_feedback("p_feedback") is not None
    counts = repo.delete_person("p_feedback")
    assert counts["feedback"] == 1
    assert repo.feedback_for_person("p_feedback") == []
    dump = "\n".join(repo.connection.iterdump())
    assert "زانو صدا می‌داد" not in dump


# ---------------------------------------------------------------------------
# what the coach does with it
# ---------------------------------------------------------------------------
def test_a_hard_week_holds_the_volume_instead_of_ramping(repo, coach):
    coach.plan(weeks=1)
    repo.save_feedback("p_feedback", "hard")
    result = coach.plan(weeks=4)
    assert result.cycle is not None
    sets = result.cycle.weekly_sets
    assert sets[1] == sets[0], "a hard week must not be followed by a bigger one"
    assert all("تثبیت" in week.week_label_fa for week in result.cycle.weeks[1:-1])
    assert result.cycle.deload.total_weekly_sets < sets[0], "the deload still arrives"


def test_an_easy_week_keeps_the_normal_wave(repo, coach):
    coach.plan(weeks=1)
    repo.save_feedback("p_feedback", "easy")
    result = coach.plan(weeks=4)
    assert result.cycle.weekly_sets[1] > result.cycle.weekly_sets[0]
    assert hold_ramp(SessionFeedback.from_row(repo.latest_feedback("p_feedback"))) is False


def test_pain_holds_volume_and_gives_words_not_a_diagnosis(repo, coach):
    coach.plan(weeks=1)
    repo.save_feedback("p_feedback", "pain", note_fa="شانهٔ راست")
    result = coach.plan(weeks=4)
    advice = result.explanation.feedback_fa
    text = " ".join(advice)
    assert "درد" in text
    assert "ارزیابی تازه" in text, "the person is sent to an assessment, not a label"
    for forbidden in ("تشخیص", "درمان", "بیماری"):
        assert forbidden not in text
    assert result.cycle.weekly_sets[1] == result.cycle.weekly_sets[0]


def test_feedback_cannot_override_a_red_flag(repo):
    result = plan_program(
        make_dossier(red_flags=("chest_pain",)),
        weeks=4,
        repository=repo,
        persist=False,
    )
    repo.save_feedback("p_feedback", "easy")
    again = plan_program(
        make_dossier(red_flags=("chest_pain",)),
        weeks=4,
        repository=repo,
        persist=False,
    )
    assert result.program.status.value == "withheld_for_safety"
    assert again.program.status.value == "withheld_for_safety"
    assert again.cycle is not None and all(
        week.status.value == "withheld_for_safety" for week in again.cycle.weeks
    )


def test_feedback_never_raises_the_effort_cap(repo, coach):
    coach.plan(weeks=1)
    repo.save_feedback("p_feedback", "easy")
    result = coach.plan(weeks=4)
    for week in result.cycle.weeks:
        assert max(item.rpe for day in week.days for item in day.exercises) <= 8


def test_the_sheet_reports_the_last_feedback(coach, repo):
    coach.plan(weeks=1)
    repo.save_feedback("p_feedback", "right", note_fa="تمیز اجرا شد")
    result = coach.plan(weeks=2)
    assert result.feedback is not None and result.feedback.felt == "right"
    sheet = result.explanation.attach_markdown("# برنامه")
    assert "بازخورد جلسهٔ قبل" in sheet
    assert "درست بود" in sheet
    assert "تمیز اجرا شد" in sheet


def test_no_feedback_means_no_feedback_section(coach):
    result = coach.plan(weeks=1)
    assert result.feedback is None
    assert result.explanation.feedback_fa == ()


def test_advice_is_empty_without_a_report():
    assert feedback_advice_fa(None) == ()
    assert hold_ramp(None) is False

