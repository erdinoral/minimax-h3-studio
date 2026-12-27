const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

const js = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
const html = fs.readFileSync('studio/static/index.html', 'utf8');
const v2 = fs.readFileSync('studio/static/h3-v2.js', 'utf8');
const playback = fs.readFileSync('studio/tests/director_playback.test.js', 'utf8');

test('seed scan sits beside the existing take modes', () => {
  assert.match(js, /data-new-mode="same_angle"/);
  assert.match(js, /data-new-mode="camera"/);
  assert.match(js, /data-new-mode="director"/);
  assert.match(js, /data-new-mode="seed_scan"/);
  assert.match(js, /director\.seedScan/);
  assert.match(js, /data-take-reproduce/);
});

test('optional Euler plus Beta 57 stays in expert controls', () => {
  assert.match(html, /cinema-beta57/);
  assert.match(js, /expert_beta57/);
  assert.match(v2, /cinema-beta57|expert_beta57|placeAdvanced/);
  assert.doesNotMatch(html, /<option>beta57<\/option>/);
  assert.doesNotMatch(html, /id="scheduler"[\s\S]{0,80}er_sde/);
});

test('phase 9.10 playback fixture stays in place', () => {
  assert.match(playback, /edit timeline uses six cards, five sources, and thirty seconds/);
  assert.match(js, /function locateFilmTime/);
  assert.match(js, /playMode === 'edit'/);
});
