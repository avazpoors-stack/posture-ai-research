"""Dataset manifest, audit, and subject-level splitting.

The rule this module enforces: **unverified data never reaches a model.** A
manifest that does not say where the data came from, under which licence, and
whether each subject consented to it is audited, reported, and refused — not
trained on "just to see".

Three things are deliberately strict:

* splitting is by **subject**, never by sample, so the same person cannot be in
  train and test (that is leakage, and it inflates every metric);
* duplicate image hashes are an error, because a duplicated photo is a leaked
  sample whatever the split says;
* the label space is declared by the manifest. Code does not invent labels, and
  a label outside the declared space is an error, not an "unknown class".
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from .features import unknown_keys

MANIFEST_SCHEMA = 1
REQUIRED_KEYS = ("dataset_id", "version", "license", "subjects", "label_space")
#: Licences the audit accepts as "stated and permission-bearing".
APPROVED_LICENSES = ("CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "consent-form", "internal-consent")
#: A source that mentions these is fine for testing the machinery, never for promotion.
SYNTHETIC_MARKERS = ("synthetic", "demo", "fixture", "toy", "مصنوعی")
MIN_SUBJECTS_PER_SPLIT = 2


class DatasetError(Exception):
    """A manifest that cannot be used, with a stable code and a Persian message."""

    def __init__(self, code: str, message_fa: str) -> None:
        super().__init__(message_fa)
        self.code = code
        self.message_fa = message_fa


@dataclass(frozen=True)
class Issue:
    code: str
    severity: str  # error | warning
    message_fa: str
    subject_key: str = ""
    sample_id: str = ""


@dataclass(frozen=True)
class Sample:
    sample_id: str
    subject_key: str
    label: str
    features: dict[str, float]
    image_sha256: str = ""


@dataclass(frozen=True)
class Dataset:
    dataset_id: str
    version: str
    license: str
    source: str
    approved: bool
    label_space: tuple[str, ...]
    samples: tuple[Sample, ...]
    issues: tuple[Issue, ...] = field(default_factory=tuple)

    @property
    def subjects(self) -> tuple[str, ...]:
        return tuple(sorted({sample.subject_key for sample in self.samples}))

    @property
    def errors(self) -> tuple[Issue, ...]:
        return tuple(item for item in self.issues if item.severity == "error")

    @property
    def warnings(self) -> tuple[Issue, ...]:
        return tuple(item for item in self.issues if item.severity == "warning")

    @property
    def synthetic(self) -> bool:
        lowered = self.source.lower()
        return any(marker in lowered for marker in SYNTHETIC_MARKERS)

    @property
    def trainable(self) -> bool:
        """Only an approved, error-free dataset may be trained on."""
        return self.approved and not self.errors

    def fingerprint(self) -> str:
        payload = json.dumps(
            [
                [sample.sample_id, sample.subject_key, sample.label, sample.features]
                for sample in sorted(self.samples, key=lambda item: item.sample_id)
            ],
            sort_keys=True,
            ensure_ascii=False,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_manifest(path: Path) -> dict[str, Any]:
    if not path.is_file():
        raise DatasetError("manifest_missing", "فایل مانیفست پیدا نشد.")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise DatasetError("manifest_invalid_json", f"مانیفست خوانا نیست: {exc}") from exc
    if not isinstance(payload, dict):
        raise DatasetError("manifest_not_object", "مانیفست باید یک شیء JSON باشد.")
    missing = [key for key in REQUIRED_KEYS if key not in payload]
    if missing:
        raise DatasetError("manifest_incomplete", f"کلیدهای لازم در مانیفست نیست: {', '.join(missing)}")
    return payload


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def audit(manifest: Mapping[str, Any]) -> Dataset:
    """Build the dataset and collect every reason it should not be trusted."""
    issues: list[Issue] = []
    license_name = str(manifest.get("license", "")).strip()
    if license_name not in APPROVED_LICENSES:
        issues.append(
            Issue("license_unstated", "error", f"مجوز داده تأییدشده نیست: «{license_name or 'خالی'}».")
        )
    approved = manifest.get("approved_for_training")
    if approved is not True:
        issues.append(
            Issue(
                "not_approved",
                "error",
                "این مجموعه برای آموزش تأیید نشده است؛ تا بازبینی داده و مجوز، آموزش اجرا نمی‌شود.",
            )
        )
    label_space = tuple(str(item) for item in (manifest.get("label_space") or []))
    if len(label_space) < 2:
        issues.append(Issue("label_space_tiny", "error", "فضای برچسب باید حداقل دو مقدار داشته باشد."))

    samples: list[Sample] = []
    seen_ids: dict[str, str] = {}
    seen_hashes: dict[str, str] = {}
    for raw_subject in manifest.get("subjects") or []:
        if not isinstance(raw_subject, dict):
            issues.append(Issue("subject_not_object", "error", "یکی از افراد در مانیفست شیء نیست."))
            continue
        subject_key = str(raw_subject.get("subject_key", "")).strip()
        if not subject_key:
            issues.append(Issue("subject_key_missing", "error", "کد نفر در مانیفست خالی است."))
            continue
        if raw_subject.get("consent") is not True:
            issues.append(
                Issue("no_consent", "error", "برای این نفر رضایت ثبت نشده است.", subject_key=subject_key)
            )
        raw_samples = [item for item in (raw_subject.get("samples") or []) if isinstance(item, dict)]
        if len(raw_samples) < 2:
            issues.append(
                Issue(
                    "single_sample_subject",
                    "warning",
                    "این نفر کمتر از دو نمونه دارد؛ سهمش در آموزش کم است.",
                    subject_key=subject_key,
                )
            )
        for raw_sample in raw_samples:
            sample_id = str(raw_sample.get("sample_id", "")).strip()
            label = str(raw_sample.get("label", "")).strip()
            raw_features = raw_sample.get("features") or {}
            features: dict[str, float] = {}
            for key, value in raw_features.items():
                number = _number(value)
                if number is None:
                    issues.append(
                        Issue(
                            "feature_not_numeric",
                            "error",
                            f"مقدار شاخص «{key}» عدد نیست.",
                            subject_key=subject_key,
                            sample_id=sample_id,
                        )
                    )
                    continue
                features[str(key)] = number
            extra = unknown_keys(features)
            if extra:
                issues.append(
                    Issue(
                        "unknown_feature",
                        "warning",
                        f"شاخص ناشناخته در نمونه: {', '.join(extra)}",
                        subject_key=subject_key,
                        sample_id=sample_id,
                    )
                )
            if not sample_id:
                issues.append(
                    Issue("sample_id_missing", "error", "شناسهٔ نمونه خالی است.", subject_key=subject_key)
                )
                continue
            if sample_id in seen_ids:
                issues.append(
                    Issue(
                        "duplicate_sample_id",
                        "error",
                        "شناسهٔ نمونه تکراری است.",
                        subject_key=subject_key,
                        sample_id=sample_id,
                    )
                )
                continue
            seen_ids[sample_id] = subject_key
            if label_space and label not in label_space:
                issues.append(
                    Issue(
                        "label_unknown",
                        "error",
                        f"برچسب «{label}» در فضای برچسب اعلام‌شده نیست.",
                        subject_key=subject_key,
                        sample_id=sample_id,
                    )
                )
            digest = str(raw_sample.get("image_sha256", "")).strip().lower()
            if digest:
                if digest in seen_hashes:
                    issues.append(
                        Issue(
                            "duplicate_image",
                            "error",
                            "همین تصویر در نمونهٔ دیگری هم هست؛ داده تکراری است.",
                            subject_key=subject_key,
                            sample_id=sample_id,
                        )
                    )
                seen_hashes[digest] = sample_id
            samples.append(
                Sample(
                    sample_id=sample_id,
                    subject_key=subject_key,
                    label=label,
                    features=features,
                    image_sha256=digest,
                )
            )

    if not samples:
        issues.append(Issue("no_samples", "error", "هیچ نمونه‌ای در مانیفست نیست."))
    counts: dict[str, int] = {}
    for sample in samples:
        counts[sample.label] = counts.get(sample.label, 0) + 1
    for label, count in sorted(counts.items()):
        if count < 2:
            issues.append(Issue("class_thin", "warning", f"کلاس «{label}» فقط {count} نمونه دارد."))

    return Dataset(
        dataset_id=str(manifest.get("dataset_id", "")),
        version=str(manifest.get("version", "")),
        license=license_name,
        source=str(manifest.get("source", "")),
        approved=approved is True,
        label_space=label_space,
        samples=tuple(samples),
        issues=tuple(issues),
    )


def split_by_subject(
    dataset: Dataset,
    *,
    seed: int = 0,
    fractions: tuple[float, float, float] = (0.6, 0.2, 0.2),
) -> dict[str, tuple[Sample, ...]]:
    """Deterministic subject-level split; every sample of a subject stays together."""
    subjects = list(dataset.subjects)
    if len(subjects) < MIN_SUBJECTS_PER_SPLIT * 3:
        raise DatasetError(
            "too_few_subjects",
            f"برای سه بخش آموزش/اعتبارسنجی/آزمون حداقل {MIN_SUBJECTS_PER_SPLIT * 3} نفر لازم است.",
        )
    shuffled = subjects[:]
    random.Random(seed).shuffle(shuffled)
    total = len(shuffled)
    train_end = max(MIN_SUBJECTS_PER_SPLIT, round(total * fractions[0]))
    val_end = min(total - MIN_SUBJECTS_PER_SPLIT, max(train_end + MIN_SUBJECTS_PER_SPLIT, round(total * (fractions[0] + fractions[1]))))
    assignment = {
        "train": set(shuffled[:train_end]),
        "validation": set(shuffled[train_end:val_end]),
        "test": set(shuffled[val_end:]),
    }
    splits: dict[str, tuple[Sample, ...]] = {}
    for name, members in assignment.items():
        splits[name] = tuple(
            sample for sample in dataset.samples if sample.subject_key in members
        )
    return splits


def leakage_issues(splits: Mapping[str, Sequence[Sample]]) -> tuple[Issue, ...]:
    """A subject in two splits, or a sample id in two splits, is leakage."""
    issues: list[Issue] = []
    owners: dict[str, list[str]] = {}
    for name, samples in splits.items():
        for sample in samples:
            owners.setdefault(sample.subject_key, []).append(name)
    for subject_key, names in sorted(owners.items()):
        if len(set(names)) > 1:
            issues.append(
                Issue(
                    "subject_leakage",
                    "error",
                    f"این نفر در بیش از یک بخش است: {', '.join(sorted(set(names)))}.",
                    subject_key=subject_key,
                )
            )
    return tuple(issues)
