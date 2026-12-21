"""Two sessions, side by side — with the noise left visible.

A difference between two numbers is not a change in a person. Every row here carries
the measurement spread that produced it (the half-range of the per-photo candidates
when the session kept them, a per-unit floor otherwise), and the verdict is ``noise``
unless the difference is larger than that spread. The wording refuses direction
claims: a row says *بیشتر* or *کمتر* — never better, worse or improved.

The trend series follows the same rule: three points are drawn, and a trend sentence
is written only when the first-to-last change clears the spread of the points.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Optional, Sequence

from posture_ai.lab.program.text import fa_digits

#: Half of the smallest band change, per unit, used when a session stored only one
#: photo: a single photo cannot tell you its own spread.
DEFAULT_SPREAD = {"degrees": 1.0, "ratio": 0.01, "percent": 1.0, "cm": 0.5, "": 1.0}

VERDICT_MORE = "more"
VERDICT_LESS = "less"
VERDICT_NOISE = "noise"
VERDICT_NOT_COMPARABLE = "not_comparable"

VERDICT_LABEL_FA = {
    VERDICT_MORE: "بیشتر",
    VERDICT_LESS: "کمتر",
    VERDICT_NOISE: "در محدودهٔ نوسان اندازه‌گیری",
    VERDICT_NOT_COMPARABLE: "قابل مقایسه نیست",
}

#: Printed under every table. It is the whole point of the module.
NO_DIRECTION_NOTICE_FA = (
    "این جدول فقط تفاوت دو اندازه‌گیری است؛ «بیشتر» یا «کمتر» یعنی جهت تغییر عدد، "
    "نه بهتر یا بدتر شدن وضعیت."
)


@dataclass(frozen=True)
class MetricComparison:
    metric_id: str
    name_fa: str
    unit_label_fa: str
    first: Optional[float]
    second: Optional[float]
    delta: Optional[float]
    uncertainty: float
    verdict: str
    note_fa: str = ""

    @property
    def verdict_label_fa(self) -> str:
        return VERDICT_LABEL_FA[self.verdict]

    def as_dict(self) -> dict[str, Any]:
        return {
            "metric_id": self.metric_id,
            "name_fa": self.name_fa,
            "unit_label_fa": self.unit_label_fa,
            "first": self.first,
            "second": self.second,
            "delta": self.delta,
            "uncertainty": round(self.uncertainty, 4),
            "verdict": self.verdict,
            "verdict_label_fa": self.verdict_label_fa,
            "note_fa": self.note_fa,
        }


@dataclass(frozen=True)
class SessionComparison:
    rows: tuple[MetricComparison, ...] = ()
    first_label_fa: str = ""
    second_label_fa: str = ""
    limitations_fa: tuple[str, ...] = field(default_factory=tuple)

    @property
    def comparable(self) -> bool:
        return any(row.verdict != VERDICT_NOT_COMPARABLE for row in self.rows)

    def summary_fa(self) -> str:
        comparable = [row for row in self.rows if row.verdict != VERDICT_NOT_COMPARABLE]
        beyond = [row for row in comparable if row.verdict in (VERDICT_MORE, VERDICT_LESS)]
        if not comparable:
            return "هیچ شاخصی در این دو جلسه قابل مقایسه نبود؛ هیچ تفاوتی هم ادعا نمی‌شود."
        if not beyond:
            return (
                f"هر {fa_digits(str(len(comparable)))} شاخص قابل مقایسه، تفاوتش در محدودهٔ "
                "نوسان اندازه‌گیری است؛ تغییر قابل ادعایی ثبت نمی‌شود."
            )
        return (
            f"از {fa_digits(str(len(comparable)))} شاخص قابل مقایسه، "
            f"{fa_digits(str(len(beyond)))} شاخص تفاوتی بزرگ‌تر از نوسان اندازه‌گیری دارد؛ "
            "بقیه در محدودهٔ نوسان‌اند."
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "first_label_fa": self.first_label_fa,
            "second_label_fa": self.second_label_fa,
            "rows": [row.as_dict() for row in self.rows],
            "comparable": self.comparable,
            "summary_fa": self.summary_fa(),
            "notice_fa": NO_DIRECTION_NOTICE_FA,
            "limitations_fa": list(self.limitations_fa),
        }


def _spread_from_candidates(candidates: Iterable[Any], unit: str) -> float:
    values = [float(item) for item in candidates if isinstance(item, (int, float))]
    if len(values) < 2:
        return DEFAULT_SPREAD.get(str(unit), 1.0)
    return max(0.0, (max(values) - min(values)) / 2.0)


#: How each supported metric prints when the stored row carries no label. The
#: catalogue is the single source; this module only reads it.
_UNIT_LABEL_FA = {"degrees": "درجه", "ratio": "نسبت", "": ""}


def _label_for(metric_id: str) -> tuple[str, str]:
    """A Persian name and unit label for a metric id, or the id itself."""
    from posture_ai.lab.program.policy import POSTURE_METRIC_NAME_FA, POSTURE_METRIC_UNIT

    name = POSTURE_METRIC_NAME_FA.get(metric_id) or metric_id
    unit = POSTURE_METRIC_UNIT.get(metric_id) or ""
    return name, _UNIT_LABEL_FA.get(unit, unit)


def _read_metrics(report: Mapping[str, Any]) -> dict[str, dict[str, Any]]:
    rows: dict[str, dict[str, Any]] = {}
    for metric in report.get("metrics") or ():
        metric_id = str(metric.get("metric_id") or "")
        if not metric_id:
            continue
        rows[metric_id] = metric
    return rows


def compare_sessions(first: Mapping[str, Any], second: Mapping[str, Any]) -> SessionComparison:
    """Compare two stored multi-view reports without inventing a direction."""
    first_metrics = _read_metrics(first)
    second_metrics = _read_metrics(second)
    shared = [metric_id for metric_id in first_metrics if metric_id in second_metrics]
    rows: list[MetricComparison] = []
    for metric_id in shared:
        mine = first_metrics[metric_id]
        theirs = second_metrics[metric_id]
        unit = str(mine.get("unit") or theirs.get("unit") or "")
        fallback_name, fallback_unit = _label_for(metric_id)
        name_fa = str(mine.get("name_fa") or theirs.get("name_fa") or fallback_name)
        unit_label_fa = str(
            mine.get("unit_label_fa") or theirs.get("unit_label_fa") or fallback_unit
        )
        value_first = mine.get("value")
        value_second = theirs.get("value")
        if value_first is None or value_second is None:
            rows.append(
                MetricComparison(
                    metric_id=metric_id,
                    name_fa=name_fa,
                    unit_label_fa=unit_label_fa,
                    first=value_first,
                    second=value_second,
                    delta=None,
                    uncertainty=0.0,
                    verdict=VERDICT_NOT_COMPARABLE,
                    note_fa=str(
                        mine.get("reason") or theirs.get("reason") or "یکی از دو جلسه عدد نداشت."
                    ),
                )
            )
            continue
        first_value = float(value_first)
        second_value = float(value_second)
        delta = second_value - first_value
        uncertainty = _spread_from_candidates(
            mine.get("candidates") or (), unit
        ) + _spread_from_candidates(theirs.get("candidates") or (), unit)
        if abs(delta) <= uncertainty:
            verdict = VERDICT_NOISE
            note = "تفاوت از نوسان اندازه‌گیری بزرگ‌تر نیست؛ تغییر قابل ادعا نیست."
        else:
            verdict = VERDICT_MORE if delta > 0 else VERDICT_LESS
            note = "تفاوت از نوسان اندازه‌گیری بزرگ‌تر است، ولی جهت عدد دلیل بهتر یا بدتر شدن نیست."
        rows.append(
            MetricComparison(
                metric_id=metric_id,
                name_fa=name_fa,
                unit_label_fa=unit_label_fa,
                first=first_value,
                second=second_value,
                delta=delta,
                uncertainty=uncertainty,
                verdict=verdict,
                note_fa=note,
            )
        )

    limitations: list[str] = []
    missing_first = sorted(set(first_metrics) - set(second_metrics))
    if missing_first:
        limitations.append(
            "این شاخص‌ها فقط در یکی از دو جلسه ثبت شده‌اند و مقایسه نشدند: "
            + "، ".join(missing_first)
        )
    if not rows:
        limitations.append(
            "دو جلسه هیچ شاخص مشترکی ندارند؛ پیش از مقایسه باید همان نما و همان شاخص‌ها گرفته شود."
        )
    limitations.append(
        "مقایسه فقط وقتی معنا دارد که هر دو جلسه با همان فاصله، نور و پوشش گرفته شده باشند."
    )
    return SessionComparison(
        rows=tuple(rows),
        first_label_fa=str(first.get("created_at") or ""),
        second_label_fa=str(second.get("created_at") or ""),
        limitations_fa=tuple(limitations),
    )


# --------------------------------------------------------------------------- #
# Trend
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class TrendPoint:
    label_fa: str
    value: Optional[float]

    def as_dict(self) -> dict[str, Any]:
        return {"label_fa": self.label_fa, "value": self.value}


def trend_note_fa(points: Sequence[TrendPoint], *, uncertainty: float) -> str:
    """A trend is claimed only when the ends clear the spread; otherwise say so."""
    values = [point.value for point in points if point.value is not None]
    if len(values) < 3:
        return "برای ادعای روند دست‌کم سه اندازه‌گیری لازم است؛ این سری کوتاه‌تر است."
    change = values[-1] - values[0]
    if abs(change) <= uncertainty:
        return "تغییر ابتدا تا انتها از نوسان اندازه‌گیری بزرگ‌تر نیست؛ روندی ادعا نمی‌شود."
    direction = "بیشتر" if change > 0 else "کمتر"
    return (
        f"در این سری، عدد آخر نسبت به عدد اول {direction} است، ولی این جهتِ عدد است نه "
        "بهتر یا بدتر شدن وضعیت."
    )


def trend_svg(points: Sequence[TrendPoint], *, width: int = 320, height: int = 120) -> str:
    """A tiny inline SVG line chart; no library, no colour-only meaning."""
    values = [point.value for point in points]
    known = [value for value in values if value is not None]
    if len(known) < 2:
        return ""
    low, high = min(known), max(known)
    span = (high - low) or 1.0
    pad = 12
    step = (width - 2 * pad) / max(1, len(values) - 1)
    coords: list[str] = []
    for index, value in enumerate(values):
        if value is None:
            continue
        x = pad + index * step
        y = height - pad - ((value - low) / span) * (height - 2 * pad)
        coords.append(f"{x:.1f},{y:.1f}")
    circles = "".join(
        f'<circle cx="{coord.split(",")[0]}" cy="{coord.split(",")[1]}" r="3" fill="#155e75"/>'
        for coord in coords
    )
    return (
        f'<svg class="trend" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="نمودار روند اندازه‌گیری" xmlns="http://www.w3.org/2000/svg">'
        f'<rect x="0" y="0" width="{width}" height="{height}" fill="#f8fafc"/>'
        f'<polyline fill="none" stroke="#155e75" stroke-width="2" points="{" ".join(coords)}"/>'
        f"{circles}"
        f"</svg>"
    )


def render_comparison_html_fa(comparison: SessionComparison, *, trend: Optional[str] = None) -> str:
    """The comparison as an HTML block, for the print-friendly page."""
    from html import escape

    head = (
        '<table class="compare"><thead><tr><th>شاخص</th><th>جلسهٔ اول</th><th>جلسهٔ دوم</th>'
        "<th>تفاوت</th><th>نتیجه</th></tr></thead><tbody>"
    )
    body = ""
    for row in comparison.rows:
        first = "—" if row.first is None else fa_digits(f"{row.first:g}")
        second = "—" if row.second is None else fa_digits(f"{row.second:g}")
        delta = "—" if row.delta is None else fa_digits(f"{row.delta:+g}")
        body += (
            f"<tr><td>{escape(row.name_fa)}</td><td>{first}</td><td>{second}</td>"
            f"<td>{delta}</td><td>{escape(row.verdict_label_fa)}</td></tr>"
        )
    tail = "</tbody></table>"
    notes = (
        f'<p class="muted">{escape(comparison.summary_fa())}</p>'
        f'<p class="muted">{escape(NO_DIRECTION_NOTICE_FA)}</p>'
    )
    limitations = "".join(f"<li>{escape(line)}</li>" for line in comparison.limitations_fa)
    return head + body + tail + notes + (trend or "") + (f"<ul>{limitations}</ul>" if limitations else "")


__all__ = [
    "DEFAULT_SPREAD",
    "MetricComparison",
    "NO_DIRECTION_NOTICE_FA",
    "SessionComparison",
    "TrendPoint",
    "VERDICT_LABEL_FA",
    "VERDICT_LESS",
    "VERDICT_MORE",
    "VERDICT_NOISE",
    "VERDICT_NOT_COMPARABLE",
    "compare_sessions",
    "render_comparison_html_fa",
    "trend_note_fa",
    "trend_svg",
]
