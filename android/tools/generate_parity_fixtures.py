"""Generate parity fixtures from the **Python** engine for the Android/Kotlin port.

This tool is the source of truth for behavioural parity: it runs the real
`posture_ai.lab` code, records the deterministic inputs *and* the expected
outputs, and writes them to `android/core/src/test/resources/parity/`.
`./gradlew :core:test` then replays those inputs through the Kotlin port and
fails on any difference.

Nothing here modifies the research engine; it only imports it.

Usage:
    python3 android/tools/generate_parity_fixtures.py [--check]

    --check   regenerate into a temporary directory and fail if the committed
              fixtures differ (used by CI so fixtures cannot drift silently).
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DIR = REPO_ROOT / "android" / "core" / "src" / "test" / "resources" / "parity"

sys.path.insert(0, str(REPO_ROOT / "src"))

from PIL import Image, ImageDraw, ImageFilter, ImageStat  # noqa: E402

from posture_ai.lab.contracts import QualityStatus  # noqa: E402
from posture_ai.lab.image_service import assess_quality, load_policy  # noqa: E402
from posture_ai.lab.multiview.aggregator import aggregate  # noqa: E402
from posture_ai.lab.multiview.catalog import CATALOG  # noqa: E402
from posture_ai.lab.multiview.engine import analyze_view  # noqa: E402
from posture_ai.lab.multiview.report import render_multiview_html_fa  # noqa: E402
from posture_ai.lab.multiview.views import ViewName  # noqa: E402
from posture_ai.lab.pose_engine import JsonLandmarkBackend  # noqa: E402

FIXED_TIMESTAMP = "2024-05-21T09:30:00+00:00"
FIXED_VERSION = "lab-mvp/0.4"


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def make_photo(kind: str, width: int = 800, height: int = 1200) -> Image.Image:
    """A synthetic standing-person photo with enough detail for the quality gate."""
    image = Image.new("RGB", (width, height), (238, 238, 232))
    draw = ImageDraw.Draw(image)
    for y in range(height):  # vertical light falloff
        shade = 238 - int(28 * (y / height))
        draw.line([(0, y), (width, y)], fill=(shade, shade, shade - 4))
    centre = width // 2
    draw.ellipse([centre - 70, 90, centre + 70, 240], fill=(58, 58, 62))          # head
    draw.rectangle([centre - 150, 250, centre + 150, 640], fill=(44, 46, 52))     # torso
    draw.rectangle([centre - 130, 640, centre - 30, 980], fill=(36, 38, 44))      # legs
    draw.rectangle([centre + 30, 640, centre + 130, 980], fill=(36, 38, 44))
    draw.rectangle([centre - 46, 980, centre + 46, 1140], fill=(30, 30, 34))      # feet
    if kind == "side":
        draw.rectangle([centre + 60, 340, centre + 120, 470], fill=(70, 70, 78))
    if kind == "back":
        draw.rectangle([centre - 40, 300, centre + 40, 420], fill=(78, 78, 86))
    return image.filter(ImageFilter.SMOOTH)


def encode(image: Image.Image, fmt: str = "JPEG") -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format=fmt, quality=86)
    return buffer.getvalue()


def landmark_rows(points: dict[str, tuple[float, float, float]]) -> list[dict]:
    return [
        {"name": name, "x": x, "y": y, "z": 0.0, "visibility": vis, "presence": 1.0}
        for name, (x, y, vis) in points.items()
    ]


BODY_TEMPLATE: dict[str, tuple[float, float, float]] = {
    "nose": (0.500, 0.120, 0.95),
    "left_ear": (0.462, 0.118, 0.88),
    "right_ear": (0.538, 0.118, 0.87),
    "left_shoulder": (0.400, 0.245, 0.94),
    "right_shoulder": (0.600, 0.248, 0.93),
    "left_hip": (0.430, 0.520, 0.92),
    "right_hip": (0.570, 0.523, 0.91),
    "left_knee": (0.432, 0.720, 0.90),
    "right_knee": (0.568, 0.722, 0.90),
    "left_ankle": (0.434, 0.930, 0.88),
    "right_ankle": (0.566, 0.932, 0.88),
}


def body(**overrides: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    points = dict(BODY_TEMPLATE)
    points.update(overrides)
    return points


def side_body(**overrides: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    """Foreshortened shoulders: the heuristic then says 'side'."""
    points = body(
        left_shoulder=(0.462, 0.245, 0.93),
        right_shoulder=(0.538, 0.247, 0.92),
        left_hip=(0.478, 0.520, 0.91),
        right_hip=(0.522, 0.522, 0.90),
        nose=(0.545, 0.120, 0.95),
        left_ear=(0.520, 0.118, 0.86),
        right_ear=(0.556, 0.118, 0.85),
    )
    points.update(overrides)
    return points


def back_body(**overrides: tuple[float, float, float]) -> dict[str, tuple[float, float, float]]:
    """No nose: the heuristic then says 'back'."""
    points = body(
        left_shoulder=(0.398, 0.246, 0.93),
        right_shoulder=(0.604, 0.250, 0.93),
    )
    points.pop("nose")
    points.update(overrides)
    return points


def dump_landmarks(points: dict[str, tuple[float, float, float]], path: Path) -> None:
    payload = {"width": 800, "height": 1200, "landmarks": landmark_rows(points)}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def quality_payload(quality) -> dict:
    return {
        "status": quality.status.value,
        "width": quality.width,
        "height": quality.height,
        "sharpness": quality.sharpness,
        "brightness": quality.brightness,
        "contrast": quality.contrast,
        "reasons": list(quality.reasons),
        "details": dict(quality.details),
    }


def measurement_payload(measurement) -> dict:
    return {
        "measurement_id": measurement.measurement_id,
        "name_fa": measurement.name_fa,
        "unit": measurement.unit,
        "status": measurement.status.value,
        "value": measurement.value,
        "reason": measurement.reason,
        "registry_id": measurement.registry_id,
        "registry_status": measurement.registry_status,
        "formula": measurement.formula,
        "limitations": list(measurement.limitations),
    }


def view_payload(view: ViewName, report) -> dict:
    return {
        "view": view.value,
        "state": report.state.value,
        "quality": quality_payload(report.quality) if report.quality else None,
        "measurements": [measurement_payload(item) for item in report.measurements],
        "messages_fa": list(report.messages_fa),
        "limitations": list(report.limitations),
        "occlusion": {
            "policy": report.occlusion.get("policy"),
            "observed_visibility_min": report.occlusion.get("observed_visibility_min"),
            "observed": report.occlusion.get("observed", []),
            "estimated": report.occlusion.get("estimated", []),
            "missing": report.occlusion.get("missing", []),
            "clothing_occlusion_suspected": report.occlusion.get("clothing_occlusion_suspected"),
            "note_fa": report.occlusion.get("note_fa"),
        },
    }


def metric_payload(metric) -> dict:
    return {
        "metric_id": metric.metric_id,
        "name_fa": metric.name_fa,
        "unit": metric.unit,
        "status": metric.status.value,
        "value": metric.value,
        "reason": metric.reason,
        "source_views": [item.value for item in metric.source_views],
        "required_view": metric.required_view.value if metric.required_view else None,
        "limitations": list(metric.limitations),
        "registry_status": metric.registry_status,
    }


# --------------------------------------------------------------------------- #
# fixtures
# --------------------------------------------------------------------------- #
def build_measurement_cases(tmp: Path) -> list[dict]:
    """Every geometry case: same landmarks in, same numbers/blocked reasons out."""
    cases: list[dict] = []
    scenario_sets: dict[str, tuple[ViewName, dict]] = {
        "front_symmetric": (ViewName.FRONT, body()),
        "front_shoulder_tilt": (ViewName.FRONT, body(left_shoulder=(0.400, 0.225, 0.94))),
        "front_hip_tilt": (ViewName.FRONT, body(left_hip=(0.430, 0.505, 0.92))),
        "front_head_offset": (ViewName.FRONT, body(nose=(0.455, 0.120, 0.95))),
        "front_low_visibility_hip": (ViewName.FRONT, body(right_hip=(0.570, 0.523, 0.62))),
        "front_estimated_hip": (ViewName.FRONT, body(right_hip=(0.570, 0.523, 0.66))),
        "front_hidden_shoulder": (ViewName.FRONT, {k: v for k, v in body().items() if k != "right_shoulder"}),
        "front_out_of_frame": (ViewName.FRONT, body(left_ankle=(0.434, 1.04, 0.88))),
        "side_typical": (ViewName.SIDE, side_body(nose=(0.585, 0.120, 0.95))),
        "side_head_forward": (ViewName.SIDE, side_body(nose=(0.640, 0.120, 0.95))),
        "back_typical": (ViewName.BACK, back_body()),
        "back_shoulder_tilt": (ViewName.BACK, back_body(right_shoulder=(0.604, 0.230, 0.93))),
    }

    for name, (view, points) in scenario_sets.items():
        landmark_path = tmp / f"{name}.json"
        dump_landmarks(points, landmark_path)
        backend = JsonLandmarkBackend(landmark_path)
        estimate = backend.extract(b"")
        if view is ViewName.FRONT:
            from posture_ai.lab.geometry_engine import compute_measurements as compute
        elif view is ViewName.BACK:
            from posture_ai.lab.geometry_engine import compute_backview_measurements as compute
        else:
            from posture_ai.lab.geometry_engine import compute_sideview_measurements as compute
        measurements = compute(estimate.landmarks)
        cases.append(
            {
                "name": name,
                "view": view.value,
                "landmarks": landmark_rows(points),
                "width": 800,
                "height": 1200,
                "expected": [measurement_payload(item) for item in measurements],
            }
        )
    return cases


def build_quality_cases(tmp: Path) -> list[dict]:
    """The gate runs on real images; the recorded statistics are the shared inputs.

    Each case is a photograph-like image, the three statistics the Python quality
    stage measured on it, and the exact level/reasons that stage returned. The
    Kotlin `assessQuality(width, height, sharpness, brightness, contrast)` must
    reproduce the same level and reason list from the same three numbers.
    """
    variants = [
        ("sharp_bright", 1200, 1600, 1.0, 1.0, 0.0),
        ("normal_light", 1200, 1600, 1.0, 0.85, 0.0),
        ("dark", 1200, 1600, 1.0, 0.18, 0.0),
        ("very_dark", 1200, 1600, 1.0, 0.08, 0.0),
        ("overexposed", 1200, 1600, 1.0, 1.30, 0.0),
        ("low_light_blur", 1200, 1600, 1.0, 0.55, 0.35),
        ("flat_contrast", 1200, 1600, 1.0, 1.0, 0.08),
        ("small", 400, 600, 1.0, 1.0, 0.0),
        ("below_q2", 700, 1000, 1.0, 1.0, 0.0),
        ("protocol_size", 1080, 1440, 1.0, 1.0, 0.0),
        ("phone_size", 2400, 3200, 1.0, 1.0, 0.0),
        ("wide_only_too_small", 479, 2000, 1.0, 1.0, 0.0),
        ("tall_ok", 720, 1200, 1.0, 1.0, 0.0),
    ]
    cases = []
    for name, width, height, blur, exposure, contrast_scale in variants:
        image = make_photo("front", width=width, height=height)
        if contrast_scale > 0:
            image = _flatten_contrast(image, contrast_scale)
        if exposure != 1.0:
            image = image.point(lambda value: max(0, min(255, int(value * exposure))))
        if blur > 1.0:
            image = image.filter(ImageFilter.GaussianBlur(radius=blur))
        quality = assess_quality(image)
        cases.append(
            {
                "name": name,
                "width": quality.width,
                "height": quality.height,
                "sharpness": quality.sharpness,
                "brightness": quality.brightness,
                "contrast": quality.contrast,
                "expected": {"status": quality.status.value, "reasons": list(quality.reasons)},
            }
        )
    return cases


def _flatten_contrast(image: Image.Image, scale: float) -> Image.Image:
    """Pull every channel toward the image mean, lowering contrast."""
    stat = ImageStat.Stat(image)
    means = stat.mean

    def mapper(index):
        return lambda value: max(0, min(255, int(means[index] + (value - means[index]) * scale)))

    bands = [image.getchannel(index).point(mapper(index)) for index in range(3)]
    return Image.merge("RGB", bands)


def build_engine_cases(tmp: Path) -> list[dict]:
    """Full per-view pipeline (quality gate → framing → view check → geometry)."""
    photos = {
        "front": encode(make_photo("front")),
        "side": encode(make_photo("side")),
        "back": encode(make_photo("back")),
        "dark": encode(make_photo("front").point(lambda value: int(value * 0.12))),
        "small": encode(make_photo("front", width=400, height=600)),
    }
    (tmp / "photos").mkdir(exist_ok=True)
    for name, data in photos.items():
        (tmp / "photos" / f"{name}.jpg").write_bytes(data)

    cases: list[dict] = []
    scenarios = [
        ("front_ok", "front", "front", body()),
        ("side_ok", "side", "side", side_body(nose=(0.585, 0.120, 0.95))),
        ("back_ok", "back", "back", back_body()),
        ("side_photo_in_front_slot", "front", "front", side_body()),
        ("low_light", "dark", "front", body()),
        ("resolution_too_low", "small", "front", body()),
        ("body_too_small_in_frame", "front", "front", {
            **{k: (v[0] * 0.4 + 0.3, v[1] * 0.4 + 0.3, v[2]) for k, v in body().items()},
            "nose": (0.5, 0.32, 0.95),
        }),
        ("feet_not_visible", "front", "front", {k: v for k, v in body().items()
                                                if k not in ("left_ankle", "right_ankle")}),
        ("clothing_occlusion", "front", "front", body(
            left_hip=(0.430, 0.520, 0.55), right_hip=(0.570, 0.523, 0.58))),
        ("partially_low_confidence", "front", "front", body(right_hip=(0.570, 0.523, 0.64))),
        ("no_landmarks", "front", "front", None),
    ]

    for name, photo_key, view_key, points in scenarios:
        landmark_path = tmp / f"engine_{name}.json"
        if points is None:
            landmark_path = tmp / "engine_missing_backend.json"
            landmark_path.write_text("{}", encoding="utf-8")
        else:
            dump_landmarks(points, landmark_path)
        view = ViewName(view_key)
        if points is None:
            from posture_ai.lab.pose_engine import UnavailableBackend
            backend = UnavailableBackend("pose_landmarks_unavailable")
        else:
            backend = JsonLandmarkBackend(landmark_path)
        report = analyze_view(photos[photo_key], view, pose_backend=backend)
        cases.append(
            {
                "name": name,
                "view": view.value,
                "image": f"photos/{photo_key}.jpg",
                "landmarks": landmark_rows(points) if points else None,
                "pose_reason": None if points else backend.available()[1],
                "pose_backend": backend.name,
                "expected": view_payload(view, report),
            }
        )
    return cases


def build_session_cases() -> list[dict]:
    """Aggregation + report: combination rules and byte-identical HTML.

    Quality comes from the real `assess_quality` on a real image, so the session
    cases exercise the same gate the device does.
    """
    good_photo = make_photo("front", width=1200, height=1600)
    dark_photo = make_photo("front", width=1200, height=1600).point(
        lambda value: max(0, min(255, int(value * 0.12))))
    good_quality = assess_quality(good_photo)
    dark_quality = assess_quality(dark_photo)
    assert good_quality.status is QualityStatus.Q3_PROTOCOL_COMPLIANT, good_quality.status

    session_inputs = [
        (
            "all_three_good",
            {
                ViewName.FRONT: (body(), good_quality),
                ViewName.SIDE: (side_body(), good_quality),
                ViewName.BACK: (back_body(), good_quality),
            },
        ),
        (
            "front_and_back_conflict",
            {
                ViewName.FRONT: (body(left_shoulder=(0.400, 0.205, 0.94)), good_quality),
                ViewName.BACK: (back_body(right_shoulder=(0.604, 0.246, 0.93)), good_quality),
            },
        ),
        ("front_only", {ViewName.FRONT: (body(), good_quality)}),
        ("front_dark_only", {ViewName.FRONT: (body(), dark_quality)}),
        ("no_views", {}),
    ]

    cases: list[dict] = []
    for name, inputs in session_inputs:
        from posture_ai.lab.contracts import Landmark, LandmarkSet

        views = {}
        serialized_inputs = []
        for view, (points, quality) in inputs.items():
            landmark_set = LandmarkSet(
                image_width=quality.width,
                image_height=quality.height,
                landmarks=tuple(
                    Landmark(name=n, x=x, y=y, z=0.0, visibility=v, presence=1.0)
                    for n, (x, y, v) in points.items()
                ),
            )
            if view is ViewName.FRONT:
                from posture_ai.lab.geometry_engine import compute_measurements as compute
            elif view is ViewName.BACK:
                from posture_ai.lab.geometry_engine import compute_backview_measurements as compute
            else:
                from posture_ai.lab.geometry_engine import compute_sideview_measurements as compute
            measurements = compute(landmark_set)
            report = analyze_view_with_quality(view, quality, landmark_set, measurements)
            views[view] = report
            serialized_inputs.append(
                {
                    "view": view.value,
                    "quality": quality_payload(quality),
                    "landmarks": landmark_rows(points),
                    "width": quality.width,
                    "height": quality.height,
                }
            )

        aggregated = aggregate(views)
        html = render_multiview_html_fa(
            aggregated, generated_at=FIXED_TIMESTAMP, version=FIXED_VERSION
        )
        cases.append(
            {
                "name": name,
                "generated_at": FIXED_TIMESTAMP,
                "version": FIXED_VERSION,
                "inputs": serialized_inputs,
                "expected": {
                    "views": {view.value: view_payload(view, report) for view, report in views.items()},
                    "metrics": [metric_payload(item) for item in aggregated.metrics],
                    "conflicts": [item.as_dict() for item in aggregated.conflicts],
                    "summary_fa": aggregated.summary_fa,
                    "coverage": aggregated.coverage,
                    "limitations": list(aggregated.limitations),
                    "html": html,
                },
            }
        )
    return cases


def analyze_view_with_quality(view, quality, landmarks, measurements):
    """Reproduce engine.analyze_view's decision order for a pre-measured capture.

    `analyze_view` decodes bytes and calls the pose backend; the fixture already
    holds the decoded quality and the landmarks, so the same decision order is
    replayed here on those two inputs. The Kotlin `analyzeView` takes exactly the
    same two inputs, which is what makes the comparison meaningful.
    """
    from posture_ai.lab.assessment_engine import occlusion_block
    from posture_ai.lab.contracts import QUALITY_ORDER
    from posture_ai.lab.geometry_engine import (
        FRONT_VIEW_LANDMARKS,
        estimate_view,
        framing_reasons,
    )
    from posture_ai.lab.image_service import load_policy
    from posture_ai.lab.multiview.engine import (
        VIEW_CHECK_TOLERANCE,
        _measurements_for,
        _report,
        _settings,
    )
    from posture_ai.lab.multiview.views import CaptureState

    settings = _settings(load_policy())
    if QUALITY_ORDER.index(quality.status) < QUALITY_ORDER.index(QualityStatus.Q2_ACCEPTABLE):
        return _report(
            view,
            CaptureState.NEEDS_RETAKE,
            quality=quality,
            measurements=_measurements_for(
                view, None, allowed=False,
                reason="capture_quality_below_q2_measurement_blocked", settings=settings),
            codes=tuple(quality.reasons) or ("capture_quality_below_q2_measurement_blocked",),
        )

    observed = sum(
        1 for name in FRONT_VIEW_LANDMARKS
        if landmarks.get(name) is not None and landmarks.get(name).is_observed(settings["observed_min"])
    )
    if observed < len(FRONT_VIEW_LANDMARKS) // 2:
        return _report(
            view, CaptureState.PROCESSING_FAILED, quality=quality,
            measurements=_measurements_for(view, landmarks, allowed=False,
                                           reason="pose_landmarks_unavailable", settings=settings),
            occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
            codes=("pose_landmarks_unavailable",),
            limitations=(f"تنها {observed} نقطه از ۱۱ نقطه با اطمینان دیده شد؛ محاسبهٔ هندسی انجام نشد.",),
        )

    framing = framing_reasons(
        landmarks, min_visibility=settings["min_visibility"],
        head_margin_min=settings["head_margin_min"],
        foot_margin_min=settings["foot_margin_min"],
        body_height_ratio_min=settings["body_height_ratio_min"],
    )
    if framing:
        return _report(
            view, CaptureState.NEEDS_RETAKE, quality=quality,
            measurements=_measurements_for(view, landmarks, allowed=False,
                                           reason="capture_framing_failed", settings=settings),
            occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
            codes=framing,
            limitations=("کادر یا کامل‌بودن بدن اجازهٔ محاسبهٔ هندسی نداد.",),
        )

    guess, evidence = estimate_view(landmarks, min_visibility=settings["min_visibility"])
    if guess not in VIEW_CHECK_TOLERANCE[view]:
        return _report(
            view, CaptureState.NEEDS_RETAKE, quality=quality,
            measurements=_measurements_for(view, landmarks, allowed=False,
                                           reason="view_mismatch", settings=settings),
            occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
            codes=("view_mismatch",),
            limitations=(
                f"تشخیص نما تقریبی است؛ شاهدها: {', '.join(evidence)}.",
                "شاخص‌های هندسی با نمای نادرست گزارش نمی‌شوند.",
            ),
        )

    blocked_codes = tuple(item.reason for item in measurements if not item.is_valid and item.reason)
    return _report(
        view, CaptureState.ACCEPTED, quality=quality, measurements=measurements,
        occlusion=occlusion_block(landmarks, observed_min=settings["observed_min"]),
        codes=blocked_codes,
        limitations=tuple(dict.fromkeys(
            limitation for item in measurements for limitation in item.limitations)),
    )


def build_image_stats_cases(tmp: Path) -> dict:
    """Gray-level statistics parity: exact luminance, tolerant edge energy."""
    # 1) luminance conversion parity from a deliberate RGB pattern
    pattern = Image.new("RGB", (64, 48))
    pixels = []
    for y in range(48):
        for x in range(64):
            rgb = ((x * 4) % 256, (y * 5) % 256, ((x + y) * 3) % 256)
            pattern.putpixel((x, y), rgb)
            pixels.append(rgb)
    gray_pattern = pattern.convert("L")
    gray_bytes = gray_pattern.tobytes()

    # 2) whole-photo statistics from real pixels
    photo = make_photo("front", width=600, height=900).crop((200, 220, 400, 520))
    gray_photo = photo.convert("L")
    stat = ImageStat.Stat(gray_photo)
    sharpness = _python_sharpness(gray_photo)

    # 3) the same pipeline above the 512px sample width, where Pillow resamples
    #    with a scaled triangle filter before the edge pass. A 2x2 bilinear
    #    downscale would give a different standard deviation, so this case keeps
    #    the Kotlin resampler honest.
    wide = make_photo("front", width=640, height=900)
    gray_wide = wide.convert("L")
    wide_stat = ImageStat.Stat(gray_wide)

    return {
        "luminance": {
            "width": pattern.width,
            "height": pattern.height,
            "rgb": [[r, g, b] for (r, g, b) in pixels],
            "expected_gray_base64": base64.b64encode(gray_bytes).decode("ascii"),
        },
        "photos": [
            {
                "name": "synthetic_standing_front",
                "width": photo.width,
                "height": photo.height,
                "gray_base64": base64.b64encode(gray_photo.tobytes()).decode("ascii"),
                "expected": {
                    "brightness": round(float(stat.mean[0]), 2),
                    "contrast": round(float(stat.stddev[0]), 2),
                    "sharpness": sharpness,
                },
            },
            {
                "name": "synthetic_standing_front_downscaled",
                "width": gray_wide.width,
                "height": gray_wide.height,
                "gray_base64": base64.b64encode(gray_wide.tobytes()).decode("ascii"),
                "expected": {
                    "brightness": round(float(wide_stat.mean[0]), 2),
                    "contrast": round(float(wide_stat.stddev[0]), 2),
                    "sharpness": _python_sharpness(gray_wide),
                },
            },
        ],
    }


def _python_sharpness(gray: Image.Image) -> float:
    sample = gray.copy()
    if sample.width > 512:
        ratio = 512 / sample.width
        sample = sample.resize((512, max(1, int(sample.height * ratio))), Image.Resampling.BILINEAR)
    edges = sample.filter(ImageFilter.FIND_EDGES)
    return round(float(ImageStat.Stat(edges).stddev[0]), 2)


def build_catalog_payload() -> dict:
    return {
        "metrics": [
            {
                "metric_id": spec.metric_id,
                "name_fa": spec.name_fa,
                "unit": spec.unit,
                "view": spec.view.value if spec.view else None,
                "required_landmarks": list(spec.required_landmarks),
                "registry_status": spec.registry_status,
                "implemented": spec.implemented,
                "evaluable": spec.evaluable,
                "not_evaluable_reason": spec.not_evaluable_reason,
                "limitations": list(spec.limitations),
            }
            for spec in CATALOG
        ]
    }


# --------------------------------------------------------------------------- #
# entry point
# --------------------------------------------------------------------------- #
def generate(target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        payloads = {
            "measurements.json": {"cases": build_measurement_cases(tmp)},
            "quality.json": {"cases": build_quality_cases(tmp)},
            "engine.json": {"cases": build_engine_cases(tmp)},
            "sessions.json": {"cases": build_session_cases()},
            "image_stats.json": build_image_stats_cases(tmp),
            "catalog.json": build_catalog_payload(),
        }
        # keep the photos used by engine.json so the Python side can be re-run
        photos_target = target / "photos"
        photos_source = tmp / "photos"
        if photos_source.exists():
            photos_target.mkdir(parents=True, exist_ok=True)
            for item in photos_source.iterdir():
                (photos_target / item.name).write_bytes(item.read_bytes())
                payloads.setdefault("_photos", []).append(item.name)
        payloads.pop("_photos", None)

        for name, payload in payloads.items():
            (target / name).write_text(
                json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=False),
                encoding="utf-8",
            )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="verify committed fixtures are current")
    args = parser.parse_args()

    if not args.check:
        generate(FIXTURE_DIR)
        print(f"parity fixtures written to {FIXTURE_DIR}")
        return 0

    with tempfile.TemporaryDirectory() as tmpdir:
        fresh = Path(tmpdir) / "parity"
        generate(fresh)
        problems = []
        for item in sorted(fresh.glob("*.json")):
            committed = FIXTURE_DIR / item.name
            if not committed.exists():
                problems.append(f"missing fixture: {item.name}")
            elif committed.read_bytes() != item.read_bytes():
                problems.append(f"fixture out of date: {item.name}")
        if problems:
            print("\n".join(problems))
            return 1
    print("parity fixtures are current")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
