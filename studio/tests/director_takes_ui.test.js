const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { test } = require('node:test');

test('director take row stays in the existing board and preview does not persist', () => {
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  const app = fs.readFileSync('studio/static/app.js', 'utf8');
  const film = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
  const css = fs.readFileSync('studio/static/film-workspace.css', 'utf8');
  assert.match(html, /data-director-new-scene/);
  assert.match(html, /data-director-continue-add/);
  assert.match(app, /director-scene-card/);
  assert.match(app, /director.compiledPrompt/);
  assert.match(app, /director.unlinkAsk/);
  assert.match(app, /seenJobs/);
  assert.match(film, /previewJobId/);
  assert.match(film, /data-take-use/);
  assert.match(film, /takeFetchToken/);
  assert.match(film, /takeFetchKey/);
  assert.match(film, /hasAttribute\('data-take-new'\)/);
  assert.match(film, /hasAttribute\('data-take-use'\)/);
  assert.match(app, /directorSourceText/);
  assert.match(app, /edit_history: data.edit_history \|\| \{\}/);
  assert.match(film, /data-take-produce/);
  assert.match(film, /takeProduceLock/);
  assert.match(film, /\/api\/cinema\/history\/undo/);
  assert.match(film, /canUndo/);
  assert.match(css, /director-take-strip/);
  assert.match(css, /overflow-x: auto/);
  assert.doesNotMatch(html, /id="director-take-abc"/);
});

test('cuts and chapter job groups match the shared continuum split', () => {
  const context = { module: { exports: {} }, globalThis: {} };
  vm.runInNewContext(fs.readFileSync('studio/static/director-chains.js', 'utf8'), context);
  const api = context.module.exports;
  const shots = [
    { id: 's1', mode: 't2v', chapter: 'Bölüm 1' },
    { id: 's2', mode: 't2v', chapter: 'Bölüm 1' },
    { id: 's3', mode: 'continue', chapter: 'Bölüm 1' },
    { id: 's4', mode: 't2v', chapter: 'Bölüm 1' },
    { id: 's5', mode: 'continue', chapter: 'Bölüm 1' },
    { id: 's6', mode: 'continue', chapter: 'Bölüm 1' },
  ];
  assert.equal(JSON.stringify(api.jobGroups(shots, 'cuts', 16).map((group) => group.map((shot) => shot.id))), JSON.stringify([
    ['s1'], ['s2', 's3'], ['s4', 's5', 's6'],
  ]));
  assert.equal(JSON.stringify(api.jobGroups(shots, 'chapter', 16).map((group) => group.map((shot) => shot.id))), JSON.stringify([
    ['s1', 's2', 's3', 's4', 's5', 's6'],
  ]));
  assert.equal(JSON.stringify(api.sequenceGroups(shots).map((group) => group.shots.map((shot) => shot.id))), JSON.stringify([
    ['s1'], ['s2', 's3'], ['s4', 's5', 's6'],
  ]));
});

test('language packs include the new director take strings', () => {
  const source = fs.readFileSync('studio/static/i18n.js', 'utf8');
  for (const key of ['director.linkedTake', 'director.useTake', 'director.produceAngle', 'director.takeTogether']) {
    assert.equal(source.split('"' + key + '"').length - 1, 2, key);
  }
  for (const code of ['de', 'es', 'fr', 'pl']) {
    const pack = JSON.parse(fs.readFileSync('studio/static/i18n/' + code + '.json', 'utf8'));
    assert.equal(typeof pack['director.linkedTake'], 'string');
    assert.equal(typeof pack['director.produceAngle'], 'string');
  }
});
