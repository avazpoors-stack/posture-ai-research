"""Deterministic synthetic data for testing the lab without any human photo.

Two independent outputs are produced from one parameter set:

``build_landmarks``
    33-style normalized landmarks, in the same shape MediaPipe produces.
``expected_measurements``
    closed-form reference values computed **without** importing the geometry
    engine, so the tests compare two independent implementations rather than a
    function against itself.

The module also renders schematic figures and quality cases (blur, exposure,
low resolution) for the image path. A schematic figure is deliberately hard for
pose detection: when MediaPipe cannot find a body, the pipeline must report
``not_assessable`` instead of inventing landmarks.
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, field, replace
from math import atan2, cos, degrees, radians, sin
from pathlib import Path
from typing import Iterable, Optional

from PIL import Image, ImageDraw, ImageFilter

SHOULDER_Y = 0.30
HIP_Y = 0.56
SHOULDER_WIDTH = 0.20
HIP_WIDTH = 0.14
NOSE_Y = 0.16
MIN_VISIBILITY = 0.6  # matches configs/lab_quality_policy.json pose_framing.landmark_visibility_min
EAR_DX = 0.035
KNEE_Y = 0.76
ANKLE_Y = 0.95


@dataclass(frozen=True)
class PersonParams:
    """Parameters shared by landmark generation and reference expectations."""

    shoulder_tilt_deg: float = 0.0
    hip_tilt_deg: float = 0.0
    shoulder_mid_offset: float = 0.0  # (shoulder mid - hip mid) / shoulder width
    head_offset_ratio: float = 0.0
    visibility: float = 0.96
    hidden: tuple[str, ...] = ()
    out_of_frame: tuple[str, ...] = ()
    mirror: bool = False
    full_body: bool = True
    image_width: int = 1200
    image_height: int = 1800

    def mirrored(self) -> "PersonParams":
        return replace(self, mirror=not self.mirror)


@dataclass(frozen=True)
class Scenario:
    name: str
    params: PersonParams
    tags: tuple[str, ...] = ()
    note_fa: str = ""
    expected: dict = field(default_factory=dict)


def _rotate_pair(centre_x: float, centre_y: float, width: float, angle_deg: float) -> tuple[tuple[float, float], tuple[float, float]]:
    half = width / 2.0
    theta = radians(angle_deg)
    dx = half * cos(theta)
    dy = half * sin(theta)
    return (centre_x - dx, centre_y - dy), (centre_x + dx, centre_y + dy)


def build_landmarks(params: PersonParams) -> dict:
    """Build a landmark document (``width``, ``height``, ``landmarks``)."""
    shoulder_centre_x = 0.5
    hip_mid_x = shoulder_centre_x - params.shoulder_mid_offset * SHOULDER_WIDTH

    left_shoulder, right_shoulder = _rotate_pair(
        shoulder_centre_x, SHOULDER_Y, SHOULDER_WIDTH, params.shoulder_tilt_deg
    )
    left_hip, right_hip = _rotate_pair(hip_mid_x, HIP_Y, HIP_WIDTH, params.hip_tilt_deg)

    nose = (shoulder_centre_x + params.head_offset_ratio * SHOULDER_WIDTH, NOSE_Y)
    visibility = params.visibility
    rows: list[dict] = [
        {"name": "nose", "x": nose[0], "y": nose[1], "visibility": visibility},
        {"name": "left_ear", "x": shoulder_centre_x - EAR_DX, "y": NOSE_Y - 0.01, "visibility": visibility},
        {"name": "right_ear", "x": shoulder_centre_x + EAR_DX, "y": NOSE_Y - 0.01, "visibility": visibility},
        {"name": "left_shoulder", "x": left_shoulder[0], "y": left_shoulder[1], "visibility": visibility},
        {"name": "right_shoulder", "x": right_shoulder[0], "y": right_shoulder[1], "visibility": visibility},
        {"name": "left_elbow", "x": left_shoulder[0] - 0.045, "y": 0.45, "visibility": visibility},
        {"name": "right_elbow", "x": right_shoulder[0] + 0.045, "y": 0.45, "visibility": visibility},
        {"name": "left_wrist", "x": left_shoulder[0] - 0.055, "y": 0.58, "visibility": visibility},
        {"name": "right_wrist", "x": right_shoulder[0] + 0.055, "y": 0.58, "visibility": visibility},
        {"name": "left_hip", "x": left_hip[0], "y": left_hip[1], "visibility": visibility},
        {"name": "right_hip", "x": right_hip[0], "y": right_hip[1], "visibility": visibility},
        {"name": "left_knee", "x": left_hip[0], "y": KNEE_Y, "visibility": visibility},
        {"name": "right_knee", "x": right_hip[0], "y": KNEE_Y, "visibility": visibility},
        {"name": "left_ankle", "x": left_hip[0] - 0.01, "y": ANKLE_Y, "visibility": visibility},
        {"name": "right_ankle", "x": right_hip[0] + 0.01, "y": ANKLE_Y, "visibility": visibility},
    ]
    if not params.full_body:
        rows = [row for row in rows if not row["name"].endswith(("ankle", "knee"))]

    for name in params.hidden:
        rows = [row for row in rows if row["name"] != name]

    if params.mirror:
        for row in rows:
            row["name"] = row["name"].replace("left", "\0").replace("right", "left").replace("\0", "right")
            row["x"] = 1.0 - row["x"]

    for name in params.out_of_frame:
        for row in rows:
            if row["name"] == name:
                row["x"] = 1.35

    for row in rows:
        row["x"] = round(row["x"], 6)
        row["y"] = round(row["y"], 6)
        row["visibility"] = round(row["visibility"], 4)

    return {"width": params.image_width, "height": params.image_height, "landmarks": rows}


def expected_measurements(params: PersonParams) -> dict:
    """Closed-form reference values; no import from ``geometry_engine``."""
    sign = -1.0 if params.mirror else 1.0
    vertical_gap = HIP_Y - SHOULDER_Y
    lean = degrees(atan2(params.shoulder_mid_offset * SHOULDER_WIDTH, vertical_gap))
    hidden = set(params.hidden)
    blocked = set(params.out_of_frame)
    visible_enough = params.visibility >= MIN_VISIBILITY

    def available(*names: str) -> bool:
        return visible_enough and not (hidden & set(names)) and not (blocked & set(names))

    def value(number: float) -> float:
        rounded = round(number, 3)
        return 0.0 if abs(rounded) < 1e-9 else rounded

    def fold(angle: float) -> float:
        while angle > 90:
            angle -= 180
        while angle <= -90:
            angle += 180
        return angle

    return {
        "F01": value(fold(sign * params.shoulder_tilt_deg))
        if available("left_shoulder", "right_shoulder") else None,
        "F02": value(fold(sign * params.hip_tilt_deg))
        if available("left_hip", "right_hip") else None,
        "F03": value(sign * params.shoulder_mid_offset)
        if available("left_shoulder", "right_shoulder", "left_hip", "right_hip") else None,
        "L01": value(sign * params.head_offset_ratio)
        if available("nose", "left_shoulder", "right_shoulder") else None,
        "L02": value(fold(sign * lean))
        if available("left_shoulder", "right_shoulder", "left_hip", "right_hip") else None,
    }


def _figure_polygon(params: PersonParams) -> dict:
    """Pixel-space drawing anchors derived from the same parameter set."""
    doc = build_landmarks(params)
    width, height = doc["width"], doc["height"]
    points = {row["name"]: (row["x"] * width, row["y"] * height) for row in doc["landmarks"]}
    return points


def _draw_figure(draw: ImageDraw.ImageDraw, params: PersonParams, fill: tuple[int, int, int] | int) -> None:
    """Draw the body of the schematic figure with one flat fill."""
    width, height = params.image_width, params.image_height
    points = _figure_polygon(params)
    if not {"nose", "left_shoulder", "right_shoulder", "left_hip", "right_hip"} <= set(points):
        return

    head_r = width * 0.035
    nose_x, nose_y = points["nose"]
    draw.ellipse([nose_x - head_r, nose_y - head_r, nose_x + head_r, nose_y + head_r], fill=fill)
    torso = [
        points["left_shoulder"],
        points["right_shoulder"],
        points["right_hip"],
        points["left_hip"],
    ]
    draw.polygon(torso, fill=fill)
    for side in ("left", "right"):
        shoulder = points[f"{side}_shoulder"]
        elbow = points.get(f"{side}_elbow", (shoulder[0], shoulder[1] + height * 0.15))
        wrist = points.get(f"{side}_wrist", (elbow[0], elbow[1] + height * 0.13))
        draw.line([shoulder, elbow, wrist], fill=fill, width=max(3, int(width * 0.018)))
        hip = points[f"{side}_hip"]
        knee = points.get(f"{side}_knee", (hip[0], hip[1] + height * 0.2))
        ankle = points.get(f"{side}_ankle", (knee[0], knee[1] + height * 0.19))
        draw.line([hip, knee, ankle], fill=fill, width=max(4, int(width * 0.024)))


def render_schematic(
    params: PersonParams,
    *,
    blur_radius: float = 0.0,
    exposure: float = 1.0,
    grain: int = 12,
) -> bytes:
    """Render a schematic figure. Intentionally simple: not a photo of a person."""
    width, height = params.image_width, params.image_height
    image = Image.new("RGB", (width, height), (238, 240, 244))
    _draw_figure(ImageDraw.Draw(image), params, (48, 62, 92))
    return _encode(image, blur_radius, exposure, grain)


def render_figure_mask(params: PersonParams) -> Image.Image:
    """Ground-truth body mask (255 = body) for the same parameter set.

    Schematic images are the only place where a pixel-accurate reference exists;
    this is what makes a segmentation IoU measurement honest.
    """
    mask = Image.new("L", (params.image_width, params.image_height), 0)
    _draw_figure(ImageDraw.Draw(mask), params, 255)
    return mask


def _encode(image: Image.Image, blur_radius: float, exposure: float, grain: int) -> bytes:
    working = image
    if exposure != 1.0:
        working = working.point(lambda value: max(0, min(255, int(value * exposure))))
    if grain:
        noise = Image.effect_noise(working.size, grain).convert("RGB")
        working = Image.blend(working, noise, 0.2)
    if blur_radius:
        working = working.filter(ImageFilter.GaussianBlur(radius=blur_radius))
    buffer = io.BytesIO()
    working.convert("RGB").save(buffer, format="JPEG", quality=95)
    return buffer.getvalue()


SCENARIOS: tuple[Scenario, ...] = (
    Scenario("symmetric_baseline", PersonParams(), ("baseline",),
             "وضعیت متقارن و بدون انحراف"),
    Scenario("shoulder_tilt_positive", PersonParams(shoulder_tilt_deg=6.0), ("shoulder",),
             "شانهٔ راست پایین‌تر"),
    Scenario("shoulder_tilt_negative", PersonParams(shoulder_tilt_deg=-6.0), ("shoulder",),
             "شانهٔ چپ پایین‌تر"),
    Scenario("hip_tilt_positive", PersonParams(hip_tilt_deg=4.5), ("hip",),
             "لگن با شیب مثبت"),
    Scenario("hip_tilt_negative", PersonParams(hip_tilt_deg=-4.5), ("hip",),
             "لگن با شیب منفی"),
    Scenario("shoulder_midpoint_shift_right", PersonParams(shoulder_mid_offset=0.08), ("trunk",),
             "جابجایی افقی مرکز شانه به سمت راست"),
    Scenario("shoulder_midpoint_shift_left", PersonParams(shoulder_mid_offset=-0.08), ("trunk",),
             "جابجایی افقی مرکز شانه به سمت چپ"),
    Scenario("head_offset", PersonParams(head_offset_ratio=0.18), ("head",),
             "انحراف جانبی سر"),
    Scenario("trunk_lean", PersonParams(shoulder_mid_offset=0.2, head_offset_ratio=0.2), ("trunk",),
             "تنهٔ متمایل با انحراف سر"),
    Scenario("combined_asymmetry", PersonParams(shoulder_tilt_deg=5.0, hip_tilt_deg=-3.0, head_offset_ratio=0.12),
             ("combined",), "ترکیب عدم‌تقارن شانه، لگن و سر"),
    Scenario("mirrored_capture", PersonParams(shoulder_tilt_deg=5.0).mirrored(), ("mirror",),
             "تصویر آینه‌ای: قدر مطلق حفظ، علامت برعکس"),
    Scenario("low_visibility", PersonParams(visibility=0.35), ("visibility",),
             "visibility پایین در همهٔ نقاط"),
    Scenario("hidden_nose", PersonParams(hidden=("nose",)), ("missing",),
             "نقطهٔ سر نامشهود"),
    Scenario("hidden_right_hip", PersonParams(hidden=("right_hip",)), ("missing",),
             "لگن راست نامشهود"),
    Scenario("out_of_frame_shoulder", PersonParams(out_of_frame=("left_shoulder",)), ("range",),
             "مختصات خارج از محدودهٔ تصویر"),
    Scenario("cropped_legs", PersonParams(full_body=False), ("framing",),
             "فرد ناقص یا خارج از کادر"),
)


def scenario_documents() -> dict[str, dict]:
    """Landmarks plus reference values for every scenario."""
    documents: dict[str, dict] = {}
    for scenario in SCENARIOS:
        documents[scenario.name] = {
            "tags": list(scenario.tags),
            "note_fa": scenario.note_fa,
            "params": {
                "shoulder_tilt_deg": scenario.params.shoulder_tilt_deg,
                "hip_tilt_deg": scenario.params.hip_tilt_deg,
                "shoulder_mid_offset": scenario.params.shoulder_mid_offset,
                "head_offset_ratio": scenario.params.head_offset_ratio,
                "visibility": scenario.params.visibility,
                "hidden": list(scenario.params.hidden),
                "out_of_frame": list(scenario.params.out_of_frame),
                "mirror": scenario.params.mirror,
                "full_body": scenario.params.full_body,
            },
            "landmarks": build_landmarks(scenario.params),
            "expected": expected_measurements(scenario.params),
        }
    return documents


def write_scenario_files(directory: Path, summary_path: Optional[Path] = None) -> list[Path]:
    """Write one landmark file per scenario plus a combined expected-results file."""
    directory.mkdir(parents=True, exist_ok=True)
    documents = scenario_documents()
    written: list[Path] = []
    for name, document in documents.items():
        path = directory / f"{name}.json"
        path.write_text(json.dumps(document["landmarks"], ensure_ascii=False, indent=2), encoding="utf-8")
        written.append(path)
    summary = {
        "generator": "posture_ai.lab.synthetic",
        "generator_version": "lab-synthetic/0.2",
        "scenario_count": len(documents),
        "scenarios": {
            name: {
                "tags": document["tags"],
                "note_fa": document["note_fa"],
                "params": document["params"],
                "landmarks_file": f"{name}.json",
                "expected": document["expected"],
            }
            for name, document in documents.items()
        },
    }
    summary_path = summary_path or directory.parent / "expected_results.json"
    summary_path.parent.mkdir(parents=True, exist_ok=True)
    summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    written.append(summary_path)
    return written


def quality_case_images(params: Optional[PersonParams] = None) -> dict[str, bytes]:
    """Image-quality cases rendered from the same figure."""
    params = params or PersonParams()
    return {
        "good": render_schematic(params),
        "blurred": render_schematic(params, blur_radius=9.0),
        "dark": render_schematic(params, exposure=0.12),
        "bright": render_schematic(params, exposure=1.9),
        "low_resolution": render_schematic(replace(params, image_width=360, image_height=540)),
        "grainy": render_schematic(params, grain=90),
    }


def iter_scenarios(tags: Iterable[str] | None = None) -> tuple[Scenario, ...]:
    if not tags:
        return SCENARIOS
    wanted = set(tags)
    return tuple(item for item in SCENARIOS if wanted & set(item.tags))
