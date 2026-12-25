const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { test } = require('node:test');

function loadPacks() {
  const context = {
    document: {
      documentElement: {},
      addEventListener() {},
      getElementById() { return null; },
      querySelectorAll() { return []; },
    },
    localStorage: { getItem: () => 'en', setItem() {} },
    navigator: { languages: ['en'], language: 'en' },
  };
  context.window = context;
  vm.createContext(context);
  vm.runInContext(fs.readFileSync('studio/static/i18n.js', 'utf8'), context);
  return context.H3_I18N;
}

const PREFIXES = ['settings.engine', 'settings.accel.', 'settings.optional', 'settings.downloads.', 'settings.storage.', 'settings.theme.', 'storage.'];

test('English and Turkish settings strings stay paired', () => {
  const packs = loadPacks();
  const keys = Object.keys(packs.en).filter(key => PREFIXES.some(prefix => key.startsWith(prefix)));
  assert.ok(keys.length > 40);
  for (const key of keys) {
    assert.equal(typeof packs.tr[key], 'string', key);
    assert.ok(packs.tr[key].trim(), key);
    assert.ok(packs.en[key].trim(), key);
  }
  assert.equal(packs.tr['settings.theme.orange'], 'Turuncu');
  assert.equal(packs.en['settings.engineTitle'], 'Video engine');
  assert.equal(packs.tr['settings.engineTitle'], 'Video motoru');
  assert.notEqual(packs.tr['lora.civitaiKey'], packs.tr['lora.civitaiRequired']);
});
