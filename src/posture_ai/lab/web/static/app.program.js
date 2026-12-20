function oneRenderPerson(person) {
  const profile = person.profile || {};
  const goals = profile.goals || [];
  const programs = person.programs || [];
  const decisions = person.decisions || [];
  const labels = LAB_OPTIONS.goals.reduce((acc, item) => {
    acc[item.value] = item.label_fa; return acc;
  }, {});
  $('onePerson').innerHTML =
    '<div class="hint">هویت: ' + esc((profile.fingerprint || '').slice(0, 12)) +
    ' · قد/وزن: ' + esc([profile.height_cm, profile.weight_kg].filter(Boolean).join(' / ') || '—') +
    ' · تجهیزات: ' + esc(profile.equipment || '—') +
    ' · سطح: ' + esc(profile.experience || '—') + '</div>' +
    (goals.length
      ? '<div class="hint">تاریخ هدف‌ها: ' + goals.map((row) =>
          esc(labels[row.goal] || row.goal) + ' (' + esc(oneWhen(row.delivered_at)) + ')').join(' ← ') + '</div>'
      : '<div class="hint">هنوز هدفی برای این شخص ثبت نشده است.</div>') +
    (programs.length
      ? '<table class="program-html"><thead><tr><th>برنامه</th><th>هدف</th><th>وضعیت</th><th>ست هفتگی</th><th>زمان</th></tr></thead><tbody>' +
        programs.map((row) =>
          '<tr><td>' + esc(row.program_id) + '</td><td>' + esc(labels[row.goal] || row.goal) +
          '</td><td>' + esc(row.status) + '</td><td>' + esc(oneFarsi(row.weekly_sets)) +
          '</td><td>' + esc(oneWhen(row.created_at)) + '</td></tr>').join('') +
        '</tbody></table>'
      : '<div class="hint">برنامه‌ای ذخیره نشده است.</div>') +
    (person.latest_feedback
      ? '<div class="hint">آخرین بازخورد: ' + esc(person.latest_feedback.label_fa || person.latest_feedback.felt) +
        (person.latest_feedback.note_fa ? ' — «' + esc(person.latest_feedback.note_fa) + '»' : '') +
        ' (' + esc(oneWhen(person.latest_feedback.occurred_at)) + ')</div>'
      : '') +
    (decisions.length
      ? '<div class="hint">آخرین تصمیم: ' + esc(oneWhen(decisions[0].created_at)) + ' — هدف ' +
        esc(labels[decisions[0].goal] || decisions[0].goal) + '، مسیر ' + esc(decisions[0].strategy) + '</div>'
      : '');
}

async function oneSendFeedback(felt) {
  if (!ONE.program) return;
  const key = (ONE.program.coach && ONE.program.coach.person_key) ||
    ($('onePersonKey').value || '').trim();
  if (!key) { $('oneFeedbackStatus').textContent = 'کد شخص لازم است.'; return; }
  const note = ($('oneFeedbackNote') && $('oneFeedbackNote').value) || '';
  $('oneFeedbackStatus').textContent = 'در حال ثبت…';
  try {
    const response = await fetch('/api/coach/' + encodeURIComponent(key) + '/feedback', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        felt: felt,
        note_fa: note,
        program_id: ONE.program.program_id,
        week_index: ONE.week || 1
      })
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'ثبت نشد.');
    $('oneFeedbackNote').value = '';
    $('oneFeedbackStatus').textContent = 'ثبت شد — برنامهٔ بعد از همین بازخورد ساخته می‌شود.';
    if ($('onePersonBox').open) oneLoadPerson();
  } catch (error) {
    $('oneFeedbackStatus').textContent = error.message;
  }
}

async function oneLoadPerson() {
  const key = ($('oneLookupKey').value || '').trim() || ($('onePersonKey').value || '').trim();
  if (!key) { $('onePersonStatus').textContent = 'کد شخص لازم است.'; return; }
  $('onePersonStatus').textContent = 'در حال خواندن پروندهٔ شخص…';
  try {
    const response = await fetch('/api/coach/' + encodeURIComponent(key));
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'پرونده خوانده نشد.');
    ONE.person = data;
    oneRenderPerson(data);
    $('onePersonStatus').textContent = (data.programs || []).length + ' برنامه و ' +
      (data.decisions || []).length + ' تصمیم در حافظه است.';
  } catch (error) {
    $('onePerson').innerHTML = '';
    $('onePersonStatus').textContent = error.message;
  }
}

async function oneForgetPerson() {
  const key = ($('oneLookupKey').value || '').trim() || ($('onePersonKey').value || '').trim();
  if (!key) { $('onePersonStatus').textContent = 'کد شخص لازم است.'; return; }
  $('onePersonStatus').textContent = 'در حال حذف کامل پروندهٔ شخص…';
  try {
    const response = await fetch('/api/coach/' + encodeURIComponent(key), { method: 'DELETE' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'حذف انجام نشد.');
    $('onePerson').innerHTML = '';
    $('onePersonStatus').textContent = 'حذف شد: ' + (data.dossiers || 0) + ' پرونده، ' +
      (data.programs || 0) + ' برنامه و ' + (data.decisions || 0) + ' تصمیم.';
    if (ONE.dossier && ONE.dossier.dossier_id) { ONE.dossier = null; ONE.program = null; }
    $('oneSaved').dataset.loaded = '';
  } catch (error) {
    $('onePersonStatus').textContent = error.message;
  }
}

async function oneOpenSaved(dossierId, showProgram) {
  if (!dossierId) return;
  $('oneSavedStatus').textContent = 'در حال باز کردن پرونده…';
  try {
    const response = await fetch('/api/dossier/' + encodeURIComponent(dossierId));
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'پرونده خوانده نشد.');
    const posture = (data.dossier && data.dossier.posture) || {};
    ONE.dossier = {
      dossier_id: data.dossier_id,
      content_sha256: data.content_sha256,
      metrics: posture.metrics || [],
      dispersion_fa: posture.dispersion_fa || [],
      notes_fa: data.notes_fa || [],
      referral_fa: data.referral_fa || [],
      programs: data.programs || []
    };
    oneRenderDossier();
    $('oneLoadedHint').textContent = 'این پرونده از حافظه خوانده شد؛ برنامه از همین پرونده ساخته می‌شود.';
    $('oneProgram').disabled = false;
    $('oneSavedStatus').textContent = 'پرونده باز شد.';
    if (showProgram) {
      oneShow(4);
      await oneLoadStoredProgram(dossierId);
      return;
    }
    oneShow(3);
  } catch (error) {
    $('oneSavedStatus').textContent = error.message;
  }
}

async function oneLoadStoredProgram(dossierId) {
  $('oneProgramStatus').textContent = 'در حال خواندن برنامهٔ ذخیره‌شده…';
  try {
    const response = await fetch('/api/dossier/' + encodeURIComponent(dossierId) + '/program');
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'برنامه خوانده نشد.');
    oneShowProgram(data, data.stored ? 'برنامهٔ همین پرونده (بدون نوشتن دوباره نمایش داده شد)' : 'برنامه از پرونده ساخته شد');
  } catch (error) {
    $('oneProgramStatus').textContent = error.message;
  }
}

async function oneDeleteSaved(dossierId) {
  if (!dossierId) return;
  try {
    const response = await fetch('/api/dossier/' + encodeURIComponent(dossierId), { method: 'DELETE' });
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'حذف انجام نشد.');
    if (ONE.dossier && ONE.dossier.dossier_id === dossierId) {
      ONE.dossier = null;
      $('oneProgram').disabled = true;
      $('oneDossier').innerHTML = '';
      $('oneLoadedHint').textContent = '';
    }
    $('oneSavedStatus').textContent = data.deleted ? 'پرونده حذف شد.' : 'این پرونده پیدا نشد.';
    await oneLoadSaved();
  } catch (error) {
    $('oneSavedStatus').textContent = error.message;
  }
}

function oneWeeksValue() {
  const select = $('oneWeeks');
  return select ? Number(select.value) || 1 : 1;
}


// ---------------------------------------------------------------------------
// Loads, weekdays and readiness: three optional answers, all empty by default.
// Nothing here decides anything — the engine does, and an empty list means the
// program is exactly what it was before these fields existed.
// ---------------------------------------------------------------------------
const ONE_LOADS = [];
const ONE_LOAD_LIMITS = LAB_OPTIONS.load_limits || { max_weight_kg: 500, max_reps: 30 };

function oneRenderLoads() {
  $('oneLoadsList').innerHTML = ONE_LOADS.length
    ? ONE_LOADS.map((item, index) =>
        '<div class="row"><span>' + esc(item.label_fa) + ' — ' + oneFarsi(item.weight_kg) + ' کیلوگرم × ' +
        oneFarsi(item.reps) + ' تکرار</span><button id="oneLoadDel' + index + '">حذف</button></div>'
      ).join('')
    : '<div class="hint">هنوز باری گزارش نشده است.</div>';
  // Listeners are attached per row id, not by querying the container: the same code
  // runs in a browser and under the test harness, which has no partial selectors.
  ONE_LOADS.forEach((_item, index) => {
    const button = $('oneLoadDel' + index);
    if (button) {
      button.addEventListener('click', () => {
        ONE_LOADS.splice(index, 1);
        oneRenderLoads();
      });
    }
  });
}

function oneAddLoad() {
  const pattern = $('oneLoadPattern').value;
  const weight = Number($('oneLoadWeight').value);
  const reps = Number($('oneLoadReps').value);
  if (!pattern) return;
  if (!weight || weight <= 0 || weight > ONE_LOAD_LIMITS.max_weight_kg) {
    $('oneLoadsStatus').textContent = 'وزن باید بین ۰.۵ و ' + oneFarsi(ONE_LOAD_LIMITS.max_weight_kg) + ' کیلوگرم باشد.';
    return;
  }
  if (!Number.isInteger(reps) || reps < 1 || reps > ONE_LOAD_LIMITS.max_reps) {
    $('oneLoadsStatus').textContent = 'تکرار باید عددی بین ۱ و ' + oneFarsi(ONE_LOAD_LIMITS.max_reps) + ' باشد.';
    return;
  }
  const option = Array.from($('oneLoadPattern').options).find((item) => item.value === pattern);
  ONE_LOADS.push({ pattern: pattern, weight_kg: weight, reps: reps, label_fa: option ? option.textContent : pattern });
  $('oneLoadWeight').value = '';
  $('oneLoadReps').value = '';
  $('oneLoadsStatus').textContent = 'بار ثبت شد؛ در برنامه به شروع محتاطانه و سقف پیشرفت تبدیل می‌شود.';
  oneRenderLoads();
}

function oneChosenDays() {
  return Array.from(document.querySelectorAll('input[name="oneDayPick"]:checked')).map((input) => Number(input.value));
}

function oneRenderCycle(cycle) {
  const row = $('oneCycleRow');
  if (!row) return;
  const weeks = (cycle && cycle.weeks) || [];
  if (weeks.length < 2) {
    row.hidden = true;
    row.innerHTML = '';
    return;
  }
  row.hidden = false;
  const active = (ONE.week || weeks[0].index);
  row.innerHTML =
    '<span class="hint">چرخهٔ ' + esc(oneFarsi(weeks.length)) + ' هفته‌ای — ' + esc(cycle.cycle_id) + ':</span>' +
    weeks.map((week) =>
      '<button data-week="' + esc(String(week.index)) + '"' + (week.index === active ? ' class="primary"' : '') +
      ' title="' + esc(week.note_fa || '') + '">' + esc(week.label_fa) +
      ' · ' + esc(oneFarsi(week.total_weekly_sets)) + ' ست</button>'
    ).join('');
  row.querySelectorAll('[data-week]').forEach((button) => {
    button.addEventListener('click', () => {
      ONE.week = Number(button.dataset.week);
      oneRenderCycle(cycle);
      oneShowProgram(ONE.program, '', ONE.week);
    });
  });
}

function oneCurrentWeek() {
  const cycle = ONE.program && ONE.program.cycle;
  if (!cycle || !cycle.weeks || cycle.weeks.length < 2) return null;
  const index = ONE.week || cycle.weeks[0].index;
  return cycle.weeks.find((week) => week.index === index) || cycle.weeks[0];
}

function oneShowProgram(data, note, weekIndex) {
  ONE.program = data;
  if (weekIndex) ONE.week = weekIndex;
  else if (!ONE.week) ONE.week = 1;
  const cycleWeek = oneCurrentWeek();
  if (cycleWeek) {
    const body = cycleWeek.status === 'withheld_for_safety'
      ? '<div class="notice">' + esc(data.status_label_fa) + '</div>'
      : '<div class="hint">' + esc(cycleWeek.label_fa) + (cycleWeek.is_deload ? ' — هفتهٔ سبک' : '') + '</div>' +
        '<div class="program-html">' + cycleWeek.html + '</div>';
    $('oneProgramBox').innerHTML = body;
    $('oneProgramStatus').textContent = (note ? note + ' · ' : '') + esc('شناسهٔ برنامه: ' + cycleWeek.program_id);
    $('oneDownloadMd').hidden = false;
    $('oneDownloadHtml').hidden = false;
    $('onePrint').hidden = false;
    $('oneFeedbackRow').hidden = data.status === 'withheld_for_safety';
    oneRenderCycle(data.cycle);
    oneRenderCoach(data.coach);
    return;
  }
  const body = data.status === 'withheld_for_safety'
    ? '<div class="notice">' + esc(data.status_label_fa) + '</div>' +
      (data.withheld_reason_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('') +
      (data.withheld_actions_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('')
    : '<div class="program-html">' + data.html + '</div>';
  $('oneProgramBox').innerHTML = body;
  $('oneProgramStatus').textContent = (note ? note + ' · ' : '') + 'شناسهٔ برنامه: ' + data.program_id;
  $('oneDownloadMd').hidden = false;
  $('oneDownloadHtml').hidden = false;
  $('onePrint').hidden = data.status === 'withheld_for_safety';
  $('oneFeedbackRow').hidden = data.status === 'withheld_for_safety';
  oneRenderCycle(data.cycle);
  oneRenderCoach(data.coach);
}

function oneRenderCoach(coach) {
  if (!coach) {
    $('oneGoalRow').hidden = true;
    $('oneExplanation').innerHTML = '';
    return;
  }
  const labels = coach.goal_labels_fa || {};
  const goals = ['health', 'corrective', 'general_fitness', 'fat_loss', 'hypertrophy', 'strength'];
  $('oneGoalRow').hidden = false;
  $('oneGoalRow').innerHTML =
    '<span class="hint">هدف همین شخص را عوض کن — پرونده، سابقه و ایمنی نمی‌عوض شود:</span>' +
    goals.map((key) => {
      const active = key === coach.goal;
      return '<button data-goal="' + esc(key) + '"' + (active ? ' class="primary"' : '') + '>' +
        esc(labels[key] || key) + '</button>';
    }).join('');
  $('oneGoalRow').querySelectorAll('[data-goal]').forEach((button) => {
    button.addEventListener('click', () => oneSwitchGoal(button.dataset.goal));
  });
  const safety = coach.safety || {};
  const check = coach.validation || {};
  const continuity = coach.continuity || {};
  const explanation = coach.explanation_markdown || '';
  $('oneExplanation').innerHTML =
    '<div class="hint">' + esc(coach.identity || '') + ' · مسیر: ' + esc(coach.strategy_label_fa || coach.strategy) +
    ' · هویت پرونده: ' + esc((coach.profile_fingerprint || '').slice(0, 10)) + '</div>' +
    (safety.veto ? '<div class="notice">' + esc(safety.label_fa || '') + '</div>' : '') +
    '<details><summary>چرا این برنامه؟ (دلیل و شاهد)</summary><pre class="why">' + esc(explanation) + '</pre></details>' +
    (check.warnings || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('') +
    (continuity.warnings_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('');
}

async function oneSwitchGoal(goal) {
  if (!ONE.dossier) return;
  $('oneProgramStatus').textContent = 'در حال عوض کردن هدف…';
  $('oneProgram').disabled = true;
  try {
    const data = await onePost(
      '/api/dossier/' + encodeURIComponent(ONE.dossier.dossier_id) + '/program',
      { goal: goal, weeks: ONE.program && ONE.program.cycle && ONE.program.cycle.weeks.length > 1
        ? ONE.program.cycle.weeks.length
        : oneWeeksValue() }
    );
    oneShowProgram(data, 'هدف عوض شد؛ پرونده و سابقهٔ همان شخص حفظ شد');
  } catch (error) {
    $('oneProgramStatus').textContent = error.message;
  }
  $('oneProgram').disabled = false;
}

function oneDaysMismatch() {
  const days = oneChosenDays();
  if (!days.length) return '';
  const wanted = Number($('oneDays').value);
  if (days.length !== wanted) {
    return 'تعداد روزهای انتخابی (' + oneFarsi(days.length) + ') با «روز در هفته» (' + oneFarsi(wanted) + ') یکی نیست.';
  }
  return '';
}

async function oneBuildProgram() {
  if (!ONE.dossier) return;
  $('oneProgramStatus').textContent = 'در حال ساخت برنامه…';
  $('oneProgram').disabled = true;
  try {
    const data = await onePost(
      '/api/dossier/' + encodeURIComponent(ONE.dossier.dossier_id) + '/program',
      { weeks: oneWeeksValue() }
    );
    oneShowProgram(data, 'برنامهٔ تازه ساخته و ذخیره شد');
    if ($('onePersonBox').open) oneLoadPerson();
  } catch (error) {
    $('oneProgramStatus').textContent = error.message;
  }
  $('oneProgram').disabled = false;
}

function oneDownload(name, text, type) {
  const blob = new Blob([text], { type: type });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 4000);
}

function oneReset() {
  ONE.setId = null; ONE.photos = []; ONE.summary = null; ONE.dossier = null; ONE.program = null; ONE.week = 1;
  $('oneList').innerHTML = '';
  $('oneResults').innerHTML = '';
  $('oneDossier').innerHTML = '';
  $('oneProgramBox').innerHTML = '';
  if ($('oneExplanation')) $('oneExplanation').innerHTML = '';
  if ($('oneGoalRow')) { $('oneGoalRow').hidden = true; $('oneGoalRow').innerHTML = ''; }
  $('oneMissing').textContent = '';
  $('oneBuildStatus').textContent = '';
  $('oneProgramStatus').textContent = '';
  $('oneDownloadMd').hidden = true;
  $('oneDownloadHtml').hidden = true;
  $('onePrint').hidden = true;
  $('oneProgram').disabled = true;
  oneStatus('', false);
  oneRenderList();
  oneShow(1);
}

document.querySelectorAll('.mode').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.mode').forEach((other) => other.classList.remove('active'));
    button.classList.add('active');
    const mode = button.dataset.mode;
    $('onePane').hidden = mode !== 'one';
    $('multiPane').hidden = mode !== 'multi';
    $('singlePane').hidden = mode !== 'single';
    $('singlePane').classList.toggle('mv-off', mode !== 'single');
    $('historyCard').classList.toggle('mv-off', mode !== 'single');
  });
});

oneFillForm();
oneChecks('oneRedFlags', ONE_RED_FLAGS, 'oneRedFlag');
oneChecks('oneReported', ONE_REPORTED, 'oneReported');
oneChecks('onePriority', ONE_PRIORITY, 'onePriorityPick');
oneChecks('onePain', ONE_PAIN, 'onePainPick');
// Loads, days and readiness: the three optional inputs of the program step.
(LAB_OPTIONS.load_patterns || []).forEach((item) => {
  const option = document.createElement('option');
  option.value = item.value;
  option.textContent = item.label_fa;
  $('oneLoadPattern').appendChild(option);
});
(LAB_OPTIONS.training_days || []).forEach((item) => {
  const label = document.createElement('label');
  label.innerHTML = '<input type="checkbox" name="oneDayPick" value="' + item.value + '"> ' + item.label_fa;
  $('oneDayPick').appendChild(label);
});
const ONE_READINESS = LAB_OPTIONS.readiness || {};
['oneSleep', 'oneStress'].forEach((id) => {
  const key = id === 'oneSleep' ? 'sleep' : 'stress';
  (ONE_READINESS[key] || []).forEach((item) => {
    const option = document.createElement('option');
    option.value = item.value;
    option.textContent = item.label_fa;
    $(id).appendChild(option);
  });
});
$('oneLoadAdd').addEventListener('click', oneAddLoad);
oneRenderLoads();
// The form enforces its own limit before the server has to: two muscles.
document.querySelectorAll('input[name="onePriorityPick"]').forEach((input) => {
  input.addEventListener('change', () => {
    const picked = document.querySelectorAll('input[name="onePriorityPick"]:checked');
    if (picked.length > ONE_MAX_PRIORITY) {
      input.checked = false;
      $('oneBuildStatus').textContent = 'حداکثر ' + oneFarsi(ONE_MAX_PRIORITY) + ' اولویت عضلانی می‌توان انتخاب کرد.';
    }
  });
});
oneShow(1);
$('oneDrop').addEventListener('click', (event) => { if (event.target !== $('oneFile')) $('oneFile').click(); });
$('oneDrop').addEventListener('dragover', (event) => { event.preventDefault(); $('oneDrop').classList.add('hot'); });
$('oneDrop').addEventListener('dragleave', () => $('oneDrop').classList.remove('hot'));
$('oneDrop').addEventListener('drop', async (event) => {
  event.preventDefault();
  $('oneDrop').classList.remove('hot');
  for (const file of Array.from(event.dataTransfer.files || [])) await oneAddFile(file);
});
$('oneFile').addEventListener('change', async (event) => {
  for (const file of Array.from(event.target.files || [])) await oneAddFile(file);
  event.target.value = '';
});
$('oneSavedRefresh').addEventListener('click', oneLoadSaved);
$('oneSavedBox').addEventListener('toggle', () => {
  if ($('oneSavedBox').open && !$('oneSaved').dataset.loaded) oneLoadSaved();
});
$('oneAnalyze').addEventListener('click', oneAnalyze);
$('oneClear').addEventListener('click', oneReset);
$('oneBackTo1').addEventListener('click', () => oneShow(1));
$('oneToDossier').addEventListener('click', () => oneShow(3));
$('oneBuild').addEventListener('click', oneBuildDossier);
$('oneProgram').addEventListener('click', oneBuildProgram);
$('onePersonLoad').addEventListener('click', oneLoadPerson);
document.querySelectorAll('#oneFeedbackRow [data-felt]').forEach((button) => {
  button.addEventListener('click', () => oneSendFeedback(button.dataset.felt));
});
$('onePersonForget').addEventListener('click', oneForgetPerson);
$('oneRestart').addEventListener('click', oneReset);
$('oneDownloadMd').addEventListener('click', () => {
  if (ONE.program) {
    const cycle = ONE.program.cycle;
    const markdown = cycle && cycle.weeks.length > 1
      ? cycle.weeks.map((week) => week.markdown).join('\n\n---\n\n')
      : ONE.program.markdown;
    oneDownload('program-' + (cycle ? cycle.cycle_id : ONE.program.program_id) + '.md', markdown, 'text/markdown;charset=utf-8');
  }
});
$('oneDownloadHtml').addEventListener('click', () => {
  if (ONE.program) {
    const cycle = ONE.program.cycle;
    const htmlBody = cycle && cycle.weeks.length > 1
      ? cycle.weeks.map((week) => '<section class="week">' + week.html + '</section>').join('')
      : ONE.program.html;
    oneDownload('program-' + (cycle ? cycle.cycle_id : ONE.program.program_id) + '.html', htmlBody, 'text/html;charset=utf-8');
  }
});
$('onePrint').addEventListener('click', () => {
  if (!ONE.program) return;
  const frame = window.open('', '_blank');
  if (!frame) return;
  frame.document.write('<!DOCTYPE html><html lang="fa" dir="rtl"><head><meta charset="utf-8">' +
    '<title>برنامهٔ تمرینی</title></head><body>' + ONE.program.html + '</body></html>');
  frame.document.close();
  frame.focus();
  frame.print();
});

$('mvStart').addEventListener('click', mvStart);
$('mvRestart').addEventListener('click', mvReset);
$('mvDrop').addEventListener('click', (event) => {
  if (event.target !== $('mvFile')) $('mvFile').click();
});
$('mvDrop').addEventListener('dragover', (event) => {
  event.preventDefault();
  $('mvDrop').classList.add('hot');
});
$('mvDrop').addEventListener('dragleave', () => $('mvDrop').classList.remove('hot'));
$('mvDrop').addEventListener('drop', (event) => {
  event.preventDefault();
  $('mvDrop').classList.remove('hot');
  if (event.dataTransfer.files && event.dataTransfer.files[0]) mvReadFile(event.dataTransfer.files[0]);
});
$('mvFile').addEventListener('change', (event) => {
  if (event.target.files[0]) mvReadFile(event.target.files[0]);
});
$('mvAnalyze').addEventListener('click', mvAnalyze);
$('mvRetake').addEventListener('click', () => {
  const view = MV_ORDER[mv.index];
  delete mv.views[view];
  mv.previews[view] = null;
  $('mvFile').value = '';
  mvStatus('عکس دیگری انتخاب کنید.', false);
  mvRenderCapture();
});
$('mvNext').addEventListener('click', mvNext);
$('mvBackCapture').addEventListener('click', () => {
  mv.index = 0;
  mvShow(2);
  mvRenderCapture();
});
$('mvBuild').addEventListener('click', mvBuild);
$('mvPrint').addEventListener('click', mvPrint);
$('mvDownload').addEventListener('click', mvDownload);

mvRenderGuides();
