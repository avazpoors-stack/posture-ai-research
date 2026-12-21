"""Training infrastructure for a specialised posture model — isolated on purpose.

Nothing in this package runs on the product path. It exists to answer one
question honestly: given a dataset that is approved, consented and clean, can a
small model on geometric features earn its way past explicit gates? Until a card
says ``promoted``, the lab keeps using its rule-based path.
"""

from .dataset import Dataset, DatasetError, Issue, Sample, audit, load_manifest, split_by_subject
from .evaluation import GateResult, GateSpec, acceptance_gates, metrics, robustness, verdict
from .features import COLUMNS, FEATURE_IDS, FEATURE_SCHEMA
from .models import available_backends, fit, fit_logit, sklearn_available
from .pipeline import TrainingConfig, render_report_fa, run_training
from .registry import read_card, read_cards, write_card

__all__ = [
    "COLUMNS",
    "Dataset",
    "DatasetError",
    "FEATURE_IDS",
    "FEATURE_SCHEMA",
    "GateResult",
    "GateSpec",
    "Issue",
    "Sample",
    "TrainingConfig",
    "acceptance_gates",
    "audit",
    "available_backends",
    "fit",
    "fit_logit",
    "load_manifest",
    "metrics",
    "read_card",
    "read_cards",
    "render_report_fa",
    "robustness",
    "run_training",
    "sklearn_available",
    "split_by_subject",
    "verdict",
    "write_card",
]
