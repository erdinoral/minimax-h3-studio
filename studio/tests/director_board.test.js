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

test('continuum clip keeps one video and seeks later sections by real durations', () => {
  const timelineApi = loadTimeline();
  const film = {
    film_id: 'film-1',
    duration: 8,
    shots: [
      { id: 'a', durationSec: 4, mode: 't2v' },
      { id: 'b', durationSec: 5, mode: 'continue' },
      { id: 'c', durationSec: 6, mode: 'continue' },
      { id: 'd', durationSec: 3, mode: 't2v' },
    ],
  };
  const jobs = [{
    id: 'clip-1',
    status: 'done',
    film_id: 'film-1',
    shot_id: 'a',
    continuum_scene_ids: ['a', 'b', 'c'],
    duration: 15,
  }];
  const timeline = timelineApi.filmTimeline(film, jobs);
  assert.equal(timeline.clips.length, 2);
  assert.equal(timeline.clips[0].jobId, 'clip-1');
  assert.equal(timeline.clips.filter((clip) => clip.jobId === 'clip-1').length, 1);
  const second = timelineApi.locateShot(timeline, 'b');
  const third = timelineApi.locateShot(timeline, 'c');
  assert.equal(second.local, 4);
  assert.equal(third.local, 9);
  assert.equal(second.film, 4);
  const scaled = timelineApi.filmTimeline({
    ...film,
    shots: film.shots.map((shot) => ({ ...shot, durationSec: 5 })),
  }, jobs);
  assert.equal(timelineApi.locateShot(scaled, 'b').local, 5);
  assert.equal(timelineApi.locateShot(scaled, 'c').local, 10);
  const back = timelineApi.sectionAt(scaled.clips[0], 5.2);
  assert.equal(back.id, 'b');
  assert.equal(timelineApi.sectionAt(scaled.clips[0], 1).id, 'a');
});

test('same shot id on another film does not bind that film clip', () => {
  const timelineApi = loadTimeline();
  const film = { film_id: 'film-a', duration: 5, shots: [{ id: 'shot-a', durationSec: 5 }] };
  const jobs = [
    { id: 'other-film', status: 'done', film_id: 'film-b', shot_id: 'shot-a', duration: 5 },
    { id: 'own-film', status: 'done', film_id: 'film-a', shot_id: 'shot-a', duration: 5 },
    { id: 'unscoped', status: 'done', shot_id: 'shot-a', duration: 5 },
  ];
  const timeline = timelineApi.filmTimeline(film, jobs);
  assert.equal(timeline.clips[0].jobId, 'own-film');
  assert.equal(timelineApi.jobForShot(film.shots[0], jobs.slice(0, 1), film.film_id), null);
});

test('missing media and old shots fall back to project duration without hardcoding five', () => {
  const timelineApi = loadTimeline();
  const film = { film_id: 'old', duration: 8, shots: [{ id: 'old-1', text: 'eski' }] };
  assert.equal(timelineApi.shotSeconds(film.shots[0], film), 8);
  const timeline = timelineApi.filmTimeline(film, []);
  assert.equal(timeline.clips[0].missing, true);
  assert.equal(timeline.duration, 8);
});

test('director board reuses the shared player and queue without opening a modal on select', () => {
  const html = fs.readFileSync('studio/static/index.html', 'utf8');
  const app = fs.readFileSync('studio/static/app.js', 'utf8');
  const css = fs.readFileSync('studio/static/film-workspace.css', 'utf8');
  assert.match(html, /id="director-stage"/);
  assert.match(html, /id="director-player-slot"/);
  assert.match(html, /id="director-queue-slot"/);
  assert.match(html, /id="director-tab-edit"/);
  assert.match(html, /id="director-edit-tools"/);
  assert.match(html, /id="director-queue-menu-btn"/);
  assert.match(html, /data-queue-target="btn-clear-errors"/);
  assert.doesNotMatch(html, /id="cinema-seamless-toggle"/);
  assert.match(html, /id="director-play"/);
  assert.match(html, /data-director-side-tab="rules"/);
  assert.match(html, /id="cinema-asset-stack"[\s\S]*id="cinema-film-rules"/);
  assert.match(html, /id="cinema-pills"[\s\S]*id="cinema-duration"/);
  assert.match(html, /id="btn-cinema-library-toggle"/);
  assert.match(html, /id="director-advanced-toggle"/);
  assert.match(app, /function setDirectorSide/);
  assert.match(css, /object-fit: contain/);
  assert.match(css, /director-split/);
  assert.doesNotMatch(css, /max-height: min\(26vh, 220px\)/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /h3-director-split-/);
  assert.equal((html.match(/id="player"/g) || []).length, 1);
  assert.equal((html.match(/id="job-list"/g) || []).length, 1);
  assert.match(html, /id="music-video-edit-preview"/);
  assert.match(app, /mountDirectorBoard/);
  assert.match(app, /getElementById\("player"\)\?\.closest\("\.zone-player"\)|\$\("player"\)\?\.closest\("\.zone-player"\)/);
  assert.match(app, /getElementById\("job-list"\)\?\.closest\("\.zone-prod"\)|\$\("job-list"\)\?\.closest\("\.zone-prod"\)/);
  assert.match(app, /director-shot-prompt/);
  assert.match(app, /function directorContinuumHtml/);
  assert.match(app, /id="cinema-seamless-toggle"/);
  assert.match(app, /closeDirectorQueueMenu/);
  assert.match(app, /function cinemaEditingField/);
  assert.match(app, /function selectDirectorShot/);
  assert.doesNotMatch(app, /select: \(id\) => \{[\s\S]*openCinemaSceneModal\(id\)/);
  assert.match(css, /body\.ws-director .cinema-grid\.director-board/);
  assert.match(css, /22%/);
  assert.match(css, /body\.ws-director \.film-shot-strip small/);
  assert.match(css, /body\.ws-director\.director-left-open \.cinema-panel \.cinema-grid\.director-board > \.cinema-col-stack/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /clock\(filmTime\) \+ ' \/ ' \+ clock\(timeline\.duration\)/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /clock\(local\) \+ ' \/ ' \+ clock\(clipDuration\)/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /if \(activeShot\) chapter = chapterOf\(activeShot\)/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /keptVideos\.get/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /stripPosters/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /function toggleDirectorPlayback/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /video\.addEventListener\('click'/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /function paintDirectorTools/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /function directorExtrasHtml/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-edit-menu="project"|editMenu\('project'/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-film="produce-takes"/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-film="concat-chapter"/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-film="library"/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-film="save-lib"/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-film="approve"/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-edit-menu="more"/);
  assert.match(css, /director-edit-menu-pop/);
  const extraBar = css.match(/body\.ws-director \.director-edit-extra \{[^}]+\}/);
  assert.ok(extraBar);
  assert.match(extraBar[0], /overflow: visible/);
  assert.doesNotMatch(extraBar[0], /overflow-x:\s*auto/);
  assert.match(css, /body\.ws-director \.film-shot-strip \{[^}]*overflow-x: auto/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /director\.editProject/);
  assert.match(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), /data-film="duplicate"/);
  assert.match(css, /director-edit-tools/);
  assert.match(css, /director-queue-menu-pop/);
  assert.match(css, /director-continuum-heading/);
  assert.match(css, /#director-queue-slot \.job-list/);
  assert.match(css, /#director-queue-slot:not\(\[hidden\]\)/);
  assert.match(css, /#progress-wrap:not\(\.hidden\)/);
  assert.doesNotMatch(css, /#progress-wrap,\s*body\.ws-director \.director-player-slot #prod-info \{\s*display: none !important;/);
  assert.match(css, /height: 31px/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /director\.shotMenu/);
  assert.match(app, /ws-director"\)\) return;/);
  assert.match(fs.readFileSync('studio/static/i18n.js', 'utf8'), /director\.missingMedia/);
});

test('selecting a shot does not start production', () => {
  const handlers = {};
  const host = {
    innerHTML: '',
    contains: () => false,
    querySelector: () => null,
  };
  const document = {
    activeElement: null,
    body: { classList: { contains: () => false } },
    addEventListener: (name, handler) => { handlers[name] = handler; },
    getElementById: (id) => (id === 'film-workspace' ? host : null),
    querySelectorAll: () => [],
  };
  const window = { t: (key) => key, h3Lang: () => 'en' };
  vm.runInNewContext(fs.readFileSync('studio/static/film-workspace.js', 'utf8'), { document, window });
  let produced = 0;
  const film = {
    film_id: 'film-1',
    duration: 7,
    shots: [
      { id: 's1', chapter: 'Bölüm 1', text: 'Birinci uzun prompt '.repeat(20), mode: 't2v', bindings: [], review: 'draft' },
      { id: 's2', chapter: 'Bölüm 1', text: 'Ikinci', mode: 'continue', bindings: [], review: 'draft' },
    ],
    characters: [], creatures: [], vehicles: [], locations: [],
  };
  const workspace = window.createFilmWorkspace({
    get: () => film,
    jobs: () => [],
    saveStatus: () => 'Saved',
    filter: () => {},
    select: () => {},
    produce: async () => { produced += 1; },
    toast: () => {},
    save: async () => {},
  });
  workspace.render();
  workspace.select('s2');
  assert.equal(workspace.active(), 's2');
  assert.equal(produced, 0);
  assert.match(host.innerHTML, /Ikinci|Shot 2|Çekim 2|s2/);
});
