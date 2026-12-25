const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

const js = fs.readFileSync('studio/static/h3-v2.js', 'utf8');
const css = fs.readFileSync('studio/static/film-workspace.css', 'utf8');

test('compact nav keeps performance, roadmap and guide on the top bar', () => {
  assert.match(js, /btn-roadmap/);
  assert.match(js, /sys-toggle/);
  assert.match(js, /btn-workflow-guide/);
  assert.match(js, /KEEP/);
  assert.doesNotMatch(js, /filter\(\(el\) => !\['btn-gallery', 'btn-settings'\]\.includes\(el\.id\)\)/);
});

test('widening restores buttons that were parked in the overflow menu', () => {
  assert.match(js, /nav-overflow-pop/);
  assert.match(js, /parked/);
  assert.match(css, /nav-keep-fit/);
});
