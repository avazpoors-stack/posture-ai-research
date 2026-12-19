"""Exercise browser state transitions without claiming browser/PDF validation."""
import shutil
import subprocess

import pytest

from posture_ai.lab.web_ui import PAGE


def test_new_photo_invalidates_inflight_analysis(tmp_path):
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
    handlers: {}, classList: { add() {}, remove() {} },
    addEventListener(name, fn) { this.handlers[name] = fn; },
    appendChild() {}, click() {}
  };
  return elements[id];
}
global.document = { getElementById: element, querySelectorAll: () => [], createElement: () => element('created'), body: element('body') };
global.FileReader = class { readAsDataURL(file) { this.result = file.data; this.onload(); } };
let finishAnalysis;
global.fetch = (url) => url === '/api/analyze'
  ? new Promise(resolve => { finishAnalysis = resolve; })
  : Promise.resolve({json: () => Promise.resolve(url === '/api/segmentation_backends' ? {backends:{}} : url === '/api/history?limit=8' ? {enabled:false} : {})});
'''
    verify = r'''
(async () => {
  readFile({name:'first.jpg', size:5, data:'data:image/jpeg;base64,YQ=='});
  const pending = element('run').handlers.click();
  readFile({name:'second.jpg', size:5, data:'data:image/jpeg;base64,Yg=='});
  finishAnalysis({ok:true, json:async () => ({report: {}})});
  await pending;
  assert.equal(state.file.name, 'second.jpg');
  assert.equal(state.result, null);
  assert.equal(element('run').disabled, false);
  assert.equal(element('saveArtifacts').disabled, true);
  assert(!element('result').innerHTML.includes('undefined'));
  readFile({name:'oversize.jpg', size:33*1024*1024});
  assert.equal(state.dataUrl, null);
  assert.equal(element('run').disabled, true);
  assert.equal(element('preview').innerHTML, '');
  // A modern phone photo (13–25 MB) must pass the client gate: only the 32 MB
  // ceiling rejects, and a Samsung HEIC file is treated as an image like any other.
  readFile({name:'samsung.heic', size:20*1024*1024, data:'data:image/heic;base64,YQ=='});
  assert.equal(state.dataUrl, 'data:image/heic;base64,YQ==');
  assert.equal(element('run').disabled, false);
})().catch(err => {console.error(err); process.exitCode = 1;});
'''
    path = tmp_path / "test.js"
    path.write_text(harness + script + verify, encoding="utf-8")
    subprocess.run([node, str(path)], check=True, timeout=15)
