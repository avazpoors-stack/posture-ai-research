"""Phase G acceptance: the comparison keeps the noise visible, and the guide exists.

Two things are checked:

* a difference between two sessions is called a *difference*, never an improvement,
  and a change smaller than the sessions' own spread is called noise;
* the page carries a photo-taking guide with drawings, and the print rules that make
  the browser the document generator (no server-side PDF — see docs/PRINTING_FA.md).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from posture_ai.lab.comparison import (
    NO_DIRECTION_NOTICE_FA,
    VERDICT_LESS,
    VERDICT_MORE,
    VERDICT_NOISE,
    VERDICT_NOT_COMPARABLE,
    TrendPoint,
    compare_sessions,
    render_comparison_html_fa,
    trend_note_fa,
    trend_svg,
)
from posture_ai.lab.database.repository import LabRepository

STATIC = Path(__file__).resolve().parents[1] / "src" / "posture_ai" / "lab" / "web" / "static"


def _session(created_at: str, *, first: float | None, second: float | None, candidates=None) -> dict:  # noqa: ANN001
    metrics = [
        {
            "metric_id": "F01",
            "name_fa": "اختلاف ارتفاع شانه",
            "value": first,
            "unit": "degrees",
            "candidates": candidates or [],
            "reason": None if first is not None else "شانه خوانده نشد.",
        },
        {
            "metric_id": "F02",
            "name_fa": "اختلاف ارتفاع لگن",
            "value": second,
            "unit": "degrees",
            "candidates": [],
        },
    ]
    return {"created_at": created_at, "metrics": metrics}


# --------------------------------------------------------------------------- #
# The verdict
# --------------------------------------------------------------------------- #
def test_a_change_smaller_than_the_spread_is_called_noise():
    first = _session("جلسهٔ اول", first=3.0, second=2.0, candidates=[2.6, 3.4])
    second = _session("جلسهٔ دوم", first=3.3, second=2.0, candidates=[3.0, 3.6])
    comparison = compare_sessions(first, second)
    row = next(row for row in comparison.rows if row.metric_id == "F01")
    assert row.verdict == VERDICT_NOISE
    assert "نوسان" in row.note_fa


def test_a_change_larger_than_the_spread_is_a_direction_not_a_judgement():
    first = _session("جلسهٔ اول", first=3.0, second=2.0, candidates=[2.9, 3.1])
    second = _session("جلسهٔ دوم", first=6.0, second=2.0, candidates=[5.9, 6.1])
    comparison = compare_sessions(first, second)
    row = next(row for row in comparison.rows if row.metric_id == "F01")
    assert row.verdict == VERDICT_MORE
    assert "بهتر" in row.note_fa  # the sentence says it is *not* a judgement
    assert NO_DIRECTION_NOTICE_FA in comparison.as_dict()["notice_fa"]


def test_a_decrease_is_reported_as_less_not_as_improvement():
    first = _session("جلسهٔ اول", first=6.0, second=2.0, candidates=[5.9, 6.1])
    second = _session("جلسهٔ دوم", first=3.0, second=2.0, candidates=[2.9, 3.1])
    row = next(row for row in compare_sessions(first, second).rows if row.metric_id == "F01")
    assert row.verdict == VERDICT_LESS
    assert "بهبود" not in row.note_fa


def test_a_missing_number_is_not_compared_and_keeps_its_reason():
    first = _session("جلسهٔ اول", first=None, second=2.0)
    second = _session("جلسهٔ دوم", first=3.0, second=2.0)
    row = next(row for row in compare_sessions(first, second).rows if row.metric_id == "F01")
    assert row.verdict == VERDICT_NOT_COMPARABLE
    assert row.delta is None
    assert "شانه خوانده نشد" in row.note_fa


def test_two_sessions_with_no_shared_metric_say_so():
    comparison = compare_sessions(
        {"created_at": "a", "metrics": [{"metric_id": "F01", "value": 1.0, "unit": "degrees"}]},
        {"created_at": "b", "metrics": [{"metric_id": "L01", "value": 1.0, "unit": "degrees"}]},
    )
    assert comparison.rows == ()
    assert comparison.comparable is False
    assert "هیچ شاخصی" in comparison.summary_fa()
    assert any("مشترکی" in line for line in comparison.limitations_fa)


def test_the_summary_counts_what_is_actually_comparable():
    first = _session("a", first=1.0, second=2.0, candidates=[1.0, 1.0])
    second = _session("b", first=9.0, second=2.0, candidates=[9.0, 9.0])
    summary = compare_sessions(first, second).summary_fa()
    assert "از ۲ شاخص" in summary
    assert "۱ شاخص" in summary


def test_the_html_block_contains_the_notice_and_the_rows():
    first = _session("a", first=1.0, second=2.0, candidates=[1.0, 1.0])
    second = _session("b", first=9.0, second=2.0, candidates=[9.0, 9.0])
    html = render_comparison_html_fa(compare_sessions(first, second))
    assert "<table" in html and "اختلاف ارتفاع شانه" in html
    assert "این جدول فقط تفاوت" in html


# --------------------------------------------------------------------------- #
# The trend
# --------------------------------------------------------------------------- #
def test_a_trend_needs_three_points_and_a_change_larger_than_the_spread():
    two = [TrendPoint("۱", 1.0), TrendPoint("۲", 2.0)]
    assert "سه اندازه‌گیری" in trend_note_fa(two, uncertainty=0.1)

    flat = [TrendPoint("۱", 3.0), TrendPoint("۲", 3.1), TrendPoint("۳", 3.2)]
    assert "روندی ادعا نمی‌شود" in trend_note_fa(flat, uncertainty=0.5)

    real = [TrendPoint("۱", 3.0), TrendPoint("۲", 4.0), TrendPoint("۳", 5.0)]
    note = trend_note_fa(real, uncertainty=0.5)
    assert "بیشتر" in note
    assert "بهتر" in note  # ...and says it is not a judgement


def test_the_chart_is_inline_svg_without_a_library():
    svg = trend_svg([TrendPoint("۱", 3.0), TrendPoint("۲", 4.0), TrendPoint("۳", 5.0)])
    assert svg.startswith("<svg")
    assert "<polyline" in svg
    assert svg.count("<circle") == 3
    assert trend_svg([TrendPoint("۱", None), TrendPoint("۲", None)]) == ""


# --------------------------------------------------------------------------- #
# The route
# --------------------------------------------------------------------------- #
def test_the_compare_route_reads_two_saved_sessions(tmp_path, monkeypatch):
    from posture_ai.lab.image_service import ImageRejected
    from posture_ai.lab.web.multiview_routes import multiview_compare_payload

    db = tmp_path / "lab.sqlite"
    repository = LabRepository(db)
    for session_id, created_at, value in (
        ("mv_one", "2026-01-01T10:00:00+00:00", 3.0),
        ("mv_two", "2026-03-01T10:00:00+00:00", 3.2),
    ):
        repository.connection.execute(
            "INSERT INTO multiview_sessions(session_id, created_at, lab_version, summary_json, coverage_json)"
            " VALUES(?,?,?,?,?)",
            (session_id, created_at, "test", '"خلاصه"', "{}"),
        )
        repository.connection.execute(
            "INSERT INTO multiview_metrics("
            "session_id, metric_id, status, value, unit, source_views_json, reason, candidates_json"
            ") VALUES(?,?,?,?,?,?,?,?)",
            (session_id, "F01", "valid", value, "degrees", "[]", None, json.dumps([value - 0.2, value + 0.2])),
        )
    repository.connection.commit()
    repository.close()

    payload = multiview_compare_payload(
        {
            "db_path": str(db),
            "first_session_id": "mv_one",
            "second_session_id": "mv_two",
        }
    )
    assert payload["comparison"]["rows"]
    assert payload["comparison"]["notice_fa"] == NO_DIRECTION_NOTICE_FA
    assert payload["trend"]["note_fa"]

    with pytest.raises(ImageRejected):
        multiview_compare_payload(
            {"db_path": str(db), "first_session_id": "mv_one", "second_session_id": "nope"}
        )
    with pytest.raises(ImageRejected):
        multiview_compare_payload({"db_path": str(db), "first_session_id": "mv_one"})


# --------------------------------------------------------------------------- #
# The guide and the print path
# --------------------------------------------------------------------------- #
def test_the_page_carries_an_illustrated_photo_guide():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    assert "راهنمای عکس گرفتن" in page
    assert page.count("<svg") >= 3
    assert "۲ تا ۳ متر" in page
    assert "نور از روبه‌رو" in page
    assert "لباس چسبان" in page
    # The page still has exactly one script and one style block (phase B invariant).
    assert page.count("<script") == 1
    assert page.count("<style") == 1


def test_the_print_rules_exist_and_hide_the_controls():
    css = (STATIC / "style.css").read_text(encoding="utf-8")
    assert "@media print" in css
    assert "@page" in css
    assert re.search(r"button[^{]*\{[^}]*display:\s*none", css)
    assert "break-inside: avoid" in css


def test_a_stored_metric_without_a_label_still_gets_its_persian_name():
    """The database stores an id; the sheet must not print «F01» to a person."""
    first = {"metrics": [{"metric_id": "F01", "value": 3.1, "unit": "degrees"}]}
    second = {"metrics": [{"metric_id": "F01", "value": 3.2, "unit": "degrees"}]}
    row = compare_sessions(first, second).rows[0]
    assert row.name_fa != "F01"
    assert "شانه" in row.name_fa
    assert row.unit_label_fa == "درجه"


def test_the_compare_route_returns_a_rendered_block_for_the_page(tmp_path):
    """The browser must not re-implement the table: it asks and shows."""
    from posture_ai.lab.web.multiview_routes import multiview_compare_payload

    db = tmp_path / "lab.sqlite"
    repository = LabRepository(db)
    for session_id, created_at, value in (
        ("mv_a", "2026-01-01T10:00:00+00:00", 3.0),
        ("mv_b", "2026-03-01T10:00:00+00:00", 6.0),
    ):
        repository.connection.execute(
            "INSERT INTO multiview_sessions(session_id, created_at, lab_version, summary_json, coverage_json)"
            " VALUES(?,?,?,?,?)",
            (session_id, created_at, "test", '"خلاصه"', "{}"),
        )
        repository.connection.execute(
            "INSERT INTO multiview_metrics("
            "session_id, metric_id, status, value, unit, source_views_json, reason, candidates_json"
            ") VALUES(?,?,?,?,?,?,?,?)",
            (session_id, "F01", "valid", value, "degrees", "[]", None, json.dumps([value, value])),
        )
    repository.connection.commit()
    repository.close()

    payload = multiview_compare_payload(
        {"db_path": str(db), "first_session_id": "mv_a", "second_session_id": "mv_b"}
    )
    html = payload["html"]
    assert "<table" in html
    assert "شیب خط شانه" in html  # catalogue name, not the raw id
    assert NO_DIRECTION_NOTICE_FA in html
    assert "<svg" in html  # the trend rides along in the same block
    assert payload["comparison"]["rows"][0]["verdict"] in (VERDICT_MORE, VERDICT_LESS)


def test_the_page_carries_the_compare_card_and_its_wiring():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for element_id in ("mvCompareFirst", "mvCompareSecond", "mvCompare", "mvCompareResult"):
        assert f'id="{element_id}"' in page, element_id
    assert "مقایسهٔ دو جلسه" in page

    js = (STATIC / "app.multiview.js").read_text(encoding="utf-8")
    assert "/api/multiview/compare" in js
    assert "first_session_id" in js and "second_session_id" in js
    assert "یک جلسه با خودش مقایسه نمی‌شود" in js
    # The page invariant from phase B still holds after adding the card.
    assert page.count("<script") == 1
