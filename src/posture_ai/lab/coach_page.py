"""Persian single-page UI for Coach v1.

Kept out of ``web_ui.py`` so the analysis page stays readable. The page is
dependency-free: relative fetches, no localhost URLs, and no external assets.
"""
from __future__ import annotations

COACH_PAGE = r"""<!DOCTYPE html>
<html lang="fa" dir="rtl">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Posture AI — مربی برنامهٔ تمرینی</title>
<style>
  :root { color-scheme: dark; --bg:#0b1120; --card:#131c31; --line:#24314d; --ink:#e6edf7; --muted:#93a4c3;
          --accent:#38bdf8; --good:#22c55e; --warn:#f59e0b; --bad:#ef4444; }
  * { box-sizing:border-box; }
  body { margin:0; background:radial-gradient(1200px 600px at 80% -10%, #16233d, var(--bg));
         color:var(--ink); font-family:"Vazirmatn","Segoe UI",Tahoma,sans-serif; line-height:1.85; }
  .wrap { max-width:1200px; margin:0 auto; padding:28px 18px 80px; }
  header h1 { font-size:26px; margin:0 0 8px; }
  header p { color:var(--muted); margin:0; max-width:880px; }
  .notice { margin-top:14px; padding:12px 16px; border:1px solid #3b2f10; background:#2a2109;
            color:#f8d17a; border-radius:12px; font-size:14px; }
  .topnav { display:flex; gap:8px; flex-wrap:wrap; margin:16px 0 20px; }
  .topnav a, .topnav span { border:1px solid var(--line); border-radius:999px; padding:6px 14px;
            font-size:13px; color:var(--muted); text-decoration:none; background:#16233a; }
  .topnav a:hover { color:var(--accent); border-color:#1d4b63; }
  .topnav .on { color:var(--accent); border-color:#1d4b63; background:#0c2130; }
  .grid { display:grid; grid-template-columns:390px minmax(0,1fr); gap:18px; align-items:start; }
  @media (max-width:980px) { .grid { grid-template-columns:1fr; } }
  .card { background:var(--card); border:1px solid var(--line); border-radius:16px; padding:18px; }
  .card h2 { font-size:17px; margin:0 0 12px; }
  .field { display:flex; flex-direction:column; gap:6px; margin-bottom:12px; }
  .field label { font-size:13px; color:var(--muted); }
  select, input[type=number], textarea { font:inherit; background:#16233a; color:var(--ink);
            border:1px solid var(--line); border-radius:10px; padding:9px 11px; width:100%; }
  textarea { direction:ltr; text-align:left; font-family:ui-monospace,Consolas,monospace;
            font-size:12px; min-height:104px; resize:vertical; }
  fieldset { border:1px solid var(--line); border-radius:12px; padding:10px 12px; margin:0 0 12px; }
  legend { color:var(--muted); font-size:13px; padding:0 6px; }
  .flags { display:grid; gap:8px; max-height:220px; overflow:auto; padding:2px; }
  .flag { display:flex; gap:8px; align-items:flex-start; font-size:13px; color:var(--ink); }
  .flag input { margin-top:5px; }
  .flag small { display:block; color:var(--muted); font-size:11.5px; }
  .checks { display:grid; gap:8px; font-size:13.5px; margin:2px 0 10px; }
  .checks label { display:flex; gap:8px; align-items:center; color:var(--ink); }
  button { font:inherit; border-radius:11px; border:1px solid var(--line); background:#1b2740;
           color:var(--ink); padding:10px 18px; cursor:pointer; }
  button.primary { background:linear-gradient(180deg,#38bdf8,#0ea5e9); color:#04121f; border:0; font-weight:700; }
  button:disabled { opacity:.5; cursor:progress; }
  .row { display:flex; gap:10px; align-items:center; flex-wrap:wrap; margin-top:12px; }
  .hint { color:var(--muted); font-size:12.5px; }
  .banner { border:1px solid var(--line); border-radius:14px; padding:12px 14px; margin-bottom:14px; background:#101a2e; }
  .banner.ok { border-color:#1c6b3a; background:#0e2418; }
  .banner.bad { border-color:#6b1c1c; background:#2a0f0f; }
  .banner strong { display:block; margin-bottom:4px; }
  .chips { display:flex; flex-wrap:wrap; gap:8px; margin:4px 0 14px; }
  .chip { border:1px solid var(--line); border-radius:999px; padding:4px 12px; font-size:12.5px;
          color:var(--muted); background:#0f1a2d; }
  .chip b { color:var(--ink); font-weight:600; }
  .day { border:1px solid var(--line); border-radius:14px; padding:12px 14px; background:#0f1a2d; margin-bottom:12px; }
  .day h3 { font-size:15px; margin:0 0 8px; display:flex; justify-content:space-between; gap:10px; flex-wrap:wrap; }
  .day h3 span { color:var(--muted); font-size:12.5px; font-weight:400; }
  table { width:100%; border-collapse:collapse; font-size:13.5px; }
  th, td { text-align:right; padding:7px 5px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { color:var(--muted); font-weight:600; font-size:12.5px; }
  ul { margin:8px 0; padding-inline-start:20px; }
  li { margin:4px 0; }
  .muted { color:var(--muted); }
  .empty { color:var(--muted); text-align:center; padding:36px 10px; }
  .llm { border:1px dashed #2f4062; border-radius:12px; padding:10px 12px; margin-top:4px; font-size:13px; }
  .llm b { color:var(--accent); }
  .narr { border:1px solid #1d4b63; background:#0c2130; border-radius:14px; padding:12px 14px; margin:14px 0; }
  .narr h3 { margin:0 0 6px; font-size:15px; color:var(--accent); }
  .narr .meta { color:var(--muted); font-size:12px; margin-top:8px; }
  .narr .rej { color:#ffd28a; font-size:12.5px; }
  .actions { display:flex; gap:8px; flex-wrap:wrap; margin-top:12px; }
  .spin { width:15px; height:15px; border:2px solid #1e3a5f; border-top-color:var(--accent);
          border-radius:50%; display:inline-block; animation:sp .8s linear infinite; }
  @keyframes sp { to { transform:rotate(360deg); } }
  [hidden] { display:none !important; }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>مربی برنامهٔ تمرینی — نسخهٔ ۱</h1>
    <p>پاسچر (اختیاری) + هدف، سطح، تجهیزات و زمان ← برنامهٔ هفتگی قاعده‌محور. متن توضیحی می‌تواند
       با یک مدل زبانی سبک و محلی بازنویسی شود؛ اعداد و حرکات همیشه از موتور قاعده‌محور می‌آیند.</p>
    <div class="notice" id="notice">این ابزار پزشکی نیست؛ خروجی آن توصیهٔ درمانی نیست.</div>
  </header>

  <nav class="topnav">
    <a href="/">آزمایشگاه تحلیل عکس</a>
    <span class="on">مربی برنامهٔ تمرینی</span>
  </nav>

  <div class="grid">
    <section class="card">
      <h2>۱. مشخصات</h2>

      <div class="field">
        <label for="goal">هدف</label>
        <select id="goal"></select>
      </div>
      <div class="field">
        <label for="experience">سطح تمرین</label>
        <select id="experience"></select>
      </div>
      <div class="field">
        <label for="equipment">تجهیزات</label>
        <select id="equipment"></select>
      </div>
      <div class="field">
        <label for="age">گروه سنی</label>
        <select id="age"></select>
      </div>
      <div class="field">
        <label for="days">روزهای تمرین در هفته</label>
        <select id="days"></select>
      </div>
      <div class="field">
        <label for="minutes">زمان هر جلسه</label>
        <select id="minutes"></select>
      </div>

      <fieldset>
        <legend>علائم و شرایط (اگر هیچ‌کدام نیست، خالی بگذار)</legend>
        <div class="flags" id="flags"></div>
      </fieldset>

      <div class="checks">
        <label><input type="checkbox" id="clearance"> تأییدیهٔ پزشک برای شرایط زمینه‌ای دارم</label>
        <label><input type="checkbox" id="emphasis" checked> استفاده از دادهٔ پاسچر برای انتخاب تمرین</label>
        <label><input type="checkbox" id="useLlm"> توضیح با مدل زبانی محلی (اختیاری)</label>
      </div>

      <div class="field">
        <label for="posture">گزارش پاسچر (JSON، اختیاری)</label>
        <textarea id="posture" spellcheck="false" placeholder='{"source":"posture_ai.lab","quality_status":"q2_acceptable","measurements":[{"id":"F01","status":"valid","value":4.2,"unit":"degrees"}]}'></textarea>
      </div>

      <div class="llm" id="llmBox">در حال بررسی مدل محلی…</div>

      <div class="row">
        <button class="primary" id="run">ساخت برنامه</button>
        <span class="hint" id="status"></span>
      </div>
    </section>

    <section class="card" id="out">
      <div class="empty">برنامه هنوز ساخته نشده است.</div>
    </section>
  </div>
</div>

<script>
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value == null ? '' : value).replace(/[&<>"']/g, (c) => (
  {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]
));
const state = { program: null, markdown: '', narrative: null, options: null, llm: null };

function fillSelect(id, items) {
  const select = $(id);
  select.innerHTML = items.map((item) =>
    '<option value="' + esc(item.id) + '">' + esc(item.label_fa) + '</option>'
  ).join('');
}

function buildFlags(flags) {
  $('flags').innerHTML = flags.map((flag) =>
    '<label class="flag"><input type="checkbox" value="' + esc(flag.id) + '">' +
    '<span>' + esc(flag.label_fa) +
    (flag.severity === 'absolute' ? '<small>بدون تأیید پزشک، برنامه صادر نمی‌شود.</small>' : '<small>نیازمند تأییدیهٔ پزشک است.</small>') +
    '</span></label>'
  ).join('');
}

async function boot() {
  try {
    const response = await fetch('/api/coach/options');
    const options = await response.json();
    state.options = options;
    $('notice').textContent = options.notice_fa + ' این ابزار پزشکی نیست.';
    fillSelect('goal', options.goals);
    fillSelect('experience', options.experience);
    fillSelect('equipment', options.equipment);
    fillSelect('age', options.age_bands);
    fillSelect('days', options.days_per_week.map((n) => ({id:String(n), label_fa:n + ' روز'})));
    fillSelect('minutes', options.session_minutes.map((n) => ({id:String(n), label_fa:n + ' دقیقه'})));
    $('days').value = '3';
    $('minutes').value = '60';
    buildFlags(options.red_flags);
  } catch (error) {
    $('notice').textContent = 'بارگذاری گزینه‌ها انجام نشد. صفحه را دوباره باز کن.';
  }
  await loadLlmStatus();
}

async function loadLlmStatus() {
  try {
    const response = await fetch('/api/coach/llm');
    const payload = await response.json();
    state.llm = payload;
    if (payload.available) {
      $('llmBox').innerHTML = '<b>مدل محلی آماده است:</b> ' + esc(payload.config.model) +
        ' (' + esc(payload.config.backend_label_fa) + ')';
    } else {
      $('llmBox').innerHTML = '<b>مدل محلی در دسترس نیست:</b> ' + esc(payload.reason_fa || 'تنظیم نشده') +
        '<br><span class="hint">متن قالبی استفاده می‌شود؛ برنامه بدون مدل هم کامل است.</span>';
      $('useLlm').checked = false;
    }
  } catch (error) {
    $('llmBox').textContent = 'وضعیت مدل محلی خوانده نشد؛ متن قالبی استفاده می‌شود.';
    $('useLlm').checked = false;
  }
}

function profile() {
  return {
    goal: $('goal').value,
    experience: $('experience').value,
    equipment: $('equipment').value,
    age_band: $('age').value,
    days_per_week: Number($('days').value),
    session_minutes: Number($('minutes').value),
    red_flags: [...document.querySelectorAll('#flags input:checked')].map((item) => item.value),
    medical_clearance: $('clearance').checked,
    include_posture_emphasis: $('emphasis').checked,
  };
}

function readPosture() {
  const raw = $('posture').value.trim();
  if (!raw) return null;
  return JSON.parse(raw);
}

async function run() {
  $('status').innerHTML = '<span class="spin"></span> در حال ساخت برنامه…';
  $('run').disabled = true;
  $('useLlm').disabled = true;
  try {
    let posture = null;
    try {
      posture = readPosture();
    } catch (error) {
      $('status').textContent = 'متن گزارش پاسچر JSON معتبر نیست.';
      return;
    }
    const response = await fetch('/api/coach/program', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({profile: profile(), posture_report: posture}),
    });
    const payload = await response.json();
    if (!response.ok) {
      $('status').textContent = payload.message_fa || 'ساخت برنامه انجام نشد.';
      return;
    }
    state.program = payload.program;
    state.markdown = payload.markdown;
    state.narrative = null;
    renderProgram(payload.program);
    $('status').textContent = 'برنامه ساخته شد.';
    if ($('useLlm').checked && payload.program.status === 'ready') {
      await loadNarrative();
    }
  } catch (error) {
    $('status').textContent = 'ارتباط با سرور محلی برقرار نشد.';
  } finally {
    $('run').disabled = false;
    $('useLlm').disabled = false;
  }
}

async function loadNarrative() {
  const box = $('narrBox');
  if (box) box.innerHTML = '<h3>توضیح مربی</h3><span class="spin"></span> در حال تولید متن…';
  try {
    const response = await fetch('/api/coach/narrative', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({
        profile: profile(),
        posture_report: readPosture(),
        use_model: true,
      }),
    });
    const payload = await response.json();
    if (!response.ok) {
      if (box) box.innerHTML = '<h3>توضیح مربی</h3><div class="rej">متن مدل تولید نشد: ' + esc(payload.message_fa || '') + '</div>';
      return;
    }
    state.narrative = payload.narrative;
    renderNarrative(payload.narrative);
  } catch (error) {
    if (box) box.innerHTML = '<h3>توضیح مربی</h3><div class="rej">ارتباط با مدل محلی برقرار نشد.</div>';
  }
}

function renderNarrative(narrative) {
  const box = $('narrBox');
  if (!box) return;
  const source = narrative.from_model ? 'مدل محلی' : 'متن قالبی';
  let html = '<h3>توضیح مربی</h3><p>' + esc(narrative.summary_fa) + '</p>';
  if (narrative.notes_fa.length) {
    html += '<ul>' + narrative.notes_fa.map((note) => '<li>' + esc(note) + '</li>').join('') + '</ul>';
  }
  if (narrative.reason_fa) {
    html += '<div class="rej">' + esc(narrative.reason_fa) + '</div>';
  }
  html += '<div class="meta">منبع: ' + esc(source) +
    (narrative.model ? ' · مدل: ' + esc(narrative.model) : '') +
    ' · نسخهٔ پرسش: ' + esc(narrative.prompt_version) + '</div>';
  box.innerHTML = html;
}

function renderProgram(program) {
  const out = $('out');
  const ok = program.status === 'ready';
  let html = '<div class="banner ' + (ok ? 'ok' : 'bad') + '"><strong>' + esc(program.status_label_fa) + '</strong>';
  if (!ok) {
    html += '<ul>' + program.withheld.reason_fa.map((item) => '<li>' + esc(item) + '</li>').join('') + '</ul>';
    html += '<div class="hint">گام‌های پیشنهادی:</div><ul>' +
      program.withheld.actions_fa.map((item) => '<li>' + esc(item) + '</li>').join('') + '</ul>';
  } else {
    html += '<div class="chips">' +
      '<span class="chip">هدف: <b>' + esc(program.goal_label_fa) + '</b></span>' +
      '<span class="chip">سطح: <b>' + esc(program.experience_label_fa) + '</b></span>' +
      '<span class="chip">تجهیزات: <b>' + esc(program.equipment_label_fa) + '</b></span>' +
      '<span class="chip">ست هفتگی: <b>' + esc(program.total_weekly_sets) + '</b></span>' +
      '</div>' +
      '<div class="muted">' + esc(program.split_name_fa) + ' · شناسه: <code>' + esc(program.program_id) + '</code></div>';
  }
  html += '</div>';

  if (ok) {
    html += '<div class="narr" id="narrBox" hidden></div>';
    for (const day of program.days) {
      html += '<div class="day"><h3>' + esc(day.name_fa) + ' <span>' + esc(day.focus_label_fa) +
        ' · حدود ' + esc(day.estimated_minutes) + ' دقیقه · ' + esc(day.total_sets) + ' ست</span></h3>' +
        '<table><thead><tr><th>حرکت</th><th>ست</th><th>تکرار</th><th>RPE</th><th>استراحت</th></tr></thead><tbody>';
      for (const item of day.exercises) {
        html += '<tr><td>' + esc(item.name_fa) + '<br><small class="muted">' + esc(item.note_fa) + '</small></td>' +
          '<td>' + esc(item.sets) + '</td><td>' + esc(item.reps_fa) + '</td>' +
          '<td>' + esc(item.rpe) + '</td><td>' + esc(item.rest_seconds) + ' ثانیه</td></tr>';
      }
      html += '</tbody></table></div>';
    }

    html += '<h3>حجم هفتگی مستقیم</h3><table><thead><tr><th>گروه عضلانی</th><th>ست</th></tr></thead><tbody>' +
      program.weekly_volume.map((row) => '<tr><td>' + esc(row.label_fa) + '</td><td>' + esc(row.sets) + '</td></tr>').join('') +
      '</tbody></table>';

    html += '<h3>پیشرفت و دلود</h3><ul>' +
      program.progression_fa.map((item) => '<li>' + esc(item) + '</li>').join('') + '</ul>';

    html += '<h3>قواعد ایمنی</h3><ul>' +
      program.safety_fa.map((item) => '<li>' + esc(item) + '</li>').join('') + '</ul>';
  }

  html += '<h3>بافت پاسچر (بدون ادعای اصلاح)</h3><ul>' +
    program.posture.notes_fa.map((item) => '<li>' + esc(item) + '</li>').join('') + '</ul>';

  html += '<h3>محدودیت‌ها</h3><ul>' +
    program.limitations_fa.map((item) => '<li>' + esc(item) + '</li>').join('') + '</ul>';

  html += '<div class="actions"><button id="download">دانلود JSON</button>' +
    '<button id="print">چاپ / PDF</button></div>';

  out.innerHTML = html;
  $('download').addEventListener('click', downloadJson);
  $('print').addEventListener('click', () => window.print());
}

function downloadJson() {
  const payload = {program: state.program, narrative: state.narrative, markdown: state.markdown};
  const blob = new Blob([JSON.stringify(payload, null, 2)], {type:'application/json;charset=utf-8'});
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'coach_program.json';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

$('run').addEventListener('click', run);
boot();
</script>
</body>
</html>
"""
