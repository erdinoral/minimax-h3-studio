(function (root) {
  'use strict';

  function modal() {
    return document.getElementById('cinema-review-modal');
  }

  function cinema() {
    return typeof root.ensureCinema === 'function' ? root.ensureCinema() : {};
  }

  function selectedShot() {
    const film = cinema();
    const shots = film.shots || [];
    const active = document.querySelector('#film-workspace [data-shot].selected');
    const id = active && active.getAttribute('data-shot');
    return shots.find((shot) => shot.id === id) || shots.find((shot) => shot.id === film.active_shot) || shots[0] || null;
  }

  function player() {
    return document.getElementById('cinema-review-player');
  }

  function escapeHtml(value) {
    return String(value || '').replace(/[&<>"']/g, (ch) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
    }[ch]));
  }

  function seek(seconds) {
    const moment = Math.max(0, Number(seconds) || 0);
    const video = player();
    if (video) video.currentTime = moment;
    const stage = document.getElementById('player');
    if (stage) stage.currentTime = moment;
  }

  function setStatus(text) {
    const box = document.getElementById('cinema-review-status');
    if (box) box.textContent = text || '';
  }

  function renderNotes(notes) {
    const list = document.getElementById('cinema-review-notes');
    if (!list) return;
    list.innerHTML = (notes || []).map((note) => (
      '<button type="button" class="btn-ghost" data-seek="' + note.start + '">' +
      Number(note.start).toFixed(1) + '–' + Number(note.end).toFixed(1) + ' · ' + escapeHtml(note.text) + '</button>'
    )).join('') || '<p class="muted">Not yok</p>';
  }

  function renderSheet(sheet) {
    const box = document.getElementById('cinema-review-sheet');
    if (!box) return;
    box.innerHTML = ((sheet && sheet.frames) || []).map((frame) => (
      '<button type="button" data-seek="' + frame.t + '"><img src="/api/refs/' + encodeURIComponent(frame.file) + '" alt="' + frame.t + '"><small>' + frame.t + 's</small></button>'
    )).join('') || '<p class="muted">Kare yok</p>';
  }

  function renderTakes(payload) {
    const box = document.getElementById('cinema-review-takes');
    if (!box) return;
    const takes = (payload && payload.takes) || [];
    box.innerHTML = takes.map((take) => (
      '<figure><video muted playsinline preload="metadata" data-take-video src="' + escapeHtml(take.url) + '"></video>' +
      '<figcaption>' + escapeHtml(String(take.id).slice(0, 8)) + (take.selected ? ' · seçili' : '') +
      ' <button type="button" data-select-take="' + escapeHtml(take.id) + '">Ana kurguya seç</button></figcaption></figure>'
    )).join('') || '<p class="muted">Karşılaştırılacak çekim yok</p>';
  }

  function renderQuality(report) {
    const box = document.getElementById('cinema-review-quality');
    if (!box) return;
    const issues = (report && report.issues) || [];
    const visual = (report && report.visual_checks) || [];
    const ran = !!(report && report.visual_analysis_ran);
    box.textContent = [
      issues.length ? issues.map((item) => item.kind + ': ' + item.detail).join('\n') : 'Yapısal sorun yok',
      '',
      ran ? 'Görsel analiz: yapıldı' : 'Görsel analiz: yapılmadı',
      visual.map((item) => item.label + ' — ' + item.status + ' — ' + item.detail).join('\n'),
    ].join('\n');
  }

  async function readJson(response) {
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || 'İstek başarısız');
    return data;
  }

  async function refresh() {
    const shot = selectedShot();
    const review = await readJson(await fetch('/api/cinema/review'));
    renderNotes(review.notes || []);
    renderQuality(review.quality || {});
    const film = cinema();
    film.director_notes = review.notes || [];
    film.contact_sheets = review.contact_sheets || {};
    film.edit_history = review.edit_history || {};
    if (!shot) return;
    const jobId = shot.selected_job || '';
    const video = player();
    if (video && jobId) video.src = '/api/gallery/' + encodeURIComponent(jobId) + '/video';
    renderSheet((review.contact_sheets || {})[jobId]);
    const takes = await readJson(await fetch('/api/cinema/takes/' + encodeURIComponent(shot.id)));
    renderTakes(takes);
  }

  function syncTakes(playing) {
    const videos = [...document.querySelectorAll('#cinema-review-takes video')];
    const lead = videos[0];
    videos.forEach((video) => {
      if (lead && video !== lead) video.currentTime = lead.currentTime;
      if (playing) video.play().catch(() => {});
      else video.pause();
    });
  }

  function bindTakeSync() {
    const videos = [...document.querySelectorAll('#cinema-review-takes video')];
    const lead = videos[0];
    if (!lead || lead.dataset.syncBound === '1') return;
    lead.dataset.syncBound = '1';
    lead.addEventListener('timeupdate', () => {
      videos.forEach((video) => {
        if (video !== lead && Math.abs(video.currentTime - lead.currentTime) > 0.15) {
          video.currentTime = lead.currentTime;
        }
      });
    });
    lead.addEventListener('play', () => syncTakes(true));
    lead.addEventListener('pause', () => syncTakes(false));
  }

  async function regional(queue) {
    const shot = selectedShot();
    const confirm = !!document.getElementById('cinema-regional-confirm')?.checked;
    if (queue && !confirm) {
      setStatus('Yeniden üretim için onay gerekli');
      return;
    }
    const plan = await readJson(await fetch('/api/cinema/regional-plan', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ shot_id: shot && shot.id, confirm: queue ? confirm : false, queue: !!queue }),
    }));
    const deps = (plan.dependents || []).join(', ') || 'yok';
    const unit = (plan.unit_ids || []).join(', ');
    setStatus((plan.message || '') + ' Birim: ' + unit + ' · Bağımlı: ' + deps + (plan.queued ? ' · kuyruğa alındı' : ' · üretim başlamadı'));
  }

  function bind() {
    const host = modal();
    if (!host || host.dataset.bound === '1') return;
    host.dataset.bound = '1';
    document.getElementById('btn-cinema-review-open')?.addEventListener('click', async () => {
      host.hidden = false;
      host.classList.remove('hidden');
      host.setAttribute('aria-hidden', 'false');
      await refresh();
      bindTakeSync();
    });
    document.getElementById('btn-cinema-review-close')?.addEventListener('click', () => {
      host.hidden = true;
      host.classList.add('hidden');
      host.setAttribute('aria-hidden', 'true');
    });
    host.addEventListener('click', async (event) => {
      const seekBtn = event.target.closest('[data-seek]');
      if (seekBtn) seek(seekBtn.getAttribute('data-seek'));
      const pick = event.target.closest('[data-select-take]');
      if (pick) {
        const shot = selectedShot();
        await readJson(await fetch('/api/cinema/takes/select', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ shot_id: shot && shot.id, job_id: pick.getAttribute('data-select-take') }),
        }));
        await refresh();
        bindTakeSync();
      }
    });
    document.getElementById('btn-cinema-note-now')?.addEventListener('click', () => {
      const video = player();
      const moment = video ? video.currentTime || 0 : 0;
      const start = document.getElementById('cinema-review-start');
      const end = document.getElementById('cinema-review-end');
      if (start) start.value = String(moment.toFixed(1));
      if (end) end.value = String(moment.toFixed(1));
    });
    document.getElementById('btn-cinema-note-add')?.addEventListener('click', async () => {
      const shot = selectedShot();
      const video = player();
      const text = document.getElementById('cinema-review-note')?.value || '';
      const start = Number(document.getElementById('cinema-review-start')?.value || video?.currentTime || 0);
      const end = Number(document.getElementById('cinema-review-end')?.value || start);
      await readJson(await fetch('/api/cinema/notes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ shot_id: shot && shot.id, job_id: shot && shot.selected_job, start, end, text }),
      }));
      await refresh();
    });
    document.getElementById('btn-cinema-contact')?.addEventListener('click', async () => {
      const shot = selectedShot();
      if (!shot || !shot.selected_job) {
        setStatus('Önce bitmiş bir çekim seç');
        return;
      }
      const interval = Number(document.getElementById('cinema-contact-interval')?.value || 1);
      const sheet = await readJson(await fetch('/api/cinema/contact-sheet', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ shot_id: shot.id, job_id: shot.selected_job, interval }),
      }));
      renderSheet(sheet);
      setStatus(sheet.frames ? sheet.frames.length + ' kare' : 'Kare çıkarılamadı');
    });
    document.getElementById('btn-cinema-takes-play')?.addEventListener('click', () => syncTakes(true));
    document.getElementById('btn-cinema-takes-pause')?.addEventListener('click', () => syncTakes(false));
    document.getElementById('btn-cinema-history-undo')?.addEventListener('click', async () => {
      await readJson(await fetch('/api/cinema/history/undo', { method: 'POST' }));
      await refresh();
    });
    document.getElementById('btn-cinema-history-redo')?.addEventListener('click', async () => {
      await readJson(await fetch('/api/cinema/history/redo', { method: 'POST' }));
      await refresh();
    });
    document.getElementById('btn-cinema-regional')?.addEventListener('click', () => regional(false));
    document.getElementById('btn-cinema-regional-regen')?.addEventListener('click', () => regional(true));
  }

  root.H3DirectorPhase3 = { bind, refresh, seek };
})(typeof window !== 'undefined' ? window : globalThis);
