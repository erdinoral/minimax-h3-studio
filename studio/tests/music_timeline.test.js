const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createModel } = require('../static/music-timeline.js');
const spec = (id, start = 0) => ({ id, start, duration: 15, prompt: 'A lake', request: { duration: 5, continuum_chunks: 3, music_video: { duration_sec: 15 } } });
const done = id => ({ id, status: 'done', progress: 100, output: { url: `/api/clips/${id}/video` } });

test('new scenes append at the previous boundary; repeated events do not duplicate takes', () => {
  const m = createModel(); m.register({ id: 'a' }, spec('s1'));
  m.register({ id: 'b' }, spec('s2', m.end())); m.update([done('a'), done('b')]);
  assert.equal(m.end(), 30); assert.equal(m.at(15).id, 's2');
  m.register({ id: 'a' }, {}, 's1'); assert.equal(m.scenes[0].takes.length, 1);
  assert.deepEqual(m.exportClips().map(c => c.start), [0, 15]);
});
test('regeneration preserves timing, the previous selected take and the next scene', () => {
  const m = createModel(); m.register({ id: 'a' }, spec('s1')); m.update([done('a')]);
  m.register({ id: 'b' }, spec('s2', 15)); m.update([done('b')]);
  m.register({ id: 'new' }, {}, 's1'); m.update([done('new')]);
  assert.equal(m.scenes[0].selectedTakeId, 'a'); assert.equal(m.scenes[1].start, 15);
  m.choose('s1', 'new'); assert.equal(m.exportClips()[0].job_id, 'new');
  assert.equal(m.scenes[0].takes.length, 2);
});
test('trim and reorder are explicit; saved projects retain alternatives and generation settings', () => {
  const m = createModel(); m.register({ id: 'a' }, spec('s1')); m.register({ id: 'b' }, spec('s2', 15));
  m.update([done('a'), done('b')]);
  m.edit('s1', { name: 'Lake', prompt: 'A different camera', duration: 10, trimIn: 2 });
  assert.equal(m.scenes[1].start, 10); assert.equal(m.exportClips()[0].trim_in, 2);
  const restored = createModel(m.snapshot()); assert.deepEqual(restored.snapshot(), m.snapshot());
  restored.move('s2', -1); assert.deepEqual(restored.scenes.map(s => s.start), [0, 15]);
  assert.equal(restored.at(15).prompt, 'A different camera');
  assert.throws(() => restored.edit('s1', { prompt: 'A lake', duration: 15, trimIn: 5 }), /exceeds/);
  assert.throws(() => restored.edit('s1', { prompt: ' ', duration: 10, trimIn: 0 }), /prompt first/);
});
test('a running progress tick does not rebuild the scene', () => {
  const m = createModel();
  m.register({ id: 'a' }, spec('s1'));
  m.selectedTake(m.scenes[0]).trimIn = 1.5;
  m.register({ id: 'b' }, { replacePrevious: true, prompt: 'A lake' }, 's1');
  assert.equal(m.scenes[0].selectedTakeId, 'a');
  assert.equal(m.scenes[0].takes.at(-1).trimIn, 1.5);
  assert.equal(m.scenes[0].start, 0);
  assert.equal(m.update([{ id: 'a', status: 'running', progress: 10 }]), 'progress');
  assert.equal(m.update([{ id: 'a', status: 'running', progress: 40 }]), 'progress');
  assert.equal(m.update([{ id: 'a', status: 'done', progress: 100, output: { url: '/v.mp4' } }]), 'structural');
  assert.equal(m.selectedTake(m.scenes[0]).url, '/v.mp4');
  assert.equal(m.update([{ id: 'a', status: 'done', progress: 100, output: { url: '/v.mp4' } }]), '');
});

test('continue queues only scenes that are not already finished at the selected quality', () => {
  const m = createModel();
  m.register({ id: 'a' }, spec('s1'));
  m.register({ id: 'b' }, spec('s2', 15));
  m.register({ id: 'c' }, spec('s3', 30));
  m.update([done('a'), done('b'), { id: 'c', status: 'cancelled' }]);
  m.scenes[0].request.quality = '1088';
  m.scenes[0].request.steps = 20;
  m.scenes[1].request.quality = '480';
  m.scenes[1].request.steps = 6;
  const remaining = m.scenesToQueue({ quality: '1088', steps: 20, resume: true });
  assert.deepEqual(remaining.map(scene => scene.id), ['s2', 's3']);
  assert.equal(m.scenesToQueue({ quality: '1088', steps: 20, resume: false }).length, 3);
});

test('pending takes cannot replace a ready selection or be exported as completed media', () => {
  const m = createModel(); m.register({ id: 'a' }, spec('s1'));
  assert.throws(() => m.choose('s1', 'a'), /not ready/);
  assert.throws(() => m.exportClips(), /not ready/);
  m.update([{ id: 'a', status: 'error', error: 'OOM' }]);
  assert.equal(m.scenes[0].takes[0].error, 'OOM');
});

test('drag reorder packs the sequence from the dropped position', () => {
  const m = createModel();
  m.register({ id: 'a' }, spec('s1'));
  m.register({ id: 'b' }, spec('s2', 15));
  m.register({ id: 'c' }, spec('s3', 30));
  m.reorder('s3', 0);
  assert.deepEqual(m.scenes.map(s => s.id), ['s3', 's1', 's2']);
  assert.deepEqual(m.scenes.map(s => s.start), [0, 15, 30]);
  m.reorder('s1', 2);
  assert.deepEqual(m.scenes.map(s => s.id), ['s3', 's2', 's1']);
  assert.equal(m.at(30).id, 's1');
});

test('removing a scene closes its slot without deleting the remaining takes', () => {
  const m = createModel(); m.register({ id: 'a' }, spec('s1')); m.register({ id: 'b' }, spec('s2', 15));
  m.update([done('a'), done('b')]);
  m.remove('s1');
  assert.equal(m.scenes.length, 1); assert.equal(m.scenes[0].start, 0);
  assert.equal(m.selectedTake(m.scenes[0]).id, 'b');
  assert.equal(m.exportClips()[0].job_id, 'b');
});
