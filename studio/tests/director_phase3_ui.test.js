const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

test('phase 3 review stays in a closed panel and a wide modal', () => {
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  const panel = html.match(/<details[^>]*id="cinema-director-phase3"[^>]*>/);
  assert.ok(panel);
  assert.equal(/\sopen[\s>]/.test(panel[0]), false);
  assert.match(html, /id="cinema-review-modal"[^>]*hidden/);
  assert.match(html, /id="cinema-review-start"/);
  assert.match(html, /id="cinema-review-end"/);
  assert.match(html, /id="cinema-contact-interval"/);
  assert.match(html, /value="0.5"/);
  assert.match(html, /id="btn-cinema-regional-regen"/);
  assert.match(html, /director-phase3\.js/);
  const script = fs.readFileSync('studio/static/director-phase3.js', 'utf8');
  assert.match(script, /data-seek/);
  assert.match(script, /visual_analysis_ran/);
  assert.match(script, /queue: !!queue/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /cinema\.phase3/);
  assert.match(fs.readFileSync('studio/static/app.js', 'utf8'), /director_notes/);
});
