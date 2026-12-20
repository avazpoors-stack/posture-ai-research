// The optional answers of the program step: loads, weekdays, readiness, and the
// three end-of-cycle questions. They live in their own file so no single static
// file grows past the size the phase-B gate allows, and so the rules for
// "optional input" sit together instead of being scattered through the renderer.
//
// Every function here is UI only: it validates what the person typed and fills the
// payload. The engine still decides everything that ends up on the sheet.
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

// ---------------------------------------------------------------------------
// End of cycle: three answers in, one verdict out. The verdict is not applied
// silently — it is offered, and the next dossier carries it only if the person
// presses the button.
// ---------------------------------------------------------------------------
let ONE_PENDING_ADJUSTMENT = '';

async function oneDecideNextCycle() {
  const personKey = ($('onePersonKey').value || '').trim();
  if (!personKey) {
    $('oneCycleStatus').textContent = 'برای ثبت تصمیم، کد شخص لازم است.';
    return;
  }
  const done = Number($('oneCycleDone').value);
  const planned = Number($('oneCyclePlanned').value);
  if (!Number.isInteger(done) || !Number.isInteger(planned) || planned < 1 || done < 0) {
    $('oneCycleStatus').textContent = 'ست انجام‌شده و ست برنامه باید عدد درست باشند.';
    return;
  }
  const body = {
    sets_done: done,
    sets_planned: planned,
    new_pain: $('oneCyclePain').checked
  };
  if ($('oneCycleRpe').value) body.actual_rpe = Number($('oneCycleRpe').value);
  $('oneCycleStatus').textContent = 'در حال تصمیم…';
  $('oneCycleDecide').disabled = true;
  try {
    const data = await onePost(
      '/api/coach/' + encodeURIComponent(personKey) + '/next-cycle',
      body
    );
    const decision = data.decision || {};
    const lines = (decision.explanation_fa || []).map((line) => '<li>' + esc(line) + '</li>').join('');
    const factorNote = decision.verdict === 'light_week'
      ? '<p class=\'hint\'>اگر این تصمیم اعمال شود، حجم هفته‌های چرخهٔ بعد ۸۰ درصد می‌شود.</p>'
      : '';
    $('oneCycleResult').innerHTML =
      '<div class="hint">تصمیم: <b>' + esc(decision.label_fa || '') + '</b></div>' +
      '<ul>' + lines + '</ul>' + factorNote +
      '<div class="row"><button id="oneCycleApply">استفاده در پروندهٔ بعدی</button>' +
      '<span class="hint" id="oneCycleApplyHint"></span></div>';
    $('oneCycleApply').addEventListener('click', () => {
      ONE_PENDING_ADJUSTMENT = decision.verdict || '';
      $('oneCycleApplyHint').textContent =
        'در ساخت پروندهٔ بعدی اعمال می‌شود؛ برنامهٔ فعلی دست‌نخورده می‌ماند.';
    });
    $('oneCycleStatus').textContent = data.decision ? 'تصمیم ثبت شد.' : '';
  } catch (error) {
    $('oneCycleResult').innerHTML = '';
    $('oneCycleStatus').textContent = error.message;
  }
  $('oneCycleDecide').disabled = false;
}
