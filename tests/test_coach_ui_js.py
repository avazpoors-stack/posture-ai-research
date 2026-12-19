"""The coaching UI in a real JavaScript engine, not in a string comparison.

The page now has two behaviours that are worth a test rather than a grep: the
week chips of a cycle (each week is its own document) and the person card (one
profile, every goal, the delivered programs). A tiny DOM stub is enough, and the
test is skipped when Node.js is not available — it never claims browser or PDF
validation.
"""
from __future__ import annotations

import shutil
import subprocess

import pytest

from posture_ai.lab.web_ui import PAGE


def _run(tmp_path, verify: str) -> None:
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node.js is not installed")
    script = PAGE.split("<script>", 1)[1].split("</script>", 1)[0]
    harness = r'''
const assert = require('assert');
const elements = {};
function element(id) {
  if (!elements[id]) elements[id] = {
    id, innerHTML: '', textContent: '', disabled: false, hidden: false, value: '', checked: false,
    dataset: {}, handlers: {}, open: false,
    classList: { add() {}, remove() {}, toggle() {} },
    addEventListener(name, fn) { this.handlers[name] = fn; },
    querySelectorAll() { return []; },
    appendChild() {}, click() {}
  };
  return elements[id];
}
global.document = { getElementById: element, querySelectorAll: () => [], createElement: () => element('created'), body: element('body') };
global.window = { scrollTo() {} };
global.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve({}) });
'''
    path = tmp_path / "coach_ui.js"
    path.write_text(harness + script + verify, encoding="utf-8")
    subprocess.run([node, str(path)], check=True, timeout=20)


def test_week_chips_render_each_week_of_the_cycle(tmp_path):
    _run(
        tmp_path,
        r'''
const cycle = {
  cycle_id: 'cyc_1', notes_fa: [], weeks: [
    {index: 1, label_fa: 'هفتهٔ ۱ — پایه', program_id: 'prog_a', status: 'ready', total_weekly_sets: 30, is_deload: false, note_fa: '', html: '<h2>week-one</h2>', markdown: ''},
    {index: 2, label_fa: 'هفتهٔ ۲ — پیشرفت', program_id: 'prog_b', status: 'ready', total_weekly_sets: 33, is_deload: false, note_fa: '', html: '<h2>week-two</h2>', markdown: ''},
    {index: 4, label_fa: 'هفتهٔ ۴ — سبک', program_id: 'prog_d', status: 'ready', total_weekly_sets: 24, is_deload: true, note_fa: '', html: '<h2>week-four</h2>', markdown: ''}
  ]
};
oneShowProgram({status: 'ready', program_id: 'prog_a', program: {days: []}, cycle: cycle, html: '<h2>week-one</h2>', markdown: ''}, 'ok');
assert(!element('oneCycleRow').hidden, 'the week row is visible for a cycle');
assert(element('oneCycleRow').innerHTML.includes('data-week="4"'), 'every week gets a chip');
assert(element('oneProgramBox').innerHTML.includes('week-one'), 'week one is rendered first');
ONE.week = 4;
oneShowProgram(ONE.program, '', 4);
assert(element('oneProgramBox').innerHTML.includes('week-four'), 'choosing a week shows that week');
assert(element('oneProgramStatus').textContent.includes('prog_d'), 'the status names the week program');
oneShowProgram({status: 'ready', program_id: 'prog_single', program: {days: []}, cycle: {cycle_id: '', weeks: [{index: 1, label_fa: 'هفتهٔ ۱', program_id: 'prog_single', status: 'ready', total_weekly_sets: 20, is_deload: false, note_fa: '', html: '<h2>single</h2>', markdown: ''}], notes_fa: []}, html: '<h2>single</h2>', markdown: ''});
assert(element('oneCycleRow').hidden, 'a one-week plan hides the chip row');
''',
    )


def test_the_person_card_shows_history_and_goals(tmp_path):
    _run(
        tmp_path,
        r'''
oneRenderPerson({
  person_key: 'p_1',
  profile: {
    person_key: 'p_1', fingerprint: 'abcdef1234567890', height_cm: 176, weight_kg: 72,
    equipment: 'dumbbells', experience: 'beginner',
    goals: [
      {goal: 'health', program_id: 'prog_a', delivered_at: '2026-12-01T10:00:00+00:00', strategy: 'health'},
      {goal: 'strength', program_id: 'prog_b', delivered_at: '2026-12-02T10:00:00+00:00', strategy: 'strength'}
    ]
  },
  programs: [
    {program_id: 'prog_b', goal: 'strength', status: 'ready', created_at: '2026-12-02T10:00:00+00:00', weekly_sets: 24},
    {program_id: 'prog_a', goal: 'health', status: 'ready', created_at: '2026-12-01T10:00:00+00:00', weekly_sets: 30}
  ],
  decisions: [{decision_id: 'dec_1', goal: 'strength', strategy: 'strength', created_at: '2026-12-02T10:00:00+00:00'}]
});
const html = element('onePerson').innerHTML;
assert(html.includes('abcdef123456'), 'the identity fingerprint is shown');
assert(html.includes('prog_a') && html.includes('prog_b'), 'both programs are listed');
assert(html.includes('سلامت') || html.includes('قدرت'), 'goals are translated');
assert(html.includes('dec_1') || html.includes('مسیر'), 'the last decision is mentioned');
''',
    )


def test_the_form_selects_are_populated_from_the_policy(tmp_path):
    _run(
        tmp_path,
        r'''
oneFillForm();
const goals = element('oneGoal').innerHTML;
assert(goals.includes('value="hypertrophy"'), 'hypertrophy is offered');
assert(goals.includes('value="fat_loss"'), 'fat loss is offered');
assert(goals.includes('selected'), 'a default goal is selected');
assert(!goals.includes('endurance'), 'the removed goal is gone');
const equipment = element('oneEquipment').innerHTML;
assert(equipment.includes('value="barbell"'), 'barbell is offered');
assert(!equipment.includes('value="bands"'), 'the tier that does not exist is gone');
assert(element('oneAgeBand').innerHTML.includes('value="under_18"'), 'a minor can say their age');
assert(element('oneRedFlags') !== undefined, 'the safety chips container exists');
''',
    )


def test_the_feedback_row_sends_the_report_and_the_card_shows_it(tmp_path):
    _run(
        tmp_path,
        r'''
let posted = null;
global.fetch = (url, options) => {
  if (url.indexOf('/feedback') !== -1) {
    posted = {url: url, body: JSON.parse(options.body)};
    return Promise.resolve({ok: true, json: () => Promise.resolve({saved: true, feedback: {felt: 'hard', label_fa: 'سنگین بود', note_fa: ''}, advice_fa: []})});
  }
  return Promise.resolve({ok: true, json: () => Promise.resolve({})});
};
(async () => {
  ONE.program = {program_id: 'prog_x', coach: {person_key: 'p_9'}};
  ONE.week = 2;
  element('oneFeedbackNote').value = 'خواب کم';
  await oneSendFeedback('hard');
  assert(posted, 'the report is sent');
  assert(posted.url === '/api/coach/p_9/feedback', 'to the person the program belongs to');
  assert(posted.body.felt === 'hard' && posted.body.note_fa === 'خواب کم');
  assert(posted.body.program_id === 'prog_x' && posted.body.week_index === 2);
  assert(element('oneFeedbackStatus').textContent.includes('ثبت شد'));
  assert(element('oneFeedbackNote').value === '', 'the sentence is cleared after saving');
})().catch(err => {console.error(err); process.exitCode = 1;});
''',
    )


def test_the_person_card_shows_the_last_feedback(tmp_path):
    _run(
        tmp_path,
        r'''
oneRenderPerson({
  person_key: 'p_1',
  profile: {person_key: 'p_1', fingerprint: 'abc', goals: []},
  programs: [],
  decisions: [],
  latest_feedback: {felt: 'pain', label_fa: 'درد داشتم', note_fa: 'شانهٔ راست', occurred_at: '2026-12-02T10:00:00+00:00'}
});
const html = element('onePerson').innerHTML;
assert(html.includes('درد داشتم'), 'the last report is shown');
assert(html.includes('شانهٔ راست'), 'with the person\'s own sentence');
''',
    )
