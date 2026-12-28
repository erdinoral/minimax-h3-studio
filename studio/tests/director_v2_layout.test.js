const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

const v2 = fs.readFileSync('studio/static/h3-v2.js', 'utf8');
const css = fs.readFileSync('studio/static/h3-v2.css', 'utf8');
const film = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
const i18n = fs.readFileSync('studio/static/i18n.js', 'utf8');

test('V2 offers Basit and Uzman without a second app', () => {
  assert.match(v2, /h3-v2-density/);
  assert.match(v2, /data-v2-density="simple"/);
  assert.match(v2, /data-v2-density="expert"/);
  assert.match(css, /data-v2-mode="simple"/);
  assert.match(i18n, /"director\.v2\.simple": "Basit"/);
  assert.match(i18n, /"director\.v2\.expert": "Uzman"/);
});

test('V2 groups look and quality and keeps advanced production in expert mode', () => {
  assert.match(v2, /director\.v2\.lookMenu/);
  assert.match(v2, /cinema-speed-chips/);
  assert.match(v2, /v2-preview-tools/);
  assert.match(css, /data-v2-mode="simple"[\s\S]*v2-setup-menu\[data-v2-kind="advanced"\]/);
  assert.match(i18n, /"director\.v2\.lookMenu": "Look"/);
});

test('V2 inspector uses summary, camera, prompt and production tabs', () => {
  assert.match(v2, /tabProduction/);
  assert.match(v2, /\['production'/);
  assert.doesNotMatch(v2, /\['physics'/);
  assert.doesNotMatch(v2, /\['sound'/);
  assert.match(css, /data-v2-tab="production"/);
  assert.match(css, /data-v2-tab="prompt"[\s\S]*director-physical/);
});

test('V2 timeline keeps scene groups, duration width and shot status', () => {
  assert.match(film, /data-shot-state/);
  assert.match(film, /film-chapter-mark/);
  assert.match(film, /film-chain-mark/);
  assert.doesNotMatch(css, /#v2-timeline-dock \.film-chapter-mark \{ display: none; \}/);
  assert.match(css, /data-shot-state="producing"/);
  assert.match(css, /data-shot-state="error"/);
  assert.match(css, /data-shot-state="done"/);
});

test('V2 produce buttons can show an estimated duration', () => {
  assert.match(v2, /director\.v2\.eta/);
  assert.match(v2, /btn-cinema-produce/);
});
