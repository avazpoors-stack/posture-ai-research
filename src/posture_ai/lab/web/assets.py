"""Assemble the single page from the files under ``static/``.

The page is built once, at import time, and served as the same bytes for every
request. Two properties matter and both are tested:

- the assembled page is exactly ``static/index.html`` with the two placeholders
  replaced — no runtime templating, no per-request cost;
- the form vocabulary inside it comes from ``lab.options`` (the policy layer), not
  from a hand-written list in the UI.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

STATIC_DIR = Path(__file__).resolve().parent / "static"

#: The script is shipped as readable files and concatenated in this order.
#: Order is the contract: the files are plain top-level statements, not modules.
#: ``app.planner.js`` precedes ``app.program.js`` because the program file's
#: start-up code calls the planner's helpers and reads its ``let`` state.
JS_PARTS: tuple[str, ...] = (
    "app.js",
    "app.multiview.js",
    "app.coach.js",
    "app.planner.js",
    "app.program.js",
)


def _read(name: str) -> str:
    return (STATIC_DIR / name).read_text(encoding="utf-8")


@lru_cache(maxsize=1)
def script_body() -> str:
    """The page's one ``<script>`` body, reassembled from its parts."""
    return "\n" + "\n\n".join(_read(name).strip("\n") for name in JS_PARTS) + "\n\n"


@lru_cache(maxsize=1)
def stylesheet() -> str:
    return "\n" + _read("style.css").strip("\n") + "\n"


def page_with_options(template: str | None = None) -> str:
    """The page, with the form vocabulary generated from the policy tables.

    The JSON is injected at import time (not at request time): the same page bytes
    are served for every request, and a test can read ``PAGE`` to prove the form
    offers exactly what the engine accepts.
    """
    from posture_ai.lab.options import lab_form_options

    if template is None:
        template = _read("index.html")
    page = template.replace("__STYLE__", stylesheet()).replace("__APP_JS__", script_body())
    return page.replace("__LAB_OPTIONS__", json.dumps(lab_form_options(), ensure_ascii=False))


PAGE = page_with_options()

__all__ = ["PAGE", "JS_PARTS", "STATIC_DIR", "page_with_options", "script_body", "stylesheet"]
