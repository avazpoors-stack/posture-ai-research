const state = { file: null, dataUrl: null, view: 'photo', result: null, backends: {}, revision: 0 };
const $ = (id) => document.getElementById(id);

function setState(text, spinning) {
  $('state').textContent = (spinning ? '⏳ ' : '') + text;
}

function renderStage() {
  if (!state.dataUrl) return;
  const view = state.view;
  const result = state.result || {};
  if (view === 'silhouette') {
    if (result.silhouette_png) {
      $('preview').innerHTML = '<img src="' + result.silhouette_png + '" alt="سیلوئت بدن: سیاه روی سفید">' +
        '<div class="hint">بدن سیاه، زمینه سفید؛ نسبت ابعاد و جهت تصویر حفظ شده است.</div>';
    } else {
      $('preview').innerHTML = '<div class="empty">سیلوئت برای این عکس تولید نشد.</div>';
    }
    return;
  }
  const composite = document.createElement('div');
  composite.className = 'composite';
  const img = document.createElement('img');
  img.src = state.dataUrl;
  img.alt = 'عکس تحلیل‌شده';
  composite.appendChild(img);
  if (view === 'photo' && result.overlay_svg) {
    const skel = document.createElement('div');
    skel.className = 'skel';
    skel.innerHTML = result.overlay_svg;
    composite.appendChild(skel);
  }
  $('preview').innerHTML = '';
  $('preview').appendChild(composite);
}

document.querySelectorAll('.tab').forEach((button) => {
  button.addEventListener('click', () => {
    document.querySelectorAll('.tab').forEach((other) => other.classList.remove('active'));
    button.classList.add('active');
    state.view = button.dataset.view;
    renderStage();
  });
});

$('drop').addEventListener('click', (e) => { if (e.target !== $('file')) $('file').click(); });
$('drop').addEventListener('dragover', (e) => { e.preventDefault(); $('drop').classList.add('hot'); });
$('drop').addEventListener('dragleave', () => $('drop').classList.remove('hot'));
$('drop').addEventListener('drop', (e) => {
  e.preventDefault();
  $('drop').classList.remove('hot');
  if (e.dataTransfer.files && e.dataTransfer.files[0]) readFile(e.dataTransfer.files[0]);
});
$('file').addEventListener('change', (e) => { if (e.target.files[0]) readFile(e.target.files[0]); });

function readFile(file) {
  const revision = ++state.revision;
  state.file = file;
  state.dataUrl = null;
  state.result = null;
  state.view = 'photo';
  $('run').disabled = true;
  $('saveArtifacts').disabled = true;
  $('artifactResult').textContent = '';
  $('preview').innerHTML = '';
  $('tabs').hidden = true;
  $('result').innerHTML = '<h2>۲. گزارش</h2><div class="empty">هنوز عکسی تحلیل نشده است.</div>';
  if (file.size > 32 * 1024 * 1024) { setState('حجم عکس بیش از ۳۲ مگابایت است.'); return; }
  const reader = new FileReader();
  reader.onload = () => {
    if (revision !== state.revision) return;
    state.dataUrl = reader.result;
    $('preview').innerHTML = '<img src="' + state.dataUrl + '" alt="پیش‌نمایش عکس">';
    $('run').disabled = false;
    setState('آمادهٔ تحلیل: ' + file.name);
  };
  reader.onerror = () => { if (revision === state.revision) setState('خواندن عکس انجام نشد.'); };
  reader.readAsDataURL(file);
}

$('run').addEventListener('click', async () => {
  if (!state.dataUrl) return;
  const revision = state.revision;
  state.result = null;
  $('tabs').hidden = true;
  $('result').innerHTML = '<h2>۲. گزارش</h2><div class="empty">در حال تحلیل…</div>';
  $('run').disabled = true;
  $('saveArtifacts').disabled = true;
  setState('در حال تحلیل…', true);
  try {
    const response = await fetch('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_base64: state.dataUrl,
        use_vision: $('useVision').checked,
        vision_backend: $('visionBackend').value || null,
        segmentation_backend: $('backend').value || null
      })
    });
    const data = await response.json();
    if (revision !== state.revision) return;
    if (!response.ok) { setState(data.message_fa || data.error || 'خطا در تحلیل'); return; }
    render(data);
    loadHistory();
    setState('تحلیل تمام شد.');
  } catch (err) {
    if (revision === state.revision) setState('ارتباط با سرور برقرار نشد.');
  } finally {
    if (revision === state.revision) $('run').disabled = false;
  }
});

function badge(text, kind) { return '<span class="badge b-' + kind + '">' + text + '</span>'; }
function qualityKind(status) {
  if (status === 'q0_unusable') return 'bad';
  if (status === 'q1_retake_required') return 'warn';
  return 'good';
}
function esc(text) {
  return String(text == null ? '' : text).replace(/[&<>"]/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
}

function render(data) {
  const r = data.report;
  const q = r.quality;
  let html = '';
  html += '<div class="stack">';
  html += badge(r.status_label_fa, r.status.indexOf('not_assessable') >= 0 ? 'bad' : (r.status.indexOf('retake') >= 0 ? 'warn' : 'good'));
  if (r.stage_quality && r.stage_quality.length) {
    html += '<div class="stages">';
    for (const s of r.stage_quality) {
      const kind = s.status === 'ok' ? 'good' : (s.status === 'degraded' ? 'warn' : 'bad');
      const confidence = s.confidence_label_fa ? ('اطمینان: ' + s.confidence_label_fa) : '—';
      const score = (s.score == null) ? '' : (' · امتیاز ' + s.score);
      html += '<div class="stage"><b>' + esc(s.label_fa) + '</b>' +
              badge(s.status_label_fa, kind) + '<div class="c">' + esc(confidence + score) + '</div></div>';
    }
    html += '</div>';
  }
  html += '<div><b>کیفیت تصویر:</b> ' + badge(q.label_fa, qualityKind(q.status)) + '</div>';
  html += '<div class="hint">وضوح: <span class="n">' + esc(q.sharpness) + '</span>' +
          ' · روشنایی: <span class="n">' + esc(q.brightness) + '</span>' +
          ' · تضاد: <span class="n">' + esc(q.contrast) + '</span>' +
          ' · <span class="n">' + esc(q.width) + '×' + esc(q.height) + '</span>' +
          ' · نما: ' + esc(q.view_label_fa || 'قابل تعیین نیست') + '</div>';
  if (r.silhouette) {
    const backendInfo = state.backends[r.silhouette.backend] || {};
    html += '<div class="hint">روش جداسازی این اجرا: <b>' +
            esc(backendInfo.label_fa || r.silhouette.backend_label_fa || 'روش نامشخص') + '</b>' +
            ' · وضعیت: ' + esc(r.silhouette.status_label_fa || 'نامشخص') + '</div>';
  }
  if (q.reasons.length) {
    html += '<div class="hint">دلایل کیفیت: ' + q.reasons.map((x) => esc(x.label_fa)).join(' · ') + '</div>';
  }

  html += '<div style="margin-top:6px">';
  html += '<table><thead><tr><th>شاخص</th><th>مقدار</th><th>وضعیت</th></tr></thead><tbody>';
  for (const m of r.measurements) {
    const unit = m.unit_label_fa || m.unit;
    const value = (m.status === 'valid')
      ? ('<span class="n">' + esc(m.value) + '</span> ' + esc(unit))
      : '—';
    html += '<tr><td>' + esc(m.name_fa) + '<div class="muted" style="font-size:12px">' +
            esc(m.registry_label_fa || 'شاخص نمایشی') + '</div></td><td>' + value + '</td><td>' +
            (m.status === 'valid' ? badge('محاسبه شد — پراکسی غیرتشخیصی', 'good') : badge('ارزیابی نشد', 'warn')) + '</td></tr>';
  }
  html += '</tbody></table></div>';

  html += '<h3 style="font-size:15px;margin:14px 0 4px">مشاهدات</h3><ul>';
  for (const o of r.observations) {
    html += '<li><span class="muted">[' + esc(o.source_label_fa || 'منبع نامشخص') + ']</span> ' + esc(o.text) + '</li>';
  }
  html += '</ul>';

  if (r.vision && r.vision.status !== 'ok') {
    html += '<div class="hint">مدل بینایی: ' + esc(r.vision.status_label_fa || 'در دسترس نیست') +
            ' — شاخص‌های هندسی مستقل از آن اجرا شدند.</div>';
  }
  if (r.vision && r.vision.image_description) {
    html += '<div class="hint">توصیف مدل: ' + esc(r.vision.image_description) + '</div>';
  }
  if (r.vision && r.vision.rejected_claims && r.vision.rejected_claims.length) {
    html += '<div class="hint">موارد ردشده از مدل: ' + r.vision.rejected_claims.map(esc).join(' · ') + '</div>';
  }

  html += '<h3 style="font-size:15px;margin:14px 0 4px">موارد غیرقابل ارزیابی</h3><ul>';
  for (const item of r.not_assessable) html += '<li>' + esc(item) + '</li>';
  html += '</ul>';

  html += '<h3 style="font-size:15px;margin:14px 0 4px">محدودیت‌ها</h3><ul>';
  for (const item of r.limitations) html += '<li>' + esc(item) + '</li>';
  html += '</ul>';

  html += '<details><summary>ردیابی فنی و خروجی خام</summary><ul>';
  for (const [k, v] of Object.entries(r.provenance)) html += '<li><code>' + esc(k) + '</code>: ' + esc(v) + '</li>';
  html += '</ul></details>';

  html += '<div class="row">' +
          '<button id="dlJson">دانلود JSON</button>' +
          '<button id="dlMd">دانلود Markdown</button>' +
          '<button id="dlHtml">دانلود HTML</button>' +
          '<button id="printPdf">چاپ / ذخیره PDF</button>' +
          '<button id="dlLandmarks">دانلود نقاط بدن</button></div>';
  if (data.run_id) { html += '<div class="hint">این تحلیل در دیتابیس محلی ثبت شد: <code>' + esc(data.run_id) + '</code></div>'; }
  html += '<div class="notice">' + esc(r.disclaimer_fa) + '</div>';
  html += '</div>';

  $('result').innerHTML = '<h2>۲. گزارش</h2>' + html;

  // The photo and the silhouette stay local: views are drawn from data already in
  // the browser plus the mask returned by the server for this single response.
  state.result = data;
  $('tabs').hidden = false;
  renderStage();

  const download = (name, text, type) => {
    const blob = new Blob([text], { type: type });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = name;
    a.click();
    URL.revokeObjectURL(a.href);
  };
  $('saveArtifacts').disabled = false;
  $('saveArtifacts').onclick = async () => {
    $('saveArtifacts').disabled = true;
    $('artifactResult').textContent = 'در حال نوشتن فایل‌ها…';
    try {
      const response = await fetch('/api/artifacts', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ image_base64: state.dataUrl, segmentation_backend: data.segmentation_backend || null })
      });
      const saved = await response.json();
      if (state.result !== data) return;
      if (!response.ok) { $('artifactResult').textContent = saved.message_fa || 'ذخیره انجام نشد.'; return; }
      $('artifactResult').innerHTML = 'ذخیره شد در <code>' + esc(saved.folder) + '</code><br>روش: ' +
        esc(saved.segmentation_backend || '—') + ' · فایل‌ها: ' + saved.files.map(esc).join('، ');
    } catch (err) {
      if (state.result === data) $('artifactResult').textContent = 'ارتباط با سرور برقرار نشد.';
    } finally {
      if (state.result === data) $('saveArtifacts').disabled = false;
    }
  };

  $('dlJson').onclick = () => download('posture-lab-report.json', JSON.stringify(r, null, 2), 'application/json');
  $('dlMd').onclick = () => download('posture-lab-report.md', data.markdown, 'text/markdown');
  $('dlLandmarks').onclick = () => download('posture-lab-landmarks.json',
    JSON.stringify(data.landmarks || { note: 'no landmarks' }, null, 2), 'application/json');
  $('dlHtml').onclick = () => download('posture-lab-report.html', data.html, 'text/html');
  $('printPdf').onclick = () => {
    // PDF is produced by the browser print engine, which shapes Persian correctly.
    // Images are injected client-side so the server-side HTML stays text-only.
    const visuals =
      '<h2>تصاویر تحلیل</h2>' +
      '<div style="display:flex;gap:12px;flex-wrap:wrap;align-items:flex-start">' +
      '<figure style="margin:0"><img src="' + state.dataUrl + '" alt="عکس انتخاب‌شده" style="max-width:200px;border-radius:8px">' +
      '<figcaption class="muted">عکس انتخاب‌شده (گزارش شامل تصویر شخص است)</figcaption></figure>' +
      (data.silhouette_png ? '<figure style="margin:0"><img src="' + data.silhouette_png + '" alt="سیلوئت" style="max-width:180px;border:1px solid #d1d5db">' +
        '<figcaption class="muted">سیلوئت: سیاه روی سفید</figcaption></figure>' : '') +
      (data.overlay_svg ? '<figure style="margin:0"><div style="width:180px">' + data.overlay_svg + '</div>' +
        '<figcaption class="muted">اسکلت نقاط بدن</figcaption></figure>' : '') +
      '</div>';
    const frame = document.createElement('iframe');
    frame.style.position = 'fixed';
    frame.style.width = '0';
    frame.style.height = '0';
    frame.style.border = '0';
    frame.srcdoc = data.html.replace('</body>', visuals + '</body>');
    frame.onload = async () => {
      try {
        const doc = frame.contentDocument;
        await Promise.all(Array.from(doc.images, (img) => img.decode().catch(() => {})));
        if (doc.fonts && doc.fonts.ready) await doc.fonts.ready;
        frame.contentWindow.addEventListener('afterprint', () => frame.remove(), { once: true });
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) { frame.remove(); setState('چاپ گزارش انجام نشد؛ تنظیمات چاپ مرورگر را بررسی کنید.'); }
    };
    document.body.appendChild(frame);
  };
}

function loadBackends() {
  fetch('/api/segmentation_backends').then((r) => r.json()).then((data) => {
    state.backends = data.backends || {};
    const select = $('backend');
    for (const [name, info] of Object.entries(state.backends)) {
      const option = document.createElement('option');
      option.value = name;
      option.textContent = info.label_fa + (info.requires_landmarks === 'yes' ? ' (نیازمند نقاط بدن)' : '');
      select.appendChild(option);
    }
  }).catch(() => {});
}
loadBackends();

function loadHistory() {
  fetch('/api/history?limit=8').then((r) => r.json()).then((h) => {
    if (!h.enabled) return;
    $('historyCard').hidden = false;
    if (!h.runs.length) { $('history').textContent = h.error ? ('خطا در خواندن تاریخچه: ' + h.error) : 'هنوز اجرایی ثبت نشده است.'; return; }
    let table = '<table><thead><tr><th>زمان</th><th>وضعیت</th><th>کیفیت</th><th>نقاط بدن</th><th>مدل</th><th>شناسه</th></tr></thead><tbody>';
    for (const run of h.runs) {
      table += '<tr><td>' + esc(run.created_at) + '</td><td>' + esc(run.status) + '</td><td>' + esc(run.quality) + '</td><td>' +
               esc(run.pose_backend || '—') + '</td><td>' + esc(run.vision_model || '—') + '</td><td><code>' + esc(run.run_id) + '</code></td></tr>';
    }
    $('history').innerHTML = table + '</tbody></table>';
  }).catch(() => {});
}
loadHistory();

const VISION_REASON_FA = {
  ollama_unreachable: 'سرویس Ollama پاسخ نمی‌دهد.',
  ollama_has_no_models: 'هیچ مدلی در Ollama نصب نشده است.',
  model_not_pulled: 'مدل خواسته‌شده در Ollama دریافت نشده است.',
  model_dir_not_configured: 'پوشهٔ مدل محلی تنظیم نشده است.',
  model_dir_missing: 'پوشهٔ مدل محلی پیدا نشد.',
  manifest_missing: 'فایل شناسنامهٔ مدل در پوشه نیست (tools/prepare_qwen_local.py را اجرا کنید).',
  manifest_unreadable: 'فایل شناسنامهٔ مدل خوانده نشد.',
  manifest_has_no_files: 'شناسنامهٔ مدل هیچ فایلی فهرست نکرده است.',
  file_missing: 'یکی از فایل‌های مدل در پوشه نیست.',
  file_hash_mismatch: 'فایل مدل با نسخهٔ ثبت‌شده نمی‌خواند.',
  llama_server_unreachable: 'سرور محلی llama.cpp پاسخ نمی‌دهد.',
  transformers_missing: 'کتابخانهٔ transformers روی این دستگاه نصب نیست.',
  capture_unusable: 'کیفیت عکس برای مدل بینایی کافی نبود.',
  retake_required_before_vision: 'پیش از توصیف تصویری باید عکس تکرار شود.'
};

function visionReasonFa(reason) {
  if (!reason) return '—';
  const key = String(reason).split(':')[0];
  return VISION_REASON_FA[key] || 'دلیل فنی در بخش پشتیبانی ثبت شد.';
}

let VISION_BACKENDS = [];

function updateVisionHint() {
  const on = $('useVision').checked;
  $('visionBackend').disabled = !on;
  if (!on) {
    $('visionStatus').textContent = 'فقط MediaPipe اجرا می‌شود؛ هیچ مدل بینایی صدا زده نمی‌شود.';
    return;
  }
  const chosen = $('visionBackend').value;
  if (!chosen || chosen === 'auto') {
    const anywhere = VISION_BACKENDS.some((b) => b.name === 'auto' ? b.available : b.available);
    $('visionStatus').textContent = anywhere
      ? 'حالت خودکار: مدل بینایی محلی پیدا شد و بدون تیک‌زدن اضافه، خودکار صدا زده می‌شود.'
      : 'حالت خودکار: هیچ مدل بینایی محلی پیدا نشد؛ تحلیل هندسی اجرا می‌شود و گزارش دلیل را می‌گوید.';
    return;
  }
  const item = VISION_BACKENDS.filter((b) => b.name === chosen)[0];
  if (!item) {
    $('visionStatus').textContent = '';
    return;
  }
  $('visionStatus').textContent = item.available
    ? item.label_fa + ' آماده است؛ مدل: ' + (item.model || '—')
    : item.label_fa + ' در دسترس نیست: ' + (item.reason_fa || 'دلیل نامشخص') +
      ' تحلیل با MediaPipe و بدون توصیف تصویری اجرا می‌شود.';
}

function loadVisionBackends() {
  fetch('/api/vision_backends').then((r) => r.json()).then((data) => {
    VISION_BACKENDS = data.backends || [];
    const select = $('visionBackend');
    select.innerHTML = '<option value="">پیش‌فرض دستگاه</option>' + VISION_BACKENDS.map((b) =>
      '<option value="' + b.name + '">' + esc(b.label_fa) + (b.available ? ' ✅' : ' ⛔') + '</option>').join('');
    if (data.default && VISION_BACKENDS.some((b) => b.name === data.default)) select.value = data.default;
    updateVisionHint();
    updateMvVisionHint();
  }).catch(() => {
    $('visionStatus').textContent = 'وضعیت مدل بینایی خوانده نشد؛ تحلیل بدون توصیف تصویری اجرا می‌شود.';
  });
}

$('useVision').addEventListener('change', updateVisionHint);
$('visionBackend').addEventListener('change', updateVisionHint);
loadVisionBackends();
function updateMvVisionHint() {
  const box = $('mvVisionHint');
  if (!box) return;
  if (!VISION_BACKENDS.length) {
    box.textContent = 'وضعیت مدل بینایی خوانده نشد؛ اگر تیک بزنید و مدلی نباشد، گزارش صریح می‌گوید بینایی اجرا نشد.';
    return;
  }
  const anywhere = VISION_BACKENDS.some((item) => item.available);
  box.textContent = anywhere
    ? 'مدل بینایی محلی به‌صورت خودکار صدا زده می‌شود؛ توصیف کیفی به نتیجهٔ هندسی اضافه می‌شود و هیچ عددی از آن گرفته نمی‌شود.'
    : 'هیچ مدل بینایی محلی در دسترس نیست؛ این نما با هندسه ارزیابی می‌شود و گزارش می‌گوید توصیف تصویری اجرا نشد. اگر Ollama نصب و یک مدل بینایی دریافت شود، دوباره خودکار فعال می‌شود.';
}

fetch('/api/health').then((r) => r.json()).then((h) => {
  const rows = [
    ['موتور نقاط بدن', (h.pose_label_fa || '—') + (h.pose_available ? ' ✅' : ' ⛔')],
    ['دلیل نبود موتور', h.pose_reason_fa || '—'],
    ['مدل بینایی', h.vision_model + (h.vision_available ? ' ✅' : ' ⛔')],
    ['دلیل نبود مدل', visionReasonFa(h.vision_reason)],
    ['مسیر اجرای مدل بینایی', h.vision_backend === 'llama_server' ? 'سرور محلی llama.cpp'
      : (h.vision_backend === 'transformers' ? 'درون‌برنامه‌ای (transformers)' : 'Ollama')],
    ['پروانهٔ مدل محلی', (h.vision_local && h.vision_local.licence) || '—'],
    ['نسخه', h.version]
  ];
  $('health').innerHTML = '<table><tbody>' + rows.map(([k, v]) =>
    '<tr><th>' + esc(k) + '</th><td>' + esc(v) + '</td></tr>').join('') + '</tbody></table>' +
    (h.pose_available ? '' : '<details class="tech"><summary>راهنمای فنی فعال‌سازی موتور</summary>' +
      '<div class="hint">' + esc(techHint) + '</div></details>');
  const techHint = 'برای فعال‌سازی موتور نقاط بدن: pip install "mediapipe==0.10.15" ' +
    'یا مسیر فایل مدل .task را در POSTURE_AI_POSE_MODEL بگذار.';
  if (!h.pose_available) {
    document.getElementById('notice').textContent =
      'این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است. موتور نقاط بدن در این محیط فعال نیست: ' +
      (h.pose_reason_fa || 'دلیل آن ثبت نشده است.') +
      ' تا فعال‌شدن آن، هیچ شاخص هندسی ساخته نمی‌شود. راهنمای فنی در جدول وضعیت موتورها آمده است.';
  } else if (!h.vision_available) {
    document.getElementById('notice').textContent =
      'این ابزار پزشکی نیست؛ نمونهٔ پژوهشی است. مدل بینایی محلی در دسترس نیست (' + visionReasonFa(h.vision_reason) + '); تحلیل هندسی به‌تنهایی اجرا می‌شود.';
  }
}).catch(() => { $('health').textContent = 'وضعیت موتورها قابل خواندن نیست.'; });
/* ---------------- ارزیابی سه‌نمایی: شش صفحه ---------------- */
const MV_ORDER = ['front', 'side', 'back'];
const MV_LABEL = { front: 'نمای روبه‌رو', side: 'نمای جانبی', back: 'نمای پشت' };
const MV_GUIDE = {
  front: [
    'کل بدن از سر تا پا داخل کادر باشد؛ فاصلهٔ کافی بالای سر و زیر پاها بماند.',
    'دوربین هم‌سطح سینه یا کمر، در فاصلهٔ حدود دو تا سه متر و کاملاً روبه‌رو.',
    'ایستادن طبیعی؛ پاها به عرض لگن، بازوها آزاد و کمی دور از تنه.',
    'نگاه مستقیم به دوربین؛ شانه‌ها را نچرخانید و خم نکنید.',
    'پس‌زمینهٔ ساده و نور یکنواخت؛ بدون فیلتر، بدون برش و بدون لرزش دوربین.',
    'لباس معمولی کافی است؛ کفش پاشنه‌بلند نپوشید و موها روی گردن نیفتد.'
  ],
  side: [
    'بدن را نود درجه بچرخانید تا نیم‌رخ کامل دیده شود؛ سر همچنان رو به جلو.',
    'کل بدن از سر تا پا در کادر باشد و پاها روی زمین مشخص باشند.',
    'بازوها آزاد و کنار تنه، بدون اینکه جلوی تنه را بپوشانند.',
    'دوربین هم‌سطح کمر و عمود بر بدن؛ بدون کج‌شدن به بالا یا پایین.',
    'پس‌زمینهٔ ساده و نور یکنواخت؛ لباس گشاد جلوی خط بدن را نپوشاند.',
    'همان جایی بایستید که برای نمای روبه‌رو ایستادید.'
  ],
  back: [
    'پشت به دوربین بایستید؛ سر رو به جلو و نگاه افقی.',
    'کل بدن از سر تا پا در کادر باشد؛ پاشنه‌ها دیده شوند.',
    'بازوها آزاد و کمی دور از تنه تا خط کمر و شانه‌ها دیده شود.',
    'موها را کنار بزنید تا گردن و بالای پشت دیده شود.',
    'پس‌زمینهٔ ساده و نور یکنواخت؛ بدون فیلتر و بدون برش.',
    'پاها را جابه‌جا نکنید؛ همان حالت نمای روبه‌رو را حفظ کنید.'
  ]
};
