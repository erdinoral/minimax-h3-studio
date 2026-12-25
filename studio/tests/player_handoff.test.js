const assert = require('node:assert/strict');
const fs = require('node:fs');
const { test } = require('node:test');

const app = fs.readFileSync('studio/static/app.js', 'utf8');
const film = fs.readFileSync('studio/static/film-workspace.js', 'utf8');

test('scene playback clears a director poster left on the shared player', () => {
  const show = app.slice(app.indexOf('function showPlayerVideo'), app.indexOf('function playerVideoItems'));
  const clear = app.slice(app.indexOf('function clearPlayer'), app.indexOf('function productionOrderCmp'));
  assert.match(show, /player\.removeAttribute\("poster"\)/);
  assert.match(clear, /player\.removeAttribute\("poster"\)/);
});

test('leaving director releases the shared player and restores the scene clip', () => {
  assert.match(film, /function releaseDirectorPlayer/);
  assert.match(film, /releasePlayer: releaseDirectorPlayer/);
  assert.match(film, /h3-workspace[\s\S]*releaseDirectorPlayer/);
  assert.match(film, /currentSrc\.includes\(located\.clip\.jobId\)/);
  assert.match(app, /filmWorkspace\.releasePlayer/);
  assert.match(app, /previous === "director" && next !== "director"/);
});
