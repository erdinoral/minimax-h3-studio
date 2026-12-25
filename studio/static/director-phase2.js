(function (root) {
  'use strict';

  function host() {
    return document.getElementById('cinema-director-phase2');
  }

  function read(cinema) {
    const box = host();
    const seconds = Number(box?.querySelector('#cinema-pilot-seconds')?.value || cinema?.pilot?.seconds || 0) || 0;
    const prev = (cinema && cinema.pilot) || {};
    const status = seconds ? (prev.status || 'idle') : 'idle';
    return {
      take_count: Math.max(1, Math.min(3, Number(box?.querySelector('#cinema-take-count')?.value || cinema?.take_count || 1) || 1)),
      take_mode: (box?.querySelector('#cinema-take-mode')?.value || cinema?.take_mode) === 'director' ? 'director' : 'seed',
      take_vary_seed: box ? !!box.querySelector('#cinema-take-vary-seed')?.checked : !!cinema?.take_vary_seed,
      reference_mode: (box?.querySelector('#cinema-reference-mode')?.value || cinema?.reference_mode) === 'sheet' ? 'sheet' : 'separate',
      director_refs_enabled: box ? !!box.querySelector('#cinema-director-refs')?.checked : !!cinema?.director_refs_enabled,
      pilot: {
        seconds,
        status: !seconds ? 'idle' : status,
        approved: !!prev.approved && status === 'approved',
      },
    };
  }

  function fill(cinema) {
    const box = host();
    if (!box) return;
    const enabled = box.querySelector('#cinema-director-refs');
    const mode = box.querySelector('#cinema-reference-mode');
    const pilot = box.querySelector('#cinema-pilot-seconds');
    const takes = box.querySelector('#cinema-take-count');
    if (enabled && document.activeElement !== enabled) enabled.checked = !!cinema?.director_refs_enabled;
    if (mode && document.activeElement !== mode) mode.value = cinema?.reference_mode === 'sheet' ? 'sheet' : 'separate';
    if (pilot && document.activeElement !== pilot) pilot.value = String((cinema?.pilot && cinema.pilot.seconds) || 0);
    if (takes && document.activeElement !== takes) takes.value = String(Math.max(1, Math.min(3, Number(cinema?.take_count) || 1)));
    const takeMode = box.querySelector('#cinema-take-mode');
    const vary = box.querySelector('#cinema-take-vary-seed');
    if (takeMode && document.activeElement !== takeMode) takeMode.value = cinema?.take_mode === 'director' ? 'director' : 'seed';
    if (vary && document.activeElement !== vary) vary.checked = !!cinema?.take_vary_seed;
  }

  function status(text) {
    const box = document.getElementById('cinema-phase2-status');
    if (!box) return;
    box.hidden = !text;
    box.textContent = text || '';
  }

  function bind(getCinema, save) {
    const box = host();
    if (!box || box.dataset.bound === '1') return;
    box.dataset.bound = '1';
    box.addEventListener('change', () => {
      const cinema = getCinema();
      Object.assign(cinema, read(cinema));
      if (typeof save === 'function') save();
    });
    document.getElementById('btn-cinema-ref-plan')?.addEventListener('click', async () => {
      const cinema = getCinema();
      Object.assign(cinema, read(cinema));
      if (typeof save === 'function') await save();
      const plan = await fetch('/api/cinema/reference-plan').then((r) => r.json());
      const lines = (plan.jobs || []).map((job) => `${job.name} / ${job.role}: ${job.purpose}${job.missing ? ' · eksik' : ''}`);
      status(lines.join('\n') || 'Referans planı boş');
    });
    document.getElementById('btn-cinema-ref-generate')?.addEventListener('click', async () => {
      const cinema = getCinema();
      cinema.director_refs_enabled = true;
      Object.assign(cinema, read(cinema), { director_refs_enabled: true });
      if (typeof save === 'function') await save();
      const result = await fetch('/api/cinema/generate-director-refs', { method: 'POST' }).then((r) => r.json());
      status((result.queued || []).length ? `${result.queued.length} referans kuyruğa alındı` : 'Eksik referans yok');
    });
    document.getElementById('btn-cinema-ref-sheet')?.addEventListener('click', async () => {
      const cinema = getCinema();
      const shot = (cinema.shots || []).find((item) => item.id === cinema.active_shot) || (cinema.shots || [])[0];
      if (!shot) {
        status('Sahne yok');
        return;
      }
      const sheet = await fetch('/api/cinema/reference-sheet', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ shot_id: shot.id }),
      }).then((r) => r.json());
      status(sheet.file ? `Tablo ${sheet.file} · ilk kare değil` : (sheet.detail || 'Tablo kurulamadı'));
    });
    document.getElementById('btn-cinema-pilot-approve')?.addEventListener('click', async () => {
      const result = await fetch('/api/cinema/pilot/approve', { method: 'POST' }).then((r) => r.json());
      if (result.pilot) getCinema().pilot = result.pilot;
      status('Pilot onaylandı. Kalan sahneler üretilebilir.');
      if (typeof save === 'function') await save();
    });
  }

  root.H3DirectorPhase2 = { read, fill, bind, status };
})(typeof window !== 'undefined' ? window : globalThis);
