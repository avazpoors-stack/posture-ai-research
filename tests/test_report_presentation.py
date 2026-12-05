"""Report presentation: what a Persian reader actually sees.

These tests come from real printed output and a real screenshot of the UI, where
internal codes leaked into the document (``candidate_proxy_display_only``,
``ollama_unreachable``, ``q3_protocol_compliant``), units were English
(``degrees``/``ratio``), the minus sign jumped to the wrong side of the number in
RTL text, the skeleton figure was torn away from its heading by a page break, and
the timestamp was a raw ISO string.

The rule they protect: *the numbers stay exactly as the engine produced them, but
everything a person reads is Persian, unambiguous and correctly ordered.*
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

from conftest import FIXTURES, FixturePoseBackend, synthetic_photo  # noqa: E402

from posture_ai.lab.assessment_engine import analyze_image  # noqa: E402
from posture_ai.lab.qwen_service import QwenVisionClient  # noqa: E402
from posture_ai.lab.report_generator import (  # noqa: E402
    LRI,
    PDI,
    format_datetime_fa,
    gregorian_to_jalali,
    render_html_fa,
    render_markdown_fa,
    report_to_dict,
)

FORBIDDEN_IN_USER_TEXT = (
    "candidate_proxy_display_only",
    "not_registered_display_only",
    "ollama_unreachable",
    "ollama_has_no_models",
    "q3_protocol_compliant",
    "q2_acceptable",
    "degrees",
    "ratio",
)


def _report(**kwargs):
    return analyze_image(
        synthetic_photo(),
        pose_backend=kwargs.pop(
            "pose_backend", FixturePoseBackend(FIXTURES / "landmarks_front_symmetric.json")
        ),
        use_vision=False,
        **kwargs,
    )


@pytest.fixture(scope="module")
def report():
    return _report()


@pytest.fixture(scope="module")
def html(report) -> str:
    return render_html_fa(report, "<svg viewBox='0 0 300 400'><line/></svg>")


@pytest.fixture(scope="module")
def markdown(report) -> str:
    return render_markdown_fa(report)


@pytest.fixture(scope="module")
def asymmetric_markdown() -> str:
    """The asymmetric fixture yields a negative ratio — the bidi trap."""
    report = analyze_image(
        synthetic_photo(),
        pose_backend=FixturePoseBackend(FIXTURES / "landmarks_front_shoulder_asymmetry.json"),
        use_vision=False,
    )
    return render_markdown_fa(report)


# --------------------------------------------------------------------------- #
# Nothing internal reaches the reader
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("token", FORBIDDEN_IN_USER_TEXT)
def test_html_never_shows_an_internal_token(html, token):
    assert token not in html, token


@pytest.mark.parametrize(
    "token",
    ("candidate_proxy_display_only", "not_registered_display_only", "degrees", "ratio",
     "q2_acceptable", "q3_protocol_compliant", "geometry_engine_only"),
)
def test_markdown_never_shows_an_internal_token(markdown, token):
    assert token not in markdown, token


def test_vision_failure_is_a_sentence_not_a_code():
    client = QwenVisionClient(model="qwen3-vl:4b", host="http://127.0.0.1:9", transport=None)
    report = analyze_image(
        synthetic_photo(),
        pose_backend=FixturePoseBackend(FIXTURES / "landmarks_front_symmetric.json"),
        vision_client=client,
    )
    html = render_html_fa(report)
    assert "ollama_unreachable" not in html
    assert "سرویس مدل بینایی در دسترس نیست" in html


def test_units_are_persian_everywhere_a_person_reads(html, markdown, report):
    assert "درجه" in html or "نسبت" in html
    assert "درجه" in markdown or "نسبت" in markdown
    for item in report.observations:
        assert "degrees" not in item.text and "ratio" not in item.text


# --------------------------------------------------------------------------- #
# Bidi: a minus sign must stay on the left of the digits
# --------------------------------------------------------------------------- #
def test_numbers_are_isolated_in_markdown(markdown):
    assert LRI in markdown and PDI in markdown


def test_negative_markdown_value_keeps_the_sign_before_the_digits(asymmetric_markdown):
    isolated = re.findall(LRI + r"(-?\d+(?:\.\d+)?)" + PDI, asymmetric_markdown)
    assert isolated, "no isolated number found"
    assert any(value.startswith("-") for value in isolated)
    # the broken pattern from the screenshot: "0.015-"
    assert not re.search(r"\d+\.\d+-", asymmetric_markdown)


def test_numbers_are_isolated_in_html(html):
    assert 'class="n"' in html
    assert 'class=\'n\'' in html  # table cells built with single quotes


# --------------------------------------------------------------------------- #
# Readable date and time
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    ("gregorian", "jalali"),
    [
        ((2026, 3, 21), (1405, 1, 1)),
        ((2025, 3, 21), (1404, 1, 1)),
        ((2024, 3, 20), (1403, 1, 1)),
        ((2023, 3, 21), (1402, 1, 1)),
        ((2026, 12, 5), (1405, 9, 14)),
        ((2026, 1, 1), (1404, 10, 11)),
    ],
)
def test_gregorian_to_jalali_known_dates(gregorian, jalali):
    assert gregorian_to_jalali(*gregorian) == jalali


def test_datetime_is_persian_digits_and_never_iso():
    text = format_datetime_fa("2026-12-05T18:42:00+00:00")
    assert re.fullmatch(r"[۰-۹]{4}/[۰-۹]{2}/[۰-۹]{2} · [۰-۹]{2}:[۰-۹]{2}", text)
    assert "T" not in text and "-" not in text


def test_datetime_rejects_empty_and_garbage():
    assert format_datetime_fa("") == "—"
    assert format_datetime_fa("not-a-date") == "not-a-date"


def test_html_header_uses_the_readable_date(html, report):
    assert report.generated_at not in html  # the ISO string is not printed


# --------------------------------------------------------------------------- #
# Print layout
# --------------------------------------------------------------------------- #
def test_figure_cannot_be_torn_from_its_heading(html):
    assert ".figure" in html and "break-inside: avoid" in html
    assert "break-after: avoid" in html
    assert ".overlay svg" in html  # width/height are explicit for the print engine


def test_sections_are_ordered_and_numbered(html):
    order = [
        "۱. کیفیت تصویر",
        "۲. نقاط بدن و شاخص‌های هندسی",
        "۳. سیلوئت و پوشیدگی بدن",
        "۳.۱ سیلوئت بدن",
        "۴. مشاهدات",
        "۵. موارد غیرقابل ارزیابی",
        "۶. محدودیت‌ها",
        "۷. پیوست فنی (برای توسعه‌دهنده)",
    ]
    positions = [html.index(heading) for heading in order]
    assert positions == sorted(positions)
    assert "۳.۲" in html or "پوشیدگی" in html


def test_technical_appendix_is_last_and_labelled(html):
    appendix = html.index("۷. پیوست فنی")
    assert "برای توسعه‌دهنده" in html[appendix : appendix + 200]
    assert "mediapipe" in html[appendix:].lower() or "بک‌اند" in html[appendix:]


# --------------------------------------------------------------------------- #
# The JSON keeps machine values untouched
# --------------------------------------------------------------------------- #
def test_payload_adds_labels_without_changing_values(report):
    payload = report_to_dict(report)
    for stored, item in zip(payload["measurements"], report.measurements):
        assert stored["unit"] == item.unit  # machine value
        assert stored["value"] == item.value
        assert stored["unit_label_fa"] in {"درجه", "نسبت", "میلی‌متر"}
        assert stored["registry_label_fa"] and "display_only" not in stored["registry_label_fa"]
    assert payload["quality"]["view_label_fa"]
    assert payload["generated_at_fa"] and "T" not in payload["generated_at_fa"]
    assert json.dumps(payload, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# The browser UI
# --------------------------------------------------------------------------- #
def test_ui_uses_server_labels_instead_of_codes():
    page = (ROOT / "src" / "posture_ai" / "lab" / "web_ui.py").read_text(encoding="utf-8")
    for needle in ("unit_label_fa", "registry_label_fa", "source_label_fa", "view_label_fa"):
        assert needle in page, needle
    assert "esc(m.registry_status)" not in page
    assert "' (' + q.status + ')'" not in page
    assert ".n { direction:ltr; unicode-bidi:isolate" in page
