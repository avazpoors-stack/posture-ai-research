"""The shared evidence schema must enforce the mission's honesty rules in code.

Every test here targets a rule that would otherwise exist only as a sentence in a
document: geometry owns numbers, confidence is qualitative, an unevaluated metric
has no value, an unseen landmark is not drawable, and a language model cannot
state a measurement.
"""
from __future__ import annotations

import dataclasses
import re
from pathlib import Path

import pytest

from posture_ai.lab.contracts import (
    Landmark,
    LandmarkSet,
    Measurement,
    MeasurementStatus,
)
from posture_ai.lab.evidence import (
    FRAMING_STATUS_BY_CODE,
    AssessmentStatus,
    ConfidenceLevel,
    EvidenceBasis,
    EvidenceSource,
    FramingEvidence,
    FramingStatus,
    GeometryEvidence,
    LandmarkEvidence,
    MetricEvidence,
    OcclusionEvidence,
    ViewEvidence,
    VisionEvidence,
    VisionObservation,
    framing_status_from,
    metric_contracts,
    to_jsonable,
)
from posture_ai.lab.multiview.catalog import CATALOG
from posture_ai.lab.multiview.views import reason_status_pairs

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE_SRC = ROOT / "src" / "posture_ai" / "lab" / "evidence.py"
DOC = ROOT / "docs" / "MULTIVIEW_V2_ARCHITECTURE_FA.md"


# --------------------------------------------------------------------------- #
# Vocabulary                                                                   #
# --------------------------------------------------------------------------- #


def test_assessment_status_is_exactly_the_five_mission_states():
    assert {status.value for status in AssessmentStatus} == {
        "ASSESSED",
        "NOT_EVALUABLE",
        "INSUFFICIENT_EVIDENCE",
        "CONFLICTING_EVIDENCE",
        "UNSUPPORTED_VIEW",
    }
    assert AssessmentStatus.ASSESSED.allows_value
    for status in AssessmentStatus:
        if status is not AssessmentStatus.ASSESSED:
            assert not status.allows_value, status
        assert status.label_fa  # every state is speakable


def test_confidence_is_qualitative_only():
    assert [level.value for level in ConfidenceLevel] == ["HIGH", "MODERATE", "LOW"]
    # No numeric confidence may be offered by the enum at all.
    assert not any(isinstance(level.value, (int, float)) for level in ConfidenceLevel)


def test_no_schema_field_accepts_a_numeric_confidence():
    numeric_types = (int, float)
    for cls in (MetricEvidence, ViewEvidence):
        annotations = {f.name: f.type for f in dataclasses.fields(cls)}
        assert "confidence" in annotations
        for name, annotation in annotations.items():
            if "confidence" in name:
                assert annotation in {"Optional[ConfidenceLevel]", "ConfidenceLevel"}, (cls, name, annotation)
        for f in dataclasses.fields(cls):
            if f.default is not dataclasses.MISSING:
                assert not isinstance(f.default, numeric_types) or f.name != "confidence"


def test_the_schema_is_immutable():
    for cls in (
        LandmarkEvidence,
        FramingEvidence,
        OcclusionEvidence,
        GeometryEvidence,
        VisionObservation,
        VisionEvidence,
        MetricEvidence,
        ViewEvidence,
    ):
        assert cls.__dataclass_params__.frozen, cls


# --------------------------------------------------------------------------- #
# Landmarks: observed is not estimated                                         #
# --------------------------------------------------------------------------- #


def test_an_estimated_landmark_is_neither_drawable_nor_direct():
    hidden = Landmark(name="left_hip", x=0.4, y=0.6, visibility=0.55, presence=0.9)
    evidence = LandmarkEvidence.from_landmark(hidden, observed_min=0.70)
    assert evidence.state == "estimated"
    assert evidence.is_drawable is False
    assert evidence.basis is EvidenceBasis.UNCERTAIN


def test_an_observed_landmark_is_drawable_and_direct():
    seen = Landmark(name="left_shoulder", x=0.3, y=0.25, visibility=0.94, presence=0.98)
    evidence = LandmarkEvidence.from_landmark(seen, observed_min=0.70)
    assert evidence.state == "observed"
    assert evidence.is_drawable is True
    assert evidence.basis is EvidenceBasis.DIRECT


def test_a_landmark_the_model_never_returned_is_missing():
    evidence = LandmarkEvidence.missing_point("right_ankle")
    assert evidence.state == "missing"
    assert evidence.is_drawable is False
    assert evidence.x is None


def test_landmark_visibility_stays_within_the_unit_interval():
    with pytest.raises(ValueError):
        LandmarkEvidence(name="nose", visibility=1.4)
    with pytest.raises(ValueError):
        LandmarkEvidence(name="", visibility=0.5)


def test_view_evidence_derives_its_visibility_map_from_the_landmarks():
    observed = LandmarkEvidence.from_landmark(
        Landmark(name="nose", x=0.5, y=0.1, visibility=0.9), observed_min=0.7
    )
    hidden = LandmarkEvidence.missing_point("right_ear")
    view = ViewEvidence(session_id="s1", view="front", landmarks=(observed, hidden))
    assert view.landmark_visibility == {"nose": 0.9, "right_ear": 0.0}
    assert view.observed_landmarks == ("nose",)
    assert view.missing_landmarks == ("right_ear",)


# --------------------------------------------------------------------------- #
# Geometry owns the numbers                                                    #
# --------------------------------------------------------------------------- #


def _measurement(**overrides) -> Measurement:
    payload = dict(
        measurement_id="F01",
        name_fa="اختلاف ارتفاع شانه",
        unit="deg",
        status=MeasurementStatus.VALID,
        value=3.4,
        formula="...",
    )
    payload.update(overrides)
    return Measurement(**payload)


def test_a_valid_measurement_becomes_direct_geometry_evidence():
    evidence = GeometryEvidence.from_measurement(_measurement())
    assert evidence.is_valid
    assert evidence.basis is EvidenceBasis.DIRECT
    metric = MetricEvidence.from_geometry(evidence, view="front")
    assert metric.status is AssessmentStatus.ASSESSED
    assert metric.value == pytest.approx(3.4)
    assert metric.confidence is ConfidenceLevel.MODERATE  # never HIGH before validation


def test_a_blocked_measurement_keeps_its_reason_and_loses_its_number():
    blocked = _measurement(
        status=MeasurementStatus.NOT_ASSESSABLE,
        value=None,
        reason="landmark_estimated_not_observed:left_hip",
    )
    evidence = GeometryEvidence.from_measurement(blocked)
    assert not evidence.is_valid
    metric = MetricEvidence.from_geometry(evidence, view="front")
    assert metric.status is AssessmentStatus.NOT_EVALUABLE
    assert metric.value is None
    assert metric.reason == "landmark_estimated_not_observed:left_hip"


def test_an_unassessed_metric_may_never_carry_a_value():
    for status in (
        AssessmentStatus.NOT_EVALUABLE,
        AssessmentStatus.INSUFFICIENT_EVIDENCE,
        AssessmentStatus.CONFLICTING_EVIDENCE,
        AssessmentStatus.UNSUPPORTED_VIEW,
    ):
        with pytest.raises(ValueError):
            MetricEvidence(
                metric_id="F02",
                view="front",
                source=EvidenceSource.GEOMETRY_ENGINE,
                status=status,
                value=0.0,
            )


def test_assessed_requires_a_value_and_a_confidence():
    with pytest.raises(ValueError):
        MetricEvidence(
            metric_id="F02",
            view="front",
            source=EvidenceSource.GEOMETRY_ENGINE,
            status=AssessmentStatus.ASSESSED,
            confidence=ConfidenceLevel.HIGH,
        )
    with pytest.raises(ValueError):
        MetricEvidence(
            metric_id="F02",
            view="front",
            source=EvidenceSource.GEOMETRY_ENGINE,
            status=AssessmentStatus.ASSESSED,
            value=1.0,
        )


def test_geometry_evidence_refuses_an_estimated_basis_with_a_number():
    with pytest.raises(ValueError):
        GeometryEvidence(
            measurement_id="F02",
            name_fa="…",
            unit="deg",
            value=2.0,
            basis=EvidenceBasis.ESTIMATED,
        )


def test_confidence_cannot_be_smuggled_in_as_a_string():
    with pytest.raises(TypeError):
        MetricEvidence(
            metric_id="F02",
            view="front",
            source=EvidenceSource.GEOMETRY_ENGINE,
            status=AssessmentStatus.ASSESSED,
            value=1.0,
            confidence="HIGH",
        )


# --------------------------------------------------------------------------- #
# Vision: describe, never measure                                              #
# --------------------------------------------------------------------------- #


def test_a_vision_observation_is_structured_and_view_bound():
    observation = VisionObservation(
        observation="خط شانه در سمت چپ کمی بالاتر دیده می‌شود",
        related_view="front",
        visual_evidence="لبهٔ شانه تا گودی گردن",
        possible_occlusion="موهای بلند روی گردن",
        uncertainty=ConfidenceLevel.LOW,
        limitations=("زوایای دوربین کنترل نشده",),
    )
    payload = to_jsonable(observation)
    assert payload["related_view"] == "front"
    assert payload["uncertainty"] == "LOW"
    assert observation.basis is EvidenceBasis.UNCERTAIN


@pytest.mark.parametrize(
    "text",
    [
        "شانه ۱۲ درجه اختلاف دارد",
        "انحراف حدود ۴.۵ سانتی‌متر است",
        "زاویه 8° است",
        "چرخش ۳۰ % است",
    ],
)
def test_a_vision_observation_may_not_state_a_measurement(text):
    with pytest.raises(ValueError):
        VisionObservation(observation=text, related_view="front", visual_evidence="تصویر")


def test_a_vision_observation_needs_text_and_a_view():
    with pytest.raises(ValueError):
        VisionObservation(observation="  ", related_view="front", visual_evidence="تصویر")
    with pytest.raises(ValueError):
        VisionObservation(observation="متن", related_view="front", visual_evidence=" ")
    with pytest.raises(ValueError):
        VisionObservation(observation="متن", related_view="", visual_evidence="تصویر")


def test_uncertainty_must_be_a_level_not_a_number():
    with pytest.raises(TypeError):
        VisionObservation(
            observation="متن",
            related_view="front",
            visual_evidence="تصویر",
            uncertainty=0.8,
        )


def test_vision_evidence_only_counts_as_run_when_it_produced_output():
    assert VisionEvidence(view="front").ran is False
    assert VisionEvidence(view="front", status="unavailable", reason="no_model").ran is False
    ok = VisionEvidence(
        view="front",
        status="ok",
        observations=(
            VisionObservation(observation="متن", related_view="front", visual_evidence="تصویر"),
        ),
    )
    assert ok.ran is True


# --------------------------------------------------------------------------- #
# Framing and occlusion adapters                                               #
# --------------------------------------------------------------------------- #


def test_every_framing_code_the_engine_emits_is_understood():
    source = (ROOT / "src" / "posture_ai" / "lab" / "geometry_engine.py").read_text(encoding="utf-8")
    emitted = set(re.findall(r'reasons\.append\("([a-z_]+)"\)', source))
    emitted |= set(re.findall(r'return \("([a-z_]+)",\)', source))
    assert emitted, "the framing function should still append named codes"
    assert emitted == set(FRAMING_STATUS_BY_CODE), emitted ^ set(FRAMING_STATUS_BY_CODE)


def test_framing_folds_to_the_most_blocking_problem():
    assert framing_status_from(()) is FramingStatus.OK
    assert framing_status_from(("head_not_visible", "body_too_small_in_frame")) is FramingStatus.HEAD_NOT_VISIBLE
    assert framing_status_from(("feet_not_visible",)) is FramingStatus.FEET_NOT_VISIBLE


def test_an_unknown_framing_code_is_never_reported_as_ok():
    assert framing_status_from(("some_new_gate",)) is FramingStatus.UNKNOWN
    assert FramingStatus.UNKNOWN.forces_retake


def test_framing_and_occlusion_adapt_the_existing_structures():
    framing = FramingEvidence.from_reasons(("feet_touch_frame_edge",))
    assert framing.status is FramingStatus.FEET_TOUCH_EDGE
    assert framing.reasons == ("feet_touch_frame_edge",)

    block = {
        "observed": ["nose", "left_shoulder"],
        "estimated": ["left_hip"],
        "missing": ["right_ankle"],
        "clothing_occlusion_suspected": True,
        "observed_visibility_min": 0.7,
    }
    occlusion = OcclusionEvidence.from_block(block)
    assert occlusion.estimated == ("left_hip",)
    assert occlusion.missing == ("right_ankle",)
    assert occlusion.clothing_occlusion_suspected
    assert occlusion.anything_unseen
    assert OcclusionEvidence.from_block({}) == OcclusionEvidence()


def test_occlusion_agrees_with_the_engine_on_the_same_landmarks():
    from posture_ai.lab.assessment_engine import occlusion_block

    landmarks = LandmarkSet(
        image_width=480,
        image_height=640,
        landmarks=(
            Landmark(name="nose", x=0.5, y=0.1, visibility=0.95, presence=1.0),
            Landmark(name="left_hip", x=0.4, y=0.6, visibility=0.5, presence=0.9),
        ),
    )
    adapted = OcclusionEvidence.from_block(occlusion_block(landmarks))
    assert adapted.observed == ("nose",)
    assert adapted.estimated == ("left_hip",)


# --------------------------------------------------------------------------- #
# View envelope                                                                #
# --------------------------------------------------------------------------- #


def test_a_view_cannot_be_assessed_without_a_number():
    with pytest.raises(ValueError):
        ViewEvidence(
            session_id="s1",
            view="front",
            status=AssessmentStatus.ASSESSED,
            confidence=ConfidenceLevel.HIGH,
        )


def test_a_view_needs_a_session_and_a_view():
    with pytest.raises(ValueError):
        ViewEvidence(session_id="", view="front")
    with pytest.raises(ValueError):
        ViewEvidence(session_id="s1", view="")


def test_view_evidence_serialises_without_loss():
    from posture_ai.lab.contracts import ImageQuality, QualityStatus

    view = ViewEvidence(
        session_id="s-42",
        view="side",
        image_quality=ImageQuality(
            status=QualityStatus.Q2_ACCEPTABLE,
            width=480,
            height=640,
            sharpness=180.0,
            brightness=120.0,
            contrast=44.0,
            reasons=("ok",),
        ),
        framing=FramingEvidence.from_reasons(()),
        geometry=(GeometryEvidence.from_measurement(_measurement()),),
        status=AssessmentStatus.ASSESSED,
        confidence=ConfidenceLevel.MODERATE,
        warnings=("یک هشدار اجرایی",),
        limitations=("زوایای دوربین کنترل نشده",),
    )
    payload = to_jsonable(view)
    assert payload["session_id"] == "s-42"
    assert payload["view"] == "side"
    assert payload["status"] == "ASSESSED"
    assert payload["confidence"] == "MODERATE"
    assert payload["image_quality"]["status"] == "q2_acceptable"
    assert payload["framing"]["status"] == "OK"
    assert payload["geometry"][0]["value"] == pytest.approx(3.4)
    assert payload["warnings"] == ["یک هشدار اجرایی"]
    assert payload["geometry"][0]["measurement_id"] == "F01"
    # nothing numeric is a confidence
    assert not any(isinstance(value, float) and key == "confidence" for key, value in payload.items())


# --------------------------------------------------------------------------- #
# Metric contracts come from the catalogue, not from memory                    #
# --------------------------------------------------------------------------- #


def test_contracts_cover_every_catalogue_metric_with_its_own_requirements():
    contracts = {contract.metric_id: contract for contract in metric_contracts()}
    # Optional catalogue rows (S03) are computed only on request, so the fused set
    # is exactly the non-optional rows.
    assert set(contracts) == {spec.metric_id for spec in CATALOG if not spec.optional}
    for spec in CATALOG:
        if spec.optional:
            continue
        contract = contracts[spec.metric_id]
        assert contract.required_landmarks == tuple(spec.required_landmarks)
        assert contract.evaluable is spec.evaluable
        assert contract.implemented is spec.implemented
        assert contract.suitable_views == ((spec.view.value,) if spec.view else ())
        assert contract.source is EvidenceSource.GEOMETRY_ENGINE


def test_impossible_metrics_keep_their_fixed_reason_and_no_view():
    contracts = {contract.metric_id: contract for contract in metric_contracts()}
    for metric_id in ("K01", "K02", "K03", "K04", "K05", "K06"):
        contract = contracts[metric_id]
        assert contract.evaluable is False
        assert contract.suitable_views == ()
        assert contract.not_evaluable_reason
        assert contract.vision_only is True  # never a number, at most an observation


def test_blocking_conditions_are_the_real_reason_codes():
    expected = tuple(code for code, _status in reason_status_pairs())
    for contract in metric_contracts():
        assert contract.blocking_conditions == expected


# --------------------------------------------------------------------------- #
# The schema stays pure and the document stays honest                          #
# --------------------------------------------------------------------------- #


def test_the_schema_module_performs_no_io():
    source = EVIDENCE_SRC.read_text(encoding="utf-8")
    for forbidden in ("open(", "Path(", "requests.", "urllib", "socket", "subprocess", "sqlite3"):
        assert forbidden not in source, forbidden


def test_the_architecture_document_names_the_pipeline_and_the_real_modules():
    text = DOC.read_text(encoding="utf-8")
    for stage in (
        "INPUT",
        "QUALITY & VIEW VALIDATION",
        "MEDIAPIPE",
        "GEOMETRY",
        "QWEN",
        "EVIDENCE FUSION",
        "ASSESSMENT & CONFIDENCE",
        "UNIFIED REPORT",
    ):
        assert stage in text, stage
    for module in (
        "lab/evidence.py",
        "lab/image_service.py",
        "lab/pose_engine.py",
        "lab/geometry_engine.py",
        "lab/qwen_service.py",
        "lab/multiview/catalog.py",
        "lab/multiview/views.py",
    ):
        assert module in text, module
        assert (ROOT / "src" / "posture_ai" / module).is_file(), module


def test_the_architecture_document_does_not_claim_unfinished_phases():
    """Each phase reports its real state: built-but-unwired is not the same as done."""
    text = DOC.read_text(encoding="utf-8")
    rows = {
        line.split("|")[1].strip().split(" — ")[0]: line
        for line in text.splitlines()
        if line.startswith("| ") and " — " in line
    }
    # C–I are built; F wired fusion into the document, G into the page, H closed
    # the regression path and I closed the vocabulary gap in the CLI and SQLite.
    for phase in ("C", "D", "E", "F", "G", "H", "I"):
        assert "پیاده‌سازی شد" in rows[phase], rows[phase]
    assert "سند چاپی" in rows["G"], rows["G"]
    assert "واژگان" in rows["I"], rows["I"]
    assert "وصل نشده" not in rows["F"], rows["F"]
    assert "تنها سند چاپی" in rows["F"], rows["F"]


def test_the_document_is_indexed_and_allowed_by_the_isolation_gate():
    assert "(MULTIVIEW_V2_ARCHITECTURE_FA.md)" in (ROOT / "docs" / "INDEX_FA.md").read_text(encoding="utf-8")
    gate = (ROOT / "tools" / "check_lab_isolation.py").read_text(encoding="utf-8")
    assert "docs/MULTIVIEW_V2_ARCHITECTURE_FA.md" in gate
