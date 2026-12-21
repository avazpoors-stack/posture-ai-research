function mvPrint() {
  const html = mvPrintableHtml();
  if (!html) {
    $('mvPrintHint').textContent = 'ابتدا نتیجه را بسازید.';
    return;
  }
  const frame = document.createElement('iframe');
  frame.style.cssText = 'position:fixed;left:-9999px;width:820px;height:1160px;border:0';
  document.body.appendChild(frame);
  frame.onload = () => setTimeout(() => {
    try {
      frame.contentWindow.focus();
      frame.contentWindow.print();
    } finally {
      setTimeout(() => frame.remove(), 4000);
    }
  }, 80);
  frame.srcdoc = html;
}

function mvDownload() {
  const html = mvPrintableHtml();
  if (!html) {
    $('mvPrintHint').textContent = 'ابتدا نتیجه را بسازید.';
    return;
  }
  const blob = new Blob([html], { type: 'text/html;charset=utf-8' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = 'posture-multiview-report.html';
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 2000);
}

async function mvStart() {
  mv.sessionId = null;
  mv.index = 0;
  mv.views = {};
  mv.previews = {};
  mv.report = null;
  mv.html = '';
  $('mvStart').disabled = true;
  mvNotice('در حال آماده‌سازی ارزیابی…');
  try {
    const data = await mvPost('/api/multiview/session');
    mv.sessionId = data.session_id;
    mvNotice('ارزیابی شروع شد. تصویرها فقط در حافظهٔ همین جلسه می‌مانند و روی سرور ذخیره نمی‌شوند.');
    mvShow(2);
    mvRenderCapture();
  } catch (error) {
    mvNotice(error.message);
  } finally {
    $('mvStart').disabled = false;
  }
}

function mvReset() {
  mv.sessionId = null;
  mv.index = 0;
  mv.views = {};
  mv.previews = {};
  mv.report = null;
  mv.html = '';
  $('mvResult').innerHTML = '';
  $('mvDocument').innerHTML = '';
  $('mvReview').innerHTML = '';
  $('mvStatus').textContent = '';
  mvNotice('برای شروع، دکمهٔ بالا را بزنید.');
  mvShow(1);
}

// ---------------------------------------------------------------------------
// مسیر واحد: عکس‌ها ← پرونده ← برنامه
// ---------------------------------------------------------------------------
const ONE = { setId: null, caps: { total: 12, per: 4 }, photos: [], summary: null, dossier: null, program: null, week: 1, person: null };

const ONE_VIEW_FA = { front: 'روبه‌رو', side: 'جانبی', back: 'پشت', unknown: 'نامشخص' };
const ONE_STATE_FA = {
  queued: 'در صف', analyzing: 'در حال تحلیل', accepted: 'پذیرفته شد', needs_retake: 'نیاز به عکس دوباره',
  failed: 'تحلیل نشد', duplicate: 'تکراری', unassigned: 'نما انتخاب نشده'
};
// فرم فقط همان چیزی را نشان می‌دهد که سیاست موتور می‌پذیرد؛ فهرست دستی ندارد.
const LAB_OPTIONS = __LAB_OPTIONS__;
const ONE_RED_FLAGS = LAB_OPTIONS.red_flags.map((item) => [
  item.value, item.label_fa + (item.hint_fa ? ' — ' + item.hint_fa : '')
]);
const ONE_UNIT_FA = { degrees: 'درجه', ratio: 'نسبت', percent: 'درصد', cm: 'سانتی‌متر', mm: 'میلی‌متر', px: 'پیکسل' };
const ONE_REPORTED = LAB_OPTIONS.reported.map((item) => [item.value, item.label_fa]);
const ONE_PRIORITY = (LAB_OPTIONS.priority_muscles || []).map((item) => [item.value, item.label_fa]);
const ONE_PAIN = (LAB_OPTIONS.pain_areas || []).map((item) => [item.value, item.label_fa]);
const ONE_MAX_PRIORITY = LAB_OPTIONS.max_priority_muscles || 2;

function oneFillSelect(id, options, selected) {
  const select = $(id);
  if (!select) return;
  select.innerHTML = options.map((item) => {
    const value = typeof item === 'object' ? item.value : item;
    const label = typeof item === 'object' ? item.label_fa : oneFarsi(item);
    const active = String(value) === String(selected) ? ' selected' : '';
    return '<option value="' + esc(String(value)) + '"' + active + '>' + esc(String(label)) + '</option>';
  }).join('');
}

function oneFillForm() {
  const defaults = LAB_OPTIONS.defaults || {};
  oneFillSelect('oneGoal', LAB_OPTIONS.goals, defaults.goal);
  oneFillSelect('oneExperience', LAB_OPTIONS.experience, defaults.experience);
  oneFillSelect('oneEquipment', LAB_OPTIONS.equipment, defaults.equipment);
  oneFillSelect('oneAgeBand', LAB_OPTIONS.age_bands, defaults.age_band);
  oneFillSelect('oneDays', LAB_OPTIONS.days_per_week, defaults.days_per_week);
  oneFillSelect('oneMinutes', LAB_OPTIONS.session_minutes, defaults.session_minutes);
}

function oneShow(step) {
  document.querySelectorAll('#onePane > section[data-step]').forEach((section) => {
    section.hidden = Number(section.dataset.step) !== step;
  });
  document.querySelectorAll('#oneStepper li').forEach((item) => {
    const value = Number(item.dataset.step);
    item.classList.toggle('active', value === step);
    item.classList.toggle('done', value < step);
  });
  if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}

function oneStatus(text, spinning) {
  $('oneStatus').textContent = text || '';
  $('oneStatus').style.color = spinning ? 'var(--accent)' : 'var(--muted)';
}

function oneFarsi(value) {
  return String(value).replace(/\d/g, (digit) => '۰۱۲۳۴۵۶۷۸۹'[Number(digit)]);
}

async function onePost(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.message_fa || data.error || 'درخواست انجام نشد.');
  return data;
}

async function oneEnsureSet() {
  if (ONE.setId) return ONE.setId;
  const session = await onePost('/api/capture/set', {});
  ONE.setId = session.set_id;
  ONE.caps = { total: session.caps.soft_cap_total, per: session.caps.soft_cap_per_view };
  $('oneCapTotal').textContent = oneFarsi(ONE.caps.total);
  $('oneCapView').textContent = oneFarsi(ONE.caps.per);
  return ONE.setId;
}

function oneRenderList() {
  $('oneListEmpty').hidden = ONE.photos.length > 0;
  $('oneAnalyze').disabled = ONE.photos.length === 0;
  $('oneList').innerHTML = ONE.photos.map((photo, index) => {
    const options = ['', 'front', 'side', 'back'].map((view) =>
      '<option value="' + view + '"' + ((photo.capture.view || '') === view ? ' selected' : '') + '>' +
      (view ? ONE_VIEW_FA[view] : 'خودکار') + '</option>'
    ).join('');
    return '<div class="one-photo" data-id="' + esc(photo.capture.capture_id) + '">' +
      '<img alt="" src="' + photo.dataUrl + '">' +
      '<div class="meta"><strong>عکس ' + oneFarsi(index + 1) + '</strong>' +
      '<span class="hint">' + esc(photo.capture.file_name || '') + ' · ' +
      esc(ONE_STATE_FA[photo.capture.state] || photo.capture.state) +
      (photo.capture.duplicate_of ? ' (تکراری)' : '') + '</span></div>' +
      '<select class="one-view" data-pick="' + esc(photo.capture.capture_id) + '">' + options + '</select>' +
      '<button data-drop="' + esc(photo.capture.capture_id) + '">حذف</button></div>';
  }).join('');
  $('oneList').querySelectorAll('[data-pick]').forEach((select) => {
    select.addEventListener('change', () => oneSetView(select.dataset.pick, select.value));
  });
  $('oneList').querySelectorAll('[data-drop]').forEach((button) => {
    button.addEventListener('click', () => oneRemove(button.dataset.drop));
  });
}

async function oneAddFile(file) {
  if (!file) return;
  const dataUrl = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error('این فایل خوانده نشد.'));
    reader.readAsDataURL(file);
  });
  try {
    await oneEnsureSet();
    const data = await onePost('/api/capture/add', { set_id: ONE.setId, image_base64: dataUrl });
    ONE.photos.push({ dataUrl, capture: { ...data.capture, file_name: file.name } });
    oneStatus(data.warnings_fa && data.warnings_fa.length ? data.warnings_fa[0] : 'عکس اضافه شد.', false);
  } catch (error) {
    oneStatus(error.message, false);
  }
  oneRenderList();
}

async function oneSetView(captureId, view) {
  if (!ONE.setId) return;
  try {
    const data = await onePost('/api/capture/view', { set_id: ONE.setId, capture_id: captureId, view: view });
    const photo = ONE.photos.find((item) => item.capture.capture_id === captureId);
    if (photo) photo.capture = { ...photo.capture, ...data.capture };
    oneStatus('نما دستی ثبت شد؛ این عکس در تحلیل بعدی دوباره بررسی می‌شود.', false);
  } catch (error) {
    oneStatus(error.message, false);
  }
}

async function oneRemove(captureId) {
  if (!ONE.setId) return;
  try {
    await onePost('/api/capture/remove', { set_id: ONE.setId, capture_id: captureId });
    ONE.photos = ONE.photos.filter((item) => item.capture.capture_id !== captureId);
    oneStatus('عکس حذف شد.', false);
  } catch (error) {
    oneStatus(error.message, false);
  }
  oneRenderList();
}

async function oneAnalyze() {
  if (!ONE.photos.length) return;
  $('oneAnalyze').disabled = true;
  oneStatus('تحلیل عکس‌ها…', true);
  oneShow(2);
  $('oneResults').innerHTML = '<div class="empty">در حال تحلیل هر عکس…</div>';
  try {
    const data = await onePost('/api/capture/analyze', { set_id: ONE.setId });
    ONE.summary = data.summary;
    oneRenderSummary();
    oneStatus('تحلیل تمام شد.', false);
  } catch (error) {
    $('oneResults').innerHTML = '<div class="empty">' + esc(error.message) + '</div>';
    oneStatus(error.message, false);
  }
  $('oneAnalyze').disabled = false;
}

function oneRenderSummary() {
  const summary = ONE.summary || { captures: [], views_ready: [], views_missing: [] };
  const rows = summary.captures.map((row) => {
    const badgeClass = row.state === 'accepted' ? 'b-good' : (row.state === 'duplicate' ? '' : 'b-warn');
    const messages = (row.messages_fa || []).map((text) => '<div class="hint">' + esc(text) + '</div>').join('');
    return '<div class="one-row"><span>' + esc(ONE_VIEW_FA[row.view] || row.view) + '</span><div>' +
      '<span class="badge ' + badgeClass + '">' + esc(ONE_STATE_FA[row.state] || row.state) + '</span>' +
      (row.is_representative ? ' <span class="badge b-good">نماینده</span>' : '') +
      (row.quality_status ? ' <span class="hint">کیفیت: ' + esc(row.quality_status) + '</span>' : '') + messages +
      '</div><span class="hint">' + esc(row.capture_id) + '</span></div>';
  }).join('');
  const perView = summary.counts && summary.counts.per_view ? summary.counts.per_view : {};
  const tally = Object.keys(perView).map((view) => ONE_VIEW_FA[view] + ': ' + oneFarsi(perView[view])).join(' · ');
  $('oneResults').innerHTML = (rows || '<div class="empty">هیچ عکسی تحلیل نشد.</div>') +
    '<div class="hint" style="margin-top:10px">' + (tally || '') + '</div>';
  const missing = (summary.views_missing || []).map((view) => ONE_VIEW_FA[view] || view).join('، ');
  $('oneMissing').textContent = missing
    ? 'نماهای بی‌عکس: ' + missing + ' — می‌توانی عکس بیشتری اضافه کنی یا با همین عکس‌ها ادامه بدهی.'
    : 'برای هر سه نما عکس پذیرفته‌شده هست.';
  $('oneToDossier').disabled = !(summary.counts && summary.counts.accepted > 0);
  ONE.photos.forEach((photo) => {
    const row = summary.captures.find((item) => item.capture_id === photo.capture.capture_id);
    if (row) photo.capture = { ...photo.capture, ...row };
  });
}

function oneChecks(containerId, items, name) {
  $(containerId).innerHTML = items.map(([value, label]) =>
    '<label><input type="checkbox" name="' + name + '" value="' + value + '"> ' + label + '</label>'
  ).join('');
}

function oneChecked(name) {
  return Array.from(document.querySelectorAll('input[name="' + name + '"]:checked')).map((input) => input.value);
}


function oneDossierContext() {
  // Every field here is optional: an empty answer is an absent key, so the engine
  // behaves exactly as it did before these questions existed.
  const context = {
    lab_reported: oneChecked('oneReported'),
    priority_muscles: oneChecked('onePriorityPick'),
    pain_areas: oneChecked('onePainPick')
  };
  if (ONE_LOADS.length) {
    context.loads = ONE_LOADS.map((item) => ({
      pattern: item.pattern,
      weight_kg: item.weight_kg,
      reps: item.reps
    }));
  }
  const days = oneChosenDays();
  if (days.length) context.training_days = days;
  if ($('oneSleep').value) context.readiness = { sleep: $('oneSleep').value };
  if ($('oneStress').value) {
    context.readiness = { ...(context.readiness || {}), stress: $('oneStress').value };
  }
  if (ONE_PENDING_ADJUSTMENT) {
    // Only the verdict travels: the three answers that produced it stay in the
    // previous cycle's record, not in this dossier.
    context.cycle_adjustment = { verdict: ONE_PENDING_ADJUSTMENT };
  }
  return context;
}

async function oneBuildDossier() {
  const mismatch = oneDaysMismatch();
  if (mismatch) {
    $('oneBuildStatus').textContent = mismatch;
    return;
  }
  $('oneBuildStatus').textContent = 'در حال ساخت پرونده…';
  $('oneBuild').disabled = true;
  const height = $('oneHeight').value ? Number($('oneHeight').value) : null;
  const weight = $('oneWeight').value ? Number($('oneWeight').value) : null;
  try {
    const data = await onePost('/api/dossier', {
      set_id: ONE.setId,
      person: {
        person_key: $('onePersonKey').value.trim() || 'p_01',
        name: $('oneName').value.trim(),
        age_band: $('oneAgeBand').value,
        height_cm: height,
        weight_kg: weight
      },
      goals: {
        goal: $('oneGoal').value,
        experience: $('oneExperience').value,
        days_per_week: Number($('oneDays').value),
        session_minutes: Number($('oneMinutes').value),
        equipment: $('oneEquipment').value,
        include_posture_emphasis: true
      },
      safety: { red_flags: oneChecked('oneRedFlag') },
      context: oneDossierContext()
    });
    ONE.dossier = data;
    oneRenderDossier();
    $('oneBuildStatus').textContent = 'پرونده ساخته و ذخیره شد.';
    $('oneProgram').disabled = false;
  } catch (error) {
    $('oneBuildStatus').textContent = error.message;
  }
  $('oneBuild').disabled = false;
}

function oneRenderDossier() {
  const data = ONE.dossier || {};
  const metrics = (data.metrics || []).map((row) => {
    const value = row.status === 'valid' && row.value !== null && row.value !== undefined
      ? oneFarsi(Number(row.value).toFixed(1)) + ' ' + (ONE_UNIT_FA[row.unit] || row.unit || '')
      : 'ارزیابی نشد';
    return '<div class="one-row"><span>' + esc(row.id || row.measurement_id || '') + '</span><div>' + esc(row.name_fa || '') +
      (row.status === 'valid' ? '' : '<div class="hint">' + esc(row.reason_fa || 'داده‌ای برای این شاخص نبود.') + '</div>') +
      '</div><span>' + value + '</span></div>';
  }).join('');
  const dispersion = (data.dispersion_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('');
  const notes = (data.notes_fa || []).map((line) => '<div class="hint">' + esc(line) + '</div>').join('');
  const referral = (data.referral_fa || []).map((line) => '<div class="hint" style="color:#f8d17a">' + esc(line) + '</div>').join('');
  $('oneDossier').innerHTML = '<h2 style="font-size:16px">شاخص‌های پرونده</h2>' +
    (metrics || '<div class="empty">شاخص پاسچری ثبت نشد؛ برنامهٔ عمومی ساخته می‌شود.</div>') +
    dispersion + notes + referral +
    '<div class="hint">شناسهٔ پرونده: <code>' + esc(data.dossier_id || '') + '</code> · اثر انگشت محتوا: <code>' +
    esc((data.content_sha256 || '').slice(0, 16)) + '…</code></div>';
}

async function oneLoadSaved() {
  $('oneSavedStatus').textContent = 'در حال خواندن…';
  try {
    const response = await fetch('/api/dossier?limit=12');
    const data = await response.json();
    if (!response.ok) throw new Error(data.message_fa || 'فهرست خوانده نشد.');
    oneRenderSaved(data);
    $('oneSavedStatus').textContent = data.total
      ? oneFarsi(data.total) + ' پرونده در حافظه'
      : 'هنوز پرونده‌ای ذخیره نشده است.';
  } catch (error) {
    $('oneSavedStatus').textContent = error.message;
  }
}

function oneWhen(value) {
  const text = String(value || '');
  if (!text) return '';
  const date = new Date(text);
  if (Number.isNaN(date.getTime())) return text;
  return oneFarsi(date.toLocaleDateString('fa-IR')) + ' ' + oneFarsi(date.toLocaleTimeString('fa-IR', { hour: '2-digit', minute: '2-digit' }));
}

function oneRenderSaved(data) {
  const rows = (data.dossiers || []).map((row) =>
    '<div class="one-photo" data-saved="' + esc(row.dossier_id) + '">' +
      '<div class="meta"><strong>' + oneWhen(row.updated_at) + '</strong>' +
      '<span class="hint">' + esc(row.dossier_id) + ' · ' + oneFarsi(row.captures) + ' عکس · ' +
      oneFarsi(row.programs) + ' برنامه</span></div>' +
      '<button data-open="' + esc(row.dossier_id) + '">باز کردن</button>' +
      '<button data-program="' + esc(row.dossier_id) + '">برنامه</button>' +
      '<button data-remove="' + esc(row.dossier_id) + '">حذف</button></div>'
  ).join('');
  $('oneSaved').innerHTML = rows || '<div class="hint">هنوز پرونده‌ای ذخیره نشده است.</div>';
  $('oneSaved').dataset.loaded = '1';
  $('oneSaved').querySelectorAll('[data-open]').forEach((button) => {
    button.addEventListener('click', () => oneOpenSaved(button.dataset.open));
  });
  $('oneSaved').querySelectorAll('[data-program]').forEach((button) => {
    button.addEventListener('click', () => oneOpenSaved(button.dataset.program, true));
  });
  $('oneSaved').querySelectorAll('[data-remove]').forEach((button) => {
    button.addEventListener('click', () => oneDeleteSaved(button.dataset.remove));
  });
}

function onePersonGoals(person) {
  const goals = (person.profile && person.profile.goals) || [];
  return goals.map((row) => row.goal);
}
