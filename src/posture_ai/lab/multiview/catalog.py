"""The metric catalogue: what each view can and cannot measure (phase 1).

One table answers the mission's central question — *what can the system evaluate
from still images, what can it not evaluate, and why*. Entries are deliberately
plain data so the report, the UI and the tests read the same source.

Honesty rules encoded here:

* a metric that a 2D still image cannot support is ``evaluable=False`` with a
  fixed reason; it is reported as ``NOT_EVALUABLE`` and no number is produced;
* a metric whose geometry is not implemented yet is ``implemented=False`` so the
  UI and the docs can say so instead of implying it works;
* the front-view entries are validated against ``geometry_engine`` at import
  time, so the catalogue cannot silently drift from the engine.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from posture_ai.lab.multiview.head_shoulder import (
    FORMULA as HEAD_SHOULDER_FORMULA,
    LIMITATIONS as HEAD_SHOULDER_LIMITATIONS,
    NAME_FA as HEAD_SHOULDER_NAME_FA,
    REGISTRY_ID as HEAD_SHOULDER_REGISTRY_ID,
    REGISTRY_STATUS as HEAD_SHOULDER_REGISTRY_STATUS,
)
from posture_ai.lab.geometry_engine import (
    BACK_MIRROR_LIMITATION,
    FRONT_VIEW_LANDMARKS,
    HIP_LIMITATION,
    SHOULDER_LIMITATION,
    SIDE_PROXY_LIMITATION,
    SIGN_LIMITATION,
    compute_backview_measurements,
    compute_measurements,
    compute_sideview_measurements,
)

from .views import ViewName

__all__ = [
    "MetricSpec",
    "CATALOG",
    "KNOWN_LANDMARKS",
    "NOT_EVALUABLE_REASONS_FA",
    "get_metric",
    "metrics_for_view",
    "metric_ids",
    "validate_catalog",
]

KNOWN_LANDMARKS = tuple(FRONT_VIEW_LANDMARKS)

#: Fixed, user-facing reason for metrics no still image can measure.
NOT_EVALUABLE_REASONS_FA = {
    "K01": "زاویهٔ کیفوز نیازمند نمای جانبی کالیبره یا معاینه است؛ یک عکس دوبعدی غیرکالیبره این زاویه را نمی‌دهد.",
    "K02": "لوردوز همانند کیفوز نیازمند اندازه‌گیری کالیبره است و از عکس ایستاده استخراج نمی‌شود.",
    "K03": "ارزیابی اسکولیوز نیازمند معاینه/تصویربرداری و اندازه‌گیری زاویهٔ کاب است؛ چرخش محوری تنه در عکس دوبعدی قابل تفکیک نیست.",
    "K04": "چرخش لگن نیازمند نشانه‌های استخوانی یا تصویربرداری است و از نقاط سطحی پوستی از چرخش تنه جدا نمی‌شود.",
    "K05": "اختلاف طول پا از عکس ایستاده بدون کنترل جابه‌جایی لگن و کف پا قابل اندازه‌گیری نیست؛ خطای اندازه‌گیری از خود اختلاف بزرگ‌تر است.",
    "K06": "ستون فقرات در تصویر تمام‌بدن دیده نمی‌شود؛ نقاط موجود فقط سطح بدن‌اند و انحنای مهره‌ها را نشان نمی‌دهند.",
}


@dataclass(frozen=True)
class MetricSpec:
    """One row of the catalogue."""

    metric_id: str
    name_fa: str
    unit: str
    view: Optional[ViewName]
    required_landmarks: tuple[str, ...] = ()
    formula: Optional[str] = None
    limitations: tuple[str, ...] = ()
    registry_id: Optional[str] = None
    registry_status: str = "not_registered_display_only"
    implemented: bool = False
    #: Optional metrics are computed only when a caller asks for them, so they are
    #: catalogued but are not part of the default per-view set the engine returns.
    optional: bool = False
    evaluable: bool = True
    not_evaluable_reason: Optional[str] = None

    @property
    def needs_number(self) -> bool:
        """A metric may only carry a number when it is evaluable and built."""
        return self.evaluable and self.implemented


def _not_evaluable(metric_id: str, name_fa: str, unit: str) -> MetricSpec:
    return MetricSpec(
        metric_id=metric_id,
        name_fa=name_fa,
        unit=unit,
        view=None,
        evaluable=False,
        not_evaluable_reason=NOT_EVALUABLE_REASONS_FA[metric_id],
        limitations=(NOT_EVALUABLE_REASONS_FA[metric_id],),
    )


CATALOG: tuple[MetricSpec, ...] = (
    # ---- front view: already computed by geometry_engine -------------------
    MetricSpec(
        metric_id="F01",
        name_fa="شیب خط شانه",
        unit="degrees",
        view=ViewName.FRONT,
        required_landmarks=("left_shoulder", "right_shoulder"),
        formula="atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x)",
        limitations=SHOULDER_LIMITATION + SIGN_LIMITATION,
        registry_id="F01",
        registry_status="candidate_proxy_display_only",
        implemented=True,
    ),
    MetricSpec(
        metric_id="F02",
        name_fa="شیب خط لگن",
        unit="degrees",
        view=ViewName.FRONT,
        required_landmarks=("left_hip", "right_hip"),
        formula="atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x)",
        limitations=HIP_LIMITATION + SIGN_LIMITATION,
        registry_id="F02",
        registry_status="candidate_proxy_display_only",
        implemented=True,
    ),
    MetricSpec(
        metric_id="F03",
        name_fa="انحراف افقی مرکز شانه نسبت به مرکز لگن",
        unit="ratio",
        view=ViewName.FRONT,
        required_landmarks=("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula="(midpoint(shoulders).x - midpoint(hips).x) / distance(left_shoulder, right_shoulder)",
        limitations=SHOULDER_LIMITATION + HIP_LIMITATION + SIGN_LIMITATION,
        registry_id="F03",
        registry_status="candidate_proxy_display_only",
        implemented=True,
    ),
    MetricSpec(
        metric_id="L01",
        name_fa="انحراف جانبی سر نسبت به مرکز شانه",
        unit="ratio",
        view=ViewName.FRONT,
        required_landmarks=("nose", "left_shoulder", "right_shoulder"),
        formula="(nose.x - midpoint(shoulders).x) / distance(left_shoulder, right_shoulder)",
        limitations=(
            "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
            "چرخش سر یا تنه می‌تواند این مقدار را بدون تغییر وضعیت واقعی جابه‌جا کند.",
        ),
        implemented=True,
    ),
    MetricSpec(
        metric_id="L02",
        name_fa="شیب جانبی تنه (خط شانه به لگن)",
        unit="degrees",
        view=ViewName.FRONT,
        required_landmarks=("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula="atan2(midpoint(shoulders).x - midpoint(hips).x, midpoint(hips).y - midpoint(shoulders).y)",
        limitations=(
            "شاخص نمایشی و ثبت‌نشده؛ برای هیچ گزارهٔ غربالگری استفاده نمی‌شود.",
            "زاویهٔ یک تصویر دوبعدی، انحنای ستون فقرات یا وضعیت سه‌بعدی را نشان نمی‌دهد.",
        ),
        implemented=True,
    ),
    # ---- back view: designed, not implemented yet --------------------------
    MetricSpec(
        metric_id="B01",
        name_fa="شیب خط شانه در نمای پشت",
        unit="degrees",
        view=ViewName.BACK,
        required_landmarks=("left_shoulder", "right_shoulder"),
        formula="fold(-atan2(right_shoulder.y - left_shoulder.y, right_shoulder.x - left_shoulder.x))",
        limitations=SHOULDER_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
        registry_status="not_registered_display_only",
        implemented=True,
    ),
    MetricSpec(
        metric_id="B02",
        name_fa="شیب خط لگن در نمای پشت",
        unit="degrees",
        view=ViewName.BACK,
        required_landmarks=("left_hip", "right_hip"),
        formula="fold(-atan2(right_hip.y - left_hip.y, right_hip.x - left_hip.x))",
        limitations=HIP_LIMITATION + SIGN_LIMITATION + BACK_MIRROR_LIMITATION,
        registry_status="not_registered_display_only",
        implemented=True,
    ),
    # ---- side view: image-plane proxies, not spinal angles -----------------
    MetricSpec(
        metric_id="S01",
        name_fa="افست افقی سر نسبت به شانه (نمای جانبی)",
        unit="ratio",
        view=ViewName.SIDE,
        required_landmarks=("nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula="abs(nose.x - midpoint(shoulders).x) / (midpoint(hips).y - midpoint(shoulders).y)",
        limitations=SIDE_PROXY_LIMITATION,
        implemented=True,
    ),
    MetricSpec(
        metric_id="S02",
        name_fa="افست افقی شانه نسبت به لگن (نمای جانبی)",
        unit="ratio",
        view=ViewName.SIDE,
        required_landmarks=("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        formula="abs(left_shoulder.x - left_hip.x) / (midpoint(hips).y - midpoint(shoulders).y)",
        limitations=SIDE_PROXY_LIMITATION,
        implemented=True,
    ),
    MetricSpec(
        metric_id="S03",
        name_fa=HEAD_SHOULDER_NAME_FA,
        unit="degrees",
        view=ViewName.SIDE,
        required_landmarks=("left_ear", "left_shoulder", "right_ear", "right_shoulder"),
        formula=HEAD_SHOULDER_FORMULA,
        limitations=HEAD_SHOULDER_LIMITATIONS,
        registry_id=HEAD_SHOULDER_REGISTRY_ID,
        registry_status=HEAD_SHOULDER_REGISTRY_STATUS,
        implemented=True,
        optional=True,
    ),
    # ---- permanently not evaluable from a still image ----------------------
    _not_evaluable("K01", "کیفوز", "degrees"),
    _not_evaluable("K02", "لوردوز", "degrees"),
    _not_evaluable("K03", "اسکولیوز", "degrees"),
    _not_evaluable("K04", "چرخش لگن", "degrees"),
    _not_evaluable("K05", "اختلاف طول پا", "millimetres"),
    _not_evaluable("K06", "انحنای ستون فقرات", "degrees"),
)

_PREFIX_VIEW = {"F": ViewName.FRONT, "B": ViewName.BACK, "S": ViewName.SIDE}


def validate_catalog(catalog: tuple[MetricSpec, ...] = CATALOG) -> None:
    """Fail loudly if the catalogue contradicts itself or the engine."""
    seen: set[str] = set()
    for spec in catalog:
        if spec.metric_id in seen:
            raise ValueError(f"duplicate metric id: {spec.metric_id}")
        seen.add(spec.metric_id)
        if len(spec.metric_id) != 3 or not spec.metric_id[1:].isdigit():
            raise ValueError(f"malformed metric id: {spec.metric_id}")
        prefix_view = _PREFIX_VIEW.get(spec.metric_id[0])
        if prefix_view is not None and spec.view is not prefix_view:
            raise ValueError(f"{spec.metric_id} must be declared for {prefix_view.value}")
        if spec.evaluable and spec.not_evaluable_reason is not None:
            raise ValueError(f"{spec.metric_id}: evaluable metrics carry no blocked reason")
        if not spec.evaluable and not spec.not_evaluable_reason:
            raise ValueError(f"{spec.metric_id}: a blocked metric must state why")
        for name in spec.required_landmarks:
            if name not in KNOWN_LANDMARKS:
                raise ValueError(f"{spec.metric_id}: unknown landmark {name}")
        if spec.needs_number and not spec.required_landmarks:
            raise ValueError(f"{spec.metric_id}: an implemented metric needs landmarks")

    # Every view's rows must mirror what the engine actually returns.
    engines = {
        ViewName.FRONT: compute_measurements(None),
        ViewName.BACK: compute_backview_measurements(None),
        ViewName.SIDE: compute_sideview_measurements(None),
    }
    for view, produced in engines.items():
        engine = {item.measurement_id: item for item in produced}
        declared = {spec.metric_id: spec for spec in catalog if spec.view is view and not spec.optional}
        if set(engine) != set(declared):
            raise ValueError(
                f"{view.value} metrics drifted: engine={sorted(engine)} catalog={sorted(declared)}"
            )
        for metric_id, item in engine.items():
            spec = declared[metric_id]
            if not spec.implemented:
                raise ValueError(f"{metric_id} is computed by the engine but marked unimplemented")
            if spec.unit != item.unit or spec.name_fa != item.name_fa:
                raise ValueError(f"{metric_id} metadata drifted from the engine")
            if spec.required_landmarks != item_landmarks(metric_id):
                raise ValueError(f"{metric_id} landmark set drifted from the engine")


def item_landmarks(metric_id: str) -> tuple[str, ...]:
    """Landmarks the engine requires for ``metric_id`` (single source of truth)."""
    return {
        "F01": ("left_shoulder", "right_shoulder"),
        "F02": ("left_hip", "right_hip"),
        "F03": ("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        "L01": ("nose", "left_shoulder", "right_shoulder"),
        "L02": ("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        "B01": ("left_shoulder", "right_shoulder"),
        "B02": ("left_hip", "right_hip"),
        "S01": ("nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        "S02": ("left_shoulder", "right_shoulder", "left_hip", "right_hip"),
        "S03": ("left_ear", "left_shoulder", "right_ear", "right_shoulder"),
    }[metric_id]


def get_metric(metric_id: str) -> MetricSpec:
    for spec in CATALOG:
        if spec.metric_id == metric_id:
            return spec
    raise KeyError(metric_id)


def metrics_for_view(view: ViewName) -> tuple[MetricSpec, ...]:
    return tuple(spec for spec in CATALOG if spec.view is view)


def metric_ids() -> tuple[str, ...]:
    return tuple(spec.metric_id for spec in CATALOG)


validate_catalog()
