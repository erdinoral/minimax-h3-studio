/* Film workspace: selections are explicit; imported Markdown is data only. */
(function (root) {
  function shotSeconds(shot, film) {
    const own = Number(shot && (shot.durationSec ?? shot.duration));
    if (Number.isFinite(own) && own > 0) return own;
    const fallback = Number(film && film.duration);
    return Number.isFinite(fallback) && fallback > 0 ? fallback : 0;
  }
  function chapterKey(shot) {
    return String((shot && shot.chapter) || '').trim();
  }
  function jobForShot(shot, jobs, filmId, options) {
    const id = String(shot && shot.id || '');
    const selected = String(shot && shot.selected_job || '');
    const gallery = (options && options.gallery) || [];
    const covers = (job) => String(job.shot_id || '') === id || (job.continuum_scene_ids || []).map(String).includes(id);
    const galleryRow = (job) => gallery.find((item) => item && String(item.id || '') === String(job && job.id || ''));
    const filmOk = (job) => {
      if (!filmId) return true;
      const jobFilm = String(job.film_id || '');
      if (jobFilm === String(filmId)) return true;
      if (jobFilm) return false;
      if (!selected || String(job.id || '') !== selected || !covers(job)) return false;
      const row = galleryRow(job);
      if (!row) return true;
      const rowFilm = String(row.film_id || '');
      const rowShot = String(row.shot_id || '');
      if (rowFilm && rowFilm !== String(filmId)) return false;
      if (rowShot && rowShot !== id && !(job.continuum_scene_ids || []).map(String).includes(id)) return false;
      return true;
    };
    const list = (jobs || []).filter((job) => job && filmOk(job));
    const done = list.filter((job) => covers(job) && (!job.status || job.status === 'done'));
    return done.find((job) => job.id === selected) || done.sort((a, b) => Number(b.created_at || b.done_at || 0) - Number(a.created_at || a.done_at || 0))[0] || null;
  }
  function clipSections(job, shots, film) {
    const ids = (job && job.continuum_scene_ids && job.continuum_scene_ids.length > 1)
      ? job.continuum_scene_ids.map(String)
      : [String((job && job.shot_id) || '')].filter(Boolean);
    const sections = ids.map((id) => {
      const shot = (shots || []).find((item) => String(item.id) === id) || { id };
      return { id, duration: shotSeconds(shot, film) };
    });
    const planned = sections.reduce((sum, item) => sum + item.duration, 0);
    const chunk = Number(job && job.continuum_chunk_seconds);
    const chunks = Number(job && (job.continuum_prompts?.length || job.native_context_chunks || (job.continuum_scene_ids || []).length));
    const media = Number(job && (job.duration || job.planned_duration || job.video_duration)) || (chunk > 0 && chunks > 0 ? chunk * chunks : 0);
    const scale = planned > 0 && Number.isFinite(media) && media > 0 ? media / planned : 1;
    let cursor = 0;
    return sections.map((item) => {
      const start = cursor;
      const duration = item.duration * scale;
      cursor += duration;
      return { id: item.id, start, duration, end: cursor };
    });
  }
  function filmTimeline(film, jobs, options) {
    const opts = options || {};
    const scope = opts.scope || 'film';
    let shots = ((film && film.shots) || []).filter((shot) => shot && shot.enabled !== false);
    if (scope === 'chapter' && opts.chapter) {
      const wanted = String(opts.chapter);
      shots = shots.filter((shot) => {
        const name = chapterKey(shot);
        return !name || name === wanted;
      });
    }
    if (scope === 'shot' && opts.shotId) {
      const activeId = String(opts.shotId);
      const activeShot = shots.find((shot) => String(shot.id) === activeId);
      const job = activeShot ? jobForShot(activeShot, jobs, film && film.film_id, opts) : null;
      const linked = job && job.continuum_scene_ids && job.continuum_scene_ids.length > 1
        ? job.continuum_scene_ids.map(String)
        : [activeId];
      shots = shots.filter((shot) => linked.includes(String(shot.id)));
    }
    const clips = [];
    const seen = new Set();
    let filmCursor = 0;
    shots.forEach((shot) => {
      const job = jobForShot(shot, jobs, film && film.film_id, opts);
      const key = job ? 'job:' + job.id : 'shot:' + shot.id;
      if (seen.has(key)) return;
      seen.add(key);
      const sections = job ? clipSections(job, shots, film) : [{ id: String(shot.id), start: 0, duration: shotSeconds(shot, film), end: shotSeconds(shot, film) }];
      const duration = sections.length ? sections[sections.length - 1].end : shotSeconds(shot, film);
      clips.push({ key, jobId: job ? job.id : '', missing: !job, start: filmCursor, duration, sections, shotIds: sections.map((item) => item.id) });
      filmCursor += duration;
    });
    return { clips, duration: filmCursor };
  }
  function locateShot(timeline, shotId) {
    const id = String(shotId || '');
    for (const clip of timeline.clips || []) {
      const section = (clip.sections || []).find((item) => item.id === id);
      if (section) return { clip, section, local: section.start, film: clip.start + section.start };
    }
    return null;
  }
  function locateFilmTime(timeline, filmTime) {
    const clips = (timeline && timeline.clips) || [];
    if (!clips.length) return null;
    const limit = Number(timeline.duration) || 0;
    const time = Math.max(0, Math.min(Number(filmTime) || 0, Math.max(0, limit - 0.001)));
    const clip = clips.find((item, index) => time + 0.001 < item.start + item.duration || index === clips.length - 1) || clips[clips.length - 1];
    const local = Math.max(0, Math.min(clip.duration, time - clip.start));
    const section = sectionAt(clip, local);
    return { clip, section, local, film: clip.start + local };
  }
  function nextClip(timeline, clipKey) {
    const clips = (timeline && timeline.clips) || [];
    const index = clips.findIndex((clip) => clip.key === clipKey);
    if (index < 0) return null;
    return clips[index + 1] || null;
  }
  function sectionAt(clip, localTime) {
    const time = Number(localTime) || 0;
    const sections = (clip && clip.sections) || [];
    return sections.find((item, index) => time + 0.001 < item.end || index === sections.length - 1) || null;
  }
  root.H3DirectorTimeline = { shotSeconds, jobForShot, clipSections, filmTimeline, locateShot, locateFilmTime, nextClip, sectionAt };
})(typeof window !== 'undefined' ? window : globalThis);

window.createFilmWorkspace = function (api) {
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let sceneFilter = '';
  let takeCount = 1;
  let takeMode = 'seed';
  let takeVarySeed = false;
  let chapter = '', filmId = '', active = '', importData = null;
  const cameras = [['static', 'camStatic'], ['push in', 'camDollyIn'], ['pull out', 'camDollyOut'], ['arc', 'camOrbit'], ['pedestal up', 'camCrane'], ['handheld', 'camHandheld']];
  const history = [];
  const future = [];
  let host;
  let boundPlayer = '';
  let pendingSeek = null;
  let editTab = 'edit';
  let editNarrow = false;
  let openEditMenu = '';
  let takeRowOpen = false;
  let previewJobId = '';
  let playMode = 'edit';
  let playScope = 'chapter';
  let playToken = 0;
  let wantPlay = false;
  let scrubbing = false;
  let heldFilmTime = null;
  let previewReturnTime = null;
  let endedKey = '';
  let preloadUrl = '';
  let takePayload = null;
  let takeFetchToken = 0;
  let takeShotKey = '';
  let takeFetchKey = '';
  let newTakeOpen = false;
  let newTakeMode = 'same_angle';
  let newTakeCount = 1;
  let framingId = 'over_shoulder';
  let movementId = 'static';
  let takePlan = null;
  let cameraCatalog = null;
  let takeProduceLock = false;
  let takeStatus = '';
  const stripPosters = new Map();
  const groups = [['characters', 'characters'], ['creatures', 'creatures'], ['vehicles', 'vehicles'], ['locations', 'locations']];
  const w = key => window.t(`film.ws.${key}`);
  const wn = (key, n) => w(key).replace('{n}', String(n));
  const defaultChapter = () => wn('chapterDefault', 1);
  const chapterDisplay = name => {
    const match = /^(?:Bölüm|Chapter|Sahne) (\d+)$/.exec(name);
    return match ? wn('chapterDefault', match[1]) : name;
  };
  const clone = x => JSON.parse(JSON.stringify(x));
  const assets = () => groups.flatMap(([key]) => (api.get()[key] || []).map(a => ({...a, kind:key.slice(0,-1)})));
  const snapshot = a => { const snap=clone(a); const parent=assets().find(x=>x.id===a.identity_id && x.id!==a.id); if(parent)snap.identity_reference=clone(parent); return snap; };
  const shot = () => api.get().shots.find(s => s.id === active);
  const chapterOf = s => String(s.chapter || '').trim() || defaultChapter();
  const busy = s => (api.jobs() || []).some(j => (j.shot_id === s.id || (j.continuum_scene_ids || []).includes(s.id)) && String(j.film_id || '') === String(api.get().film_id || '') && ['queued','running','processing','uploading'].includes(j.status));
  const reviewLabel = s => s.review === 'approved' ? w('approved') : busy(s) ? w('producing') : s.review === 'review' || s.review === 'producing' ? w('review') : w('draft');
  const timelineApi = () => window.H3DirectorTimeline;
  function galleryItems() {
    return typeof api.gallery === 'function' ? (api.gallery() || []) : [];
  }
  function chapterNames(film) {
    return [...new Set(((film && film.shots) || []).map(chapterOf))];
  }
  function editTimeline() {
    const film = playbackFilm();
    const names = chapterNames(film);
    const scope = playMode === 'shot'
      ? 'shot'
      : (playScope === 'film' || names.length < 2 ? 'film' : 'chapter');
    return timelineApi().filmTimeline(film, api.jobs() || [], {
      scope,
      chapter,
      shotId: active,
      gallery: galleryItems(),
    });
  }
  function stripTimeline() {
    const film = playbackFilm();
    return timelineApi().filmTimeline(film, api.jobs() || [], {
      scope: 'film',
      gallery: galleryItems(),
    });
  }
  function revealTimelineShot(shotId) {
    if (!shotId || typeof document.querySelector !== 'function') return;
    const card = document.querySelector('#film-workspace [data-shot="' + shotId + '"], #v2-timeline-dock [data-shot="' + shotId + '"]');
    if (card && typeof card.scrollIntoView === 'function') card.scrollIntoView({ inline: 'nearest', block: 'nearest' });
  }
  function currentFilmTime() {
    const video = player();
    const timeline = editTimeline();
    const located = timelineApi().locateShot(timeline, active);
    const local = video && boundPlayer ? (video.currentTime || 0) : (located ? located.local : 0);
    return located ? located.clip.start + local : local;
  }
  function clock(seconds) {
    const total = Math.max(0, Number(seconds) || 0);
    return String(Math.floor(total / 60)).padStart(2, '0') + ':' + String(Math.floor(total % 60)).padStart(2, '0');
  }
  function player() { return document.getElementById('player'); }
  function releasePlayerMedia(video) {
    if (!video) return;
    video.pause();
    video.removeAttribute('src');
    video.removeAttribute('poster');
    video.load();
  }
  function releaseDirectorPlayer() {
    const video = player();
    const claimed = !!boundPlayer;
    boundPlayer = '';
    pendingSeek = null;
    if (!video) return claimed;
    const hadPoster = !!video.getAttribute('poster');
    if (!claimed && !hadPoster) return false;
    video.pause();
    video.removeAttribute('poster');
    if (claimed) {
      video.removeAttribute('src');
      video.load();
    }
    return claimed;
  }
  function checkpoint() { history.push(clone(api.get().shots)); future.length = 0; if (history.length > 30) history.shift(); }
  function serverHistory() { return (api.get() && api.get().edit_history) || {}; }
  function canUndo() { return history.length > 0 || ((serverHistory().past || []).length > 0); }
  function canRedo() { return future.length > 0 || ((serverHistory().future || []).length > 0); }
  async function applyHistory(path) {
    const response = await fetch(path, { method: 'POST' });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'history');
    if (data && data.shots) api.get().shots = data.shots;
    if (data && data.edit_history) api.get().edit_history = data.edit_history;
    previewJobId = '';
    takePayload = null;
    await save();
  }
  async function save() { await api.save(); render(); }
  /** Native window.prompt mangles Turkish on some Windows/WebView builds — use UTF-8 HTML dialog. */
  function askText(title, value) {
    return new Promise(resolve => {
      const dialog = document.createElement('dialog');
      dialog.className = 'film-import-dialog';
      dialog.innerHTML = `<h2>${esc(title)}</h2><label>${esc(title)}<input id="film-ask-text" value="${esc(value || '')}"></label><button data-ask="cancel" type="button">${esc(window.t('cinema.sceneCancel'))}</button><button data-ask="ok" type="button">${esc(w('ok'))}</button>`;
      let done = false;
      const finish = (result) => {
        if (done) return;
        done = true;
        dialog.close();
        dialog.remove();
        resolve(result);
      };
      dialog.addEventListener('cancel', ev => { ev.preventDefault(); finish(null); });
      dialog.addEventListener('click', ev => {
        const act = ev.target.dataset?.ask;
        if (act === 'cancel') finish(null);
        if (act === 'ok') finish(dialog.querySelector('#film-ask-text')?.value || '');
      });
      dialog.addEventListener('keydown', ev => {
        if (ev.key === 'Enter') { ev.preventDefault(); finish(dialog.querySelector('#film-ask-text')?.value || ''); }
      });
      document.body.append(dialog);
      dialog.showModal();
      const input = dialog.querySelector('#film-ask-text');
      input?.focus();
      input?.select();
    });
  }
  function invalidate(s) {
    s.review = 'draft'; s.approved_signature = '';
    const list = api.get().shots, i = list.indexOf(s);
    for (let n=i+1;n<list.length && list[n].mode==='continue';n++) { list[n].review='review'; }
  }
  function render() {
    host = document.getElementById('film-workspace');
    if (!host) return;
    const film = api.get();
    if (filmId !== film.film_id) { filmId=film.film_id; chapter=''; sceneFilter=''; active=''; history.length=0; future.length=0; boundPlayer=''; previewJobId=''; takePayload=null; takeShotKey=''; takeRowOpen=false; newTakeOpen=false; playMode='edit'; playScope='chapter'; wantPlay=false; heldFilmTime=null; previewReturnTime=null; }
    const films = typeof api.films === 'function' ? (api.films() || []) : [];
    const chapters = [...new Set((film.shots || []).map(chapterOf))];
    const activeShot = (film.shots || []).find((item) => item.id === active);
    if (activeShot) chapter = chapterOf(activeShot);
    if (!chapters.includes(chapter)) chapter=chapters[0] || defaultChapter();
    const inChapter=(film.shots || []).filter(s => chapterOf(s)===chapter);
    const scenes=[...new Set(inChapter.map(s=>s.scene).filter(Boolean))];
    if(sceneFilter && !scenes.includes(sceneFilter))sceneFilter='';
    const visible=inChapter.filter(s=>!sceneFilter||s.scene===sceneFilter);
    if (!visible.some(s=>s.id===active)) active=visible[0]?.id || '';
    if (active && typeof api.select === 'function' && api.activeId && api.activeId() !== active) api.select(active, { passive: true });
    const s=shot();
    const jobs=api.jobs().filter(j=>(j.shot_id===active || (j.continuum_scene_ids || []).includes(active)) && String(j.film_id || '')===String(film.film_id || ''));
    const selected=jobs.find(j=>j.id===s?.selected_job) || (s?.selected_job?{id:s.selected_job,status:'done'}:null) || jobs.find(j=>j.status==='done');
    // Preserve focused edits during background refreshes. The shared player is not rebuilt here.
    if (host.contains(document.activeElement) && /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName)) {
      paintTakeRow();
      bindTransport();
      syncPlayer(false);
      return;
    }
    paintDirectorTools(s, film, jobs, selected, inChapter);
    const timeline = stripTimeline();
    const keptVideos = new Map();
    const stripBefore = typeof host.querySelector === 'function' ? host.querySelector('.film-shot-strip') : null;
    const keepScroll = stripBefore ? stripBefore.scrollLeft : 0;
    if (typeof host.querySelectorAll === 'function') {
      for (const video of host.querySelectorAll('video.film-shot-thumb')) {
        if (video.dataset.shot && video.dataset.boundUrl) keptVideos.set(video.dataset.shot + '\n' + video.dataset.boundUrl, video);
      }
    }
    const v2Timeline = document.documentElement?.dataset?.uiStyle === 'h3-v2';
    const stripShots = film.shots || [];
    const groupsForStrip = (window.H3DirectorChains?.sequenceGroups ? window.H3DirectorChains.sequenceGroups(stripShots) : stripShots.map(item => ({shots:[item]})));
    let lastChapter = '';
    const strip = groupsForStrip.map((group) => {
      const job = timelineApi().jobForShot(group.shots[0], api.jobs() || [], film.film_id);
      const shared = group.shots.length > 1;
      const chapterName = chapterOf(group.shots[0]);
      const chapterMark = chapterName !== lastChapter && chapters.length > 1 ? `<div class="film-chapter-mark">${esc(chapterDisplay(chapterName))}</div>` : '';
      lastChapter = chapterName;
      const sections = group.shots.map((item) => {
        const located = timelineApi().locateShot(timeline, item.id);
        const range = located ? `${clock(located.film)}–${clock(located.film + (located.section.duration || 0))}` : '';
        const seconds = timelineApi().shotSeconds(item, film);
        const thumb = job ? `/api/gallery/${encodeURIComponent(job.id)}/video` : (item.first_frame_name ? `/api/refs/${encodeURIComponent(item.first_frame_name)}` : '');
        const thumbHtml = job ? `<span class="film-shot-thumb-slot" data-thumb-shot="${esc(item.id)}" data-thumb-url="${esc(thumb)}" data-thumb-key="${esc(job.id)}"></span>` : (thumb ? `<img class="film-shot-thumb" src="${esc(thumb)}" alt="">` : `<span class="film-shot-thumb is-empty"></span>`);
        const width = Math.max(72, Math.round((Number(seconds) || 5) * (window.H3V2Zoom || 18)));
        const chain = v2Timeline && item.mode === 'continue' ? `<span class="film-chain-mark" aria-hidden="true">🔗</span>` : '';
        const shotJobs = (api.jobs() || []).filter((job) => String(job.film_id || '') === String(film.film_id || '') && (job.shot_id === item.id || (job.continuum_scene_ids || []).includes(item.id)));
        const shotState = shotJobs.some((job) => ['error', 'failed'].includes(job.status)) ? 'error' : busy(item) ? 'producing' : (item.review === 'approved' || shotJobs.some((job) => job.status === 'done') || item.selected_job) ? 'done' : 'draft';
        return `${chain}<button type="button" data-shot="${esc(item.id)}" data-shot-state="${shotState}" class="${item.id===active?'selected':''}" style="flex-basis:${width}px;width:${width}px" title="${esc(range)}">${thumbHtml}<b>${esc(wn('shot', film.shots.indexOf(item)+1))}</b><span>${esc(item.text?.slice(0,58)||w('newShot'))}</span><small>${seconds ? esc(seconds + 's') + ' · ' : ''}${esc(reviewLabel(item))}</small></button>`;
      }).join('');
      return `${chapterMark}<div class="film-clip${shared ? ' is-continuum' : ''}" data-clip="${esc(job ? job.id : group.shots[0].id)}">${shared ? `<span class="film-clip-label">${esc(window.t('director.linkedTake') || 'Bağlı çekim')}</span>` : ''}${sections}</div>`;
    }).join('');
    host.innerHTML = `<div class="film-toolbar">
      <strong>${esc(w('title'))}</strong><span id="film-save-state" role="status">${esc(api.saveStatus())}</span>
      <button data-film="undo" ${canUndo()?'':'disabled'}>${esc(w('undo'))}</button>
      <button data-film="redo" ${canRedo()?'':'disabled'}>${esc(window.t('director.redo') || 'İleri al')}</button>
      <label class="film-import">${esc(w('import'))}<input type="file" accept=".md,.txt" data-film="import" hidden></label>
      <button data-film="library">${esc(w('library'))}</button><button data-film="save-lib">${esc(w('saveLibrary'))}</button>
      <button data-film="queue">${esc(w('queue'))}</button></div>
      <div class="film-layout"><nav aria-label="${esc(w('chapters'))}">
      ${films.length ? `<h3>${esc(w('films'))}</h3>${films.map(f=>`<button data-film-id="${esc(f.id)}" class="${f.id===film.film_id?'selected':''}">${esc(f.title||f.id)}<small>${esc(f.meta||'')}</small></button>`).join('')}` : ''}
      <h3>${esc(w('chapters'))}</h3>${chapters.map(c=>`<button data-chapter="${esc(c)}" class="${c===chapter?'selected':''}">${esc(chapterDisplay(c))}<small>${esc(wn('shotCount', film.shots.filter(x=>chapterOf(x)===c).length))}</small></button>`).join('')}
      <button data-film="chapter">${esc(w('addChapter'))}</button>
      ${scenes.length ? `<h3>${esc(w('scenes'))}</h3><button data-scene="">${esc(w('allScenes'))}</button>${scenes.map(name=>`<button data-scene="${esc(name)}" class="${sceneFilter===name?'selected':''}">${esc(name)}</button>`).join('')}` : ''}
      <p>${esc(wn('totalShots', film.shots.length))}</p></nav>
      <section class="film-stage"><div class="film-stage-head"><h3>${esc(chapterDisplay(chapter))}</h3><button data-film="produce-chapter">${esc(w('produceChapter'))}</button></div>
      <div class="film-shot-strip">${strip}</div>
      ${directorBoard() ? takeRowHtml(s, film) : ''}
      ${directorExtrasHtml(s, jobs, selected, inChapter)}
      <div class="film-shot-actions"><button data-film="add">${esc(w('addShot'))}</button>${s ? `<button data-film="up">${esc(w('moveLeft'))}</button><button data-film="down">${esc(w('moveRight'))}</button><button data-film="duplicate">${esc(w('duplicate'))}</button><button data-film="delete">${esc(w('removeShot'))}</button>` : ''}</div>
      ${s ? `<div class="film-advanced"><p>${esc(w('takesHint'))}</p><div class="film-chip-row" role="group" aria-label="${esc(w('camera'))}">${cameras.map(([value, key]) => `<button type="button" data-camera="${esc(value)}" class="${(s.structured && s.structured.camera_movement) === value ? 'selected' : ''}">${esc(w(key))}</button>`).join('')}</div><div class="film-takes"><span>${esc(w('takeCount'))}</span><button type="button" data-take-count="1" class="${takeCount === 1 ? 'selected' : ''}">1</button><button type="button" data-take-count="2" class="${takeCount === 2 ? 'selected' : ''}">2</button><button type="button" data-take-count="3" class="${takeCount === 3 ? 'selected' : ''}">3</button><button type="button" data-film="produce-takes" ${String(s.text || '').trim() ? '' : 'disabled'}>${esc(w('produceTakes'))}</button><button type="button" data-film="concat-chapter" ${inChapter.filter(x => String(x.text || '').trim()).length >= 2 ? '' : 'disabled'}>${esc(w('concatChapter'))}</button><label>${esc(w('alternateTake'))} <select data-film="take"><option value="">${esc(w('latestFinished'))}</option>${jobs.filter(j=>j.status==='done').map((j,i)=>`<option value="${esc(j.id)}" ${s.selected_job===j.id?'selected':''}>${esc(wn('shot', i+1))} · ${esc(j.id.slice(0,8))}</option>`).join('')}</select></label><button data-film="approve" ${selected?'':'disabled'}>${esc(w('approve'))}</button><button data-film="produce-shot">${esc(w('produceAlternate'))}</button><button type="button" data-film="review">${esc(window.t('cinema.phase3.open') || 'İncele')}</button><button type="button" data-film="regen">${esc(window.t('director.regen') || 'Yeniden üret')}</button></div><p class="film-regen-scope" id="film-regen-scope"></p></div>` : ''}</section>
      <aside class="film-inspector">${s ? `<h3>${esc(w('references'))}</h3><label class="film-import">${esc(w('uploadFrame'))}<input type="file" accept="image/png,image/jpeg,image/webp" data-film="frame" hidden></label>${s.first_frame_name ? `<small>${esc(s.first_frame_name)}</small><button data-film="clear-frame">${esc(w('removeFrame'))}</button>` : ''}<label>${esc(w('sceneName'))}<input data-film="scene" value="${esc(s.scene)}" placeholder="${esc(w('scenePlaceholder'))}"></label><label>${esc(w('action'))}<textarea data-film="text" rows="4">${esc(s.text)}</textarea></label><label>${esc(w('link'))}<select data-film="mode"><option value="t2v" ${s.mode!=='continue'?'selected':''}>${esc(w('newTake'))}</option><option value="continue" ${s.mode==='continue'?'selected':''}>${esc(w('continueTake'))}</option></select></label>
      <button class="btn-secondary" data-film="preview-refs">${esc(window.h3Lang?.() !== "tr" ? "Preview references" : "Gönderilecek referanslar")}</button>
      ${!Array.isArray(s.bindings) ? `<p class="film-warning">${esc(w('legacyBindings'))}</p><button data-film="explicit">${esc(w('pickReferences'))}</button>` : ''}
      ${groups.map(([key,label])=>`<fieldset><legend>${esc(w(label))}</legend>${(film[key]||[]).map(a=>{
        const b=s.bindings?.find(b=>b.asset_id===a.id), snap=b?.snapshot||a, ims=snap.images||[];
        const pref=b?.view_pref||(Array.isArray(b?.files)&&b.files.length?'manual':'auto');
        const prefSelect=(key==='characters'||key==='creatures')?`<label class="film-ref-pref">${esc(w('refSelect'))}<select data-view-pref="${esc(a.id)}">
          <option value="auto" ${pref==='auto'?'selected':''}>${esc(w('refAuto'))}</option>
          <option value="face_close" ${pref==='face_close'?'selected':''}>${esc(w('refFace'))}</option>
          <option value="front_full" ${pref==='front_full'?'selected':''}>${esc(w('refFront'))}</option>
          <option value="back_full" ${pref==='back_full'?'selected':''}>${esc(w('refBack'))}</option>
        </select>${b?.resolved_view_role||b?.selection_reason?`<small class="muted">${esc(b.resolved_view_role||'')} · ${esc(b.selection_reason||'')}</small>`:''}</label>`:'';
        const autoPick=b&&pref!=='manual'&&(!b.files||b.files.length<=1);
        return `<div class="film-asset"><label><input type="checkbox" data-asset="${esc(a.id)}" ${b?'checked':''} ${!Array.isArray(s.bindings)?'disabled':''}>${esc(a.name)}${a.appearance&&a.appearance!=='Ana görünüm'?` · ${esc(a.appearance)}`:''}</label>${b?`${prefSelect}<div class="film-ref-images">${snap.identity_reference?.images?.[0]?`<label><img src="${esc(snap.identity_reference.images[0].url||'/api/refs/'+encodeURIComponent(snap.identity_reference.images[0].file))}" alt="${esc(w('mainFace'))}"><small>${esc(w('mainFace'))}</small></label>`:''}${ims.map(im=>`<label><img src="${esc(im.url||'/api/refs/'+encodeURIComponent(im.file))}" alt="${esc(im.name||a.name)}"><input type="checkbox" data-ref="${esc(im.file)}" data-owner="${esc(a.id)}" ${autoPick?((b.files||[])[0]===im.file?'checked':''):(!b.files||b.files.includes(im.file)?'checked':'')}><small>${esc(window.assetReferenceLabel?.(im)||im.name||im.file)}${im.view_role?` · ${esc(im.view_role)}`:''}</small></label>`).join('')}</div>${!ims.length?`<p class="film-warning">${esc(w('missingReference'))}</p>`:''}<small>${esc(w(b.snapshot?'referenceLocked':'referencePending'))}</small><button data-refresh="${esc(a.id)}">${esc(w('refreshReferences'))}</button>`:''}</div>`;
      }).join('') || `<p>${esc(w('noCards'))} <button type="button" data-film="library">${esc(w('library'))}</button> ${esc(w('addToFilm'))}</p>`}</fieldset>`).join('')}
      <p class="film-warning">${esc(w('cardsHint'))}</p>` : `<p>${esc(w('pickShot'))}</p>`}</aside></div>`;
    attachStripThumbs(keptVideos, keepScroll);
    revealTimelineShot(active);
    bindTransport();
    if (openEditMenu) {
      const btn = document.querySelector('[data-edit-menu="' + openEditMenu + '"]');
      const pop = document.querySelector('[data-edit-pop="' + openEditMenu + '"]');
      if (btn && pop) {
        placeEditMenu(btn, pop);
        btn.setAttribute('aria-expanded', 'true');
      } else openEditMenu = '';
    }
    if (directorBoard() && typeof requestAnimationFrame === 'function') {
      requestAnimationFrame(() => {
        const menuOpen = typeof document.querySelector === 'function' && document.querySelector('.director-edit-menu-pop:not([hidden])');
        if (!menuOpen && directorBoard() && stageNarrow() !== editNarrow) render();
      });
    }
    syncPlayer(pendingSeek != null);
    if (typeof api.highlight === 'function') api.highlight(s);
    api.filter(chapter,active);
    const panel = document.getElementById('director-edit-panel');
    if (panel) panel.classList.toggle('has-takes', !!(directorBoard() && takeRowOpen && s));
    if (directorBoard() && takeRowOpen && s) void loadTakes(s.id);
  }
  function frameLuma(video) {
    const canvas = document.createElement('canvas');
    canvas.width = 16;
    canvas.height = 16;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, 16, 16);
    const data = ctx.getImageData(0, 0, 16, 16).data;
    let sum = 0;
    for (let i = 0; i < data.length; i += 4) sum += data[i] + data[i + 1] + data[i + 2];
    return sum / (data.length / 4);
  }
  function rememberStripPoster(key, video) {
    if (!key || stripPosters.has(key) || !(video.videoWidth > 0)) return;
    const draw = () => {
      if (!video.isConnected || stripPosters.has(key) || !(video.videoWidth > 0)) return;
      try {
        if (frameLuma(video) < 18 && Number(video.duration) > 0.45 && video.currentTime < 0.35 && video.dataset.posterSeek !== '1') {
          video.dataset.posterSeek = '1';
          video.addEventListener('seeked', () => rememberStripPoster(key, video), { once: true });
          video.currentTime = Math.min(0.45, Math.max(0.2, (Number(video.duration) || 1) * 0.2));
          return;
        }
      } catch { /* keep the current frame if pixels cannot be read */ }
      const canvas = document.createElement('canvas');
      canvas.width = Math.min(320, video.videoWidth);
      canvas.height = Math.max(1, Math.round(canvas.width * video.videoHeight / video.videoWidth));
      canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
      try { stripPosters.set(key, canvas.toDataURL('image/jpeg', 0.7)); if (video.isConnected) video.poster = stripPosters.get(key); }
      catch { /* a tainted frame keeps the video element itself */ }
    };
    if (typeof requestIdleCallback === 'function') requestIdleCallback(draw, { timeout: 1500 });
    else setTimeout(draw, 0);
  }
  function makeStripThumb(shotId, url, posterKey) {
    const video = document.createElement('video');
    video.className = 'film-shot-thumb';
    video.muted = true;
    video.playsInline = true;
    video.preload = 'none';
    video.dataset.shot = shotId;
    video.dataset.boundUrl = url;
    video.dataset.posterKey = posterKey;
    if (stripPosters.has(posterKey)) video.poster = stripPosters.get(posterKey);
    video.dataset.src = url + '#t=0.1';
    const release = () => { delete video.dataset.loading; pumpStripThumbs(); };
    video.addEventListener('loadeddata', () => { rememberStripPoster(posterKey, video); release(); });
    video.addEventListener('error', release);
    return video;
  }
  function pumpStripThumbs() {
    const strip = host && typeof host.querySelector === 'function' ? host.querySelector('.film-shot-strip') : null;
    if (!strip || typeof strip.querySelectorAll !== 'function') return;
    let active = strip.querySelectorAll('video[data-loading="1"]').length;
    const bounds = strip.getBoundingClientRect();
    for (const video of strip.querySelectorAll('video[data-src]')) {
      if (active >= 2) break;
      const item = video.getBoundingClientRect();
      if (bounds.width > 0 && (item.right < bounds.left - 40 || item.left > bounds.right + 40)) continue;
      video.dataset.loading = '1';
      video.preload = 'metadata';
      video.src = video.dataset.src;
      delete video.dataset.src;
      active += 1;
    }
  }
  function attachStripThumbs(keptVideos, keepScroll) {
    if (!host || typeof host.querySelectorAll !== 'function' || typeof document.createElement !== 'function') return;
    host.querySelectorAll('.film-shot-thumb-slot').forEach((slot) => {
      const shotId = slot.dataset.thumbShot || '';
      const url = slot.dataset.thumbUrl || '';
      const posterKey = slot.dataset.thumbKey || '';
      const kept = keptVideos.get(shotId + '\n' + url);
      const video = kept || makeStripThumb(shotId, url, posterKey);
      if (kept && stripPosters.has(posterKey) && !kept.getAttribute('poster')) kept.poster = stripPosters.get(posterKey);
      slot.replaceWith(video);
    });
    const strip = host.querySelector('.film-shot-strip');
    if (strip) {
      strip.scrollLeft = keepScroll || 0;
      if (strip.dataset.thumbScroll !== '1') {
        strip.dataset.thumbScroll = '1';
        strip.addEventListener('scroll', pumpStripThumbs, { passive: true });
      }
    }
    pumpStripThumbs();
  }
  function setMediaNote(text, retryable) {
    const note = document.getElementById('director-media-note');
    if (!note) return;
    note.hidden = !text;
    note.textContent = text || '';
    let retry = document.getElementById('director-media-retry');
    if (!retry && note.parentNode) {
      retry = document.createElement('button');
      retry.type = 'button';
      retry.id = 'director-media-retry';
      retry.className = 'btn-secondary';
      retry.textContent = (window.t && window.t('director.retryMedia')) || 'Yeniden dene';
      retry.addEventListener('click', () => {
        boundPlayer = '';
        const video = player();
        releasePlayerMedia(video);
        syncPlayer(true);
      });
      note.parentNode.insertBefore(retry, note.nextSibling);
    }
    let skip = document.getElementById('director-media-skip');
    if (!skip && note.parentNode) {
      skip = document.createElement('button');
      skip.type = 'button';
      skip.id = 'director-media-skip';
      skip.className = 'btn-ghost';
      skip.textContent = (window.t && window.t('director.skipClip')) || 'Atla';
      skip.addEventListener('click', () => skipMissingClip());
      note.parentNode.insertBefore(skip, retry ? retry.nextSibling : note.nextSibling);
    }
    if (retry) retry.hidden = !text || retryable === false;
    if (skip) skip.hidden = !text || playMode !== 'edit';
  }
  function highlightPlayback(local) {
    const located = timelineApi().locateShot(editTimeline(), active);
    const section = located ? timelineApi().sectionAt(located.clip, local) : null;
    const id = section ? section.id : active;
    if (typeof document.querySelectorAll !== 'function') return;
    document.querySelectorAll('#film-workspace [data-shot], #cinema-shots .cinema-shot').forEach((el) => {
      const shotId = el.dataset.shot || el.dataset.id;
      el.classList.toggle('is-playing', !!id && shotId === id);
    });
  }
  function followSection(sectionId) {
    if (!sectionId || sectionId === active) return;
    active = sectionId;
    const picked = (api.get()?.shots || []).find((item) => item.id === sectionId);
    if (picked) chapter = chapterOf(picked);
    if (typeof document.querySelectorAll !== 'function') return;
    document.querySelectorAll('#film-workspace [data-shot], #cinema-shots .cinema-shot').forEach((el) => {
      const shotId = el.dataset.shot || el.dataset.id;
      el.classList.toggle('is-playing', shotId === sectionId);
      el.classList.toggle('selected', shotId === sectionId);
      el.classList.toggle('is-selected', shotId === sectionId);
    });
    revealTimelineShot(sectionId);
  }
  function paintClock() {
    const video = player();
    const timeline = editTimeline();
    const located = timelineApi().locateShot(timeline, active);
    const local = video && boundPlayer ? (video.currentTime || 0) : (located ? located.local : 0);
    const clipDuration = Number(video && video.duration) || (located ? located.clip.duration : 0) || 0;
    const filmTime = located ? located.clip.start + local : local;
    if (located && located.clip) {
      const section = timelineApi().sectionAt(located.clip, local);
      if (section && playMode === 'edit' && video && !video.paused) followSection(section.id);
    }
    const clockEl = document.getElementById('director-clock');
    if (clockEl) {
      if (playMode === 'edit') {
        clockEl.textContent = clock(filmTime) + ' / ' + clock(timeline.duration);
      } else {
        clockEl.textContent = clock(local) + ' / ' + clock(clipDuration);
      }
      clockEl.dataset.filmTime = clock(filmTime) + ' / ' + clock(timeline.duration);
      clockEl.dataset.filmSeconds = String(filmTime);
    }
    const scrub = document.getElementById('director-scrub');
    if (scrub && !scrubbing && document.activeElement !== scrub) {
      if (playMode === 'edit') {
        scrub.max = String(timeline.duration || 0);
        scrub.value = String(filmTime || 0);
      } else {
        scrub.max = String(clipDuration);
        scrub.value = String(local || 0);
      }
    }
    const play = document.getElementById('director-play');
    if (play) play.textContent = video && !video.paused ? '❚❚' : '▶';
    highlightPlayback(local);
    paintPlayMode();
  }
  function paintPlayMode() {
    const shotBtn = document.getElementById('director-play-shot');
    const editBtn = document.getElementById('director-play-edit');
    const chapterBtn = document.getElementById('director-scope-chapter');
    const filmBtn = document.getElementById('director-scope-film');
    if (shotBtn) {
      shotBtn.classList.toggle('on', playMode === 'shot');
      shotBtn.setAttribute('aria-pressed', playMode === 'shot' ? 'true' : 'false');
    }
    if (editBtn) {
      editBtn.classList.toggle('on', playMode === 'edit');
      editBtn.setAttribute('aria-pressed', playMode === 'edit' ? 'true' : 'false');
    }
    const multi = chapterNames(api.get() || {}).length > 1;
    if (chapterBtn) {
      chapterBtn.hidden = !multi || playMode !== 'edit';
      chapterBtn.classList.toggle('on', playScope !== 'film');
    }
    if (filmBtn) {
      filmBtn.hidden = !multi || playMode !== 'edit';
      filmBtn.classList.toggle('on', playScope === 'film');
    }
  }
  function mediaUrl(jobId) {
    return '/api/gallery/' + encodeURIComponent(jobId) + '/video';
  }
  function preloadNext(timeline, clip) {
    const next = timelineApi().nextClip(timeline, clip && clip.key);
    if (!next || !next.jobId || next.missing) {
      preloadUrl = '';
      return;
    }
    const url = mediaUrl(next.jobId);
    if (preloadUrl === url) return;
    preloadUrl = url;
    let holder = document.getElementById('director-preload');
    if (!holder) {
      holder = document.createElement('video');
      holder.id = 'director-preload';
      holder.preload = 'auto';
      holder.muted = true;
      holder.playsInline = true;
      holder.hidden = true;
      document.body.appendChild(holder);
    }
    if (holder.getAttribute('src') !== url) holder.src = url;
  }
  function skipMissingClip() {
    const timeline = editTimeline();
    const located = timelineApi().locateShot(timeline, active);
    const next = located ? timelineApi().nextClip(timeline, located.clip.key) : timeline.clips[0];
    if (!next) {
      wantPlay = false;
      player()?.pause();
      paintClock();
      return;
    }
    const section = (next.sections || [])[0];
    if (section) followSection(section.id);
    pendingSeek = section ? section.start : 0;
    heldFilmTime = next.start;
    boundPlayer = '';
    syncPlayer(true);
    if (wantPlay) void player()?.play().catch(() => {});
  }
  function seekFilmTime(filmTime, options) {
    const opts = options || {};
    const timeline = editTimeline();
    const located = timelineApi().locateFilmTime(timeline, filmTime);
    if (!located) return;
    heldFilmTime = located.film;
    if (located.section) followSection(located.section.id);
    pendingSeek = located.local;
    const video = player();
    const stayPaused = opts.keepPaused || (video && video.paused && !wantPlay);
    if (located.clip.missing || !located.clip.jobId) {
      syncPlayer(true);
      if (stayPaused) video?.pause();
      return;
    }
    if (boundPlayer === located.clip.jobId && video) {
      video.currentTime = located.local;
      if (stayPaused) video.pause();
      else if (wantPlay || opts.play) void video.play().catch(() => {});
      paintClock();
      return;
    }
    boundPlayer = '';
    syncPlayer(true);
    if (stayPaused) player()?.pause();
    else if (wantPlay || opts.play) void player()?.play().catch(() => {});
  }
  function advanceEdit() {
    if (playMode !== 'edit' || !wantPlay) return;
    const timeline = editTimeline();
    const located = timelineApi().locateShot(timeline, active);
    const next = located ? timelineApi().nextClip(timeline, located.clip.key) : null;
    if (!next) {
      wantPlay = false;
      const video = player();
      if (video) video.pause();
      paintClock();
      return;
    }
    seekFilmTime(next.start, { play: true });
  }
  function syncPlayer(forceSeek) {
    const video = player();
    if (!video || !document.body || !document.body.classList || !document.body.classList.contains('ws-director')) return;
    const current = shot();
    const timeline = editTimeline();
    const located = current ? timelineApi().locateShot(timeline, current.id) : null;
    if (!current || !located || located.clip.missing || !located.clip.jobId) {
      const filmId = api.get() && api.get().film_id;
      const producing = !!(current && (api.jobs() || []).some((job) => job && String(job.film_id || '') === String(filmId || '') && (job.shot_id === current.id || (job.continuum_scene_ids || []).includes(current.id)) && ['queued', 'running', 'processing', 'uploading'].includes(job.status)));
      const failed = !!(current && (api.jobs() || []).some((job) => job && String(job.film_id || '') === String(filmId || '') && (job.shot_id === current.id || (job.continuum_scene_ids || []).includes(current.id)) && ['error', 'failed'].includes(job.status)));
      const message = !current ? ''
        : producing ? (window.t('director.producingMedia') || 'Bu sahnenin videosu üretiliyor')
        : failed ? (window.t('director.failedMedia') || 'Bu sahnenin videosu üretilemedi')
        : (window.t('director.missingMedia') || 'Bu sahnenin videosu yok');
      setMediaNote(message, !producing);
      releasePlayerMedia(video);
      boundPlayer = '';
      const stage = video.closest('.player-stage');
      stage?.classList.remove('has-video');
      stage?.classList.add('cleared');
      document.getElementById('btn-player-close')?.classList.add('hidden');
      const empty = document.getElementById('player-empty');
      if (empty) empty.hidden = false;
      paintClock();
      return;
    }
    setMediaNote('');
    preloadNext(timeline, located.clip);
    if (video.dataset.mediaErrorBound !== '1') {
      video.dataset.mediaErrorBound = '1';
      video.addEventListener('error', () => {
        if (!document.body.classList.contains('ws-director')) return;
        setMediaNote((window.t && window.t('director.mediaFailed')) || 'Video açılamadı. Yeniden dene.');
      });
    }
    const url = mediaUrl(located.clip.jobId);
    const seekTo = pendingSeek != null ? pendingSeek : located.local;
    pendingSeek = null;
    const currentSrc = String(video.getAttribute('src') || '');
    if (boundPlayer !== located.clip.jobId || !currentSrc.includes(located.clip.jobId)) {
      const playing = wantPlay || !video.paused;
      const token = ++playToken;
      boundPlayer = located.clip.jobId;
      video.pause();
      if (stripPosters.has(located.clip.jobId)) video.poster = stripPosters.get(located.clip.jobId);
      else video.removeAttribute('poster');
      video.src = url;
      const stage = video.closest('.player-stage');
      stage?.classList.add('has-video');
      stage?.classList.remove('cleared');
      document.getElementById('btn-player-close')?.classList.remove('hidden');
      const empty = document.getElementById('player-empty');
      if (empty) empty.hidden = true;
      const onReady = () => {
        if (token !== playToken || boundPlayer !== located.clip.jobId) return;
        video.currentTime = Math.min(seekTo, video.duration || seekTo);
        if (playing && wantPlay) void video.play().catch(() => {});
        else video.pause();
        paintClock();
      };
      if (video.readyState >= 1) onReady();
      else video.addEventListener('loadedmetadata', onReady, { once: true });
    } else if (forceSeek) {
      video.currentTime = seekTo;
      if (!wantPlay && video.paused) video.pause();
    }
    paintClock();
  }
  function playbackFilm() {
    const film = clone(api.get() || {});
    if (!previewJobId) return film;
    const scoped = (takePayload && takePayload.scope && takePayload.scope.job_ids) || [];
    const preview = ((takePayload && takePayload.takes) || []).find((take) => take.id === previewJobId);
    const jobIds = (preview && preview.continuum_scene_ids && preview.continuum_scene_ids.length)
      ? preview.continuum_scene_ids.map(String)
      : scoped.map(String);
    const unit = window.H3DirectorChains?.sequenceGroups
      ? ((window.H3DirectorChains.sequenceGroups(film.shots || []).find((group) => group.shots.some((row) => row.id === active)) || {}).shots || [])
      : [];
    const ids = new Set(jobIds.length ? jobIds : (unit.length ? unit : [{ id: active }]).map((item) => item.id));
    for (const shot of film.shots || []) {
      if (ids.has(shot.id)) shot.selected_job = previewJobId;
    }
    return film;
  }
  function selectShot(id, seek) {
    if (!id) return;
    if (active !== id) {
      previewJobId = '';
      takePayload = null;
      takePlan = null;
      newTakeOpen = false;
    }
    active = id;
    const picked = (api.get()?.shots || []).find((item) => item.id === id);
    if (picked) chapter = chapterOf(picked);
    takeRowOpen = true;
    pendingSeek = timelineApi().locateShot(editTimeline(), id)?.local ?? 0;
    heldFilmTime = timelineApi().locateShot(editTimeline(), id)?.film ?? 0;
    if (typeof api.select === 'function') api.select(id);
    render();
    if (seek) syncPlayer(true);
  }
  function takeLabel(take, index) {
    const letter = take.letter || String.fromCharCode(65 + index);
    const original = take.original || index === 0;
    const cameraText = String(take.camera || '');
    const framing = String(take.camera_id || '').split('+')[0] || (
      cameraText.includes('over the near shoulder') ? 'over_shoulder'
        : cameraText.includes('close three-quarter') ? 'close_up'
        : cameraText.includes('low three-quarter') ? 'low_three_quarter'
        : cameraText.includes('gentle high angle') ? 'overhead' : ''
    );
    const framingKey = { close_up: 'director.framingClose', over_shoulder: 'director.framingShoulder', low_three_quarter: 'director.framingLow', overhead: 'director.framingOverhead' }[framing];
    const angle = (framingKey && window.t(framingKey)) || take.camera || (window.t('director.takeAlt') || 'Alternatif');
    const mark = take.selected ? ' ✓ ' + (window.t('director.inEdit') || 'Kurguda') : (previewJobId === take.id ? ' ▶' : '');
    return letter + ' · ' + (original ? (window.t('director.takeOriginal') || 'Orijinal') : angle) + mark;
  }
  function paintTakeRow() {
    const row = document.getElementById('director-take-row');
    const current = shot();
    if (!row || !current || !takeRowOpen) return;
    const wrap = document.createElement('div');
    wrap.innerHTML = takeRowHtml(current, api.get() || {});
    if (wrap.firstElementChild) row.replaceWith(wrap.firstElementChild);
  }
  function takeRowHtml(current, film) {
    if (!takeRowOpen || !current) return '';
    const shots = (film && film.shots) || [];
    const group = window.H3DirectorChains?.sequenceGroups
      ? ((window.H3DirectorChains.sequenceGroups(shots).find((item) => item.shots.some((row) => row.id === current.id)) || {}).shots || [current])
      : [current];
    const numbers = group.map((item) => shots.indexOf(item) + 1);
    const span = numbers.length > 1
      ? String(numbers[0]).padStart(2, '0') + '–' + String(numbers[numbers.length - 1]).padStart(2, '0')
      : String(numbers[0] || 0).padStart(2, '0');
    const seconds = group.reduce((sum, item) => sum + timelineApi().shotSeconds(item, film), 0);
    const title = String((group[0].structured && group[0].structured.title) || group[0].scene || group[0].text || '').trim().split('\n')[0].slice(0, 28);
    const takes = (takePayload && takePayload.takes) || [];
    const preview = takes.find((take) => take.id === previewJobId);
    const unit = (takePayload && takePayload.scope && takePayload.scope.job_numbers) || numbers;
    const linkedNote = unit.length > 1
      ? (window.t('director.takeTogether') || 'Bu seçim {span} çekimlerini birlikte değiştirir').replace('{span}', joinTakeNumbers(unit))
      : '';
    const cards = takes.map((take, index) => {
      const disabled = take.selectable ? '' : ' disabled';
      const thumb = take.selectable && take.url ? `<video muted playsinline preload="metadata" src="${esc(take.url)}#t=0.1"></video>` : '<span class="director-take-empty"></span>';
      const status = take.status === 'queued' ? (window.t('director.takeWaiting') || take.status)
        : (take.status === 'running' || take.status === 'processing' || take.status === 'uploading') ? (window.t('film.ws.producing') || take.status)
        : (take.status === 'error' || take.status === 'failed') ? (window.t('director.takeFailed') || take.status)
        : (take.missing_file ? (window.t('director.takeNotReady') || take.status)
        : (take.status === 'done' ? (window.t('ui.progress5') || take.status) : (take.status || '')));
      const unit = (window.t('sec') || 'sn').trim();
      const seedText = take.seed == null || take.seed === '' ? '' : ` · ${esc((window.t('director.takeSeed') || 'Seed') + ' ' + take.seed)}`;
      return `<div class="director-take-card-wrap"><button type="button" class="director-take-card${take.selected ? ' is-edit' : ''}${previewJobId === take.id ? ' is-preview' : ''}" data-take-preview="${esc(take.id)}"${disabled}>${thumb}<b>${esc(takeLabel(take, index))}</b><small>${esc(String(take.duration || seconds) + ' ' + unit)} · ${esc(status)}${seedText}</small></button><button type="button" data-take-reproduce="${esc(take.id)}">${esc(window.t('director.reproduceTake') || 'Aynı ayarlarla tekrar üret')}</button></div>`;
    }).join('') || `<p class="muted">${esc(window.t('director.takeEmpty') || 'Karşılaştırılacak çekim yok')}</p>`;
    const previewName = preview ? takeLabel(preview, takes.indexOf(preview)) : '';
    const useDisabled = preview && preview.selectable && preview.id !== current.selected_job ? '' : ' disabled';
    return `<div class="director-take-row" id="director-take-row">
      <div class="director-take-head"><strong>${esc(span + ' · ' + (title || '') + ' · ' + seconds + ' ' + (window.t('sec') || 'sn').trim())}</strong>
        <button type="button" data-take-new>${esc(window.t('director.newTake') || '+ Yeni çekim')}</button>
        <button type="button" data-take-close>${esc(window.t('director.takeClose') || 'Kapat')}</button></div>
      ${linkedNote ? `<p class="director-take-note">${esc(linkedNote)}</p>` : ''}
      ${current.continuity_stale ? `<p class="director-take-note">${esc(window.t('director.dependentStale') || 'Bağımlı devam güncel değil. Otomatik yeniden üretilmez.')}</p>` : ''}
      <div class="director-take-strip">${cards}</div>
      <div class="director-take-actions"><span>${preview ? esc(previewName + ' ' + (window.t('director.takePreviewing') || 'önizleniyor')) : esc(window.t('director.takeEdit') || 'Kurgu seçimi')}</span>
        <button type="button" data-take-use ${useDisabled}>${esc(window.t('director.useTake') || 'Bunu kullan')}</button>
        ${previewJobId ? `<button type="button" data-take-return>${esc(window.t('director.returnEdit') || 'Kurguya dön')}</button>` : ''}</div>
      ${takeStatus ? `<p class="director-take-status" role="status">${esc(takeStatus)}</p>` : ''}
      ${newTakeOpen ? newTakeHtml(current, film) : ''}
    </div>`;
  }
  function newTakeHtml(current, film) {
    const catalog = cameraCatalog || { framings: [], movements: [] };
    const lang = window.h3Lang && window.h3Lang() !== 'tr' ? 'en' : 'tr';
    const framing = (catalog.framings || []).find((item) => item.id === framingId) || {};
    const movement = (catalog.movements || []).find((item) => item.id === movementId) || {};
    const plan = takePlan || {};
    const scanSummary = newTakeMode === 'seed_scan' && (plan.scan_seeds || []).length && window.tf
      ? window.tf('director.seedScanSummary', {
          n: String(plan.count || newTakeCount),
          secs: String((plan.scope && plan.scope.job_seconds) || plan.edit_seconds || ''),
          seeds: (plan.scan_seeds || []).join(', '),
        })
      : (plan.summary || '');
    return `<div class="director-new-take">
      <div class="film-takes">
        <button type="button" data-new-mode="same_angle" class="${newTakeMode === 'same_angle' ? 'selected' : ''}">${esc(window.t('director.sameAngle') || 'Aynı açı, farklı yorum')}</button>
        <button type="button" data-new-mode="camera" class="${newTakeMode === 'camera' ? 'selected' : ''}">${esc(window.t('director.changeAngle') || 'Kamera açısını değiştir')}</button>
        <button type="button" data-new-mode="director" class="${newTakeMode === 'director' ? 'selected' : ''}">${esc(window.t('film.ws.takeDirector') || 'Yönetmen varyasyonu')}</button>
        <button type="button" data-new-mode="seed_scan" class="${newTakeMode === 'seed_scan' ? 'selected' : ''}">${esc(window.t('director.seedScan') || 'Seed tara')}</button>
      </div>
      <div class="film-takes"><span>${esc(window.t('director.newCount') || 'Yeni alternatif')}</span>
        ${[1, 2, 3].map((n) => `<button type="button" data-new-count="${n}" class="${newTakeCount === n ? 'selected' : ''}">${n}</button>`).join('')}</div>
      ${newTakeMode === 'camera' ? `<div class="director-camera-picks"><span>${esc(window.t('director.framing') || 'Kadraj')}</span>${(catalog.framings || []).map((item) => `<button type="button" data-framing="${esc(item.id)}" class="${framingId === item.id ? 'selected' : ''}">${esc(lang === 'tr' ? item.label_tr : item.label)}</button>`).join('')}</div>
      <div class="director-camera-picks"><span>${esc(window.t('director.movement') || 'Hareket')}</span>${(catalog.movements || []).map((item) => `<button type="button" data-movement="${esc(item.id)}" class="${movementId === item.id ? 'selected' : ''}">${esc(lang === 'tr' ? item.label_tr : item.label)}</button>`).join('')}</div>
      <p class="muted">${esc(lang === 'tr' ? (framing.example || '') : (framing.example_en || ''))} ${esc(lang === 'tr' ? (movement.example || '') : (movement.example_en || ''))}</p>` : ''}
      <p class="director-take-plan">${esc(scanSummary)}</p>
      <p class="muted">${esc((window.t('director.takeQuality') || 'Kalite') + ': ' + (plan.quality || film.quality || ''))}</p>
      ${(plan.conflicts || []).length ? `<label>${esc(window.t('director.cameraConflict') || 'Kamera çelişkisi')}<textarea data-conflict-preview rows="3">${esc(plan.preview_text || (plan.conflicts || []).join('\n'))}</textarea></label>` : ''}
      <p class="muted">${esc(window.t('director.motionNote') || 'Yeni üretimde hareketin birebir aynı kalacağı varsayılmaz.')}</p>
      <button type="button" data-take-produce ${takeProduceLock ? 'disabled' : ''}>${esc(window.t('director.produceAngle') || 'Bu açıyla üret')}</button>
    </div>`;
  }
  function joinTakeNumbers(numbers) {
    const list = (numbers || []).map((item) => String(item));
    if (list.length <= 1) return list[0] || '';
    const glue = window.h3Lang && window.h3Lang() !== 'tr' ? ' and ' : ' ve ';
    if (list.length === 2) return list[0] + glue + list[1];
    return list.slice(0, -1).join(', ') + glue + list[list.length - 1];
  }
  async function loadTakes(shotId) {
    const film = api.get() || {};
    const key = String(film.film_id || '') + ':' + String(shotId || '');
    if (!shotId || (takeShotKey === key && takePayload) || takeFetchKey === key) return;
    const token = ++takeFetchToken;
    takeShotKey = key;
    takeFetchKey = key;
    try {
      const response = await fetch('/api/cinema/takes/' + encodeURIComponent(shotId) + '?film_id=' + encodeURIComponent(film.film_id || ''));
      const data = await response.json();
      if (token !== takeFetchToken || takeShotKey !== key) return;
      if (!response.ok) throw new Error((data && data.detail) || 'takes');
      takePayload = data;
      paintTakeRow();
      render();
    } catch (err) {
      if (token !== takeFetchToken) return;
      takeStatus = err.message || String(err);
      paintTakeRow();
    } finally {
      if (takeFetchKey === key && token === takeFetchToken) takeFetchKey = '';
    }
  }
  async function loadCameraCatalog() {
    if (cameraCatalog) return cameraCatalog;
    try {
      cameraCatalog = await fetch('/api/cinema/camera-presets').then((r) => r.json());
    } catch {
      cameraCatalog = { framings: [], movements: [] };
    }
    return cameraCatalog;
  }
  async function refreshTakePlan(current) {
    if (!current) return;
    const film = api.get() || {};
    const response = await fetch('/api/cinema/takes/plan', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        film_id: film.film_id, shot_id: current.id, mode: newTakeMode, framing_id: framingId,
        movement_id: movementId, count: newTakeCount, quality: film.quality || '', grouping: film.continuum_grouping || 'cuts',
      }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'plan');
    if (current.id !== active) return;
    takePlan = data;
  }
  function directorBoard() {
    return !!(document.body && document.body.classList && document.body.classList.contains('ws-director') && document.getElementById('director-edit-tools'));
  }
  function closeDirectorShotMenu() {
    const pop = document.getElementById('director-shot-menu-pop');
    const btn = document.getElementById('director-shot-menu-btn');
    if (pop) pop.hidden = true;
    if (btn) btn.setAttribute('aria-expanded', 'false');
  }
  function paintDirectorTools(current, film, jobs, selected, inChapter) {
    const tools = document.getElementById('director-edit-tools');
    if (!tools) return;
    if (!directorBoard()) {
      tools.innerHTML = '';
      return;
    }
    const list = (film && film.shots) || [];
    const index = current ? list.indexOf(current) : -1;
    const canLeft = !!(current && list[index - 1] && chapterOf(list[index - 1]) === chapter);
    const canRight = !!(current && list[index + 1] && chapterOf(list[index + 1]) === chapter);
    const shotDisabled = current ? '' : ' disabled';
    const menuLabel = window.t('director.shotMenu') || 'Çekim işlemleri';
    tools.innerHTML = `<button type="button" data-film="up" ${canLeft ? '' : 'disabled'} aria-label="${esc(w('moveLeft'))}" title="${esc(w('moveLeft'))}">←</button>
      <button type="button" data-film="down" ${canRight ? '' : 'disabled'} aria-label="${esc(w('moveRight'))}" title="${esc(w('moveRight'))}">→</button>
      <button type="button" data-film="add">${esc(w('addShot'))}</button>
      <div class="director-shot-menu">
        <button type="button" id="director-shot-menu-btn" aria-haspopup="menu" aria-expanded="false" aria-label="${esc(menuLabel)}" title="${esc(menuLabel)}">⋯</button>
        <div class="director-shot-menu-pop" id="director-shot-menu-pop" role="menu" hidden>
          <button type="button" role="menuitem" data-film="duplicate"${shotDisabled}>${esc(w('duplicate'))}</button>
          <button type="button" role="menuitem" data-film="delete"${shotDisabled}>${esc(w('removeShot'))}</button>
        </div>
      </div>`;
  }
  function stageNarrow() {
    const stage = document.getElementById('director-stage');
    return !!(stage && stage.clientWidth && stage.clientWidth < 640);
  }
  function closeEditMenus() {
    if (typeof document.querySelectorAll !== 'function') return;
    document.querySelectorAll('.director-edit-menu-pop').forEach((pop) => {
      pop.hidden = true;
      pop.style.left = '';
      pop.style.bottom = '';
      pop.style.top = '';
    });
    document.querySelectorAll('[data-edit-menu]').forEach((btn) => btn.setAttribute('aria-expanded', 'false'));
    openEditMenu = '';
  }
  function placeEditMenu(btn, pop) {
    const rect = btn.getBoundingClientRect();
    pop.hidden = false;
    pop.style.position = 'fixed';
    pop.style.left = Math.round(rect.left) + 'px';
    pop.style.top = 'auto';
    pop.style.bottom = Math.round(window.innerHeight - rect.top + 4) + 'px';
    const box = pop.getBoundingClientRect();
    if (box.right > window.innerWidth - 8) pop.style.left = Math.max(8, Math.round(window.innerWidth - box.width - 8)) + 'px';
    if (box.left < 8) pop.style.left = '8px';
  }
  function editMenu(name, label, body) {
    return `<div class="director-edit-group">
      <button type="button" class="director-edit-menu-btn" data-edit-menu="${esc(name)}" aria-haspopup="menu" aria-expanded="false">${esc(label)} ▾</button>
      <div class="director-edit-menu-pop" data-edit-pop="${esc(name)}" role="menu" hidden>${body}</div>
    </div>`;
  }
  function projectMenuBody() {
    return `<label class="film-import" role="menuitem">${esc(w('import'))}<input type="file" accept=".md,.txt" data-film="import" hidden></label>`;
  }
  function takePreview(current) {
    const film = api.get() || {};
    const seed = Number(film.seed);
    const base = Number.isFinite(seed) && seed >= 0 ? seed : 1;
    const lines = [];
    for (let index = 1; index <= takeCount; index++) {
      const vary = takeMode === 'director' && takeVarySeed;
      const shotSeed = (takeMode === 'seed' || vary) && index > 1 ? (base + (index - 1) * 10007) % 2147483646 : base;
      const camera = takeMode === 'director'
        ? ['close controlled follow', 'dramatic low diagonal framing', 'over the near shoulder'][index - 1]
        : ((current && current.structured && current.structured.camera) || w('takeSameCamera'));
      lines.push(index + ' · ' + takeMode + ' · seed ' + shotSeed + ' · ' + camera);
    }
    return lines.join('\n');
  }
  function shotsMenuBody(current, jobs, inChapter) {
    if (!current) return `<p class="director-edit-empty">${esc(w('addHint'))}</p>`;
    return `<div class="film-takes"><span>${esc(w('takeCount'))}</span><button type="button" data-take-count="1" class="${takeCount === 1 ? 'selected' : ''}">1</button><button type="button" data-take-count="2" class="${takeCount === 2 ? 'selected' : ''}">2</button><button type="button" data-take-count="3" class="${takeCount === 3 ? 'selected' : ''}">3</button></div>
      <div class="film-takes"><span>${esc(w('takeMode'))}</span><button type="button" data-take-mode="seed" class="${takeMode === 'seed' ? 'selected' : ''}">${esc(w('takeSeed'))}</button><button type="button" data-take-mode="director" class="${takeMode === 'director' ? 'selected' : ''}">${esc(w('takeDirector'))}</button><button type="button" data-take-vary-seed="1" class="${takeVarySeed ? 'selected' : ''}">${esc(w('takeVarySeed'))}</button></div>
      <pre class="film-take-preview">${esc(takePreview(current))}</pre>
      <label>${esc(w('alternateTake'))}<select data-film="take"><option value="">${esc(w('latestFinished'))}</option>${jobs.filter(j => j.status === 'done').map((j, i) => `<option value="${esc(j.id)}" ${current.selected_job === j.id ? 'selected' : ''}>${esc(wn('shot', i + 1))} · ${esc(j.take_mode || 'seed')} · ${esc(j.seed ?? '')} · ${esc(j.id.slice(0, 8))}</option>`).join('')}</select></label>
      <button type="button" role="menuitem" data-film="produce-takes" ${String(current.text || '').trim() ? '' : 'disabled'}>${esc(w('produceTakes'))}</button>
      <button type="button" role="menuitem" data-film="concat-chapter" ${inChapter.filter(x => String(x.text || '').trim()).length >= 2 ? '' : 'disabled'}>${esc(w('concatChapter'))}</button>
      <button type="button" role="menuitem" data-film="produce-shot">${esc(w('produceAlternate'))}</button>
      <button type="button" role="menuitem" data-film="review">${esc(window.t('cinema.phase3.open') || 'İncele')}</button>
      <button type="button" role="menuitem" data-film="regen">${esc(window.t('director.regen') || 'Yeniden üret')}</button>
      <span class="film-chip-row" role="group" aria-label="${esc(w('camera'))}">${cameras.map(([value, key]) => `<button type="button" data-camera="${esc(value)}" class="${(current.structured && current.structured.camera_movement) === value ? 'selected' : ''}">${esc(w(key))}</button>`).join('')}</span>`;
  }
  function assetsMenuBody() {
    return `<button type="button" role="menuitem" data-film="library">${esc(w('library'))}</button>
      <button type="button" role="menuitem" data-film="save-lib">${esc(w('saveLibrary'))}</button>`;
  }
  function directorExtrasHtml(current, jobs, selected, inChapter) {
    if (!directorBoard()) return '';
    editNarrow = stageNarrow();
    const project = window.t('director.editProject') || 'Proje';
    const shots = window.t('director.editShots') || 'Çekimler';
    const assetsLabel = window.t('director.editAssets') || 'Varlıklar';
    const more = window.t('director.editMore') || 'Kurgu işlemleri';
    const approve = window.t('director.approve') || 'Onayla';
    const groups = editNarrow
      ? `<div class="director-edit-group director-edit-overflow">
          <button type="button" class="director-edit-menu-btn" data-edit-menu="more" aria-haspopup="menu" aria-expanded="false" aria-label="${esc(more)}" title="${esc(more)}">⋯</button>
          <div class="director-edit-menu-pop" data-edit-pop="more" role="menu" hidden>
            <p class="director-edit-heading">${esc(project)}</p>${projectMenuBody()}
            <p class="director-edit-heading">${esc(shots)}</p>${shotsMenuBody(current, jobs, inChapter)}
            <p class="director-edit-heading">${esc(assetsLabel)}</p>${assetsMenuBody()}
          </div>
        </div>`
      : `${editMenu('project', project, projectMenuBody())}${editMenu('shots', shots, shotsMenuBody(current, jobs, inChapter))}${editMenu('assets', assetsLabel, assetsMenuBody())}`;
    return `<div class="director-edit-extra${editNarrow ? ' is-narrow' : ''}">
      <button type="button" class="director-edit-icon" data-film="undo" ${canUndo() ? '' : 'disabled'} aria-label="${esc(w('undo'))}" title="${esc(w('undo'))}">↶</button>
      <button type="button" class="director-edit-icon" data-film="redo" ${canRedo() ? '' : 'disabled'} aria-label="${esc(window.t('director.redo') || 'İleri al')}" title="${esc(window.t('director.redo') || 'İleri al')}">↷</button>
      ${groups}
      ${current ? `<button type="button" class="director-edit-approve" data-film="approve" ${selected ? '' : 'disabled'} title="${esc(w('approve'))}">✓ ${esc(approve)}</button>` : ''}
      <p class="film-regen-scope" id="film-regen-scope"></p>
    </div>`;
  }
  function toggleDirectorPlayback() {
    const media = player();
    if (!document.body || !document.body.classList || !document.body.classList.contains('ws-director')) return;
    if (!media || !media.getAttribute('src')) {
      const timeline = editTimeline();
      const start = heldFilmTime != null ? heldFilmTime : (timelineApi().locateShot(timeline, active)?.film || 0);
      wantPlay = true;
      seekFilmTime(start, { play: true });
      return;
    }
    if (media.paused) {
      wantPlay = true;
      void media.play().catch(() => {});
    } else {
      wantPlay = false;
      media.pause();
    }
    paintClock();
  }
  function restartDirectorPlayback() {
    wantPlay = true;
    heldFilmTime = 0;
    seekFilmTime(0, { play: true });
  }
  function bindTransport() {
    const play = document.getElementById('director-play');
    const scrub = document.getElementById('director-scrub');
    const video = player();
    if (play && play.dataset.bound !== '1') {
      play.dataset.bound = '1';
      play.addEventListener('click', () => toggleDirectorPlayback());
    }
    if (video && video.dataset.directorClick !== '1') {
      video.dataset.directorClick = '1';
      video.addEventListener('click', (event) => {
        if (!document.body || !document.body.classList || !document.body.classList.contains('ws-director')) return;
        event.preventDefault();
        toggleDirectorPlayback();
      });
    }
    if (scrub && scrub.dataset.bound !== '1') {
      scrub.dataset.bound = '1';
      scrub.addEventListener('pointerdown', () => { scrubbing = true; });
      scrub.addEventListener('pointerup', () => { scrubbing = false; paintClock(); });
      scrub.addEventListener('input', () => {
        const media = player();
        const paused = !media || media.paused;
        const value = Number(scrub.value) || 0;
        if (playMode === 'edit') seekFilmTime(value, { keepPaused: paused });
        else if (media) {
          media.currentTime = value;
          if (paused) media.pause();
          paintClock();
        }
      });
    }
    const restart = document.getElementById('director-restart');
    if (restart && restart.dataset.bound !== '1') {
      restart.dataset.bound = '1';
      restart.addEventListener('click', () => restartDirectorPlayback());
    }
    ['director-play-shot', 'director-play-edit', 'director-scope-chapter', 'director-scope-film'].forEach((id) => {
      const btn = document.getElementById(id);
      if (!btn || btn.dataset.bound === '1') return;
      btn.dataset.bound = '1';
      btn.addEventListener('click', () => {
        if (id === 'director-play-shot') playMode = 'shot';
        if (id === 'director-play-edit') playMode = 'edit';
        if (id === 'director-scope-chapter') playScope = 'chapter';
        if (id === 'director-scope-film') playScope = 'film';
        const located = timelineApi().locateShot(editTimeline(), active);
        heldFilmTime = located ? located.film : 0;
        pendingSeek = located ? located.local : pendingSeek;
        paintPlayMode();
        paintClock();
        revealTimelineShot(active);
      });
    });
    if (video && video.dataset.directorBound !== '1') {
      video.dataset.directorBound = '1';
      video.addEventListener('timeupdate', () => {
        if (scrubbing) return;
        paintClock();
      });
      video.addEventListener('play', paintClock);
      video.addEventListener('pause', paintClock);
      video.addEventListener('ended', () => {
        const key = boundPlayer + ':' + playToken;
        if (endedKey === key) return;
        endedKey = key;
        if (playMode === 'edit') advanceEdit();
        else {
          wantPlay = false;
          paintClock();
        }
      });
    }
    const tools = document.getElementById('director-edit-tools');
    if (tools && tools.dataset.bound !== '1') {
      tools.dataset.bound = '1';
      tools.addEventListener('click', (event) => {
        const toggle = event.target.closest('#director-shot-menu-btn');
        if (!toggle) return;
        event.preventDefault();
        const pop = document.getElementById('director-shot-menu-pop');
        const open = !!(pop && pop.hidden);
        if (pop) pop.hidden = !open;
        toggle.setAttribute('aria-expanded', open ? 'true' : 'false');
      });
    }
    if (typeof document.querySelectorAll !== 'function') return;
    document.querySelectorAll('[data-director-tab]').forEach((btn) => {
      if (btn.dataset.bound === '1') return;
      btn.dataset.bound = '1';
      btn.addEventListener('click', () => {
        editTab = btn.dataset.directorTab === 'queue' ? 'queue' : 'edit';
        const edit = document.getElementById('director-edit-panel');
        const queue = document.getElementById('director-queue-slot');
        if (edit) edit.hidden = editTab !== 'edit';
        if (queue) queue.hidden = editTab !== 'queue';
        document.querySelectorAll('[data-director-tab]').forEach((tab) => {
          const on = tab.dataset.directorTab === editTab;
          tab.classList.toggle('on', on);
          tab.setAttribute('aria-selected', on ? 'true' : 'false');
        });
        paintClock();
      });
    });
  }
  async function change(e) {
    const el=e.target, action=el.dataset.film, s=shot();
    if(action==='import') {
      const file=el.files?.[0]; if(!file)return;
      try {
        if(file.size>1000000)throw Error(w('fileTooLarge'));
        const r=await fetch('/api/cinema/outline-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:await file.text()})});
        const data=await r.json();if(!r.ok)throw Error(data.detail||w('fileReadError'));importData=data;
        const dialog=document.createElement('dialog');dialog.className='film-import-dialog';
        dialog.innerHTML=`<h2>${esc(w('previewImport'))}</h2><p>${esc(data.title)}</p><p>${esc(wn('shotCount',data.shots.length))} · ${esc(wn('chapterCount',new Set(data.shots.map(chapterOf)).size))} · ${groups.map(([k,l])=>`${data[k].length} ${esc(w(l).toLowerCase())}`).join(' · ')}</p><p>${esc(w('importHint'))}</p><label>${esc(w('filmName'))}<input id="film-import-title" value="${esc(data.title)}"></label><label>${esc(w('shotPreview'))}<textarea readonly rows="9">${esc(data.shots.map((s,i)=>`${i+1}. ${chapterDisplay(s.chapter)}\n${s.text}`).join('\n\n'))}</textarea></label>${data.warnings.map(w=>`<p>${esc(w)}</p>`).join('')}<button data-import="cancel">${esc(window.t('cinema.sceneCancel'))}</button><button data-import="apply">${esc(w('openAsNew'))}</button>`;
        document.body.append(dialog);dialog.showModal();dialog.addEventListener('close',()=>dialog.remove());
        dialog.addEventListener('click',async ev=>{if(ev.target.dataset.import==='cancel')dialog.close();if(ev.target.dataset.import==='apply'){ev.target.disabled=true;try{importData.title=dialog.querySelector('input').value;await api.importFilm(importData);dialog.close();render();}catch(err){api.toast(err.message);ev.target.disabled=false;}}});
      }catch(err){api.toast(err.message);}return;
    }
    if(!s)return;
    checkpoint();
    if(action==='frame'){
      const file=el.files?.[0];if(!file)return;
      const data=new FormData();data.append('file',file);
      const r=await fetch('/api/refs/upload',{method:'POST',body:data}),body=await r.json();
      if(!r.ok)throw Error(body.detail||w('uploadError'));
      s.first_frame_name=body.name;invalidate(s);await save();return;
    }
    if(['scene','text','mode'].includes(action)){s[action]=el.value;invalidate(s);}
    if(action==='take'){s.selected_job=el.value;s.review='review'; boundPlayer='';}
    if(el.dataset.asset){
      const a=assets().find(a=>a.id===el.dataset.asset);
      s.bindings=s.bindings||[];
      if(el.checked){s.bindings=s.bindings.filter(b=>{const other=assets().find(x=>x.id===b.asset_id);return (other?.identity_id||other?.id)!==(a.identity_id||a.id);});s.bindings.push({asset_id:a.id,view_pref:'auto',...(a.images?.length?{snapshot:snapshot(a)}:{})});}
      else s.bindings=s.bindings.filter(b=>b.asset_id!==a.id);
      invalidate(s);
    }
    if(el.dataset.viewPref){
      const b=s.bindings.find(b=>b.asset_id===el.dataset.viewPref);
      if(b){b.view_pref=el.value; if(el.value==='auto'){ delete b.files; } else { delete b.files; } b.selection_reason=undefined; b.resolved_view_role=undefined; invalidate(s);}
    }
    if(el.dataset.ref){const b=s.bindings.find(b=>b.asset_id===el.dataset.owner);b.files=b.files||(b.snapshot?.images||[]).map(im=>im.file);b.files=el.checked?[...new Set([...b.files,el.dataset.ref])]:b.files.filter(f=>f!==el.dataset.ref);b.view_pref='manual';invalidate(s);}
    await save();
  }
  async function click(e){
    const el=e.target.closest('button');if(!el)return;
    if (el.hasAttribute('data-take-close')) { takeRowOpen = false; previewJobId = ''; render(); return; }
    if (el.dataset.takePreview) {
      const take = ((takePayload && takePayload.takes) || []).find((item) => item.id === el.dataset.takePreview);
      if (!take || !take.selectable) { api.toast(window.t('director.takeNotReady') || 'Tamamlanmamış çekim seçilemez'); return; }
      previewJobId = take.id;
      previewReturnTime = currentFilmTime();
      pendingSeek = player() ? (player().currentTime || 0) : pendingSeek;
      render();
      syncPlayer(true);
      return;
    }
    if (el.hasAttribute('data-take-return')) {
      previewJobId = '';
      const restore = previewReturnTime;
      previewReturnTime = null;
      render();
      if (restore != null) seekFilmTime(restore, { keepPaused: true });
      else syncPlayer(true);
      return;
    }
    if (el.dataset.takeReproduce) {
      const current = shot();
      if (!current || takeProduceLock) return;
      takeProduceLock = true;
      takeStatus = window.t('director.takeWaiting') || 'Bekliyor';
      render();
      try {
        const response = await fetch('/api/cinema/takes/reproduce', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            film_id: api.get().film_id, shot_id: current.id, job_id: el.dataset.takeReproduce,
            request_id: 'repro-' + el.dataset.takeReproduce + '-' + Date.now(),
          }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || 'reproduce');
        takeStatus = window.t('director.takeQueued') || 'Sıraya alındı';
        takePayload = null;
      } catch (err) {
        takeStatus = (window.t('director.takeFailed') || 'Hata') + ': ' + (err.message || err);
      } finally {
        takeProduceLock = false;
        render();
      }
      return;
    }
    if (el.hasAttribute('data-take-use')) {
      const current = shot();
      if (!current || !previewJobId) return;
      checkpoint();
      const response = await fetch('/api/cinema/takes/select', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ film_id: api.get().film_id, shot_id: current.id, job_id: previewJobId }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.detail || 'select');
      if (data && data.shots) api.get().shots = data.shots;
      if (data && data.edit_history) api.get().edit_history = data.edit_history;
      previewJobId = '';
      takePayload = null;
      await save();
      return;
    }
    if (el.hasAttribute('data-take-new')) {
      newTakeOpen = !newTakeOpen;
      await loadCameraCatalog();
      if (newTakeOpen) await refreshTakePlan(shot());
      render();
      return;
    }
    if (el.dataset.newMode) { newTakeMode = el.dataset.newMode; await refreshTakePlan(shot()); render(); return; }
    if (el.dataset.newCount) { newTakeCount = Math.max(1, Math.min(3, Number(el.dataset.newCount) || 1)); await refreshTakePlan(shot()); render(); return; }
    if (el.dataset.framing) { framingId = el.dataset.framing; await refreshTakePlan(shot()); render(); return; }
    if (el.dataset.movement) { movementId = el.dataset.movement; await refreshTakePlan(shot()); render(); return; }
    if (el.hasAttribute('data-take-produce')) {
      if (takeProduceLock) return;
      takeProduceLock = true;
      takeStatus = window.t('director.takeWaiting') || 'Bekliyor';
      render();
      try {
        const current = shot();
        const response = await fetch('/api/cinema/takes/produce', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            film_id: api.get().film_id, shot_id: current.id, mode: newTakeMode, framing_id: framingId,
            movement_id: movementId, count: newTakeCount, quality: api.get().quality || '',
            grouping: api.get().continuum_grouping || 'cuts', request_id: String(Date.now()) + '-' + current.id,
            expert_beta57: !!(document.getElementById('cinema-beta57') && document.getElementById('cinema-beta57').checked),
            resolved_text: (document.querySelector('[data-conflict-preview]') || {}).value || '',
          }),
        });
        const data = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(data.detail || 'produce');
        takeStatus = window.t('director.takeQueued') || 'Sıraya alındı';
        takePayload = null;
        newTakeOpen = false;
      } catch (err) {
        takeStatus = (window.t('director.takeFailed') || 'Hata') + ': ' + (err.message || err);
      } finally {
        takeProduceLock = false;
        render();
      }
      return;
    }
    if(el.dataset.filmId){
      if(el.dataset.filmId===api.get().film_id)return;
      if(typeof api.switchFilm==='function') await api.switchFilm(el.dataset.filmId);
      render();
      return;
    }
    if(el.dataset.chapter){chapter=el.dataset.chapter;sceneFilter='';active='';render();return;}
    if(el.hasAttribute('data-scene')){sceneFilter=el.dataset.scene;active='';render();return;}
    if(el.dataset.shot){
      if (el.dataset.shot === active && takeRowOpen) { takeRowOpen = false; previewJobId = ''; render(); return; }
      selectShot(el.dataset.shot, true);
      return;
    }
    const action=el.dataset.film,s=shot();
    if(action==='queue'){
      const tab = document.getElementById('director-tab-queue');
      if (tab) tab.click();
      else document.body.classList.toggle('film-queue-open');
      return;
    }
    if(action==='review'){ document.getElementById('btn-cinema-review-open')?.click(); return; }
    if(action==='regen'){
      const scope = document.getElementById('film-regen-scope');
      const group = window.H3DirectorChains?.sequenceGroups
        ? (window.H3DirectorChains.sequenceGroups(api.get().shots || []).find(item => item.shots.some(row => row.id === active))?.shots || [])
        : [];
      const ids = (group.length ? group : [{id: active}]).map(item => item.id).filter(Boolean);
      if (scope) scope.textContent = (window.t('director.regenScope') || 'Yeniden üretim kapsamı') + ': ' + ids.join(', ');
      const box = document.getElementById('cinema-director-phase3');
      if (box) box.open = true;
      document.querySelector('[data-director-side-tab="review"]')?.click();
      api.toast((window.t('director.regenConfirm') || 'Yeniden üretim için inceleme panelindeki onayı kullan'));
      return;
    }
    if(action==='library'){
      if(typeof api.openLibrary==='function') api.openLibrary();
      return;
    }
    if(action==='save-lib'){
      if(typeof api.saveAllToLibrary==='function') await api.saveAllToLibrary();
      return;
    }
    if(action==='preview-refs' && s){
      await window.previewAssetReferences({prompt:s.text,asset_bindings:s.bindings ?? null,
        asset_film_id:api.get().film_id,continuation:s.mode==='continue',first_frame_name:s.first_frame_name||null});
      return;
    }
    if(action==='produce-chapter'||action==='produce-shot'){
      const selected=api.get().shots.filter(x=>action==='produce-shot'?x.id===active:chapterOf(x)===chapter);
      selected.forEach(x=>{ if(x.review!=='approved') x.review='producing'; });
      await api.produce(selected);render();return;
    }
    if(el.dataset.takeCount){takeCount=Math.max(1, Math.min(3, Number(el.dataset.takeCount) || 1)); const film=api.get(); if(film) film.take_count=takeCount; render();return;}
    if(el.dataset.takeMode){takeMode=el.dataset.takeMode==='director'?'director':'seed'; const film=api.get(); if(film) film.take_mode=takeMode; render();return;}
    if(el.dataset.takeVarySeed){takeVarySeed=!takeVarySeed; const film=api.get(); if(film) film.take_vary_seed=takeVarySeed; render();return;}
    if(action==='produce-takes'){
      if(!s||!String(s.text||'').trim()||typeof api.produceTakes!=='function'){api.toast(w('takesFailed'));return;}
      await api.produceTakes(s, takeCount);render();return;
    }
    if(action==='concat-chapter'){
      if(typeof api.concatChapter!=='function'){api.toast(w('concatNeed'));return;}
      await api.concatChapter();return;
    }
    if(el.dataset.camera){
      if(!s)return;
      checkpoint();
      const value=el.dataset.camera;
      s.structured=s.structured&&typeof s.structured==='object'?s.structured:{};
      s.structured.camera_movement=s.structured.camera_movement===value?'':value;
      invalidate(s);await save();return;
    }
    if(action==='chapter'){
      const name=await askText(w('chapterName'), wn('chapterDefault',new Set(api.get().shots.map(chapterOf)).size+1));
      if(!name?.trim())return;
      chapter=name.trim();
    }
    if(action==='add'||action==='chapter'){checkpoint();const x={id:crypto.randomUUID?.() || Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join(''),text:'',mode:'t2v',chapter,scene:sceneFilter,bindings:[],review:'draft'};api.get().shots.push(x);active=x.id;await save();return;}
    if(action==='undo'){if(history.length){future.push(clone(api.get().shots));api.get().shots=history.pop();await save();}else if((serverHistory().past||[]).length){await applyHistory('/api/cinema/history/undo');}return;}
    if(action==='redo'){if(future.length){history.push(clone(api.get().shots));api.get().shots=future.pop();await save();}else if((serverHistory().future||[]).length){await applyHistory('/api/cinema/history/redo');}return;}
    if(!s)return;
    if(['up','down','delete','duplicate'].includes(action)){
      checkpoint();const list=api.get().shots,i=list.indexOf(s);
      if(action==='delete'){list.splice(i,1);active='';}
      if(action==='duplicate'){const dupe=clone(s);dupe.id=String(Date.now())+'-'+Math.random().toString(36).slice(2);dupe.selected_job='';dupe.review='draft';dupe.approved_signature='';list.splice(i+1,0,dupe);active=dupe.id;}
      if(action==='up'||action==='down'){const n=i+(action==='up'?-1:1);if(list[n]&&chapterOf(list[n])===chapter){[list[i],list[n]]=[list[n],list[i]];invalidate(s);invalidate(list[i]);}}
      await save();return;
    }
    if(action==='clear-frame'){checkpoint();s.first_frame_name='';invalidate(s);await save();}
    if(action==='explicit'){checkpoint();s.bindings=[];invalidate(s);await save();}
    if(el.dataset.refresh){checkpoint();const b=s.bindings.find(b=>b.asset_id===el.dataset.refresh),a=assets().find(a=>a.id===el.dataset.refresh);if(a){b.snapshot=snapshot(a);if(b.view_pref==='manual'){b.files=(a.images||[]).map(im=>im.file);}else{delete b.files;b.view_pref=b.view_pref||'auto';}invalidate(s);await save();}}
    if(action==='approve'){const jobs=api.jobs().filter(j=>(j.shot_id===s.id || (j.continuum_scene_ids||[]).includes(s.id))&&j.status==='done');const j=jobs.find(j=>j.id===s.selected_job)||jobs[0];if(j){checkpoint();if(api.approve){const approved=await api.approve(s,j);Object.assign(shot(),approved);render();}else{s.selected_job=j.id;s.approved_signature=j.shot_signature||'';s.review='approved';await save();}}}
  }
  document.addEventListener('change',e=>{if(e.target.closest('#film-workspace')||e.target.closest('#director-edit-tools'))void change(e).catch(err=>api.toast(err.message));});
  document.addEventListener('click',e=>{
    const editToggle = e.target.closest && e.target.closest('[data-edit-menu]');
    if (editToggle) {
      const name = editToggle.getAttribute('data-edit-menu');
      const pop = document.querySelector('.director-edit-menu-pop[data-edit-pop="' + name + '"]');
      const open = !!(pop && pop.hidden);
      closeEditMenus();
      if (open && pop) {
        openEditMenu = name;
        placeEditMenu(editToggle, pop);
        editToggle.setAttribute('aria-expanded', 'true');
      }
      return;
    }
    if (!(e.target.closest && (e.target.closest('.director-edit-menu-pop') || e.target.closest('select') || e.target.closest('[data-take-count]')))) closeEditMenus();
    if(e.target.closest('#director-shot-menu-btn'))return;
    if(!e.target.closest('#director-edit-tools'))closeDirectorShotMenu();
    if(e.target.closest('#film-workspace')||e.target.closest('#director-edit-tools')||e.target.closest('#director-take-row'))void click(e).catch(err=>api.toast(err.message));
    if(e.target.closest('#director-shot-menu-pop button'))closeDirectorShotMenu();
    if(e.target.closest('.director-edit-menu-pop button[data-film], .director-edit-menu-pop button[data-camera]'))closeEditMenus();
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeEditMenus();
  });
  if (typeof window.addEventListener === 'function') {
    window.addEventListener('resize', () => {
      if (!directorBoard()) return;
      if (stageNarrow() !== editNarrow) render();
    });
  }
  document.addEventListener('h3-lang', () => render());
  document.addEventListener('h3-workspace', (event) => {
    const next = event && event.detail && event.detail.workspace;
    if (next !== 'director') releaseDirectorPlayer();
  });
  document.addEventListener('h3-player-clip', () => {
    if (!document.body || !document.body.classList.contains('ws-director')) boundPlayer = '';
  });
  return {render, currentChapter:()=>chapter, active:()=>active, select: selectShot, releasePlayer: releaseDirectorPlayer, retryMedia: () => { boundPlayer = ''; syncPlayer(true); }};
};

(() => {
  if (!document || typeof document.addEventListener !== 'function' || typeof document.createElement !== 'function') return;
  const MIN_PLAYER = 120;
  const MIN_LOWER = 72;
  const keyFor = () => (document.documentElement?.dataset?.uiStyle === 'h3-v2' ? 'h3-director-split-v2' : 'h3-director-split-classic');
  const saved = () => {
    try {
      const value = Number(localStorage.getItem(keyFor()));
      return Number.isFinite(value) && value >= MIN_LOWER ? value : 0;
    } catch { return 0; }
  };
  const lowerPane = () => {
    if (document.documentElement?.dataset?.uiStyle === 'h3-v2') return document.getElementById('v2-timeline-dock');
    const queue = document.getElementById('director-queue-slot');
    if (queue && !queue.hidden) return queue;
    return document.getElementById('director-edit-panel');
  };
  const frame = () => {
    if (document.documentElement?.dataset?.uiStyle === 'h3-v2') return document.querySelector('#view-cinema .cinema-panel');
    return document.getElementById('director-stage');
  };
  const playerBox = () => document.getElementById('player-stage') || document.getElementById('director-player-slot');
  function applySaved() {
    const height = saved();
    document.body?.classList.toggle('director-split-locked', height > 0);
    if (height > 0) document.body.style.setProperty('--director-lower-h', height + 'px');
    else document.body?.style.removeProperty('--director-lower-h');
    fitClassic();
  }
  function fitClassic() {
    if (document.documentElement?.dataset?.uiStyle === 'h3-v2') return;
    if (document.body?.classList.contains('director-split-locked')) return;
    const stage = document.getElementById('director-stage');
    const panel = lowerPane();
    if (!stage || !panel || panel.hidden) return;
    panel.style.maxHeight = '';
    const room = Math.floor(stage.getBoundingClientRect().bottom - panel.getBoundingClientRect().top);
    if (room > 64 && panel.scrollHeight > room + 1) panel.style.maxHeight = room + 'px';
  }
  function place() {
    if (!document.body?.classList.contains('ws-director')) {
      document.getElementById('director-split')?.remove();
      return;
    }
    let split = document.getElementById('director-split');
    if (!split) {
      split = document.createElement('div');
      split.id = 'director-split';
      split.className = 'director-split';
      split.setAttribute('role', 'separator');
      split.setAttribute('aria-orientation', 'horizontal');
      split.tabIndex = 0;
      bind(split);
    }
    const v2 = document.documentElement?.dataset?.uiStyle === 'h3-v2';
    const dock = document.getElementById('v2-timeline-dock');
    const stage = document.getElementById('director-stage');
    const tabs = stage?.querySelector('.director-edit-tabs');
    if (v2 && dock?.parentNode) dock.parentNode.insertBefore(split, dock);
    else if (stage && tabs) stage.insertBefore(split, tabs);
    split.setAttribute('aria-label', (window.t && window.t('director.split')) || 'Oynatıcı ve kurgu yüksekliği');
    split.title = split.getAttribute('aria-label');
    applySaved();
  }
  function clamp(next) {
    const box = frame();
    const player = playerBox();
    const lower = lowerPane();
    if (!box || !player || !lower) return Math.max(MIN_LOWER, next);
    const room = box.clientHeight - MIN_PLAYER - (box.clientHeight - player.clientHeight - lower.clientHeight);
    return Math.max(MIN_LOWER, Math.min(Math.max(MIN_LOWER, room), next));
  }
  function commit(height) {
    const next = clamp(height);
    try { localStorage.setItem(keyFor(), String(Math.round(next))); } catch {}
    applySaved();
  }
  function bind(split) {
    let startY = 0;
    let startH = 0;
    split.addEventListener('pointerdown', (event) => {
      const lower = lowerPane();
      if (!lower) return;
      startY = event.clientY;
      startH = lower.getBoundingClientRect().height;
      split.setPointerCapture?.(event.pointerId);
      event.preventDefault();
    });
    split.addEventListener('pointermove', (event) => {
      if (!split.hasPointerCapture?.(event.pointerId)) return;
      commit(startH + (startY - event.clientY));
    });
    split.addEventListener('pointerup', (event) => {
      if (split.hasPointerCapture?.(event.pointerId)) split.releasePointerCapture(event.pointerId);
    });
    split.addEventListener('dblclick', () => {
      try { localStorage.removeItem(keyFor()); } catch {}
      applySaved();
    });
    split.addEventListener('keydown', (event) => {
      if (event.key !== 'ArrowUp' && event.key !== 'ArrowDown') return;
      const lower = lowerPane();
      if (!lower) return;
      event.preventDefault();
      const delta = event.key === 'ArrowUp' ? 16 : -16;
      commit(lower.getBoundingClientRect().height + delta);
    });
  }
  const sync = () => { if (document.documentElement && document.body) { place(); requestAnimationFrame(fitClassic); } };
  document.addEventListener('h3-ui-style', () => requestAnimationFrame(() => requestAnimationFrame(sync)));
  document.addEventListener('h3-workspace', () => requestAnimationFrame(sync));
  document.addEventListener('h3-lang', sync);
  window.addEventListener?.('resize', () => { if (document.body) applySaved(); });
  if (typeof MutationObserver === 'function') {
    const host = document.getElementById('film-workspace');
    if (host) new MutationObserver(() => requestAnimationFrame(fitClassic)).observe(host, { childList: true, subtree: true });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', sync);
  else sync();
  if (typeof MutationObserver === 'function' && document.documentElement) {
    new MutationObserver(sync).observe(document.documentElement, { attributes: true, attributeFilter: ['data-ui-style'] });
  }
})();
