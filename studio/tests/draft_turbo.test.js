const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {test} = require('node:test');
const source = fs.readFileSync('studio/static/app.js', 'utf8');
const id = 'pika-flex-fl2va';

function selectEl(value, values) {
  const options = values.map(v => ({value: v}));
  return {
    value,
    options,
    appendChild(option) { options.push(option); },
  };
}

function setup(download = async spec => ({...spec, ready: true})) {
  const elements = {
    steps: {value: '20'},
    'cinema-steps': {value: '20'},
    sampler: selectEl('res_multistep', ['res_multistep', 'lcm']),
    scheduler: selectEl('simple', ['simple']),
  };
  const cinema = {};
  const selected = ['actor', 'old-speed'];
  const messages = [];
  const state = {cinemaLoaded: true, loraCatalog: [
    {id, file: 'pika_h3_flex_fl2va_comfy_bf16.safetensors', ready: true, preset: true, sampler: 'lcm', scheduler: 'simple', category: 'speed'},
    {id: 'pika-flex-ref2va', file: 'pika_h3_flex_ref2va_comfy_bf16.safetensors', ready: true, preset: true, sampler: 'lcm', scheduler: 'simple', category: 'speed'},
    {id: 'actor', file: 'actor.safetensors', category: 'character'},
    {id: 'old-speed', file: 'other.safetensors', preset: true, category: 'speed'},
    {id: 'lightx2v-hybrid-r48', file: 'lightx2v_hybrid-4to8step-Turbo_r48.safetensors', preset: true, category: 'speed'},
  ]};
  const context = {
    state,
    document: {createElement: (tag) => ({tagName: tag, value: '', textContent: ''})},
    $: key => elements[key],
    ensureCinema: () => cinema,
    loadLoras: async () => {},
    downloadCatalogLora: download,
    selectedLoraIds: () => [...selected],
    syncLoraSelection: ids => selected.splice(0, selected.length, ...ids),
    saveCinema: async () => {},
    toast: text => messages.push(text),
  };
  vm.createContext(context);
  const start = source.indexOf('  let pendingDraftLoraApply');
  const end = source.indexOf('  function saveH3AccelerationSettings');
  assert.ok(start >= 0 && end > start);
  vm.runInContext(source.slice(start, end), context);
  return {context, elements, selected, messages};
}

test('draft selects Pika Flex, keeps the character and respects a later manual step edit', async () => {
  const {context, elements, selected} = setup();
  context.prepareDraftLora('draft');
  assert.equal(elements.steps.value, '6');
  elements.steps.value = '10';
  await context.waitForDraftLora();
  assert.deepEqual(selected, ['actor', id]);
  assert.equal(elements.steps.value, '10');
  assert.equal(elements.sampler.value, 'lcm');
});

test('generation waits for the missing adapter and fails closed on download error', async () => {
  const pending = [];
  const {context, messages} = setup(() => new Promise((resolve, reject) => pending.push({resolve, reject})));
  context.prepareDraftLora('draft');
  const waiting = context.waitForDraftLora();
  await new Promise(resolve => setImmediate(resolve));
  pending.forEach(({reject}) => reject(Error('download failed')));
  await assert.rejects(waiting, /LoRA/);
  assert.equal(messages[0], 'download failed');
});

test('draft downloads the Ref2VA companion after the FL2VA adapter', async () => {
  const order = [];
  const {context} = setup(async spec => {
    order.push(spec.id);
    return {...spec, ready: true};
  });
  context.prepareDraftLora('draft');
  await context.waitForDraftLora();
  assert.deepEqual(order, ['pika-flex-fl2va', 'pika-flex-ref2va']);
});

test('motion draft fails closed when the Ref2VA adapter cannot download', async () => {
  const {context, messages} = setup(async spec => {
    if (spec.id === 'pika-flex-ref2va') throw Error('download failed');
    return {...spec, ready: true};
  });
  context.state.studioWorkspace = 'motion';
  context.prepareDraftLora('draft');
  await assert.rejects(context.waitForDraftLora(), /LoRA/);
  assert.equal(messages[0], 'download failed');
});

test('motion draft selects Pika Flex Ref2VA and downloads the FL2VA companion second', async () => {
  const order = [];
  const {context, selected} = setup(async spec => {
    order.push(spec.id);
    return {...spec, ready: true};
  });
  context.state.studioWorkspace = 'motion';
  context.prepareDraftLora('draft');
  await context.waitForDraftLora();
  assert.deepEqual(selected, ['actor', 'pika-flex-ref2va']);
  assert.deepEqual(order, ['pika-flex-ref2va', 'pika-flex-fl2va']);
});

test('quality drops every speed adapter, including the old Hybrid draft', async () => {
  const {context, selected} = setup();
  selected.push('erosmax-beta1-fl2v-4step', 'lightx2v-fl2v-4step-v12', 'lightx2v-hybrid-r48');
  context.prepareDraftLora('quality');
  assert.deepEqual(selected, ['actor']);
});

test('medium preset drops Pika Flex and other speed adapters', async () => {
  const {context, selected} = setup();
  context.prepareDraftLora('quick');
  await context.waitForDraftLora();
  assert.deepEqual(selected, ['actor']);
});

test('switching to quality during a download cannot activate the draft adapter later', async () => {
  const pending = [];
  const {context, selected} = setup(() => new Promise(resolve => pending.push(resolve)));
  context.prepareDraftLora('draft');
  context.prepareDraftLora('quality');
  await new Promise(resolve => setImmediate(resolve));
  pending.forEach(resolve => resolve({id, ready: true, sampler: 'lcm', scheduler: 'simple'}));
  await new Promise(resolve => setImmediate(resolve));
  pending.forEach(resolve => resolve({id: 'pika-flex-ref2va', ready: true, sampler: 'lcm', scheduler: 'simple'}));
  await new Promise(resolve => setImmediate(resolve));
  await context.waitForDraftLora();
  assert.equal(selected.includes(id), false);
});
