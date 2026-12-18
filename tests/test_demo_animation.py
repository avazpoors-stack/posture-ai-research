"""The demo clip must be generated from real code, and stay honest.

Checks that the animation:

1. takes its numbers from ``geometry_engine`` (not hand-typed strings),
2. shows the occlusion case exactly as the engine reports it,
3. is deterministic, small enough for GitHub, and correctly timed,
4. never touches a human photo and never writes outside ``docs/assets/``,
5. is actually embedded in the README and documented.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools" / "make_demo_animation.py"
GIF = ROOT / "docs" / "assets" / "lab-demo.gif"
DOC = ROOT / "docs" / "DEMO_ANIMATION_FA.md"
README = ROOT / "README.md"
sys.path.insert(0, str(ROOT / "src"))


def _module():
    spec = importlib.util.spec_from_file_location("make_demo_animation", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules["make_demo_animation"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def tool():
    return _module()


class _Recorder:
    """A stand-in canvas that records what the drawing code asked for."""

    def __init__(self) -> None:
        self.ellipses = []
        self.lines = []

    def ellipse(self, box, fill=None, outline=None, width=1):
        self.ellipses.append({"box": box, "fill": fill, "outline": outline})

    def line(self, xy, fill=None, width=1):
        self.lines.append({"xy": xy, "fill": fill})


def test_the_demo_never_draws_an_estimated_joint(tool):
    """A guess is data, not pixels: the garment scene leaves the hips blank."""
    layout = tool.Layout(width=720, height=int(720 * 0.62))
    figure = tool._figure_image(layout, tool.PersonParams(visibility=tool.BASELINE_VISIBILITY))
    occluded = tool.landmark_set(hips=tool.OCCLUDED_VISIBILITY)
    draw = _Recorder()
    points = tool._draw_landmarks(draw, layout, figure, occluded, len(tool.FRONT_VIEW_LANDMARKS))

    assert "left_hip" not in points and "right_hip" not in points
    hip = occluded.get("left_hip")
    assert not hip.is_observed()
    hip_x = round(tool._to_px(layout, figure, hip.x, hip.y)[0], 3)
    hip_y = round(tool._to_px(layout, figure, hip.x, hip.y)[1], 3)
    for ellipse in draw.ellipses:
        left, top, right, bottom = ellipse["box"]
        assert not (left < hip_x < right and top < hip_y < bottom), ellipse
    # every drawn marker is the observed colour; no outline style exists at all
    assert draw.ellipses
    assert {ellipse["fill"] for ellipse in draw.ellipses} == {tool.GREEN}
    assert all(ellipse["outline"] is None for ellipse in draw.ellipses)
    # and no skeleton line hangs off a joint that was not seen
    for line in draw.lines:
        for x, y in line["xy"]:
            assert not (round(x, 3) == hip_x and round(y, 3) == hip_y)


# --------------------------------------------------------------------------- #
# Numbers come from the engine
# --------------------------------------------------------------------------- #
def test_scene_values_match_the_geometry_engine(tool):
    from posture_ai.lab.geometry_engine import compute_measurements

    values = tool.scene_values()
    clean = {item.measurement_id: (item.status.value, item.value) for item in compute_measurements(tool.landmark_set())}
    assert values["clean"] == clean


def test_occluded_values_are_not_assessable_for_hip_metrics(tool):
    values = tool.scene_values()
    assert values["occluded"]["F01"][0] == "valid"
    assert values["occluded"]["L01"][0] == "valid"
    for metric in ("F02", "F03", "L02"):
        status, value = values["occluded"][metric]
        assert status == "not_assessable"
        assert value is None
        assert values["occluded_reason"][metric].startswith("landmark_estimated_not_observed:")


def test_occlusion_scene_uses_a_visibility_below_the_observed_threshold(tool):
    from posture_ai.lab.contracts import OBSERVED_VISIBILITY_MIN

    assert tool.OCCLUDED_VISIBILITY < OBSERVED_VISIBILITY_MIN
    assert tool.BASELINE_VISIBILITY >= OBSERVED_VISIBILITY_MIN


def test_clean_figure_has_every_metric_valid(tool):
    assert {status for status, _ in tool.scene_values()["clean"].values()} == {"valid"}


# --------------------------------------------------------------------------- #
# Frames
# --------------------------------------------------------------------------- #
def test_frame_count_and_order(tool):
    frames = tool.render_frames(width=560)
    assert len(frames) == len(tool.SCENES) * tool.SCENE_FRAMES + 8
    assert frames[0].size == (560, int(560 * 0.62))


def test_rendering_is_deterministic(tool):
    first = tool.render_frames(width=520)
    second = tool.render_frames(width=520)
    assert len(first) == len(second)
    for left, right in zip(first[::17], second[::17]):
        assert left.tobytes() == right.tobytes()


def test_text_helper_rejects_glyphs_the_font_cannot_draw(tool):
    from PIL import Image, ImageDraw

    canvas = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    with pytest.raises(ValueError, match="cannot draw"):
        tool._text(canvas, (0, 0), "visibility >= 0.70 with an arrow →")


def test_frames_differ_between_scenes(tool):
    frames = tool.render_frames(width=520)
    step = tool.SCENE_FRAMES
    assert frames[step // 2].tobytes() != frames[step + step // 2].tobytes()
    assert frames[-1].tobytes() != frames[0].tobytes()


# --------------------------------------------------------------------------- #
# The committed GIF
# --------------------------------------------------------------------------- #
def test_committed_gif_exists_and_is_small_enough():
    assert GIF.is_file(), "run: python tools/make_demo_animation.py"
    assert GIF.stat().st_size <= 2_000_000, "the demo asset must stay light for GitHub"


def test_committed_gif_matches_a_fresh_render(tool, tmp_path):
    """The asset in the repository must be exactly what the tool produces."""
    fresh = tmp_path / "fresh.gif"
    assert tool.main(["--out", str(fresh)]) == 0
    assert fresh.read_bytes() == GIF.read_bytes(), "docs/assets/lab-demo.gif is stale: re-run the tool"


def test_committed_gif_is_a_loop_with_the_expected_duration():
    image = Image.open(GIF)
    total = 0
    for index in range(image.n_frames):
        image.seek(index)
        total += image.info.get("duration", 0)
    expected = (len(_module().SCENES) * _module().SCENE_FRAMES + 8) * (1000 // _module().FPS)
    assert image.n_frames >= 20
    assert abs(total - expected) <= 600  # identical frames are merged by the GIF writer
    assert image.info.get("loop") == 0


def test_committed_gif_is_portrait_panel_landscape_clip():
    image = Image.open(GIF)
    assert image.width > image.height
    assert 600 <= image.width <= 1200


# --------------------------------------------------------------------------- #
# Privacy and output rules
# --------------------------------------------------------------------------- #
def test_tool_only_uses_the_synthetic_figure():
    source = TOOL.read_text(encoding="utf-8")
    assert "render_schematic" in source
    for forbidden in ("requests", "urllib", "https://", "qwen", "mediapipe"):
        assert forbidden not in source.lower()


def test_cli_refuses_other_paths_inside_the_repository(tool, tmp_path, capsys):
    assert tool.main(["--out", str(ROOT / "lab_artifacts" / "demo.gif")]) == 2
    assert "only docs/assets" in capsys.readouterr().err
    assert not (ROOT / "lab_artifacts" / "demo.gif").exists()


def test_cli_allows_writes_outside_the_repository(tool, tmp_path):
    out = tmp_path / "demo.gif"
    assert tool.main(["--out", str(out), "--width", "520", "--fps", "5"]) == 0
    assert out.is_file() and out.stat().st_size > 0


def test_cli_dry_run_writes_nothing(tool, tmp_path):
    out = tmp_path / "demo.gif"
    assert tool.main(["--out", str(out), "--dry-run"]) == 0
    assert not out.exists()


def test_cli_rejects_absurd_parameters(tool, tmp_path):
    assert tool.main(["--out", str(tmp_path / "a.gif"), "--width", "100"]) == 2
    assert tool.main(["--out", str(tmp_path / "b.gif"), "--fps", "99"]) == 2


# --------------------------------------------------------------------------- #
# Documentation
# --------------------------------------------------------------------------- #
def test_readme_embeds_the_clip():
    text = README.read_text(encoding="utf-8")
    assert "docs/assets/lab-demo.gif" in text
    assert "ابزار تشخیص پزشکی نیست" in text


def test_doc_explains_what_the_clip_shows():
    text = DOC.read_text(encoding="utf-8")
    for phrase in ("make_demo_animation.py", "not_assessable", "بدون عکس واقعی"):
        assert phrase in text
