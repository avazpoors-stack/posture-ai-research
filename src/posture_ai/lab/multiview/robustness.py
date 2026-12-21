"""Robustness helpers for repeated photos: median landmarks, tilt, visible side.

Three separate questions, all answered without touching the measurement engines:

- **Repeat photos of one view.** The value shown for a view is computed from
  *median landmark positions*, not from the mean of several metric values. Median
  first, geometry second: one photo where the nose was detected two pixels off
  must not move the shoulder line at all, and averaging the finished angles would
  let it.
- **Camera roll.** A tilted phone rotates every horizontal line in the image. The
  midline between the hips and the shoulders should be vertical; how far it leans
  is a *proxy* that mixes camera roll with an actual lateral lean, so it is
  reported as a warning before the numbers and never subtracted from them.
- **Which side is facing the camera.** In a side view one shoulder is nearer, so
  it is better observed. The choice is made from visibility and the reason is
  recorded, because "left" and "right" must never be guessed.

Nothing here is a measurement of a person. The first two produce a data-quality
statement; the third produces an input-selection note.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from posture_ai.lab.contracts import Landmark, LandmarkSet

#: A minute amount of lean is normal in a standing person and in any phone held by
#: hand. Above this the warning appears; it is an exploratory quality constant, not
#: a clinical cut-off, and it lives in the quality policy so it can be reviewed.
DEFAULT_TILT_WARNING_DEG = 3.0

SIDE_TRIPLETS = {
    "left": ("left_shoulder", "left_hip", "left_ear"),
    "right": ("right_shoulder", "right_hip", "right_ear"),
}


@dataclass(frozen=True)
class MedianCapture:
    """The median of several landmark sets, with the spread that produced it."""

    landmarks: LandmarkSet
    n: int
    #: Per landmark, the larger of the x and y ranges across the photos (normalized).
    dispersion: dict[str, float] = field(default_factory=dict)
    #: The largest dispersion, so one number can gate "the photos agree".
    max_spread: float = 0.0
    #: Landmarks that were not present in every photo, so they were not merged.
    dropped: tuple[str, ...] = ()
    notes_fa: tuple[str, ...] = ()

    @property
    def usable(self) -> bool:
        return bool(self.landmarks.landmarks)

    def as_dict(self) -> dict[str, object]:
        return {
            "n": self.n,
            "landmarks": [
                {
                    "name": item.name,
                    "x": round(item.x, 5),
                    "y": round(item.y, 5),
                    "visibility": round(item.visibility, 4),
                    "dispersion": round(self.dispersion.get(item.name, 0.0), 5),
                }
                for item in self.landmarks.landmarks
            ],
            "dispersion": {name: round(value, 5) for name, value in self.dispersion.items()},
            "max_spread": round(self.max_spread, 5),
            "dropped": list(self.dropped),
            "notes_fa": list(self.notes_fa),
        }


def _median(values: list[float]) -> float:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle]
    return (ordered[middle - 1] + ordered[middle]) / 2


def _spread(values: list[float]) -> float:
    return max(values) - min(values)


def median_landmarks(sets: list[LandmarkSet]) -> MedianCapture:
    """Median of the landmark positions themselves, per landmark and component.

    A landmark that is missing from any photo is left out entirely: a median over
    two of three photos, silently, would be a worse answer than not using it.
    """
    usable = [item for item in sets if item.landmarks]
    if not usable:
        return MedianCapture(
            landmarks=LandmarkSet(image_width=0, image_height=0),
            n=0,
            notes_fa=("هیچ عکسی برای ترکیب نبود.",),
        )

    names: list[str] = []
    for item in usable:
        for landmark in item.landmarks:
            if landmark.name not in names:
                names.append(landmark.name)

    merged: list[Landmark] = []
    dispersion: dict[str, float] = {}
    dropped: list[str] = []
    for name in names:
        points = [item.get(name) for item in usable]
        if any(point is None for point in points):
            dropped.append(name)
            continue
        present = [point for point in points if point is not None]
        merged.append(
            Landmark(
                name=name,
                x=_median([point.x for point in present]),
                y=_median([point.y for point in present]),
                z=_median([point.z for point in present]),
                visibility=_median([point.visibility for point in present]),
                presence=_median([point.presence for point in present]),
            )
        )
        dispersion[name] = max(
            _spread([point.x for point in present]), _spread([point.y for point in present])
        )

    width = max(item.image_width for item in usable)
    height = max(item.image_height for item in usable)
    notes: list[str] = []
    if len(usable) >= 2:
        notes.append(
            f"این نما از میانهٔ {len(usable)} عکس ساخته شد؛ پراکندگی هر نقطه در بخش داده آمده است."
        )
    if dropped:
        notes.append(
            "این نقطه‌ها در همهٔ عکس‌ها پیدا نشدند و کنار گذاشته شدند: " + "، ".join(sorted(dropped))
        )
    return MedianCapture(
        landmarks=LandmarkSet(image_width=width, image_height=height, landmarks=tuple(merged)),
        n=len(usable),
        dispersion=dispersion,
        max_spread=max(dispersion.values()) if dispersion else 0.0,
        dropped=tuple(sorted(dropped)),
        notes_fa=tuple(notes),
    )


@dataclass(frozen=True)
class TiltProxy:
    """How far the shoulder-to-hip midline leans, and whether to warn."""

    degrees: float | None
    status: str  # "estimated" | "not_evaluable"
    warning: bool
    threshold_deg: float
    reason_fa: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "degrees": None if self.degrees is None else round(self.degrees, 2),
            "status": self.status,
            "warning": self.warning,
            "threshold_deg": self.threshold_deg,
            "label_fa": "پراکسی کجی دوربین (دوبعدی)",
            "reason_fa": list(self.reason_fa),
        }


def camera_tilt(
    landmarks: LandmarkSet | None, *, threshold_deg: float = DEFAULT_TILT_WARNING_DEG
) -> TiltProxy:
    """Angle of the shoulder-to-hip midline from vertical, in degrees.

    Two decimal facts make this honest: the number is a *proxy* (a leaning person
    and a rotated phone produce the same value), and the warning is a prompt to
    retake the photo rather than something subtracted from the metrics.
    """
    if landmarks is None:
        return TiltProxy(
            degrees=None,
            status="not_evaluable",
            warning=False,
            threshold_deg=threshold_deg,
            reason_fa=("نقاط بدن در دسترس نبود؛ کجی دوربین سنجیده نشد.",),
        )
    points = {name: landmarks.get(name) for name in ("left_shoulder", "right_shoulder", "left_hip", "right_hip")}
    if any(point is None for point in points.values()):
        return TiltProxy(
            degrees=None,
            status="not_evaluable",
            warning=False,
            threshold_deg=threshold_deg,
            reason_fa=("هر چهار نقطهٔ شانه و لگن لازم است؛ دست‌کم یکی پیدا نشد.",),
        )
    left_shoulder = points["left_shoulder"]
    right_shoulder = points["right_shoulder"]
    left_hip = points["left_hip"]
    right_hip = points["right_hip"]
    assert left_shoulder and right_shoulder and left_hip and right_hip
    shoulder_x = (left_shoulder.x + right_shoulder.x) / 2
    shoulder_y = (left_shoulder.y + right_shoulder.y) / 2
    hip_x = (left_hip.x + right_hip.x) / 2
    hip_y = (left_hip.y + right_hip.y) / 2
    dx = shoulder_x - hip_x
    dy = shoulder_y - hip_y
    if dy == 0 and dx == 0:
        return TiltProxy(
            degrees=None,
            status="not_evaluable",
            warning=False,
            threshold_deg=threshold_deg,
            reason_fa=("شانه و لگن روی هم افتادند؛ زاویه معنا ندارد.",),
        )
    degrees = math.degrees(math.atan2(dx, -dy))
    if abs(degrees) <= 0.05:
        degrees = 0.0
    warning = abs(degrees) > threshold_deg
    reasons: list[str] = [
        "این عدد پراکسی دوبعدی است: کج‌گرفتن دوربین و کج‌ایستادن هر دو همین را جابه‌جا می‌کنند و از هم جدا نمی‌شوند.",
    ]
    if warning:
        reasons.append(
            "کجی بیش از آستانهٔ کیفی است؛ پیش از خواندن شاخص‌ها، عکس را با دوربین تراز دوباره بگیر."
        )
    return TiltProxy(
        degrees=degrees,
        status="estimated",
        warning=warning,
        threshold_deg=threshold_deg,
        reason_fa=tuple(reasons),
    )


@dataclass(frozen=True)
class VisibleSide:
    """Which side of the body the camera actually sees best in a side view."""

    side: str | None
    status: str  # "chosen" | "ambiguous" | "not_evaluable"
    visibility: dict[str, float] = field(default_factory=dict)
    reason_fa: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, object]:
        return {
            "side": self.side,
            "status": self.status,
            "visibility": {name: round(value, 3) for name, value in self.visibility.items()},
            "reason_fa": list(self.reason_fa),
        }


def visible_side(landmarks: LandmarkSet | None, *, minimum: float = 0.6) -> VisibleSide:
    """Pick the better-observed side; say why, and refuse when it is a coin toss.

    The mean visibility of shoulder, hip and ear on each side is compared. A gap
    under 0.05 is reported as ambiguous: the honest answer there is "either side
    works", not a silent pick that later reads as an anatomical claim.
    """
    if landmarks is None:
        return VisibleSide(side=None, status="not_evaluable", reason_fa=("نقاط بدن در دسترس نبود.",))
    scores: dict[str, float] = {}
    for side, names in SIDE_TRIPLETS.items():
        values = []
        for name in names:
            point = landmarks.get(name)
            values.append(float(point.visibility) if point is not None else 0.0)
        scores[side] = sum(values) / len(values)
    if max(scores.values()) < minimum:
        return VisibleSide(
            side=None,
            status="not_evaluable",
            visibility=scores,
            reason_fa=("هیچ‌کدام از دو طرف به‌اندازهٔ کافی دیده نشده.",),
        )
    order = sorted(scores.items(), key=lambda item: item[1], reverse=True)
    best_side, best = order[0]
    other = order[1][1]
    if abs(best - other) < 0.05:
        return VisibleSide(
            side=None,
            status="ambiguous",
            visibility=scores,
            reason_fa=(
                "دو طرف تقریباً یکسان دیده شده‌اند؛ انتخاب سمت معنادار نیست و هیچ سمتی فرض نمی‌شود.",
            ),
        )
    return VisibleSide(
        side=best_side,
        status="chosen",
        visibility=scores,
        reason_fa=(
            f"سمت {best_side} بهتر دیده شده ({best:.2f} در برابر {other:.2f})؛ حرکت‌های این نما به همین سمت تکیه می‌کنند.",
        ),
    )
