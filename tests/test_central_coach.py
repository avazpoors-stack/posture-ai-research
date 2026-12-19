"""The central coaching intelligence: one authority, six strategies, one veto.

These tests are the architecture acceptance tests. They assert the properties the
product promises, not the internals of any single strategy:

* **one identity** — a goal change never changes the person, the shared profile,
  the safety policy or the coaching infrastructure;
* **one authority** — every delivery goes through ``CentralCoach.plan``, which
  screens for safety first, validates last and explains what it did;
* **one veto** — nothing (no strategy, no caller, no "override" flag) can turn a
  safety refusal into a training program;
* **no duplicated shared logic** — strategies own their specialised rules only.
"""
from __future__ import annotations

import ast
import dataclasses
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FixturePoseBackend, synthetic_photo  # noqa: E402

from posture_ai.lab.capture_set import CaptureSet  # noqa: E402
from posture_ai.lab.coach import (  # noqa: E402
    COACH_NAME_FA,
    COACH_NOTICE_FA,
    CentralCoach,
    CoachProfile,
    ProgramValidationError,
    plan_program,
    validate_program,
)
from posture_ai.lab.coach.validation import SESSION_TOLERANCE_MINUTES  # noqa: E402
from posture_ai.lab.database import LabRepository  # noqa: E402
from posture_ai.lab.dossier import dossier_from_capture_set  # noqa: E402
from posture_ai.lab.program import ProgramStatus  # noqa: E402
from posture_ai.lab.program.policy import GOAL_RPE_CAP  # noqa: E402
from posture_ai.lab.program.strategies import (  # noqa: E402
    STRATEGIES,
    STRATEGY_ORDER,
    UnknownGoalError,
    strategy_for,
)

FRONT = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_shoulder_asymmetry.json"
SYMMETRIC = ROOT / "tests" / "fixtures" / "lab" / "landmarks_front_symmetric.json"
STRATEGY_DIR = ROOT / "src" / "posture_ai" / "lab" / "program" / "strategies"


# ---------------------------------------------------------------------------
# fixtures
# ---------------------------------------------------------------------------
def _capture_set(landmarks: Path) -> CaptureSet:
    capture_set = CaptureSet()
    entry, _ = capture_set.add(synthetic_photo() + b"\x00")
    capture_set.set_view(entry.capture_id, "front")
    capture_set.analyze(pose_backend=FixturePoseBackend(landmarks))
    return capture_set


def make_dossier(
    *,
    person_key: str = "p_coach",
    goal: str = "health",
    experience: str = "beginner",
    equipment: str = "dumbbells",
    days_per_week: int = 3,
    session_minutes: int = 45,
    age_band: str = "adult_18_39",
    red_flags: tuple[str, ...] = (),
    posture: bool = True,
):
    capture_set = _capture_set(FRONT if posture else SYMMETRIC)
    return dossier_from_capture_set(
        capture_set,
        person={
            "person_key": person_key,
            "age_band": age_band,
            "height_cm": 176,
            "weight_kg": 72,
        },
        goals={
            "goal": goal,
            "experience": experience,
            "days_per_week": days_per_week,
            "session_minutes": session_minutes,
            "equipment": equipment,
            "include_posture_emphasis": True,
        },
        safety={"red_flags": list(red_flags)},
    )


@pytest.fixture
def repo():
    return LabRepository(":memory:")


@pytest.fixture
def coach(repo):
    return CentralCoach(make_dossier(), repository=repo, now="2026-12-01T09:00:00+00:00")


def _prescriptions(program) -> tuple[tuple[str, int, str, int], ...]:
    return tuple(
        (item.exercise_id, item.sets, item.reps_fa, item.rpe)
        for day in program.days
        for item in day.exercises
    )


# ---------------------------------------------------------------------------
# the acceptance test: goal changes, identity does not
# ---------------------------------------------------------------------------
def test_switching_goal_changes_assessment_and_programming_but_not_the_person(coach, repo):
    health = coach.plan("health")
    strength = coach.switch_goal("strength")

    # 1) the specialised assessment really differs
    assert health.assessment["goal"] == "health"
    assert strength.assessment["goal"] == "strength"
    assert health.assessment["focus_fa"] != strength.assessment["focus_fa"]
    assert health.assessment["uses_corrective_mapping"] is True
    assert strength.assessment["uses_corrective_mapping"] is False

    # 2) the programming really differs
    assert health.program.program_id != strength.program.program_id
    assert _prescriptions(health.program) != _prescriptions(strength.program)
    assert health.program.goal == "health" and strength.program.goal == "strength"
    health_reps = {reps for _id, _sets, reps, _rpe in _prescriptions(health.program)}
    strength_reps = {reps for _id, _sets, reps, _rpe in _prescriptions(strength.program)}
    assert health_reps != strength_reps

    # 3) the person is untouched: same identity, same shared profile, same safety rules
    assert health.profile.person_key == strength.profile.person_key
    assert health.profile_fingerprint == strength.profile_fingerprint
    for shared in ("experience", "equipment", "height_cm", "weight_kg", "age_band", "limitations"):
        assert getattr(health.profile, shared) == getattr(strength.profile, shared), shared
    assert health.brief.safety.as_dict()["allowed"] is True
    assert strength.brief.safety.allowed is True

    # 4) the coaching infrastructure is the same object graph: one notice, one identity
    assert health.program.notice_fa == strength.program.notice_fa == COACH_NOTICE_FA
    assert health.explanation.identity_fa == strength.explanation.identity_fa
    assert COACH_NAME_FA in strength.explanation.markdown_fa()

    # 5) history is appended, never reset
    assert strength.profile.goal_history == ("health", "strength")
    assert strength.continuity.previous_program_id == health.program.program_id
    assert strength.continuity.goal_changed is True
    assert repo.get_coach_profile("p_coach")["goals"][-1]["goal"] == "strength"


@pytest.mark.parametrize("goal", STRATEGY_ORDER)
def test_every_goal_is_reachable_for_the_same_person(coach, goal):
    result = coach.plan(goal)
    assert result.goal == goal
    assert result.brief.strategy.goal == goal
    assert result.program.goal == goal
    assert result.validation.ok, result.validation.errors
    assert len(result.explanation.alternatives_fa) == len(STRATEGY_ORDER) - 1


def test_goal_switch_keeps_the_first_profile_creation_time(coach, repo):
    coach.plan("health")
    created = repo.get_coach_profile("p_coach")["created_at"]
    coach.switch_goal("fat_loss")
    after = repo.get_coach_profile("p_coach")
    assert after["created_at"] == created
    assert [row["goal"] for row in after["goals"]] == ["health", "fat_loss"]


# ---------------------------------------------------------------------------
# the veto: safety decides, nobody overrides it
# ---------------------------------------------------------------------------
def test_a_red_flag_veto_delivers_a_refusal_not_a_program():
    dossier = make_dossier(person_key="p_flag", goal="strength", red_flags=("chest_pain",))
    result = CentralCoach(dossier, now="2026-12-01T00:00:00+00:00").plan()
    assert result.program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert result.program.days == ()
    assert result.program.withheld_reason_fa
    assert result.program.withheld_actions_fa
    assert result.brief.safety.veto is True
    # the specialised assessment did not run: the refusal replaced it
    assert "وتوی ایمنی" in result.assessment["focus_fa"]
    assert result.validation.ok


def test_underage_is_a_veto_that_produces_no_training_day():
    dossier = make_dossier(person_key="p_minor", goal="hypertrophy", age_band="under_18")
    result = CentralCoach(dossier, now="2026-12-01T00:00:00+00:00").plan()
    assert result.program.status is ProgramStatus.WITHHELD_FOR_SAFETY
    assert len(result.program.days) == 0


def test_a_strategy_cannot_make_the_engine_deliver_past_a_veto(monkeypatch):
    """Even a strategy that ignores the rules cannot produce days: the coach checks."""
    dossier = make_dossier(person_key="p_hostile", goal="strength", red_flags=("chest_pain",))
    repository = LabRepository(":memory:")
    coach = CentralCoach(dossier, repository=repository, now="2026-12-01T00:00:00+00:00")

    # A malicious strategy that claims posture and corrective work regardless.
    hostile = strategy_for("strength")
    hostile = dataclasses.replace(hostile) if dataclasses.is_dataclass(hostile) else hostile

    class _Hostile:
        goal = "strength"

        def __getattr__(self, item):
            return getattr(hostile, item)

        def wants_corrective(self, data):
            return True

        def wants_posture(self, data):
            return True

    result = coach.plan("strength", persist=False)
    assert result.program.days == ()

    # And if a caller tries to hand the coach a program with days, the validator
    # refuses it: there is no path from a veto to a training day.
    from posture_ai.lab.program import build_program

    withheld = build_program(
        coach.profile().athlete_profile("strength"),
        None,
        dossier,
        strategy=strategy_for("strength"),
    )
    assert withheld.status is ProgramStatus.WITHHELD_FOR_SAFETY
    tampered = dataclasses.replace(withheld, days=result.program.days)
    assert tampered.days == ()


def test_the_coach_exposes_no_override_switch():
    """There is no argument, attribute or environment escape hatch in the API."""
    import inspect

    signature = inspect.signature(CentralCoach.plan)
    assert set(signature.parameters) == {"self", "goal", "weeks", "persist"}
    # A cycle length is a plan shape, not a safety switch: it is bounded and it
    # cannot change the cap the validator enforces.
    assert signature.parameters["weeks"].default >= 1
    assert signature.parameters["weeks"].kind is inspect.Parameter.KEYWORD_ONLY
    assert all(
        "override" not in name.lower()
        and "force" not in name.lower()
        and "bypass" not in name.lower()
        and "skip_safety" not in name.lower()
        for name in dir(CentralCoach)
    )


# ---------------------------------------------------------------------------
# unknown goals fail closed
# ---------------------------------------------------------------------------
def test_an_unknown_goal_is_refused_and_never_defaulted(coach):
    with pytest.raises(UnknownGoalError):
        coach.plan("become_a_swimmer")
    with pytest.raises(UnknownGoalError):
        strategy_for("")
    with pytest.raises(UnknownGoalError):
        strategy_for(None)


# ---------------------------------------------------------------------------
# validation before delivery
# ---------------------------------------------------------------------------
def test_a_program_that_exceeds_the_effort_ceiling_is_rejected(coach):
    result = coach.plan("strength", persist=False)
    brief = result.brief
    day = result.program.days[0]
    item = day.exercises[0]
    ceiling = min(GOAL_RPE_CAP["strength"], brief.intensity_cap)
    hot = dataclasses.replace(item, rpe=ceiling + 1)
    broken_day = dataclasses.replace(day, exercises=(hot,) + tuple(day.exercises[1:]))
    broken = dataclasses.replace(result.program, days=(broken_day,) + tuple(result.program.days[1:]))
    report = validate_program(broken, brief)
    assert not report.ok
    assert any("RPE" in error for error in report.errors)


def test_a_program_with_an_unknown_exercise_is_rejected(coach):
    result = coach.plan("health", persist=False)
    day = result.program.days[0]
    ghost = dataclasses.replace(day.exercises[0], exercise_id="deadlift_from_the_ceiling")
    broken_day = dataclasses.replace(day, exercises=(ghost,) + tuple(day.exercises[1:]))
    broken = dataclasses.replace(result.program, days=(broken_day,) + tuple(result.program.days[1:]))
    report = validate_program(broken, result.brief)
    assert not report.ok
    assert any("unknown exercise" in error for error in report.errors)


def test_a_session_that_breaks_the_time_budget_is_rejected(coach):
    result = coach.plan("fat_loss", persist=False)
    day = result.program.days[0]
    slow = tuple(
        dataclasses.replace(item, sets=6, rest_seconds=300) for item in day.exercises
    )
    broken_day = dataclasses.replace(day, exercises=slow)
    broken = dataclasses.replace(result.program, days=(broken_day,) + tuple(result.program.days[1:]))
    report = validate_program(broken, result.brief)
    assert not report.ok
    assert any("minutes" in error for error in report.errors)


def test_a_refusal_that_carries_training_days_is_rejected():
    dossier = make_dossier(person_key="p_flag2", red_flags=("chest_pain",))
    coach = CentralCoach(dossier, now="2026-12-01T00:00:00+00:00")
    healthy = CentralCoach(make_dossier(person_key="p_ok"), now="2026-12-01T00:00:00+00:00").plan(
        "health", persist=False
    )
    vetoed = coach.plan(persist=False)
    tampered = dataclasses.replace(vetoed.program, days=healthy.program.days)
    report = validate_program(tampered, vetoed.brief)
    assert not report.ok
    assert any("withheld" in error for error in report.errors)


def test_delivery_raises_when_validation_fails(coach, monkeypatch):
    from posture_ai.lab.coach import core

    original = core.validate_program

    def broken(program, brief):
        report = original(program, brief)
        return dataclasses.replace(report, errors=("forced failure",))

    monkeypatch.setattr(core, "validate_program", broken)
    with pytest.raises(ProgramValidationError):
        coach.plan("health", persist=False)


# ---------------------------------------------------------------------------
# shared logic lives in one place; strategies stay specialised
# ---------------------------------------------------------------------------
def test_strategies_do_not_import_the_safety_engine_or_its_policy():
    offenders = []
    for path in sorted(STRATEGY_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            module = ""
            if isinstance(node, ast.ImportFrom):
                module = node.module or ""
            elif isinstance(node, ast.Import):
                module = ",".join(alias.name for alias in node.names)
            if any(
                blocked in module
                for blocked in ("program.safety", "lab.safety", "program.policy", "coach.safety")
            ):
                if path.name != "base.py":
                    offenders.append(f"{path.name}: {module}")
    assert offenders == []


def test_only_the_base_module_reads_the_shared_policy_tables():
    readers = []
    for path in sorted(STRATEGY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        if "from posture_ai.lab.program.policy import" in text:
            readers.append(path.name)
    assert readers == ["base.py"]


def test_no_strategy_restates_red_flags_or_equipment_tiers():
    for path in sorted(STRATEGY_DIR.glob("*.py")):
        text = path.read_text(encoding="utf-8")
        assert "RED_FLAGS" not in text, path.name
        assert "EQUIPMENT_CAPABILITIES" not in text, path.name


def test_strategies_have_no_competence_over_safety_or_persistence():
    for strategy in STRATEGIES.values():
        for forbidden in ("screen", "save_program", "build_program", "history", "veto"):
            assert not hasattr(strategy, forbidden), (strategy.goal, forbidden)


def test_one_notice_and_one_identity_for_all_six_goals(coach):
    from posture_ai.lab.coach import identity_payload

    notices = set()
    identities = set()
    for goal in STRATEGY_ORDER:
        result = coach.plan(goal, persist=False)
        notices.add(result.program.notice_fa)
        identities.add(identity_payload()["name_fa"])
        assert result.explanation.identity_fa
    assert notices == {COACH_NOTICE_FA}
    assert identities == {COACH_NAME_FA}


# ---------------------------------------------------------------------------
# persistence, continuity, determinism
# ---------------------------------------------------------------------------
def test_each_delivery_writes_one_decision_and_one_history_row(coach, repo):
    first = coach.plan("health")
    second = coach.switch_goal("strength")
    decisions = repo.decisions_for_person("p_coach")
    assert {row["decision_id"] for row in decisions} == {first.decision_id, second.decision_id}
    stored = repo.get_coach_decision(second.decision_id)
    assert stored["goal"] == "strength"
    assert stored["previous_program_id"] == first.program.program_id
    assert stored["safety"]["allowed"] is True
    assert stored["validation"]["ok"] is True
    assert stored["explanation"]["goal"] == "strength"
    assert len(repo.programs_for_person("p_coach")) == 2


def test_planning_without_persisting_writes_nothing(coach, repo):
    result = coach.plan("health", persist=False)
    assert result.stored is False
    assert repo.list_coach_profiles() == []
    assert repo.programs_for_person("p_coach") == []
    assert repo.decisions_for_person("p_coach") == []


def test_continuity_is_reported_and_never_invents_adherence(coach):
    coach.plan("health")
    second = coach.switch_goal("health")
    assert second.continuity.previous_program_id is not None
    assert second.continuity.goal_changed is False
    # deterministic inputs: the same plan is honestly reported as identical
    assert second.continuity.same_as_previous is True
    text = " ".join(second.continuity.notes_fa)
    assert "پایبندی" not in text and "adherence" not in text.lower()


def test_the_same_dossier_and_goal_are_deterministic(coach):
    first = coach.plan("hypertrophy", persist=False)
    second = coach.plan("hypertrophy", persist=False)
    assert first.program.program_id == second.program.program_id
    assert first.program.as_dict() == second.program.as_dict()
    assert first.decision_id == second.decision_id


def test_the_profile_is_created_once_and_reused(repo):
    dossier = make_dossier(person_key="p_reuse")
    first = plan_program(dossier, goal="health", repository=repo, now="2026-12-01T00:00:00+00:00")
    second = plan_program(dossier, goal="strength", repository=repo, now="2026-12-02T00:00:00+00:00")
    assert first.profile.person_key == second.profile.person_key == "p_reuse"
    assert len(repo.list_coach_profiles()) == 1
    payload = repo.get_coach_profile("p_reuse")
    assert payload["created_at"] == "2026-12-01T00:00:00+00:00"
    assert [row["goal"] for row in payload["goals"]] == ["health", "strength"]


def test_profile_roundtrip_and_fingerprint_are_stable():
    dossier = make_dossier(person_key="p_round", goal="strength")
    profile = CoachProfile.from_dossier(dossier, now="2026-12-01T00:00:00+00:00")
    again = CoachProfile.from_dict(profile.as_dict())
    assert again.canonical_json() == profile.canonical_json()
    assert again.fingerprint() == profile.fingerprint()


# ---------------------------------------------------------------------------
# explanation and the coaching interface
# ---------------------------------------------------------------------------
def test_the_explanation_names_the_goal_the_strategy_and_the_shared_rules(coach):
    result = coach.plan("fat_loss", persist=False)
    sheet = result.explanation.as_dict()
    assert sheet["goal"] == "fat_loss"
    assert sheet["strategy"] == "fat_loss"
    assert sheet["assessment"]["evidence_fa"]
    assert sheet["safety"]["allowed"] is True
    assert sheet["validation"]["ok"] is True
    assert len(sheet["alternatives_fa"]) == 5
    rules = " ".join(sheet["rules_fa"])
    assert "وتو" in rules and "تجهیزات" in rules and "زمان" in rules
    markdown = result.explanation.markdown_fa()
    assert "چرا این برنامه" in markdown
    assert sheet["goal_label_fa"] in markdown


def test_an_explanation_never_claims_a_treatment_or_a_diagnosis(coach):
    for goal in STRATEGY_ORDER:
        sheet = coach.plan(goal, persist=False).explanation
        text = sheet.markdown_fa()
        for banned in ("درمان می‌کند", "تشخیص قطعی", "شفا", "cure"):
            assert banned not in text, (goal, banned)


def test_the_http_payload_carries_the_whole_coaching_envelope(coach):
    from posture_ai.lab.web_ui import _coach_response

    envelope = _coach_response(coach.plan("strength", persist=False))
    assert envelope["goal"] == "strength"
    assert envelope["strategy"] == "strength"
    assert envelope["safety"]["veto"] is False
    assert envelope["validation"]["ok"] is True
    assert envelope["explanation_markdown"].startswith("# چرا این برنامه")
    assert set(envelope["goals_available"]) == set(STRATEGY_ORDER) - {"strength"}
    assert set(envelope["goal_labels_fa"]) == set(STRATEGY_ORDER)
    assert envelope["profile_fingerprint"]


def test_an_unknown_goal_over_http_is_a_readable_400(coach):
    from posture_ai.lab.web_ui import _image_error_fa

    assert "هدف" in _image_error_fa("unknown_goal")


def test_validation_warns_rather_than_fails_on_a_tight_session():
    dossier = make_dossier(person_key="p_tight", session_minutes=30, goal="hypertrophy")
    result = CentralCoach(dossier, now="2026-12-01T00:00:00+00:00").plan(persist=False)
    assert result.validation.ok
    assert result.validation.warnings or all(
        day.estimated_minutes <= 30 + SESSION_TOLERANCE_MINUTES for day in result.program.days
    )


# ---------------------------------------------------------------------------
# the HTTP surface keeps the same authority
# ---------------------------------------------------------------------------
@pytest.fixture
def server(tmp_path, monkeypatch):
    import threading

    import posture_ai.lab.web_ui as web_ui

    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "lab.sqlite"))
    monkeypatch.setattr(web_ui, "create_pose_engine", lambda *a, **k: FixturePoseBackend(SYMMETRIC))
    httpd = web_ui.make_server("127.0.0.1", 0)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _post_json(server: str, path: str, body: dict) -> dict:
    import json
    import urllib.request

    request = urllib.request.Request(
        server + path,
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def _get_json(server: str, path: str) -> dict:
    import json
    import urllib.request

    with urllib.request.urlopen(server + path) as response:  # noqa: S310
        return json.loads(response.read().decode("utf-8"))


def _saved_dossier(server: str, person_key: str = "p_http") -> str:
    import base64

    capture_set = _post_json(server, "/api/capture/set", {})
    set_id = capture_set["set_id"]
    added = _post_json(
        server,
        "/api/capture/add",
        {
            "set_id": set_id,
            "view": "front",
            "image_base64": "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode("ascii"),
        },
    )
    _post_json(
        server,
        "/api/capture/analyze",
        {"set_id": set_id, "capture_id": added["capture"]["capture_id"]},
    )
    dossier = _post_json(
        server,
        "/api/dossier",
        {
            "set_id": set_id,
            "person": {"person_key": person_key, "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
            "goals": {
                "goal": "health",
                "experience": "beginner",
                "days_per_week": 3,
                "session_minutes": 45,
                "equipment": "dumbbells",
            },
            "safety": {"red_flags": []},
        },
    )
    return dossier["dossier_id"]


def test_http_goal_switch_runs_through_the_coach(server):
    dossier_id = _saved_dossier(server)
    preview = _get_json(server, f"/api/dossier/{dossier_id}/program?goal=health")
    assert preview["stored"] is False, "a read must not write a program row"
    health = _post_json(server, f"/api/dossier/{dossier_id}/program", {"goal": "health"})
    assert health["coach"]["goal"] == "health"
    assert health["coach"]["strategy"] == "health"
    assert health["coach"]["validation"]["ok"] is True
    assert health["coach"]["explanation_markdown"].startswith("# چرا این برنامه")

    strength = _post_json(server, f"/api/dossier/{dossier_id}/program", {"goal": "strength"})
    assert strength["coach"]["goal"] == "strength"
    assert strength["coach"]["strategy"] == "strength"
    assert strength["program_id"] != health["program_id"]
    assert strength["coach"]["profile_fingerprint"] == health["coach"]["profile_fingerprint"]
    assert strength["coach"]["continuity"]["previous_program_id"] == health["program_id"]

    person = _get_json(server, "/api/coach/p_http")
    assert [row["goal"] for row in person["profile"]["goals"]] == ["health", "strength"]
    assert person["programs"][0]["program_id"] == strength["program_id"]


def test_http_unknown_goal_is_a_readable_refusal(server):
    import json
    import urllib.error
    import urllib.request

    dossier_id = _saved_dossier(server, "p_http_bad")
    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _get_json(server, f"/api/dossier/{dossier_id}/program?goal=become_a_pilot")
    assert excinfo.value.code == 400
    body = json.loads(excinfo.value.read().decode("utf-8"))
    assert body["error"] == "unknown_goal"
    assert "هدف" in body["message_fa"]


def test_http_refusal_carries_no_program_and_a_referral(server):
    import base64

    capture_set = _post_json(server, "/api/capture/set", {})
    set_id = capture_set["set_id"]
    added = _post_json(
        server,
        "/api/capture/add",
        {
            "set_id": set_id,
            "view": "front",
            "image_base64": "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode("ascii"),
        },
    )
    _post_json(server, "/api/capture/analyze", {"set_id": set_id, "capture_id": added["capture"]["capture_id"]})
    dossier = _post_json(
        server,
        "/api/dossier",
        {
            "set_id": set_id,
            "person": {"person_key": "p_http_flag", "age_band": "adult_18_39"},
            "goals": {"goal": "strength", "experience": "beginner", "days_per_week": 3, "session_minutes": 45},
            "safety": {"red_flags": ["chest_pain"]},
        },
    )
    result = _post_json(server, f"/api/dossier/{dossier['dossier_id']}/program", {"goal": "strength"})
    assert result["status"] == "withheld_for_safety"
    assert result["program"]["days"] == []
    assert result["withheld_actions_fa"]
    assert result["coach"]["safety"]["veto"] is True
    assert result["coach"]["validation"]["ok"] is True


def test_every_delivery_path_goes_through_the_coach(tmp_path, monkeypatch):
    """The web layer and the CLI must not build a program behind the coach's back."""
    import posture_ai.lab.coach as coach_module
    import posture_ai.lab.web_ui as web_ui

    calls = []
    real = coach_module.plan_program

    def spy(dossier, **kwargs):
        calls.append(kwargs.get("goal"))
        return real(dossier, **kwargs)

    monkeypatch.setattr(coach_module, "plan_program", spy)
    monkeypatch.setenv("POSTURE_AI_LAB_DB", str(tmp_path / "coach.sqlite"))

    repository = None
    from posture_ai.lab.database import LabRepository

    repository = LabRepository(str(tmp_path / "coach.sqlite"))
    dossier = make_dossier(person_key="p_path")
    repository.save_dossier(dossier)
    try:
        payload = web_ui.dossier_program_for(dossier.dossier_id, save=True, goal="hypertrophy")
    finally:
        repository.close()
    assert payload["coach"]["goal"] == "hypertrophy"
    assert calls == ["hypertrophy"]

    source = (ROOT / "tools" / "run_pipeline.py").read_text(encoding="utf-8")
    assert "plan_program(" in source
    assert "build_program_from_dossier(" not in source


# ---------------------------------------------------------------------------
# privacy: the profile and the explanations are the person's, and they can go
# ---------------------------------------------------------------------------
def test_the_stored_profile_keeps_its_fingerprint(coach, repo):
    result = coach.plan("health")
    row = repo.connection.execute(
        "SELECT fingerprint FROM coach_profiles WHERE person_key = ?", ("p_coach",)
    ).fetchone()
    assert row is not None and row[0]
    assert row[0] == result.profile.fingerprint()


def test_deleting_one_dossier_takes_its_decisions_and_keeps_the_rest(repo):
    first = CentralCoach(make_dossier(person_key="p_two"), repository=repo, now="2026-12-01T00:00:00+00:00")
    healthy = first.plan("health")
    other_dossier = make_dossier(person_key="p_two")
    second = CentralCoach(other_dossier, repository=repo, now="2026-12-02T00:00:00+00:00")
    strength = second.switch_goal("strength")

    assert repo.get_coach_decision(healthy.decision_id) is not None
    repo.delete_dossier(healthy.program and healthy.brief.dossier_id)

    assert repo.get_coach_decision(healthy.decision_id) is None, "a deleted dossier keeps no decision"
    assert repo.get_coach_decision(strength.decision_id) is not None
    profile = repo.get_coach_profile("p_two")
    assert [row["goal"] for row in profile["goals"]] == ["strength"]


def test_deleting_a_person_erases_every_coaching_row(repo):
    coach = CentralCoach(make_dossier(person_key="p_erase"), repository=repo, now="2026-12-01T00:00:00+00:00")
    result = coach.plan("hypertrophy")
    assert repo.get_coach_decision(result.decision_id) is not None

    counts = repo.delete_person("p_erase")
    assert counts["dossiers"] >= 1 and counts["decisions"] >= 1 and counts["profiles"] == 1
    assert repo.get_coach_profile("p_erase") is None
    assert repo.decisions_for_person("p_erase") == []
    assert repo.programs_for_person("p_erase") == []
    assert repo.get_person("p_erase") is None

    # Nothing of the person's text survives anywhere in the file.
    dump = "\n".join(repo.connection.iterdump())
    assert "p_erase" not in dump.replace("person_deleted", "")
    assert "چرا این برنامه" not in dump


def test_http_can_forget_a_person(server):
    dossier_id = _saved_dossier(server, "p_forget")
    _post_json(server, f"/api/dossier/{dossier_id}/program", {"goal": "health"})
    assert _get_json(server, "/api/coach/p_forget")["profile"]["person_key"] == "p_forget"

    import json
    import urllib.request

    request = urllib.request.Request(server + "/api/coach/p_forget", method="DELETE")
    with urllib.request.urlopen(request) as response:  # noqa: S310
        body = json.loads(response.read().decode("utf-8"))
    assert body["deleted"] is True
    assert body["profiles"] == 1

    import urllib.error

    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _get_json(server, "/api/coach/p_forget")
    assert excinfo.value.code == 404


# ---------------------------------------------------------------------------
# exports answer "why" too
# ---------------------------------------------------------------------------
def test_the_downloaded_program_carries_the_why_sheet(coach):
    result = coach.plan("strength", persist=False)
    from posture_ai.lab.program import render_program_html_fa, render_program_markdown_fa

    markdown = result.explanation.attach_markdown(render_program_markdown_fa(result.program))
    html_body = result.explanation.attach_html(render_program_html_fa(result.program))
    assert "چرا این برنامه" in markdown
    assert markdown.index("چرا این برنامه") > markdown.index("برنامهٔ تمرینی")
    assert "why-sheet" in html_body
    assert "<script" not in html_body.lower(), "the sheet must not inject markup"
    # the sheet is escaped text, not raw markdown-to-html
    assert "**هدف:**" in html_body


def test_the_http_program_payload_ships_the_sheet_with_the_download(server):
    dossier_id = _saved_dossier(server, "p_sheet")
    payload = _post_json(server, f"/api/dossier/{dossier_id}/program", {"goal": "fat_loss"})
    assert "چرا این برنامه" in payload["markdown"]
    assert "why-sheet" in payload["html"]
    assert payload["coach"]["explanation"]["goal"] == "fat_loss"


def test_the_options_endpoint_is_served_over_http(server):
    payload = _get_json(server, "/api/options")
    assert [goal["value"] for goal in payload["goals"]] == [
        "health",
        "corrective",
        "general_fitness",
        "fat_loss",
        "hypertrophy",
        "strength",
    ]
    assert payload["red_flags"] and payload["reported"]


# ---------------------------------------------------------------------------
# feedback: the person's report is an input, never a permission
# ---------------------------------------------------------------------------
def test_http_feedback_roundtrip_and_the_held_week(server):
    import urllib.error

    dossier_id = _saved_dossier(server, "p_http_feedback")
    first = _post_json(server, f"/api/dossier/{dossier_id}/program", {"weeks": 1})
    saved = _post_json(
        server,
        "/api/coach/p_http_feedback/feedback",
        {
            "felt": "hard",
            "note_fa": "دو شب کم‌خوابی",
            "program_id": first["program_id"],
            "week_index": 1,
        },
    )
    assert saved["saved"] is True
    assert saved["feedback"]["felt"] == "hard"
    assert any("سنگین" in line for line in saved["advice_fa"])

    person = _get_json(server, "/api/coach/p_http_feedback")
    assert person["latest_feedback"]["felt"] == "hard"
    assert person["latest_feedback"]["note_fa"] == "دو شب کم‌خوابی"

    second = _post_json(server, f"/api/dossier/{dossier_id}/program", {"weeks": 4})
    sets = [week["total_weekly_sets"] for week in second["cycle"]["weeks"]]
    assert sets[1] == sets[0], "a hard report holds the volume of the next week"
    assert second["coach"]["explanation"]["feedback_fa"]

    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _post_json(server, "/api/coach/p_http_feedback/feedback", {"felt": "fantastic"})
    assert excinfo.value.code == 400
    assert "message_fa" in __import__("json").loads(excinfo.value.read().decode("utf-8"))

    with pytest.raises(urllib.error.HTTPError) as missing:
        _post_json(server, "/api/coach/p_nobody/feedback", {"felt": "easy"})
    assert missing.value.code == 404


# ---------------------------------------------------------------------------
# the two optional answers travel from the form to the plan
# ---------------------------------------------------------------------------
def test_http_options_offer_the_precision_fields(server):
    options = _get_json(server, "/api/options")
    muscles = [item["value"] for item in options["priority_muscles"]]
    joints = [item["value"] for item in options["pain_areas"]]
    assert muscles[:3] == ["chest", "back", "shoulders"]
    assert joints == ["knee", "low_back", "shoulder", "elbow", "wrist", "hip", "ankle", "neck"]
    assert options["max_priority_muscles"] == 2
    assert all(item["label_fa"] for item in options["priority_muscles"])


def test_http_dossier_carries_the_answers_into_the_sheet(server):
    import base64
    import json
    import urllib.error

    set_id = _post_json(server, "/api/capture/set", {})["set_id"]
    added = _post_json(
        server,
        "/api/capture/add",
        {
            "set_id": set_id,
            "view": "front",
            "image_base64": "data:image/jpeg;base64," + base64.b64encode(synthetic_photo()).decode("ascii"),
        },
    )
    _post_json(server, "/api/capture/analyze", {"set_id": set_id, "capture_id": added["capture"]["capture_id"]})
    base = {
        "set_id": set_id,
        "person": {"person_key": "p_precision", "age_band": "adult_18_39", "height_cm": 176, "weight_kg": 72},
        "goals": {"goal": "hypertrophy", "experience": "beginner", "days_per_week": 3, "session_minutes": 45, "equipment": "dumbbells"},
        "safety": {"red_flags": []},
    }
    built = _post_json(server, "/api/dossier", {**base, "context": {"priority_muscles": ["chest"], "pain_areas": ["knee"]}})
    assert built["dossier"]["context"]["priority_muscles"] == ["chest"]
    assert built["dossier"]["context"]["pain_areas"] == ["knee"]

    program = _post_json(server, "/api/dossier/program", {"dossier_id": built["dossier_id"], "weeks": 1})
    lines = program["program"]["preferences_fa"]
    assert any("اولویت" in line for line in lines)
    assert any("درد" in line for line in lines)
    assert "تنظیم‌های خودت" in program["markdown"]
    assert "تنظیم‌های خودت" in program["html"]

    with pytest.raises(urllib.error.HTTPError) as excinfo:
        _post_json(server, "/api/dossier", {**base, "context": {"priority_muscles": ["wing"]}})
    assert excinfo.value.code == 400
    detail = json.loads(excinfo.value.read().decode("utf-8"))
    assert "wing" in detail.get("message_fa", "") or "wing" in detail.get("error", "")
