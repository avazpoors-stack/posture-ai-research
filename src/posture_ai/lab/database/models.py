"""Typed access objects for the lab database."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass(frozen=True)
class DatasetSampleRecord:
    sample_id: str
    source: str
    source_url: Optional[str] = None
    license: Optional[str] = None
    image_sha256: Optional[str] = None
    split: Optional[str] = None
    created_at: Optional[str] = None
    notes: Optional[str] = None
    annotation_sha256: Optional[str] = None
    status: Optional[str] = None
    provenance: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RunRecord:
    run_id: str
    created_at: str
    lab_version: str
    status: str
    quality_status: str
    image_sha256: str
    pose_backend: Optional[str] = None
    pose_status: Optional[str] = None
    vision_model: Optional[str] = None
    vision_status: Optional[str] = None
    dataset_sample_id: Optional[str] = None
    notes: Optional[str] = None
    quality: dict = field(default_factory=dict)
    silhouette_backend: Optional[str] = None
    silhouette_status: Optional[str] = None
    stage_quality: tuple[dict, ...] = ()


@dataclass(frozen=True)
class StoredMeasurement:
    measurement_id: str
    name_fa: str
    unit: str
    status: str
    value: Optional[float]
    reason: Optional[str]
    registry_id: Optional[str]
    registry_status: str
    provenance: str


@dataclass(frozen=True)
class StoredLandmark:
    name: str
    x: float
    y: float
    z: Optional[float]
    visibility: Optional[float]
    presence: Optional[float]


@dataclass(frozen=True)
class StoredObservation:
    kind: str
    source: str
    region: Optional[str]
    text: str
    confidence: Optional[str] = None


@dataclass(frozen=True)
class StoredRun:
    run: RunRecord
    image_metadata: dict
    landmarks: tuple[StoredLandmark, ...] = ()
    measurements: tuple[StoredMeasurement, ...] = ()
    observations: tuple[StoredObservation, ...] = ()

    def measurement(self, measurement_id: str) -> Optional[StoredMeasurement]:
        for item in self.measurements:
            if item.measurement_id == measurement_id:
                return item
        return None
