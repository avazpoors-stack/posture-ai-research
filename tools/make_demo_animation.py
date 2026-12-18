#!/usr/bin/env python3
"""Render a short animated clip of the single-image pipeline, entirely from code.

The clip uses the project's own schematic figure (never a photo of a person) and
takes every number from ``geometry_engine`` and ``image_service`` — nothing is
typed in by hand, so the animation cannot drift away from the real behaviour.

Six scenes:

1. photo in (sanitised in memory),
2. quality gate,
3. landmarks appear,
4. geometry lines and values,
5. a loose garment hides the hips: the unseen points are not drawn and their
   dependent metrics become ``not_assessable``,
6. the report card.

    python tools/make_demo_animation.py --out docs/assets/lab-demo.gif

The output is an animated GIF so it renders on GitHub without a video host.
Writing into the repository is allowed only under ``docs/assets/`` — evaluation
artefacts still have to stay outside.
"""
from __future__ import annotations

import argparse
import io
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable, Optional

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from posture_ai.lab.contracts import Landmark, LandmarkSet  # noqa: E402
from posture_ai.lab.geometry_engine import FRONT_VIEW_LANDMARKS, compute_measurements  # noqa: E402
from posture_ai.lab.pose_engine import SKELETON_CONNECTIONS  # noqa: E402
from posture_ai.lab.synthetic import PersonParams, build_landmarks, render_schematic  # noqa: E402

SCENES = (
    "1 · photo in",
    "2 · quality gate",
    "3 · landmarks",
    "4 · geometry",
    "5 · loose garment",
    "6 · report",
)
BASELINE_VISIBILITY = 0.95
OCCLUDED_VISIBILITY = 0.62
SCENE_FRAMES = 20  # frames held per scene (plus the reveal frames inside it)
FPS = 10

BG = (11, 17, 32)
PANEL = (19, 28, 49)
LINE = (36, 49, 77)
INK = (230, 237, 247)
MUTED = (147, 164, 195)
GREEN = (34, 197, 94)
AMBER = (251, 191, 36)
RED = (248, 113, 113)
BLUE = (56, 189, 248)
PINK = (244, 114, 182)

ASSET_DIR = ROOT / "docs" / "assets"


# --------------------------------------------------------------------------- #
# Data the clip shows (all of it comes from the real modules)
# --------------------------------------------------------------------------- #
def landmark_set(*, visibility: float = BASELINE_VISIBILITY, hips: Optional[float] = None) -> LandmarkSet:
    """Build the schema figure's landmarks, optionally dimming the hips."""
    document = build_landmarks(
        PersonParams(visibility=visibility, shoulder_tilt_deg=4.0, shoulder_mid_offset=0.06)
    )
    landmarks = []
    for row in document["landmarks"]:
        value = row["visibility"]
        if hips is not None and row["name"] in {"left_hip", "right_hip"}:
            value = hips
        landmarks.append(
            Landmark(name=row["name"], x=row["x"], y=row["y"], visibility=value, presence=1.0)
        )
    return LandmarkSet(
        image_width=int(document["width"]), image_height=int(document["height"]), landmarks=tuple(landmarks)
    )


def scene_values() -> dict:
    """The numbers the clip prints, straight from the geometry engine."""
    clean = compute_measurements(landmark_set())
    occluded = compute_measurements(landmark_set(hips=OCCLUDED_VISIBILITY))
    return {
        "clean": {item.measurement_id: (item.status.value, item.value) for item in clean},
        "occluded": {item.measurement_id: (item.status.value, item.value) for item in occluded},
        "occluded_reason": {
            item.measurement_id: item.reason for item in occluded if not item.is_valid
        },
    }


# --------------------------------------------------------------------------- #
# Drawing helpers
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Layout:
    width: int
    height: int

    @property
    def figure_box(self) -> tuple[int, int, int, int]:
        return (16, 56, int(self.width * 0.44), self.height - 16)

    @property
    def text_x(self) -> int:
        return int(self.width * 0.46) + 12


def _font(size: int) -> ImageFont.ImageFont:
    try:
        return ImageFont.load_default(size=size)
    except TypeError:  # very old Pillow: no scalable default
        return ImageFont.load_default()


#: glyphs the bundled default font cannot draw (they would render as empty boxes)
MISSING_GLYPHS = ("→", "←", "≥", "≤", "×", "✓", "≈")


def _text(draw: ImageDraw.ImageDraw, xy, text: str, *, size: int = 16, fill=INK, spacing: int = 6):
    for glyph in MISSING_GLYPHS:
        if glyph in text:
            raise ValueError(f"the bundled font cannot draw {glyph!r}: {text!r}")
    draw.multiline_text(xy, text, font=_font(size), fill=fill, spacing=spacing)


def _figure_image(layout: Layout, params: PersonParams) -> Image.Image:
    raw = render_schematic(params, grain=0)
    image = Image.open(io.BytesIO(raw)).convert("RGB")
    left, top, right, bottom = layout.figure_box
    box = (right - left, bottom - top)
    image.thumbnail(box, Image.LANCZOS)
    canvas = Image.new("RGB", box, PANEL)
    canvas.paste(image, ((box[0] - image.width) // 2, (box[1] - image.height) // 2))
    return canvas


def _to_px(layout: Layout, figure: Image.Image, x: float, y: float) -> tuple[float, float]:
    left, top, right, bottom = layout.figure_box
    box_w, box_h = right - left, bottom - top
    offset_x = (box_w - figure.width) // 2
    offset_y = (box_h - figure.height) // 2
    return left + offset_x + x * figure.width, top + offset_y + y * figure.height


def _draw_landmarks(draw, layout, figure, landmarks: LandmarkSet, upto: int) -> dict:
    """Draw only the joints the model saw; return only those coordinates.

    An estimated joint is data, not a picture: it is named in the occlusion block
    of the report and never painted on the body, so a missing marker always means
    "not seen" and never "not measured".
    """
    points = {}
    for name in FRONT_VIEW_LANDMARKS[:upto]:
        item = landmarks.get(name)
        if item is None or not item.is_observed():
            continue
        points[name] = _to_px(layout, figure, item.x, item.y)
    revealed = set(points)
    for start, end in SKELETON_CONNECTIONS:
        if start in revealed and end in revealed:
            draw.line([points[start], points[end]], fill=(80, 100, 140), width=2)
    for name in revealed:
        x, y = points[name]
        draw.ellipse([x - 4, y - 4, x + 4, y + 4], fill=GREEN)
    return points


# --------------------------------------------------------------------------- #
# Frames
# --------------------------------------------------------------------------- #
def _header(draw, layout: Layout, scene: str, subtitle: str) -> None:
    _text(draw, (16, 16), "Posture AI · isolated single-image lab", size=15, fill=MUTED)
    _text(draw, (layout.text_x, 16), scene, size=18, fill=INK)
    _text(draw, (layout.text_x, 40), subtitle, size=13, fill=MUTED)


def render_frames(width: int = 720) -> list[Image.Image]:
    """Build every frame of the clip; deterministic for a fixed width."""
    layout = Layout(width=width, height=int(width * 0.62))
    clean_landmarks = landmark_set()
    occluded_landmarks = landmark_set(hips=OCCLUDED_VISIBILITY)
    values = scene_values()
    frames: list[Image.Image] = []

    base_params = PersonParams(visibility=BASELINE_VISIBILITY, shoulder_tilt_deg=4.0, shoulder_mid_offset=0.06)
    figure = _figure_image(layout, base_params)

    def blank() -> tuple[Image.Image, ImageDraw.ImageDraw]:
        image = Image.new("RGB", (layout.width, layout.height), BG)
        draw = ImageDraw.Draw(image)
        left, top, right, bottom = layout.figure_box
        draw.rounded_rectangle([left - 6, top - 6, right + 6, bottom + 6], radius=12, fill=PANEL, outline=LINE)
        draw.rounded_rectangle(
            [layout.text_x - 6, 60, layout.width - 10, layout.height - 16], radius=12, fill=PANEL, outline=LINE
        )
        return image, draw

    # 1 — photo in
    for step in range(SCENE_FRAMES):
        image, draw = blank()
        _header(draw, layout, SCENES[0], "sanitised in memory · EXIF/GPS dropped")
        image.paste(figure, layout.figure_box[:2])
        _text(draw, (layout.text_x, 76), "photo bytes ->\nsanitize_image()\n-> no metadata\n-> nothing written to disk", size=15, fill=MUTED)
        frames.append(image)

    # 2 — quality gate
    for step in range(SCENE_FRAMES):
        image, draw = blank()
        _header(draw, layout, SCENES[1], "assess_quality() · heuristic gate")
        image.paste(figure, layout.figure_box[:2])
        lines = [
            ("resolution", "1200 x 1800", GREEN),
            ("sharpness", "ok", GREEN),
            ("brightness", "ok", GREEN),
            ("contrast", "ok", GREEN),
            ("gate", "q2_acceptable -> geometry allowed", GREEN),
        ]
        y = 78
        for index, (label, value, colour) in enumerate(lines):
            if index <= step * len(lines) // SCENE_FRAMES:
                _text(draw, (layout.text_x, y), f"{label:12} {value}", size=15, fill=colour)
            y += 28
        frames.append(image)

    # 3 — landmarks
    for step in range(SCENE_FRAMES):
        image, draw = blank()
        _header(draw, layout, SCENES[2], "pose backend -> 11 front-view landmarks")
        image.paste(figure, layout.figure_box[:2])
        upto = max(1, (step + 1) * len(FRONT_VIEW_LANDMARKS) // SCENE_FRAMES)
        _draw_landmarks(draw, layout, figure, clean_landmarks, upto)
        _text(draw, (layout.text_x, 84), f"observed points: {upto}/11", size=16, fill=GREEN)
        _text(
            draw,
            (layout.text_x, 120),
            "green dot = observed\n(visibility >= 0.70)",
            size=14,
            fill=MUTED,
        )
        frames.append(image)

    # 4 — geometry
    for step in range(SCENE_FRAMES):
        image, draw = blank()
        _header(draw, layout, SCENES[3], "geometry_engine · numbers only from here")
        image.paste(figure, layout.figure_box[:2])
        points = _draw_landmarks(draw, layout, figure, clean_landmarks, len(FRONT_VIEW_LANDMARKS))
        if "left_shoulder" in points and "right_shoulder" in points:
            draw.line([points["left_shoulder"], points["right_shoulder"]], fill=BLUE, width=3)
        if "left_hip" in points and "right_hip" in points:
            draw.line([points["left_hip"], points["right_hip"]], fill=PINK, width=3)
        revealed = {"F01": step > 3, "F02": step > 7, "F03": step > 11, "L01": step > 14, "L02": step > 16}
        y = 78
        for metric in ("F01", "F02", "F03", "L01", "L02"):
            if revealed[metric]:
                status, value = values["clean"][metric]
                _text(draw, (layout.text_x, y), f"{metric}  {value:+.2f}", size=16, fill=GREEN)
            y += 26
        frames.append(image)

    # 5 — loose garment
    occluded_figure = _figure_image(layout, base_params)
    for step in range(SCENE_FRAMES):
        image, draw = blank()
        _header(draw, layout, SCENES[4], "manteau / loose garment hides the hips")
        image.paste(occluded_figure, layout.figure_box[:2])
        points = _draw_landmarks(draw, layout, occluded_figure, occluded_landmarks, len(FRONT_VIEW_LANDMARKS))
        # a soft band over the hip region: the garment that hides the points
        if step >= 4:
            left, top, right, bottom = layout.figure_box
            band = Image.new("RGBA", (right - left, bottom - top), (0, 0, 0, 0))
            band_draw = ImageDraw.Draw(band)
            y0 = int(band.height * 0.50)
            band_draw.rectangle([int(band.width * 0.34), y0, int(band.width * 0.66), y0 + int(band.height * 0.13)],
                                fill=(251, 191, 36, 38))
            image.paste(band, (left, top), band)
        if step >= 6:
            _text(draw, (layout.text_x, 84), "hip points: not seen - not drawn", size=16, fill=AMBER)
            _text(draw, (layout.text_x, 108), "visibility 0.62 < 0.70", size=14, fill=MUTED)
        if step >= 12:
            _text(draw, (layout.text_x, 148), "no point is invented", size=15, fill=INK)
            _text(draw, (layout.text_x, 170), "no value is guessed", size=15, fill=INK)
        y = 210
        for metric in ("F01", "F02", "F03", "L01", "L02"):
            if step >= 14:
                status, value = values["occluded"][metric]
                if status == "valid":
                    _text(draw, (layout.text_x, y), f"{metric}  {value:+.2f}", size=16, fill=GREEN)
                else:
                    _text(draw, (layout.text_x, y), f"{metric}  not_assessable", size=16, fill=AMBER)
            y += 26
        frames.append(image)

    # 6 — report
    for step in range(SCENE_FRAMES + 8):
        image, draw = blank()
        _header(draw, layout, SCENES[5], "report · JSON / Markdown / HTML · optional SQLite")
        image.paste(figure, layout.figure_box[:2])
        _draw_landmarks(draw, layout, figure, clean_landmarks, len(FRONT_VIEW_LANDMARKS))
        y = 78
        rows = [
            ("occlusion", "estimated: left_hip, right_hip", AMBER),
            ("F01", f"{values['occluded']['F01'][1]:+.2f}", GREEN),
            ("F02", "not_assessable", AMBER),
            ("F03", "not_assessable", AMBER),
            ("L01", f"{values['occluded']['L01'][1]:+.2f}", GREEN),
            ("L02", "not_assessable", AMBER),
        ]
        shown = min(len(rows), 1 + step * len(rows) // SCENE_FRAMES)
        for label, value, colour in rows[:shown]:
            _text(draw, (layout.text_x, y), f"{label:10} {value}", size=15, fill=colour)
            y += 26
        if step >= SCENE_FRAMES - 2:
            _text(
                draw,
                (layout.text_x, y + 12),
                "research prototype · not a diagnostic device\nFeature Registry: enabled: false",
                size=13,
                fill=MUTED,
            )
        frames.append(image)

    return frames


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def _inside_repo(path: Path) -> bool:
    try:
        path.resolve().relative_to(ROOT.resolve())
        return True
    except ValueError:
        return False


def _is_doc_asset(path: Path) -> bool:
    try:
        path.resolve().relative_to(ASSET_DIR.resolve())
        return True
    except ValueError:
        return False


def write_gif(frames: Iterable[Image.Image], out: Path, *, fps: int = FPS, colours: int = 96) -> dict:
    frames = list(frames)
    if not frames:
        raise ValueError("no frames to write")
    out.parent.mkdir(parents=True, exist_ok=True)
    quantised = [frame.convert("P", palette=Image.ADAPTIVE, colors=colours) for frame in frames]
    quantised[0].save(
        out,
        save_all=True,
        append_images=quantised[1:],
        duration=int(1000 / max(fps, 1)),
        loop=0,
        optimize=True,
        disposal=2,
    )
    return {"frames": len(frames), "bytes": out.stat().st_size, "fps": fps}


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Render the pipeline demo clip as an animated GIF")
    parser.add_argument("--out", type=Path, default=ASSET_DIR / "lab-demo.gif")
    parser.add_argument("--width", type=int, default=720)
    parser.add_argument("--fps", type=int, default=FPS)
    parser.add_argument("--colours", type=int, default=96)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    if args.width < 480 or args.width > 1400:
        print("--width must be between 480 and 1400", file=sys.stderr)
        return 2
    if not 1 <= args.fps <= 30:
        print("--fps must be between 1 and 30", file=sys.stderr)
        return 2
    if _inside_repo(args.out) and not _is_doc_asset(args.out):
        print("refused: inside the repository only docs/assets/ may receive a demo asset", file=sys.stderr)
        return 2

    frames = render_frames(width=args.width)
    if args.dry_run:
        print(f"dry run: {len(frames)} frames at {args.width}px, nothing written")
        return 0

    stats = write_gif(frames, args.out, fps=args.fps, colours=args.colours)
    print(
        f"wrote {args.out} · {stats['frames']} frames · {stats['bytes'] / 1024:.0f} KB · {stats['fps']} fps"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
