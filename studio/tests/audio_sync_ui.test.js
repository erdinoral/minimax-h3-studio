// Exercise actual UI submission with fake API responses; never queues a render.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const script = path.join(__dirname, '../static/audio-sync.js');

async function run(role, kind, preset) {
  const fields = {};
  const requests = [];
  const element = id => fields[id] ||= {
    value: '', hidden: false, files: [], firstChild: {}, append() {}, replaceChildren() {},
    addEventListener() {}, setAttribute() {}, pause() {}, dataset: {}, duration: 12,
    dispatchEvent() {}, classList: { toggle() {} },
  };
  const buttons = ['sing', 'speak'].map(kind => ({ ...element(kind), dataset: { performance: kind } }));
  const storage = () => ({ getItem() { return null; }, setItem() {}, removeItem() {} });
  const context = {
    document: {
      documentElement: { lang: 'tr' },
      getElementById: element,
      querySelectorAll: (selector) => selector === '[data-performance]' ? buttons : [],
      createElement: () => element(Math.random()),
      addEventListener() {},
    },
    localStorage: storage(),
    sessionStorage: storage(),
    URL: { createObjectURL: () => 'blob:preview', revokeObjectURL() {} },
    FormData: class { append() {} },
    setTimeout() {},
    console,
    Option: class { constructor(text, value) { this.text = text; this.value = value; } },
    fetch: async (url, options) => {
      requests.push({ url, options });
      let data = url.includes('upload-audio') ? { filename: 'voice.wav' }
        : url.includes('upload') ? { name: 'character.png' }
        : url === '/api/generate' ? { id: 'test-job' }
        : { id: 'test-job', status: 'queued' };
      return { ok: true, json: async () => data };
    },
  };
  vm.runInNewContext(fs.readFileSync(script, 'utf8'), context);
  element('character').files = [{ name: 'character.png' }];
  element('character').onchange();
  element('audio-file').files = [{ name: 'voice.wav', size: 100 }];
  element('audio-file').onchange();
  Object.entries({
    'image-role': role, 'excerpt-start': '2', duration: '5', preset: String(preset),
    seed: '-1', aspect: '16:9', quality: '480', direction: 'Gentle gestures.',
  }).forEach(([k, v]) => { element(k).value = v; });
  buttons.find(b => b.dataset.performance === kind).onclick();
  await element('sync-form').onsubmit({ preventDefault() {} });
  const body = JSON.parse(requests.find(r => r.url === '/api/generate').options.body);
  assert.equal(body.scene_audio_mode, 'performance');
  assert.equal(body.scene_audio_file, 'voice.wav');
  assert.equal(body.mode, role === 'start' ? 't2v' : 'ref');
  assert.equal(body.first_frame_name, role === 'start' ? 'character.png' : null);
  assert.deepEqual(body.ref_images, role === 'reference' ? ['character.png'] : []);
  assert.equal(body.steps, preset);
  assert.equal(body.prompt_rewriter_enabled, false);
  assert.match(body.prompt, kind === 'sing' ? /supplied song/ : /directly to the viewer/);
}

(async () => {
  for (const role of ['start', 'reference']) {
    for (const kind of ['sing', 'speak']) {
      for (const preset of [4, 8, 20]) await run(role, kind, preset);
    }
  }
  console.log('12 Audio Sync submission combinations passed.');
})().catch(e => { console.error(e); process.exitCode = 1; });
