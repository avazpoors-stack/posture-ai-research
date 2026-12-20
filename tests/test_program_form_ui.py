"""Phase E on the page: the three optional answers exist, and they stay optional.

The engine was finished in phase E; what this file guards is the *form*: a person can
type a load, pick weekdays and say how they slept, and the payload carries them —
while an untouched form produces exactly the payload it produced before them.

The JavaScript is exercised with a small fake DOM (the same approach as
``test_exhibition_js``), so a regression in the load helper fails here rather than in
a browser nobody is watching.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "posture_ai" / "lab" / "web" / "static"


# --------------------------------------------------------------------------- #
# Source-level guarantees
# --------------------------------------------------------------------------- #
def test_the_options_are_injected_not_frozen_in_the_source():
    """A baked copy would drift from the policy tables the engine actually reads."""
    coach_js = (STATIC / "app.coach.js").read_text(encoding="utf-8")
    assert "const LAB_OPTIONS = __LAB_OPTIONS__;" in coach_js
    assert '"priority_muscles": [{' not in coach_js

    from posture_ai.lab.web_ui import PAGE

    match = re.search(r"const LAB_OPTIONS = (\{.*?\});", PAGE, re.S)
    assert match
    payload = json.loads(match.group(1))
    assert payload["load_patterns"], "the load patterns must reach the form"
    assert len(payload["training_days"]) == 7
    assert set(payload["readiness"]) == {"sleep", "stress"}
    assert payload["load_limits"]["max_weight_kg"] == 500.0


def test_the_form_has_the_three_optional_blocks():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for element_id in (
        "oneLoadPattern",
        "oneLoadWeight",
        "oneLoadReps",
        "oneLoadAdd",
        "oneLoadsList",
        "oneDayPick",
        "oneSleep",
        "oneStress",
    ):
        assert f'id="{element_id}"' in page, element_id
    assert "اختیاری" in page
    # The page invariant from phase B still holds.
    assert page.count("<script") == 1
    assert page.count("<style") == 1


def test_the_payload_builder_keeps_empty_answers_out():
    coach_js = (STATIC / "app.coach.js").read_text(encoding="utf-8")
    assert "oneDossierContext()" in coach_js
    block = coach_js.split("function oneDossierContext()", 1)[1].split("async function oneBuildDossier", 1)[0]
    # Each of the three fields is guarded by a truthiness check, not sent empty.
    assert "if (ONE_LOADS.length)" in block
    assert "if (days.length)" in block
    assert "if ($('oneSleep').value)" in block
    assert "if ($('oneStress').value)" in block


def test_the_form_refuses_a_day_count_that_disagrees_with_the_plan():
    coach_js = (STATIC / "app.coach.js").read_text(encoding="utf-8")
    assert "oneDaysMismatch()" in coach_js
    program_js = (STATIC / "app.program.js").read_text(encoding="utf-8")
    assert "function oneDaysMismatch()" in program_js
    assert "یکی نیست" in program_js


# --------------------------------------------------------------------------- #
# Behaviour of the load helper
# --------------------------------------------------------------------------- #
HARNESS = r'''
const assert = require('assert');
const fs = require('fs');
const elements = {};
function element(id) {
  if (!elements[id]) elements[id] = {
    id, innerHTML: '', textContent: '', disabled: false, hidden: false, value: '', checked: false,
    dataset: {}, options: [], handlers: {}, classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(name, fn) { this.handlers[name] = fn; },
    appendChild(child) { this.options.push(child); }, click() {}, focus() {}
  };
  return elements[id];
}
global.document = {
  getElementById: element,
  querySelectorAll: () => [],
  createElement: () => element('tmp' + Math.random()),
  body: element('body')
};
global.LAB_OPTIONS = { load_limits: { max_weight_kg: 500, max_reps: 30 } };
global.$ = (id) => element(id);
global.esc = (value) => String(value);
global.oneFarsi = (value) => String(value);

const source = fs.readFileSync('src/posture_ai/lab/web/static/app.planner.js', 'utf8');
const start = source.indexOf('const ONE_LOADS = [];');
const end = source.indexOf('function oneChosenDays()');
assert(start > 0 && end > start, 'the load helpers must stay in one contiguous block');
let code = source.slice(start, end)
  .replace('const ONE_LOADS = [];', 'const ONE_LOADS = []; global.ONE_LOADS = ONE_LOADS;')
  .replace(/const ONE_LOAD_LIMITS = [^;]+;/, 'const ONE_LOAD_LIMITS = LAB_OPTIONS.load_limits;');
eval(code + '\nglobal.oneAddLoad = oneAddLoad; global.oneRenderLoads = oneRenderLoads;');

const pattern = element('oneLoadPattern');
pattern.value = 'horizontal_push';
pattern.options = [{ value: 'horizontal_push', textContent: 'پرس افقی' }];

element('oneLoadWeight').value = '40';
element('oneLoadReps').value = '8';
oneAddLoad();
assert.equal(ONE_LOADS.length, 1);
assert.equal(ONE_LOADS[0].weight_kg, 40);
assert.equal(ONE_LOADS[0].reps, 8);
assert.equal(ONE_LOADS[0].label_fa, 'پرس افقی');
assert.equal(element('oneLoadWeight').value, '', 'the inputs clear after a successful add');

for (const bad of [['0', '8'], ['600', '8'], ['40', '0'], ['40', '31'], ['40', '8.5']]) {
  element('oneLoadWeight').value = bad[0];
  element('oneLoadReps').value = bad[1];
  oneAddLoad();
  assert.equal(ONE_LOADS.length, 1, 'refused input must not be stored: ' + bad.join('x'));
}

element('oneLoadWeight').value = '40';
element('oneLoadReps').value = '8';
oneAddLoad();
assert.equal(ONE_LOADS.length, 2, 'the same pattern twice is allowed: two reports, two rows');
oneRenderLoads();
assert(element('oneLoadsList').innerHTML.includes('پرس افقی'));
console.log('ok');
'''


def test_the_load_helper_accepts_only_sane_numbers(tmp_path: Path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    script = tmp_path / "loads.js"
    script.write_text(HARNESS, encoding="utf-8")
    completed = subprocess.run(
        [node, str(script)],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert completed.returncode == 0, completed.stderr
    assert "ok" in completed.stdout


def test_the_end_of_cycle_card_asks_the_three_questions():
    page = (STATIC / "index.html").read_text(encoding="utf-8")
    for element_id in (
        "oneCycleDone",
        "oneCyclePlanned",
        "oneCycleRpe",
        "oneCyclePain",
        "oneCycleDecide",
        "oneCycleResult",
    ):
        assert f'id="{element_id}"' in page, element_id
    assert "پایان چرخه" in page
    assert page.count("<script") == 1


def test_the_verdict_is_offered_and_only_then_carried_into_the_next_dossier():
    program_js = (STATIC / "app.planner.js").read_text(encoding="utf-8")
    assert "/next-cycle" in program_js
    assert "ONE_PENDING_ADJUSTMENT" in program_js
    assert "استفاده در پروندهٔ بعدی" in program_js
    # The verdict is only set when the person presses the button, never automatically.
    apply_block = program_js.split("oneCycleApply').addEventListener", 1)[1].split("});", 1)[0]
    assert "ONE_PENDING_ADJUSTMENT = decision.verdict" in apply_block

    coach_js = (STATIC / "app.coach.js").read_text(encoding="utf-8")
    assert "cycle_adjustment" in coach_js
    block = coach_js.split("function oneDossierContext()", 1)[1].split("async function oneBuildDossier", 1)[0]
    assert "if (ONE_PENDING_ADJUSTMENT)" in block
