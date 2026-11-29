const { test } = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync('studio/static/music-video.js', 'utf8');

function readFunction(start, end, globals = {}) {
  const scope = { ...globals };
  vm.runInNewContext(source.slice(source.indexOf(start), source.indexOf(end, source.indexOf(start))) + '\nthis.result = ' + start.match(/function (\w+)/)[1] + ';', scope);
  return scope.result;
}
const prompt = readFunction('function musicVisualPrompt', '// End music visual contract.');

test('lyric selection follows timestamps, blank clears, and reverse seeks', () => {
  const at = readFunction('function musicLyricAt', 'function musicLyricClock');
  const lines = [{ time: 1.12, text: 'First' }, { time: null, text: 'Untimed' },
    { time: 23.16, text: 'Second' }, { time: 25, text: '' }];
  assert.equal(at(lines, 0), -1);
  assert.equal(at(lines, 1.12), 0);
  assert.equal(at(lines, 24), 2);
  assert.equal(at(lines, 25), 3);
  assert.equal(at(lines, 2), 0);
});

test('result lyrics use the scene song start, independently of trimmed audio playback offset', () => {
  const clock = readFunction('function musicLyricClock', 'function musicSingingPrompt');
  assert.equal(clock('workspace', 57.5, 0, 55), 57.5);
  assert.equal(clock('result', 0, 2.5, 55), 57.5);
  assert.equal(clock('result', 70, 0, 55), 55);
});

test('Continuum singing uses an advancing driving song without an unbound Audio label', () => {
  const result = prompt(true, 'continuum', 'realistic', 'Cabin performance', true);
  assert.match(result.prompt, /driving audio/);
  assert.match(result.prompt, /Do not restart the song/);
  assert.doesNotMatch(result.prompt, /<Audio/);
});

test('singing removes the saved system instruction that forbids lip sync', () => {
  const clean = readFunction('function musicSingingPrompt', 'function musicRequestFromJob');
  const text = 'Cabin.\nSILENT VISUAL ONLY for music video: no spoken dialogue, no singing lipsync, no generated music, no sound effects, no diegetic audio description. Picture-only cinematic performance; final song will be muxed later. One continuous shot, no cuts, no dialogue, silent.';
  assert.equal(clean(text), 'Cabin.');
});

test('scene-only song clips use soundtrack mood without a missing picture or lip-sync target', () => {
  const result = prompt(false, 'normal', 'realistic', 'An empty rainy street');
  assert.match(result.prompt, /<Audio 1>/);
  assert.match(result.prompt, /An empty rainy street/);
  assert.doesNotMatch(result.prompt, /<Picture|mouth movements|singing/);
});

test('scene-only Continuum carries scene geography rather than a nonexistent performer reference', () => {
  const result = prompt(false, 'continuum', 'cinematic', 'Clouds over a mountain');
  assert.doesNotMatch(result.prompt + result.sectionPrefix + result.context, /<Picture|<Audio|same performer/);
  assert.match(result.context, /scene geography/);
});

test('performer clips retain identity and audio-driven singing', () => {
  const result = prompt(true, 'normal', 'realistic', 'A singer on stage', true);
  assert.match(result.prompt, /<Picture 1>/);
  assert.match(result.prompt, /mouth movements/);
  assert.match(result.sectionPrefix, /same performer/);
});

test('player progress reflects real job state, including completion and failure', () => {
  const nodes = {};
  const $ = id => nodes[id] ||= { style: {}, dataset: {}, parentElement: {}, setAttribute(name, value) { this[name] = value; } };
  const progress = readFunction('function showStageProgress', 'function translate', { $, window: {}, strings: () => ({ queued: 'Queued', rendering: 'Rendering' }) });
  progress({ status: 'running', progress: 42, progress_label: 'Sampling 4/8' });
  assert.equal($('progress-fill').style.width, '42%');
  assert.equal($('progress-track')['aria-valuenow'], '42');
  assert.equal($('progress-label').textContent, 'Sampling 4/8');
  progress({ status: 'done', progress: 91 });
  assert.equal($('progress-pct').textContent, '100%');
  progress({ status: 'error', error: 'Out of memory' });
  assert.equal($('progress-label').textContent, 'Out of memory');
  progress(null);
  assert.equal($('progress').hidden, false);
  assert.equal($('progress-track').parentElement.hidden, true);
  assert.equal($('progress-label').textContent, 'Ready');
  assert.equal($('progress-fill').style.width, '0%');
  progress({ status: 'running', progress: 10 });
  assert.equal($('progress-track').parentElement.hidden, false);
});
