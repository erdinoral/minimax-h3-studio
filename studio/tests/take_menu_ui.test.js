const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { test } = require('node:test');

test('shots menu offers seed and director variations with a comparison preview', () => {
  const workspace = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
  assert.match(workspace, /data-take-mode="seed"/);
  assert.match(workspace, /data-take-mode="director"/);
  assert.match(workspace, /film-take-preview/);
  assert.match(workspace, /close controlled follow/);
  assert.match(workspace, /dramatic low diagonal framing/);
  assert.match(workspace, /over the near shoulder/);
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  assert.match(html, /id="cinema-take-mode"/);
  assert.match(html, /Seed varyasyonu/);
  assert.match(html, /Yönetmen varyasyonu/);
});

test('isolated preview text lists camera, seed and mode', () => {
  const source = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
  const start = source.indexOf('  function takePreview(');
  const end = source.indexOf('  function shotsMenuBody(', start);
  assert.ok(start >= 0 && end > start);
  const context = vm.createContext({
    takeCount: 3,
    takeMode: 'director',
    takeVarySeed: false,
    api: { get: () => ({ seed: 42 }) },
    w: (key) => key,
  });
  vm.runInContext(source.slice(start, end), context);
  const text = vm.runInContext('takePreview({ structured: { camera: "source camera" } })', context);
  assert.match(text, /seed 42/);
  assert.match(text, /close controlled follow/);
  assert.match(text, /dramatic low diagonal framing/);
  assert.match(text, /over the near shoulder/);
});
