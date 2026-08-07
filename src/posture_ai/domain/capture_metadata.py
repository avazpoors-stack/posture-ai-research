"""P1 capture-metadata validation without a third-party runtime dependency."""
from __future__ import annotations

from dataclasses import dataclass, MISSING
from datetime import datetime
from typing import Any

from posture_ai.domain.models import CaptureView


class CaptureMetadataError(ValueError):
    """Raised when a capture cannot meet the candidate research protocol."""


@dataclass(frozen=True)
class CaptureMetadata:
    sample_id: str
    subject_id: str
    capture_session_id: str
    view: CaptureView
    protocol_version: str
    camera_distance_m: float
    lens_height_m: float
    operator_id: str
    retake_index: int
    captured_at: str
    tripod_used: bool
    camera_level_checked: bool
    lens_mode: str
    image_width: int
    image_height: int
    clothing_fit: str = "not_recorded"
    clothing_surface: str = "not_recorded"
    ear_visibility: str = "not_recorded"
    landmark_obscuration: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "CaptureMetadata":
        required = {
            name for name, field in cls.__dataclass_fields__.items()
            if field.default is MISSING and field.default_factory is MISSING and name != "view"
        }
        missing = sorted(field for field in required if field not in raw)
        if missing:
            raise CaptureMetadataError(f"missing_capture_fields:{','.join(missing)}")
        if not isinstance(raw.get("sample_id"), str) or len(raw["sample_id"]) != 71 or not raw["sample_id"].startswith("sha256:"):
            raise CaptureMetadataError("invalid_sample_id")
        if raw["protocol_version"] != "0.1":
            raise CaptureMetadataError("unsupported_protocol_version")
        try:
            view = CaptureView(raw["view"])
        except ValueError as exc:
            raise CaptureMetadataError("unsupported_capture_view") from exc
        if raw["lens_mode"] != "native_standard":
            raise CaptureMetadataError("unsupported_lens_mode")
        if raw["tripod_used"] is not True or raw["camera_level_checked"] is not True:
            raise CaptureMetadataError("camera_setup_not_confirmed")
        if not 2.5 <= float(raw["camera_distance_m"]) <= 3.5:
            raise CaptureMetadataError("camera_distance_outside_candidate_range")
        if not 0.5 <= float(raw["lens_height_m"]) <= 2.0:
            raise CaptureMetadataError("lens_height_outside_candidate_range")
        if int(raw["image_width"]) < 640 or int(raw["image_height"]) < 640:
            raise CaptureMetadataError("image_resolution_too_low")
        if int(raw["retake_index"]) < 0:
            raise CaptureMetadataError("invalid_retake_index")
        try:
            datetime.fromisoformat(raw["captured_at"].replace("Z", "+00:00"))
        except (TypeError, ValueError) as exc:
            raise CaptureMetadataError("invalid_capture_timestamp") from exc
        return cls(
            sample_id=raw["sample_id"], subject_id=raw["subject_id"], capture_session_id=raw["capture_session_id"],
            view=view, protocol_version=raw["protocol_version"], camera_distance_m=float(raw["camera_distance_m"]),
            lens_height_m=float(raw["lens_height_m"]), operator_id=raw["operator_id"], retake_index=int(raw["retake_index"]),
            captured_at=raw["captured_at"], tripod_used=True, camera_level_checked=True,
            lens_mode=raw["lens_mode"], image_width=int(raw["image_width"]), image_height=int(raw["image_height"]),
            clothing_fit=raw.get("clothing_fit", "not_recorded"),
            clothing_surface=raw.get("clothing_surface", "not_recorded"),
            ear_visibility=raw.get("ear_visibility", "not_recorded"),
            landmark_obscuration=tuple(raw.get("landmark_obscuration", [])),
        )
