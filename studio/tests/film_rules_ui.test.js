const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

test('film rules panel starts closed and keeps optional fields', () => {
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  const panel = html.match(/<details[^>]*id="cinema-film-rules"[^>]*>/);
  assert.ok(panel);
  assert.equal(/\sopen[\s>]/.test(panel[0]), false);
  for (const field of ['visual_language', 'lighting', 'world_physics', 'camera_axis', 'performance', 'sound', 'audience']) {
    assert.match(html, new RegExp('data-film-rule="' + field + '"'));
  }
  assert.match(html, /id="btn-cinema-direction-review"/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /cinema\.filmRules/);
});

test('physics panel stays beside the selected prompt and starts closed', () => {
  const app = fs.readFileSync('studio/static/app.js', 'utf8');
  const rules = fs.readFileSync('studio/static/film-rules.js', 'utf8');
  assert.match(app, /physicalPanelHtml\(shot\)/);
  assert.match(app, /director-shot-prompt/);
  assert.match(rules, /<details class="director-physical"/);
  assert.equal(rules.includes('class="director-physical" open'), false);
  assert.match(rules, /root\.__h3PhysicalOpen === shot\.id \? ' open' : ''/);
  assert.match(rules, /cinema\.physical/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /Fizik ve koreografi/);
  assert.doesNotMatch(fs.readFileSync('studio/static/index.html', 'utf8'), /director-physical-toolbar/);
});
