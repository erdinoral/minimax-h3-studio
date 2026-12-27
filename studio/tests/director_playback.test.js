const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const { test } = require('node:test');

function loadTimeline() {
  const window = {};
  vm.runInNewContext(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), {
    window,
    document: {
      activeElement: null,
      addEventListener() {},
      getElementById() { return null; },
    },
  });
  return window.H3DirectorTimeline;
}

function fixture() {
  const film = {
    film_id: 'film-edit',
    duration: 5,
    shots: [
      { id: 'c1', chapter: 'A', durationSec: 5, selected_job: 'src-1', mode: 't2v' },
      { id: 'c2', chapter: 'A', durationSec: 5, selected_job: 'src-2', mode: 't2v' },
      { id: 'c3', chapter: 'A', durationSec: 5, selected_job: 'src-3', mode: 't2v' },
      { id: 'c4', chapter: 'A', durationSec: 5, selected_job: 'src-4', mode: 't2v' },
      { id: 'c5', chapter: 'A', durationSec: 5, selected_job: 'src-link', mode: 't2v' },
      { id: 'c6', chapter: 'A', durationSec: 5, selected_job: 'src-link', mode: 'continue' },
    ],
  };
  const jobs = [
    { id: 'src-1', status: 'done', film_id: 'film-edit', shot_id: 'c1', duration: 5, title: 'Same title' },
    { id: 'src-2', status: 'done', film_id: 'film-edit', shot_id: 'c2', duration: 5, title: 'Same title' },
    { id: 'src-3', status: 'done', film_id: 'film-edit', shot_id: 'c3', duration: 5, title: 'Same title' },
    { id: 'src-4', status: 'done', film_id: 'film-edit', shot_id: 'c4', duration: 5, title: 'Same title' },
    {
      id: 'src-link',
      status: 'done',
      film_id: 'film-edit',
      shot_id: 'c5',
      continuum_scene_ids: ['c5', 'c6'],
      duration: 10,
      title: 'Same title',
    },
    { id: 'alt-c1', status: 'done', film_id: 'film-edit', shot_id: 'c1', duration: 5, title: 'Same title' },
  ];
  return { film, jobs };
}

test('edit timeline uses six cards, five sources, and thirty seconds', () => {
  const timelineApi = loadTimeline();
  const { film, jobs } = fixture();
  const cards = film.shots.length;
  const timeline = timelineApi.filmTimeline(film, jobs, { scope: 'film' });
  const sources = [...new Set(timeline.clips.map((clip) => clip.jobId).filter(Boolean))];
  assert.equal(cards, 6);
  assert.equal(timeline.clips.length, 5);
  assert.equal(sources.length, 5);
  assert.equal(timeline.duration, 30);
  assert.equal(typeof timelineApi.locateFilmTime, 'function');
  const at25 = timelineApi.locateFilmTime(timeline, 25);
  const at24 = timelineApi.locateFilmTime(timeline, 24.2);
  assert.equal(at24.clip.jobId, 'src-link');
  assert.equal(at25.clip.jobId, 'src-link');
  assert.equal(at25.section.id, 'c6');
  assert.equal(at24.section.id, 'c5');
  assert.ok(Math.abs(at25.local - 5) < 0.001);
  const at27 = timelineApi.locateFilmTime(timeline, 27);
  assert.equal(at27.clip.jobId, 'src-link');
  assert.ok(Math.abs(at27.local - 7) < 0.001);
  assert.equal(at27.section.start, 5);
});

test('linked cards keep real source in and out instead of wrapping', () => {
  const timelineApi = loadTimeline();
  const { film, jobs } = fixture();
  const timeline = timelineApi.filmTimeline(film, jobs, { scope: 'film' });
  const linked = timeline.clips.find((clip) => clip.jobId === 'src-link');
  assert.equal(linked.sections[0].start, 0);
  assert.equal(linked.sections[0].end, 5);
  assert.equal(linked.sections[1].start, 5);
  assert.equal(linked.sections[1].end, 10);
  const next = timelineApi.nextClip(timeline, linked.key);
  assert.equal(next, null);
});

test('main strip keeps every film shot while chapter playback stays scoped', () => {
  const js = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
  const css = fs.readFileSync('studio/static/film-workspace.css', 'utf8');
  const app = fs.readFileSync('studio/static/app.js', 'utf8');
  assert.match(js, /const stripShots = film\.shots \|\| \[\]/);
  assert.doesNotMatch(js, /const stripShots = v2Timeline \? \(film\.shots \|\| \[\]\) : visible/);
  assert.match(js, /function stripTimeline\(\)/);
  assert.match(js, /scope: 'film'/);
  assert.match(js, /playScope === 'film'/);
  assert.match(js, /function followSection/);
  assert.match(js, /revealTimelineShot\(sectionId\)/);
  assert.match(css, /#cinema-shots \.cinema-shot:hover/);
  assert.match(css, /#cinema-shots \.cinema-shot:focus-visible/);
  assert.match(app, /tabindex="0"/);
  assert.match(app, /selectDirectorShot\(first\.id\)/);
});

test('chapter scope stays on the active chapter until whole film is chosen', () => {
  const timelineApi = loadTimeline();
  const film = {
    film_id: 'film-chapters',
    duration: 5,
    shots: [
      { id: 'a1', chapter: 'A', durationSec: 5, selected_job: 'ja' },
      { id: 'b1', chapter: 'B', durationSec: 5, selected_job: 'jb' },
      { id: 'c1', chapter: 'C', durationSec: 5, selected_job: 'jc' },
    ],
  };
  const jobs = [
    { id: 'ja', status: 'done', film_id: 'film-chapters', shot_id: 'a1', duration: 5 },
    { id: 'jb', status: 'done', film_id: 'film-chapters', shot_id: 'b1', duration: 5 },
    { id: 'jc', status: 'done', film_id: 'film-chapters', shot_id: 'c1', duration: 5 },
  ];
  const chapter = timelineApi.filmTimeline(film, jobs, { scope: 'chapter', chapter: 'B' });
  const whole = timelineApi.filmTimeline(film, jobs, { scope: 'film' });
  assert.equal(chapter.clips.map((clip) => clip.jobId).join(','), 'jb');
  assert.equal(chapter.duration, 5);
  assert.equal(whole.duration, 15);
  assert.equal(whole.clips.length, 3);
});

test('disabled shots and unselected alternatives stay out of the edit', () => {
  const timelineApi = loadTimeline();
  const { film, jobs } = fixture();
  film.shots[1].enabled = false;
  const timeline = timelineApi.filmTimeline(film, jobs, { scope: 'film' });
  assert.equal(timeline.clips.some((clip) => clip.jobId === 'src-2'), false);
  assert.equal(timeline.clips.some((clip) => clip.jobId === 'alt-c1'), false);
  assert.equal(timeline.duration, 25);
});

test('missing director link recovers by film shot job ids and never by title', () => {
  const timelineApi = loadTimeline();
  const film = {
    film_id: 'film-edit',
    duration: 5,
    shots: [{ id: 'c1', durationSec: 5, selected_job: 'src-1', title: 'Same title' }],
  };
  const jobs = [
    { id: 'other', status: 'done', film_id: 'film-other', shot_id: 'c1', duration: 5, title: 'Same title' },
    { id: 'src-1', status: 'done', shot_id: 'c1', duration: 5, title: 'Same title' },
    { id: 'titled', status: 'done', film_id: 'film-edit', shot_id: 'other-shot', duration: 5, title: 'Same title' },
  ];
  const recovered = timelineApi.jobForShot(film.shots[0], jobs, film.film_id, {
    gallery: [{ id: 'src-1', film_id: 'film-edit', shot_id: 'c1' }],
  });
  assert.equal(recovered && recovered.id, 'src-1');
  const byTitle = timelineApi.jobForShot(
    { id: 'c1', selected_job: '', title: 'Same title' },
    jobs.filter((job) => job.id !== 'src-1'),
    film.film_id,
  );
  assert.equal(byTitle, null);
});

test('director transport offers shot and edit playback with edit as the default', () => {
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  const js = fs.readFileSync('studio/static/film-workspace.js', 'utf8');
  const i18n = fs.readFileSync('studio/static/i18n.js', 'utf8');
  assert.match(html, /id="director-play-shot"/);
  assert.match(html, /id="director-play-edit"/);
  assert.match(html, /id="director-restart"/);
  assert.match(html, /class="chip on" id="director-play-edit"/);
  assert.match(js, /playMode\s*=\s*'edit'/);
  assert.match(js, /addEventListener\('ended'/);
  assert.match(js, /function seekFilmTime|locateFilmTime/);
  assert.match(i18n, /"director.playShot"/);
  assert.match(i18n, /"director.playEdit"/);
  assert.match(i18n, /"director.restart"/);
  assert.match(i18n, /"director.skipClip"/);
  for (const lang of ['de', 'es', 'fr', 'pl']) {
    const pack = fs.readFileSync(`studio/static/i18n/${lang}.json`, 'utf8');
    assert.match(pack, /"director.playShot"/);
    assert.match(pack, /"director.playEdit"/);
  }
});
