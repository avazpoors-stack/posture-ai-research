"""Skeleton overlay rendered as inline SVG (no image leaves the process)."""
from __future__ import annotations

from typing import Optional

from posture_ai.lab.contracts import OBSERVED_VISIBILITY_MIN, LandmarkSet
from posture_ai.lab.pose_engine import SKELETON_CONNECTIONS

# Only a point the model actually saw is drawn. A coordinate the model produced
# without seeing the joint (loose garment, coat, headscarf, ...) is still recorded
# in the data and named in the occlusion block, but it never appears on the
# picture: a guessed joint drawn on a body reads as an observation.
DRAW_VISIBILITY_MIN = OBSERVED_VISIBILITY_MIN


def render_overlay_svg(
    landmarks: Optional[LandmarkSet],
    max_width: int = 420,
    *,
    transparent: bool = True,
) -> str:
    """Return an SVG skeleton.

    ``transparent=True`` produces an overlay that can be stacked on top of the
    uploaded photo in the browser (the image itself is never re-uploaded for
    drawing). ``transparent=False`` produces a standalone dark plate for the CLI
    and for saved artefacts.
    """
    if landmarks is None or not landmarks.landmarks:
        return (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 320 120" width="320" height="120">'
            '<rect width="320" height="120" fill="#f4f5f7" rx="12"/>'
            '<text x="160" y="64" text-anchor="middle" font-size="13" fill="#6b7280" '
            'font-family="sans-serif">اسکلت نقاط بدن در دسترس نیست</text></svg>'
        )

    width = landmarks.image_width or 1
    height = landmarks.image_height or 1
    scale = max_width / width
    height_px = round(height * scale, 1)

    def point(name: str) -> Optional[tuple[float, float]]:
        item = landmarks.get(name)
        if item is None or not item.is_observed(DRAW_VISIBILITY_MIN):
            return None
        return round(item.x * width * scale, 1), round(item.y * height * scale, 1)

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {max_width} {height_px}" '
        f'width="100%" preserveAspectRatio="xMidYMid meet" style="display:block">'
    ]
    if not transparent:
        parts.append(f'<rect width="{max_width}" height="{height_px}" fill="#0f172a" rx="10"/>')

    if transparent:
        underlay, underlay_width = "#0b1120", 4.5
        overlay_width = 2.0
    else:
        underlay, underlay_width = "#0b1120", 0.0
        overlay_width = 2.4

    def line_segment(x1, y1, x2, y2, colour, width_px, dash=None, opacity=1.0):
        dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
        return (
            f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{colour}" '
            f'stroke-width="{width_px}" stroke-opacity="{opacity}" stroke-linecap="round"{dash_attr}/>'
        )

    # Reference lines: shoulder and hip are drawn across the body so the tilt is visible.
    for left_name, right_name, colour in (
        ("left_shoulder", "right_shoulder", "#38bdf8"),
        ("left_hip", "right_hip", "#f472b6"),
    ):
        left, right = point(left_name), point(right_name)
        if left and right:
            if underlay_width:
                parts.append(line_segment(*left, *right, underlay, underlay_width + 2))
            parts.append(line_segment(*left, *right, colour, 2.5, dash="6 4"))

    for start, end in SKELETON_CONNECTIONS:
        first, second = point(start), point(end)
        if first and second:
            if underlay_width:
                parts.append(line_segment(*first, *second, underlay, underlay_width, opacity=0.65))
            parts.append(line_segment(*first, *second, "#f8fafc", overlay_width, opacity=0.85))

    drawn = 0
    for item in landmarks.landmarks:
        coords = point(item.name)
        if coords is None:
            continue
        drawn += 1
        radius = 3.4 if item.visibility >= 0.85 else 2.6
        if underlay_width:
            parts.append(
                f'<circle cx="{coords[0]}" cy="{coords[1]}" r="{radius + 1.1}" fill="{underlay}" fill-opacity="0.8"/>'
            )
        parts.append(
            f'<circle cx="{coords[0]}" cy="{coords[1]}" r="{radius}" fill="#22c55e" fill-opacity="0.92"/>'
        )

    if drawn == 0:
        parts.append(
            f'<text x="{max_width / 2:.0f}" y="{max(height_px / 2, 24):.0f}" text-anchor="middle" '
            'font-size="12" fill="#e2e8f0" fill-opacity="0.9" font-family="sans-serif">'
            "هیچ نقطهٔ مشاهده‌شده‌ای برای رسم وجود ندارد</text>"
        )

    label = "MediaPipe landmarks — geometric proxy, not anatomical markers"
    parts.append(
        f'<text x="10" y="{max(height_px - 9, 16)}" font-size="10.5" fill="#e2e8f0" fill-opacity="0.75" '
        f'font-family="sans-serif">{label}</text>'
    )
    # Legend: says out loud that an unseen joint is not drawn, so a missing
    # marker is read as "not seen", not as "not measured".
    parts.append(
        f'<g font-size="10.5" font-family="sans-serif" fill="#e2e8f0" fill-opacity="0.85">'
        f'<circle cx="12" cy="{max(height_px - 26, 30)}" r="3.4" fill="#22c55e"/>'
        f'<text x="22" y="{max(height_px - 22, 34)}">مشاهده‌شده</text>'
        f'<text x="92" y="{max(height_px - 22, 34)}">نقاط تخمینی رسم نمی‌شوند</text>'
        f'</g>'
    )
    parts.append("</svg>")
    return "".join(parts)
