const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {test} = require('node:test');

const source = fs.readFileSync('studio/static/app.js', 'utf8');

function loadDownloader(fetchImpl) {
  const messages = [];
  const state = {loraCatalog: [], loraDownload: {}};
  const context = {
    state,
    fetch: fetchImpl,
    toast: (text) => messages.push(text),
    tt: (key) => key,
    tf: (key, vars) => `${key}:${vars.label || ''}`,
    loraDownloadMessage: (text) => String(text || ''),
    errDetail: (data) => data?.detail || '',
    loadLoras: async () => {},
    fillLoraShop: () => {},
    fillLoraSelect: () => {},
    $: () => null,
    setTimeout,
  };
  vm.createContext(context);
  const start = source.indexOf('  async function requestLoraDownload');
  const end = source.indexOf('  async function ensureCatalogLora');
  assert.ok(start >= 0 && end > start);
  vm.runInContext(source.slice(start, end), context);
  return {context, state, messages};
}

test('a busy reply for another LoRA waits and then starts the requested download', async () => {
  const calls = [];
  let polls = 0;
  const spec = {id: 'pika-flex-ref2va', file: 'ref.safetensors', label: 'Pika Ref2VA', ready: false, downloadable: true};
  const {context} = loadDownloader(async (url, options) => {
    calls.push({url, body: options?.body || ''});
    if (url === '/api/loras/download') {
      const id = JSON.parse(options.body).id;
      if (calls.filter((call) => call.url === '/api/loras/download').length === 1) {
        return {ok: true, json: async () => ({ok: true, ready: false, busy: true, id: 'pika-flex-fl2va'})};
      }
      return {ok: true, json: async () => ({ok: true, ready: false, busy: true, id})};
    }
    polls += 1;
    if (polls === 1) {
      return {json: async () => ({
        download: {busy: true, id: 'pika-flex-fl2va', error: null},
        loras: [{...spec, ready: false}, {id: 'pika-flex-fl2va', ready: false, label: 'Pika FL2VA'}],
      })};
    }
    if (polls === 2) {
      return {json: async () => ({
        download: {busy: false, id: 'pika-flex-fl2va', error: null},
        loras: [{...spec, ready: false}, {id: 'pika-flex-fl2va', ready: true, label: 'Pika FL2VA'}],
      })};
    }
    return {json: async () => ({
      download: {busy: false, id: 'pika-flex-ref2va', error: null},
      loras: [{...spec, ready: true}],
    })};
  });
  const realTimeout = context.setTimeout;
  context.setTimeout = (fn) => realTimeout(fn, 0);
  const got = await context.downloadCatalogLora(spec, false);
  assert.equal(got.ready, true);
  assert.equal(calls.filter((call) => call.url === '/api/loras/download').length, 2);
});

test('character swap and face swap request their own adapters before generating', () => {
  assert.match(source, /ensureCatalogLora\(swapId\)/);
  assert.match(source, /ensureCatalogLora\("face-swap"\)/);
  assert.match(source, /function prefetchMotionLoras/);
  assert.match(source, /if \(next === "motion"\) prefetchMotionLoras\(\)/);
  assert.match(source, /async function ensureMotionModels/);
  assert.match(source, /\["shared", "ref2va"\]/);
  assert.match(source, /const ids = \["shared", id, "ref2va"\]/);
});

test('character swap and face swap keep the Pika Ref2VA source lock on Orta', () => {
  assert.match(source, /async function attachMotionSwapSourceLock/);
  assert.match(source, /await attachMotionSwapSourceLock\(body\)/);
  assert.match(source, /ensureCatalogLora\(DRAFT_LORA_COMPANION_ID\)/);
  assert.match(source, /body\.steps = DRAFT_LORA_STEPS/);
  assert.match(source, /function syncMotionSwapSourceLockUi/);
});
