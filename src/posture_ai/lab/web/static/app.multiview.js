const mv = {
  sessionId: null, step: 1, index: 0,
  views: {}, previews: {}, report: null, html: '', busy: false
};

function mvFarsiDigits(value) {
  return String(value).replace(/[0-9]/g, (d) => '۰۱۲۳۴۵۶۷۸۹'[Number(d)]);
}

function mvNotice(text) {
  $('mvSessionHint').textContent = text;
}

function mvStatus(text, spinning) {
  $('mvStatus').textContent = (spinning ? '⏳ ' : '') + text;
}

function mvRenderGuides() {
  $('mvGuides').innerHTML = MV_ORDER.map((view) => {
    const items = MV_GUIDE[view].map((line) => '<li>' + esc(line) + '</li>').join('');
    return '<div class="guide"><h3>' + esc(MV_LABEL[view]) + '</h3><ul>' + items + '</ul></div>';
  }).join('');
}

function mvShow(step) {
  mv.step = step;
  document.querySelectorAll('#multiPane > section[data-step]').forEach((section) => {
    const own = Number(section.dataset.step);
    const visible = own === step || (own === 2 && step >= 2 && step <= 4);
    section.hidden = !visible;
  });
  document.querySelectorAll('#mvStepper li').forEach((item) => {
    const own = Number(item.dataset.step);
    item.classList.toggle('active', own === step);
    item.classList.toggle('done', own < step);
  });
  if (typeof window !== 'undefined' && typeof window.scrollTo === 'function') {
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
}

function mvStageChip(stage) {
  const tone = stage.status === 'ok' ? 'good'
    : (stage.status === 'blocked' ? 'bad' : 'warn');
  return '<span class="chip ' + tone + '">' + esc(stage.label_fa) + ': ' + esc(stage.status_fa) + '</span>';
}

function mvLandmarkChip(item) {
  const tone = item.state === 'observed' ? 'good' : (item.state === 'estimated' ? 'warn' : 'bad');
  return '<span class="chip ' + tone + '">' + esc(item.name_fa) + ' — ' + esc(item.state_fa) + '</span>';
}

function mvVisibilityText(value) {
  if (value === null || value === undefined) return '—';
  return mvFarsiDigits(String(Math.round(Number(value) * 100))) + '٪';
}

function mvTechDetails(result) {
  const tech = result.technical || {};
  let html = '<details class="tech"><summary>جزئیات فنی (برای پیگیری خطا)</summary>';
  html += '<div class="hint">این بخش برای عیب‌یابی است و در گزارش خواننده نمی‌آید.</div>';
  if (result.stages && result.stages.length) {
    html += '<table><thead><tr><th>مرحله</th><th>وضعیت</th><th>کد</th></tr></thead><tbody>';
    result.stages.forEach((stage) => {
      const codes = (stage.codes && stage.codes.length) ? stage.codes.join('، ') : '—';
      html += '<tr><td>' + esc(stage.label_fa) + '</td><td>' + esc(stage.status) +
        '</td><td class="hint">' + esc(codes) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
  if (result.landmarks && result.landmarks.length) {
    html += '<table><thead><tr><th>نقطه</th><th>کد</th><th>دید</th><th>وضعیت</th></tr></thead><tbody>';
    result.landmarks.forEach((item) => {
      html += '<tr><td>' + esc(item.name_fa) + '</td><td class="hint">' + esc(item.name) +
        '</td><td>' + esc(mvVisibilityText(item.visibility)) + '</td><td>' + esc(item.state) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
  if (result.technical && result.technical.measurement_reasons) {
    const reasons = Object.keys(result.technical.measurement_reasons);
    if (reasons.length) {
      html += '<div class="hint">دلیل خام شاخص‌های ارزیابی‌نشده:</div><ul>' + reasons.map((id) =>
        '<li class="hint">' + esc(id) + ': ' + esc(result.technical.measurement_reasons[id]) + '</li>').join('') + '</ul>';
    }
  }
  html += '</details>';
  return html;
}

function mvBindCard(result) {
  if (!result) return '';
  const tone = result.state === 'ACCEPTED' ? 'b-good'
    : (result.state === 'NEEDS_RETAKE' ? 'b-bad' : 'b-warn');
  let html = '<div class="view-card"><h3>' + esc(MV_LABEL[result.view]) +
    '<span class="badge ' + tone + '">' + esc(result.state_label_fa) + '</span>' +
    (result.quality_label_fa ? '<span class="hint">کیفیت تصویر: ' + esc(result.quality_label_fa) + '</span>' : '') +
    '</h3>';
  if (result.failure) {
    html += '<div class="fail"><b>تحلیل این نما در مرحلهٔ «' + esc(result.failure.label_fa) + '» متوقف شد.</b><br>' +
      esc(result.failure.reason_fa) + '</div>';
  }
  if (result.messages_fa && result.messages_fa.length) {
    html += '<ul>' + result.messages_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>';
  }
  if (result.warnings_fa && result.warnings_fa.length) {
    html += '<div class="warnbox"><b>هشدار اجرایی:</b><ul>' +
      result.warnings_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul></div>';
  }
  if (result.stages && result.stages.length) {
    html += '<div class="hint">مراحل این تصویر:</div><div class="chips">' +
      result.stages.map(mvStageChip).join('') + '</div>';
  }
  if (result.occlusion && (result.occlusion.estimated_fa.length || result.occlusion.missing_fa.length)) {
    html += '<div class="chips">' +
      result.occlusion.estimated_fa.map((name) => '<span class="chip warn">تخمینی: ' + esc(name) + '</span>').join('') +
      result.occlusion.missing_fa.map((name) => '<span class="chip bad">دیده نشد: ' + esc(name) + '</span>').join('') +
      '</div>';
  }
  if (result.measurements && result.measurements.length) {
    html += '<table><thead><tr><th>شاخص</th><th>مقدار</th><th>توضیح</th></tr></thead><tbody>';
    result.measurements.forEach((item) => {
      const value = item.value === null || item.value === undefined
        ? '—'
        : '<span class="n">' + esc(mvFarsiDigits(String(item.value))) + '</span> ' + esc(item.unit_label_fa);
      const note = item.reason_fa || '—';
      html += '<tr><td>' + esc(item.name_fa) + '</td><td>' + value + '</td><td class="hint">' + esc(note) + '</td></tr>';
    });
    html += '</tbody></table>';
  }
  if (result.vision) {
    const v = result.vision;
    if (!v.requested) {
      html += '<div class="hint">توصیف تصویری برای این نما درخواست نشده بود؛ نتیجه فقط هندسی است.</div>';
    } else if (!v.ran) {
      html += '<div class="warnbox"><b>' + esc(v.status_fa) + '</b>' +
        (v.warnings_fa && v.warnings_fa.length
          ? '<ul>' + v.warnings_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>' : '') +
        '<div class="hint">هیچ جمله‌ای از مدل در این نما استفاده نشد و هیچ ادعایی دربارهٔ اجرای آن ثبت نمی‌شود.</div></div>';
    } else {
      html += '<div class="hint">' + esc(v.status_fa) + ' — منبع: توصیف تصویری (نه اندازه‌گیری)</div>';
      html += '<ul>' + v.observations.map((item) =>
        '<li>' + esc(item.text) +
        (item.evidence ? '<div class="hint">شاهد تصویری: ' + esc(item.evidence) + '</div>' : '') +
        '<div class="chips"><span class="chip">' + esc(item.severity_fa) + '</span>' +
        '<span class="chip">عدم‌قطعیت: ' + esc(item.uncertainty_fa) + '</span>' +
        (item.occlusion ? '<span class="chip warn">پوشیدگی احتمالی: ' + esc(item.occlusion) + '</span>' : '') +
        '</div></li>').join('') + '</ul>';
      if (v.rejected_count) {
        html += '<div class="hint">' + mvFarsiDigits(v.rejected_count) +
          ' مورد از پاسخ مدل پذیرفته نشد (در جزئیات فنی).</div>';
      }
    }
  }
  if (result.limitations_fa && result.limitations_fa.length) {
    html += '<div class="hint">محدودیت‌های این نما:</div><ul class="hint">' +
      result.limitations_fa.map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>';
  }
  html += mvTechDetails(result);
  html += '</div>';
  return html;
}

function mvRenderCapture() {
  const view = MV_ORDER[mv.index];
  const result = mv.views[view];
  $('mvCaptureTitle').textContent = mvFarsiDigits(mv.index + 1) + ' از ۳ — ' + MV_LABEL[view];
  $('mvGuideBox').innerHTML = '<b>پیش از عکاسی:</b><ul>' +
    MV_GUIDE[view].map((line) => '<li>' + esc(line) + '</li>').join('') + '</ul>';
  $('mvDropTitle').textContent = 'عکس ' + MV_LABEL[view] + ' را اینجا رها کن یا کلیک کن';
  $('mvPreview').innerHTML = mv.previews[view]
    ? '<div class="fig-slot"><img src="' + mv.previews[view] + '" alt="پیش‌نمایش ' + esc(MV_LABEL[view]) + '">' +
      (result && result.overlay_svg && result.state !== 'NEEDS_RETAKE'
        ? '<div class="skel">' + result.overlay_svg + '</div>' : '') + '</div>'
    : '';
  $('mvViewResult').innerHTML = result
    ? mvBindCard(result)
    : '<div class="hint">این نما هنوز بررسی نشده است.</div>';
  $('mvAnalyze').disabled = !mv.previews[view] || mv.busy;
  $('mvRetake').hidden = !result;
  $('mvNext').hidden = !result;
  $('mvNext').textContent = mv.index < MV_ORDER.length - 1
    ? 'نگه‌داشتن و رفتن به ' + MV_LABEL[MV_ORDER[mv.index + 1]]
    : 'نگه‌داشتن و بازبینی کیفیت';
}

function mvReadFile(file) {
  if (!file) return;
  const view = MV_ORDER[mv.index];
  const reader = new FileReader();
  reader.onload = () => {
    mv.previews[view] = String(reader.result);
    delete mv.views[view];
    mvStatus('تصویر آمادهٔ بررسی است.', false);
    mvRenderCapture();
  };
  reader.readAsDataURL(file);
}

// ---------------------------------------------------------------------------
// Two saved sessions, side by side. The server renders the table; the browser
// only asks and shows, so the printed report and the screen cannot disagree.
// ---------------------------------------------------------------------------
async function mvCompareSessions() {
  const first = $('mvCompareFirst').value.trim();
  const second = $('mvCompareSecond').value.trim();
  if (!first || !second) {
    $('mvCompareStatus').textContent = 'شناسهٔ هر دو جلسه لازم است.';
    return;
  }
  if (first === second) {
    $('mvCompareStatus').textContent = 'یک جلسه با خودش مقایسه نمی‌شود؛ دو جلسهٔ متفاوت لازم است.';
    return;
  }
  $('mvCompareStatus').textContent = 'در حال مقایسه…';
  $('mvCompare').disabled = true;
  try {
    const data = await mvPost('/api/multiview/compare', {
      first_session_id: first,
      second_session_id: second
    });
    $('mvCompareResult').innerHTML = data.html ||
      '<div class="empty">نتیجه‌ای برنگشت.</div>';
    $('mvCompareStatus').textContent = (data.comparison && data.comparison.summary_fa) || 'مقایسه انجام شد.';
  } catch (error) {
    $('mvCompareResult').innerHTML = '';
    $('mvCompareStatus').textContent = error.message;
  }
  $('mvCompare').disabled = false;
}

async function mvPost(url, body) {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body || {})
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.message_fa || 'درخواست انجام نشد.');
  return data;
}

async function mvAnalyze() {
  const view = MV_ORDER[mv.index];
  if (!mv.previews[view]) return;
  if (!mv.sessionId) {
    mvStatus('ابتدا ارزیابی را شروع کنید.', false);
    return;
  }
  mv.busy = true;
  mvStatus('در حال بررسی این تصویر…', true);
  mvRenderCapture();
  try {
    const data = await mvPost('/api/multiview/view', {
      session_id: mv.sessionId, view: view, image_base64: mv.previews[view],
      use_vision: !!($('mvUseVision') && $('mvUseVision').checked)
    });
    mv.views[view] = data.view_result;
    // A new capture invalidates the report: showing the previous document next to
    // a fresh picture would describe a session that no longer exists.
    mv.report = null;
    mv.html = '';
    mvStatus(data.view_result.state === 'ACCEPTED'
      ? 'این تصویر پذیرفته شد. می‌توانید ادامه دهید.'
      : 'این تصویر نیاز به اصلاح دارد؛ می‌توانید همان نما را دوباره بگیرید یا نتیجه را ببینید.', false);
  } catch (error) {
    mvStatus(error.message, false);
  } finally {
    mv.busy = false;
    mvRenderCapture();
  }
}

function mvNext() {
  if (mv.index < MV_ORDER.length - 1) {
    mv.index += 1;
    mvShow(2 + mv.index);
    mvRenderCapture();
    return;
  }
  mvReview();
}

async function mvReview() {
  mvShow(5);
  $('mvReview').innerHTML = '<div class="hint">در حال جمع‌بندی وضعیت نماها…</div>';
  try {
    const data = await mvPost('/api/multiview/report', { session_id: mv.sessionId });
    mv.report = data.report;
    mv.html = data.html;
    const cards = MV_ORDER.map((view) => {
      const result = mv.views[view];
      const head = '<div class="view-card"><h3>' + esc(MV_LABEL[view]);
      if (!result) {
        return head + '<span class="badge b-warn">بارگذاری نشده</span></h3>' +
          '<div class="hint">برای این نما تصویری ثبت نشده است. در گزارش هم ارزیابی‌نشده می‌ماند.</div>' +
          '<div class="row"><button data-mv-fix="' + view + '">گرفتن عکس این نما</button></div></div>';
      }
      const tone = result.state === 'ACCEPTED' ? 'b-good'
        : (result.state === 'NEEDS_RETAKE' ? 'b-bad' : 'b-warn');
      const message = (result.messages_fa || [])[0] || 'مشکلی ثبت نشد.';
      const where = result.failure
        ? '<div class="fail">متوقف در مرحلهٔ «' + esc(result.failure.label_fa) + '»</div>'
        : '';
      // A tilted phone rotates every horizontal line, so this comes *before* the
      // numbers rather than being quietly subtracted from them.
      const tilt = result.camera_tilt || {};
      const tiltHtml = tilt.warning
        ? '<div class="fail">کجی دوربین: ' +
          esc((tilt.reason_fa || []).slice(-1)[0] || 'دوربین تراز نیست؛ پیش از خواندن شاخص‌ها عکس را دوباره بگیر.') +
          '</div>'
        : '';
      return head + '<span class="badge ' + tone + '">' + esc(result.state_label_fa) + '</span></h3>' +
        '<div class="hint">' + esc(message) + '</div>' + where + tiltHtml +
        '<div class="row"><button data-mv-fix="' + view + '">اصلاح این تصویر</button></div></div>';
    }).join('');
    const coverage = mv.report && mv.report.coverage ? mv.report.coverage : {};
    $('mvReview').innerHTML =
      '<div class="stages"><div class="stage"><b>شاخص‌های ارزیابی‌شده</b><span class="n">' +
      mvFarsiDigits(coverage.evaluated || 0) + '</span></div>' +
      '<div class="stage"><b>شاخص‌های ارزیابی‌نشده</b><span class="n">' +
      mvFarsiDigits(coverage.not_evaluated || 0) + '</span></div>' +
      '<div class="stage"><b>تعارض بین نماها</b><span class="n">' +
      mvFarsiDigits((mv.report.conflicts || []).length) + '</span></div></div>' + cards;
    $('mvReview').querySelectorAll('[data-mv-fix]').forEach((button) => {
      button.addEventListener('click', () => {
        mv.index = MV_ORDER.indexOf(button.dataset.mvFix);
        mvShow(2 + mv.index);
        mvRenderCapture();
      });
    });
  } catch (error) {
    $('mvReview').innerHTML = '<div class="empty">' + esc(error.message) + '</div>';
  }
}

function mvRenderResult() {
  const report = mv.report;
  if (!report) {
    $('mvResult').innerHTML = '<div class="empty">نتیجه‌ای برای نمایش نیست.</div>';
    return;
  }
  const coverage = report.coverage || {};
  const counts = report.counts || {};
  const chips = (report.metrics || []).reduce((acc, item) => {
    const key = item.status_label_fa || 'نامشخص';
    acc[key] = (acc[key] || 0) + 1;
    return acc;
  }, {});
  const chipHtml = Object.keys(chips).map((key) =>
    '<div class="stage"><b>' + esc(key) + '</b><span class="n">' +
    mvFarsiDigits(chips[key]) + '</span></div>').join('');
  let html = '<div class="card stack"><h3>کارت خلاصه</h3><p>' + esc(report.summary_fa || '') + '</p>' +
    '<p class="hint"><span class="n">' + mvFarsiDigits(coverage.evaluated || 0) + '</span> شاخص ارزیابی شد و ' +
    '<span class="n">' + mvFarsiDigits(counts.total ? (counts.total - (coverage.evaluated || 0)) : (coverage.not_evaluated || 0)) +
    '</span> شاخص ارزیابی نشد.</p>' +
    '<p class="hint">گزارش کامل، با شاهد هندسی، مشاهدهٔ تصویری و دلیل ارزیابی‌نشدن هر شاخص، در مرحلهٔ بعد و در فایل قابل چاپ آمده است؛ همین متن مبنای دانلود است.</p></div>';
  html += '<div class="stages">' + chipHtml + '</div>';
  const host = $('mvDocument');
  if (host) {
    host.innerHTML = '';
    const docHtml = mvPrintableHtml();
    if (docHtml) {
      const frame = document.createElement('iframe');
      frame.className = 'mv-doc-frame';
      frame.title = 'گزارش ارزیابی';
      frame.srcdoc = docHtml;
      host.appendChild(frame);
    } else {
      host.innerHTML = '<p class="hint">گزارش هنوز آماده نیست؛ دوباره «دیدن نتیجه» را بزنید.</p>';
    }
  }
  if (report.conflicts && report.conflicts.length) {
    html += '<h3>تعارض بین نماها</h3><ul>' +
      report.conflicts.map((item) => '<li>' + esc(item.note_fa) + '</li>').join('') + '</ul>' +
      '<p class="hint">هیچ‌کدام از دو مقدار جایگزین دیگری نشده و میانگینی گرفته نشده است.</p>';
  }
  $('mvResult').innerHTML = html;
}

async function mvBuild() {
  $('mvBuild').disabled = true;
  try {
    if (!mv.report) {
      const data = await mvPost('/api/multiview/report', { session_id: mv.sessionId });
      mv.report = data.report;
      mv.html = data.html;
    }
    mvRenderResult();
    mvShow(6);
  } catch (error) {
    $('mvReview').innerHTML = '<div class="empty">' + esc(error.message) + '</div>';
  } finally {
    $('mvBuild').disabled = false;
  }
}

function mvPrintableHtml() {
  if (!mv.html) return '';
  const doc = new DOMParser().parseFromString(mv.html, 'text/html');
  MV_ORDER.forEach((view) => {
    const figure = doc.querySelector('[data-mv-figure="' + view + '"]');
    const body = figure ? figure.querySelector('.fig-body') : null;
    if (!body) return;
    const preview = mv.previews[view];
    const result = mv.views[view];
    if (!preview) {
      body.textContent = 'تصویری برای این نما ثبت نشد.';
      return;
    }
    body.className = 'fig-body';
    body.innerHTML = '';
    const wrapper = doc.createElement('div');
    wrapper.className = 'fig-skel';
    const image = doc.createElement('img');
    image.src = preview;
    image.alt = 'تصویر ' + MV_LABEL[view];
    wrapper.appendChild(image);
    if (result && result.overlay_svg && result.state !== 'NEEDS_RETAKE') {
      const skeleton = doc.createElement('div');
      skeleton.className = 'skel';
      skeleton.innerHTML = result.overlay_svg;
      wrapper.appendChild(skeleton);
    }
    body.appendChild(wrapper);
    if (result) {
      const note = doc.createElement('div');
      note.className = 'muted';
      note.textContent = result.state_label_fa +
        (result.quality_label_fa ? ' · کیفیت تصویر: ' + result.quality_label_fa : '');
      body.appendChild(note);
    }
  });
  return '<!DOCTYPE html>' + doc.documentElement.outerHTML;
}

if ($('mvCompare')) $('mvCompare').addEventListener('click', mvCompareSessions);
