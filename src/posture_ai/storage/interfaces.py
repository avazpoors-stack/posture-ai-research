"""Storage contracts retained when CSV repositories move to SQLite in P2."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from posture_ai.storage.annotations import ExpertAnnotation
from posture_ai.storage.sample_registry import RegisteredSample


class SampleRepository(Protocol):
    def register_image(self, image_path: Path) -> RegisteredSample: ...


class AnnotationRepository(Protocol):
    def append(self, annotation: ExpertAnnotation) -> ExpertAnnotation: ...

    def history(self, sample_id: str) -> list[dict[str, str]]: ...
