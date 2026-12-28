const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

test('phase 2 panel starts closed and take default is one', () => {
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  const panel = html.match(/<details[^>]*id="cinema-director-phase2"[^>]*>/);
  assert.ok(panel);
  assert.equal(/\sopen[\s>]/.test(panel[0]), false);
  assert.match(html, /id="cinema-reference-mode"/);
  assert.match(html, /id="cinema-pilot-seconds"/);
  assert.match(html, /id="btn-cinema-pilot-approve"/);
  assert.match(html, /director-phase2\.js/);
  const workspace = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
  assert.match(workspace, /let takeCount = 1;/);
  assert.match(workspace, /data-take-count="1"/);
  assert.match(workspace, /data-take-mode="seed"/);
  assert.match(workspace, /data-take-mode="director"/);
  assert.match(html, /id="cinema-take-mode"/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /cinema\.phase2/);
});
