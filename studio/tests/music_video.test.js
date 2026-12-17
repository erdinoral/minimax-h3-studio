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

test('only a draft regenerate uses Pika; 768p stays LoRA-free with accelerators', () => {
  const plan = readFunction('function musicRegeneratePlan', 'async function musicPresetLora');
  const draft = plan('draft', 22);
  assert.equal(draft.speedLora, true);
  assert.equal(draft.steps, 6);
  assert.equal(draft.sampler, 'lcm');
  const quality = plan('high', 22);
  assert.equal(quality.speedLora, false);
  assert.equal(quality.steps, 22);
  assert.equal(quality.sampler, 'res_multistep');
  assert.equal(quality.continuum_extendable, false);
  assert.equal(quality.acceleration.spectrum_enabled, true);
  assert.equal(quality.acceleration.sparse_enabled, true);
  assert.equal(quality.acceleration.sage_enabled, true);
});

test('regenerate follows current extendable choice instead of a saved Continuum flag', async () => {
  const plan = readFunction('function musicRegeneratePlan', 'async function musicPresetLora');
  for (const [preset, checked, saved, expected] of [
    ['draft', false, true, false], ['draft', true, false, true], ['high', true, false, true], ['high', false, true, false],
  ]) {
    const sent = [];
    const nodes = { song: { files: [{ name: 'song.wav' }] }, steps: { value: '20' },
      extendable: { checked }, quality: { value: '480' }, seed: { value: '-1' } };
    const scope = { busy: false, restoringWorkspace: false, preset, aspect: '16:9',
      continuumSongAudio: true, source: { duration: 100 }, $: id => nodes[id],
      assertWorkspaceCurrent: async () => {},
      musicAudioWindow: readFunction('function musicAudioWindow', 'const $ = (id) => document.getElementById'),
      upload: async () => ({ filename: 'audio.wav', url: '/audio.wav' }),
      musicRegeneratePlan: plan, updateForm() {},
      window: { H3MusicProduction: { speedLora: async () => ({ lora_name: 'pika', lora_strengths: { pika: 1 } }) } },
      request: async (path, options) => { sent.push({ path, body: JSON.parse(options.body) }); return { id: 'test-job', status: 'queued' }; },
      omitUnusedMusicRefs() {}, editTimeline: { register() {}, showScene() {} },
      musicJobRecords: {}, updateMusicQueueJob() {}, scheduleWorkspaceSave() {}, watch() {},
      finish() {},
    };
    const start = source.indexOf('async regenerate(scene,');
    const end = source.indexOf('    async export(clips)', start);
    vm.runInNewContext('this.run = ({' + source.slice(start, end) + '}).regenerate;', scope);
    await scope.run({ id: 'scene', start: 150, prompt: 'Current prompt', request: {
      continuation_method: 'continuum', continuum_extendable: saved,
      continuum_chunks: 2, duration: 5, continuum_segment_prompts: ['Old first', 'Continue movement'],
      music_video: { duration_sec: 10 },
    } });
    const payload = sent.find(x => x.path === '/api/generate').body;
    assert.equal(payload.continuum_extendable, expected);
    assert.equal(payload.continuum_chunks, 2);
    assert.equal(payload.continuum_segment_prompts[1], 'Continue movement');
    assert.equal(payload.continuum_segment_prompts[0], 'Current prompt');
    assert.equal(payload.music_video.start_sec, 150);
    assert.equal(payload.music_video.duration_sec, 10);
    assert.equal(payload.music_video.audio_offset, 90);
    const accel = sent.find(x => x.path === '/api/h3-acceleration').body;
    assert.deepEqual(accel, { spectrum_enabled: true, sparse_enabled: true, sage_enabled: true });
    assert.equal(payload.sampler, preset === 'draft' ? 'lcm' : 'res_multistep');
    assert.equal(payload.lora_name, preset === 'draft' ? 'pika' : '');
  }
});

test('visual footage may extend beyond the song while sung footage keeps exact timing', () => {
  const window = readFunction('function musicAudioWindow', 'const $ = (id) => document.getElementById');
  assert.equal(JSON.stringify(window(104, 130, 5)), JSON.stringify({ start: 99, end: 104 }));
  assert.equal(JSON.stringify(window(104, 20, 5)), JSON.stringify({ start: 20, end: 25 }));
  assert.throws(() => window(104, 130, 5, true), /singing scene/);
});

test('stale workspace save is rejected without retrying over a newer record', async () => {
  const revisions = new Map([['film', 3]]);
  let body;
  const save = readFunction('async function persistWorkspace', 'async function assertWorkspaceCurrent', {
    workspaceRevisions: revisions,
    request: async (_url, options) => {
      body = JSON.parse(options.body);
      throw Object.assign(new Error('Reload'), { status: 409 });
    },
  });
  await assert.rejects(save('film', { direction: 'Old prompt' }, 'Film'), /Reload/);
  assert.equal(body.expected_revision, 3);
  assert.equal(revisions.get('film'), 3);
});

test('music clips drop pictures the direction says are not used', () => {
  const omit = readFunction('function omitUnusedMusicRefs', 'const $ = (id) => document.getElementById');
  const binding = n => `<Picture ${n}> defines a separate character ${n}; preserve their own face and clothing, do not blend identities. `;
  const payload = omit({
    ref_images: ['a.png', 'b.png', 'c.png', 'd.png'],
    prompt: binding(2) + binding(3) + binding(4) + '<Picture 1> is the performer. Only these two people appear; the alternate outfits in Pictures 3 and 4 are not used.',
    continuum_segment_prompts: [binding(3) + 'Keep going.', 'Continue the clasp.'],
  });
  assert.equal([...payload.ref_images].join(), 'a.png,b.png');
  assert.match(payload.prompt, /<Picture 1>/);
  assert.match(payload.prompt, /<Picture 2>/);
  assert.match(payload.prompt, /Only these two people appear/);
  assert.doesNotMatch(payload.prompt, /<Picture [34]>|character [34]|not used/);
  assert.doesNotMatch(payload.continuum_segment_prompts[0], /<Picture 3>/);
  assert.equal(payload.continuum_segment_prompts[1], 'Continue the clasp.');
});

test('music clips keep the full reference list when no picture is excluded', () => {
  const omit = readFunction('function omitUnusedMusicRefs', 'const $ = (id) => document.getElementById');
  const payload = omit({ ref_images: ['a.png', 'b.png'], prompt: '<Picture 1> and <Picture 2> dance.' });
  assert.equal([...payload.ref_images].join(), 'a.png,b.png');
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

test('24-bit and float wav become 16-bit audio the browser can play', () => {
  const tools = readFunction('function musicWavTools', 'const $ = (id) => document.getElementById')();
  function wav(format, bits, sampleBytes) {
    const bytes = new Uint8Array(44 + sampleBytes.length);
    const view = new DataView(bytes.buffer);
    bytes.set([0x52, 0x49, 0x46, 0x46], 0);
    view.setUint32(4, 36 + sampleBytes.length, true);
    bytes.set([0x57, 0x41, 0x56, 0x45, 0x66, 0x6d, 0x74, 0x20], 8);
    view.setUint32(16, 16, true);
    view.setUint16(20, format, true);
    view.setUint16(22, 1, true);
    view.setUint32(24, 48000, true);
    view.setUint32(28, 48000 * sampleBytes.length, true);
    view.setUint16(32, sampleBytes.length, true);
    view.setUint16(34, bits, true);
    bytes.set([0x64, 0x61, 0x74, 0x61], 36);
    view.setUint32(40, sampleBytes.length, true);
    bytes.set(sampleBytes, 44);
    return bytes;
  }
  const sixteen = wav(1, 16, Uint8Array.of(0x34, 0x12));
  assert.equal(tools.layout(sixteen).playable, true);
  assert.equal(tools.pcm16(sixteen), sixteen);
  const wide = wav(1, 24, Uint8Array.of(0xff, 0xff, 0x7f));
  assert.equal(tools.layout(wide).playable, false);
  const playable = tools.pcm16(wide);
  assert.equal(tools.layout(playable).bits, 16);
  assert.equal(tools.layout(playable).playable, true);
  assert.equal(new DataView(playable.buffer, playable.byteOffset, playable.byteLength).getInt16(44, true), 32767);
  const quiet = wav(3, 32, new Uint8Array(4));
  new DataView(quiet.buffer).setFloat32(44, -1, true);
  assert.equal(new DataView(tools.pcm16(quiet).buffer).getInt16(44, true), -32768);
});
