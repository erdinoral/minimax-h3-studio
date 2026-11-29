/* Editable music scenes: stable slots, non-destructive takes, song-clock playback. */
(() => {
  const copy = value => JSON.parse(JSON.stringify(value));
  const end = scenes => scenes.reduce((n, s) => Math.max(n, s.start + s.duration), 0);
  function createModel(saved = {}) {
    let scenes = Array.isArray(saved.scenes) ? copy(saved.scenes) : [];
    const selectedTake = s => s.takes.find(t => t.id === s.selectedTakeId);
    return {
      get scenes() { return scenes; }, end: () => end(scenes),
      snapshot: () => ({ version: 1, scenes: copy(scenes) }),
      restore(data) { scenes = Array.isArray(data?.scenes) ? copy(data.scenes) : []; },
      register(job, spec, sceneId) {
        let scene = scenes.find(s => s.id === sceneId);
        if (!scene) {
          scene = { id: spec.id, name: spec.name || `Scene ${scenes.length + 1}`, start: spec.start,
            duration: spec.duration, prompt: spec.prompt, request: copy(spec.request), takes: [], selectedTakeId: null };
          scenes.push(scene);
        }
        if (!scene.takes.some(t => t.id === job.id)) scene.takes.push({ id: job.id, status: job.status || 'queued', progress: 0, trimIn: 0,
          prompt: spec.prompt || scene.prompt, request: copy(spec.request || scene.request) });
        if (!scene.selectedTakeId) scene.selectedTakeId = job.id;
        if (sceneId && spec.replacePrevious) scene.pendingReplacement = job.id;
        return scene;
      },
      update(jobs) {
        let changed = false;
        for (const scene of scenes) for (const take of scene.takes) {
          const job = jobs.find(j => j.id === take.id);
          if (!job) continue;
          const next = { ...take, status: job.status, progress: job.progress || 0,
            error: job.error || '', url: job.output?.url || take.url, label: job.progress_label || '' };
          if (JSON.stringify(next) !== JSON.stringify(take)) { Object.assign(take, next); changed = true; }
        }
        for (const scene of scenes) {
          const replacement = scene.takes.find(t => t.id === scene.pendingReplacement);
          if (replacement?.status === 'done' && replacement.url) {
            scene.selectedTakeId = replacement.id;
            scene.prompt = replacement.prompt || scene.prompt;
            scene.request = replacement.request ? copy(replacement.request) : scene.request;
            scene.takes = [replacement];
            delete scene.pendingReplacement;
            changed = true;
          }
        }
        return changed;
      },
      selectedTake,
      choose(sceneId, takeId) {
        const s = scenes.find(s => s.id === sceneId);
        if (!s?.takes.some(t => t.id === takeId && t.status === 'done' && t.url)) throw Error('This take is not ready.');
        s.selectedTakeId = takeId;
        const take = selectedTake(s);
        s.prompt = take.prompt || s.prompt;
        s.request = take.request ? copy(take.request) : s.request;
      },
      edit(id, values) {
        const s = scenes.find(s => s.id === id); if (!s) throw Error('Scene not found');
        const duration = Number(values.duration), trim = Number(values.trimIn);
        if (!Number.isFinite(duration) || duration <= 0 || !Number.isFinite(trim) || trim < 0) throw Error('Invalid trim');
        if (!String(values.prompt || '').trim()) throw Error('Write a scene prompt first.');
        const rendered = s.request?.music_video?.duration_sec || s.duration;
        if (duration + trim > rendered + .05) throw Error('Trim exceeds the original clip duration.');
        const delta = duration - s.duration;
        for (const later of scenes) if (later.start >= s.start + s.duration - .001 && later.id !== s.id) later.start += delta;
        s.duration = duration; s.name = values.name; s.prompt = values.prompt;
        if (values.sectionPrompts && s.request) s.request.continuum_segment_prompts = [values.prompt, ...values.sectionPrompts];
        const take = selectedTake(s); if (take) take.trimIn = trim;
      },
      move(id, delta) {
        const i = scenes.findIndex(s => s.id === id), j = i + delta;
        if (i < 0 || j < 0 || j >= scenes.length) return;
        [scenes[i], scenes[j]] = [scenes[j], scenes[i]];
        let at = 0; for (const s of scenes) { s.start = at; at += s.duration; }
      },
      remove(id) { scenes = scenes.filter(s => s.id !== id); let at = 0; for (const s of scenes) { s.start = at; at += s.duration; } },
      at(time) { return scenes.find(s => time >= s.start && time < s.start + s.duration); },
      exportClips() {
        if (!scenes.length) throw Error('No scenes in the workspace.');
        let at = 0;
        return scenes.map(s => {
          const t = selectedTake(s);
          if (!t?.url || t.status !== 'done') throw Error(`Scene not ready: ${s.name}`);
          if (Math.abs(s.start - at) > .05) throw Error('The sequence has a gap or overlap.');
          at += s.duration;
          return { job_id: t.id, start: s.start, duration: s.duration, trim_in: t.trimIn || 0 };
        });
      },
    };
  }
  function mount(root, options) {
    const model = createModel(); let selected = null, playing = false, activeUrl = '', visible = true, regenerating = false, submitting = false;
    let editorOpen = false, followedScene = null;
    const audio = options.audio;
    const tr = () => document.documentElement.lang === 'tr';
    const text = (a, b) => tr() ? a : b;
    const node = (tag, label, cls) => { const n = document.createElement(tag); if (label) n.textContent = label; if (cls) n.className = cls; return n; };
    const clock = n => `${Math.floor(n / 60)}:${(n % 60).toFixed(2).padStart(5, '0')}`;
    const preview = document.getElementById('music-video-edit-preview');
    const hint = document.getElementById('music-video-edit-empty');
    const controls = node('div', '', 'music-edit-toolbar');
    const button = (label, action, parent = controls) => { const b = node('button', label, 'btn-secondary'); b.type = 'button'; b.addEventListener('click', () => Promise.resolve().then(action).catch(e => status.textContent = e.message)); parent.append(b); return b; };
    const play = button('', async () => { if (!audio.paused) { audio.pause(); return; } if (!model.scenes.length) return; if (audio.currentTime >= model.end()) audio.currentTime = 0; options.showWorkspace(); await audio.play(); playing = true; render(); sync(); });
    play.classList.add('music-edit-play');
    button('≪', () => { audio.currentTime = Math.max(0, audio.currentTime - 5); sync(); });
    button('≫', () => { audio.currentTime = Math.min(model.end(), audio.currentTime + 5); sync(); });
    const next = button('', () => { selected = null; audio.currentTime = Math.min(model.end(), audio.duration || model.end()); options.onNext(); render(); });
    const exportButton = button('', async () => {
      const clips = model.exportClips(); exportButton.disabled = true; status.textContent = text('Dışa aktarılıyor…', 'Exporting…');
      try { const result = await options.export(clips); link.href = result.url; link.hidden = false; link.textContent = text('MP4 indir', 'Download MP4'); status.textContent = text('Video hazır.', 'Video ready.'); }
      finally { exportButton.disabled = false; }
    });
    const link = node('a', '', 'btn-secondary'); link.hidden = true; link.download = ''; controls.append(link);
    const summary = node('span', '', 'muted'); controls.append(summary);
    const menu = button('☰', () => { selected ||= model.scenes[0]?.id; editorOpen = !editorOpen; render(); });
    menu.setAttribute('aria-controls', 'music-edit-scene-settings');
    const scrub = node('input', '', 'music-edit-scrub'); scrub.type = 'range'; scrub.min = 0; scrub.max = 0; scrub.step = .01; scrub.value = 0;
    scrub.setAttribute('aria-label', text('Çalışmada gezin', 'Seek sequence'));
    const position = node('output', '0:00.00 / 0:00.00', 'music-edit-position');
    const transport = node('div', '', 'music-edit-transport'); transport.append(scrub, position);
    let scrubbing = false;
    scrub.addEventListener('pointerdown', () => { scrubbing = true; });
    const seek = () => {
      // Showing the workspace synchronizes its preview; capture the user's value first.
      const target = Number(scrub.value);
      options.showWorkspace(); audio.currentTime = target; sync();
    };
    scrub.addEventListener('input', seek);
    scrub.addEventListener('change', () => { seek(); scrubbing = false; sync(); });
    scrub.addEventListener('pointerup', () => { scrubbing = false; sync(); });
    scrub.addEventListener('pointercancel', () => { scrubbing = false; sync(); });
    const rail = node('div', '', 'music-edit-rail'); rail.setAttribute('role', 'list');
    const editor = node('div', '', 'music-edit-editor');
    editor.id = 'music-edit-scene-settings'; editor.hidden = true;
    const status = node('p', '', 'muted'); status.setAttribute('role', 'status');
    next.hidden = true;
    const spectrum = node('canvas', '', 'music-edit-spectrum');
    spectrum.height = 64;
    spectrum.addEventListener('click', e => { const r = spectrum.getBoundingClientRect(); audio.currentTime = Math.max(0, Math.min(model.end(), (e.clientX-r.left)/r.width*model.end())); sync(); });
    const footer = node('div', '', 'music-edit-footer'); footer.append(exportButton, link);
    root.append(spectrum, transport, controls, rail, editor, status, footer);
    function drawSpectrum() {
      const bins = options.peaks?.(); const w = spectrum.width = Math.max(300, spectrum.clientWidth); const h = spectrum.height; const ctx = spectrum.getContext('2d'); ctx.clearRect(0,0,w,h);
      if (!bins?.length) return;
      const ratio = Math.min(1, model.end() / (audio.duration || model.end() || 1));
      for (let x=0;x<w;x+=3) { const v = bins[Math.min(bins.length-1, Math.floor(x/w*bins.length*ratio))] || 0; ctx.fillStyle = x/w <= audio.currentTime/(model.end()||1) ? '#f58230' : '#72849b'; ctx.fillRect(x,(h-v*h)/2,2,Math.max(2,v*h)); }
    }
    const changed = () => { link.hidden = true; options.onChange(); render(); };
    const pending = scene => scene.takes.some(t => ['queued', 'running'].includes(t.status));
    async function regenerate(scene, singing = false) {
      if (regenerating || submitting || pending(scene)) return;
      regenerating = true; render();
      try {
        await options.regenerate(scene, { singing });
        status.textContent = text('Yeni alternatif sıraya alındı. Önceki seçim korundu.', 'New take queued. Previous selection was preserved.');
      } finally { regenerating = false; render(); }
    }
    function render() {
      if (editor.contains(document.activeElement) && ['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;
      drawSpectrum();
      play.textContent = playing ? 'Ⅱ' : '▶';
      play.setAttribute('aria-label', playing ? text('Duraklat', 'Pause') : text('Oynat', 'Play'));
      play.title = play.getAttribute('aria-label');
      play.setAttribute('aria-pressed', String(playing));
      menu.title = text('Sahne düzenleme menüsü', 'Scene editing menu'); menu.setAttribute('aria-label', menu.title);
      menu.setAttribute('aria-expanded', String(editorOpen)); menu.disabled = !model.scenes.length;
      editor.hidden = !editorOpen;
      scrub.max = model.end(); scrub.disabled = !model.scenes.length;
      next.textContent = text('Sonraki sahne', 'Next scene'); exportButton.textContent = text('Dışa aktar', 'Export');
      summary.textContent = `${model.scenes.length} ${text('sahne', 'scenes')} · ${clock(model.end())}`;
      rail.replaceChildren(); editor.replaceChildren();
      if (!model.scenes.length) rail.append(node('p', text('Üretilen klipler burada sırayla yer alacak.', 'Generated clips will appear here in sequence.'), 'muted'));
      for (const scene of model.scenes) {
        const card = node('div', '', 'music-edit-card'); card.setAttribute('role', 'listitem');
        const take = model.selectedTake(scene); const b = node('button', '', 'music-edit-scene'); b.type = 'button';
        const current = scene.id === model.at(audio.currentTime)?.id;
        b.classList.toggle('on', current); b.dataset.sceneId = scene.id;
        if (current) b.setAttribute('aria-current', 'true');
        b.append(node('strong', scene.name), node('small', `${clock(scene.start)} – ${clock(scene.start + scene.duration)}`));
        if (take?.url) { const v = node('video'); v.muted = true; v.preload = 'metadata'; v.src = take.url + '#t=0.1'; b.append(v); }
        b.append(node('small', take?.status === 'done' ? text('Hazır', 'Ready') : `${take?.status || ''} · ${take?.progress || 0}%`));
        b.addEventListener('click', () => { audio.pause(); if (selected !== scene.id) editorOpen = false; selected = scene.id; audio.currentTime = scene.start; options.showWorkspace(); render(); sync(); }); card.append(b);
        const quick = node('div', '', 'music-edit-card-actions'); card.append(quick);
        button(text('Düzenle', 'Edit'), () => { selected = scene.id; editorOpen = true; render(); }, quick);
        const retry = button(text('Yeniden üret', 'Regenerate'), () => {
          selected = scene.id; editorOpen = true; render();
          editor.querySelector('textarea')?.focus();
          editor.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }, quick);
        const sing = button(text('Şarkıyı söyle', 'Sing the song'), () => regenerate(scene, true), quick);
        retry.disabled = sing.disabled = regenerating || submitting || !scene.request || pending(scene);
        if (options.canSing && !options.canSing(scene)) {
          sing.disabled = true;
          sing.title = text('Şarkı desteği için mevcut kuyruk bittikten sonra Studio yeniden başlatılmalı.', 'Restart Studio after the current queue finishes to enable song guidance.');
        }
        const remove = button(text('Çalışmadan kaldır', 'Remove from sequence'), () => {
          audio.pause(); model.remove(scene.id); if (selected === scene.id) selected = null;
          audio.currentTime = Math.min(audio.currentTime, model.end()); activeUrl = ''; changed(); sync();
        }, quick);
        remove.disabled = regenerating || submitting || pending(scene);
        rail.append(card);
      }
      const scene = model.scenes.find(s => s.id === selected); if (!scene) return;
      const field = (title, value, type = 'text') => { const label = node('label', title); const input = node(type === 'textarea' ? 'textarea' : 'input'); if (type !== 'textarea') input.type = type; input.value = value; label.append(input); editor.append(label); return input; };
      const name = field(text('Sahne adı', 'Scene name'), scene.name);
      const prompt = field('Prompt', scene.prompt, 'textarea'); prompt.rows = 3;
      const sectionPrompts = (scene.request?.continuum_segment_prompts || []).slice(1).map((value, i) => {
        const input = field(`${text('Bölüm', 'Section')} ${i + 2} · Prompt`, value, 'textarea'); input.rows = 2; return input;
      });
      const trim = field(text('Klip içinden başlangıç (sn)', 'Clip in-point (s)'), model.selectedTake(scene)?.trimIn || 0, 'number'); trim.min = 0; trim.step = .1;
      const duration = field(text('Kullanılan süre (sn)', 'Used duration (s)'), scene.duration, 'number'); duration.min = .1; duration.step = .1;
      const takesLabel = node('label', text('Alternatifler', 'Takes')); const takes = node('select');
      scene.takes.forEach((take, i) => { const o = node('option', `${i + 1} · ${take.status}${take.error ? ' · ' + take.error : ''}`); o.value = take.id; o.selected = take.id === scene.selectedTakeId; o.disabled = take.status !== 'done' || !take.url; takes.append(o); });
      takes.addEventListener('change', () => { model.choose(scene.id, takes.value); activeUrl = ''; changed(); sync(); }); takesLabel.append(takes); editor.append(takesLabel);
      const actions = node('div', '', 'music-edit-actions'); editor.append(actions);
      const apply = () => { model.edit(scene.id, { name: name.value, prompt: prompt.value, duration: duration.value, trimIn: trim.value,
        sectionPrompts: sectionPrompts.length ? sectionPrompts.map(input => input.value) : null }); changed(); };
      button(text('Düzenlemeyi uygula', 'Apply changes'), apply, actions);
      const regen = button(regenerating ? text('Sıraya alınıyor…', 'Queuing…') : text('Onayla ve yeniden üret', 'Confirm and regenerate'), async () => {
        apply(); regenerating = true; render();
        try { await options.regenerate(scene); status.textContent = text('Yeni alternatif sıraya alındı. Önceki seçim korundu.', 'New take queued. Previous selection was preserved.'); }
        finally { regenerating = false; render(); }
      }, actions); regen.disabled = regenerating || !scene.request || scene.takes.some(t => ['queued', 'running'].includes(t.status));
      button('←', () => { model.move(scene.id, -1); changed(); }, actions);
      button('→', () => { model.move(scene.id, 1); changed(); }, actions);
      button(text('Çalışmadan çıkar', 'Remove from sequence'), () => { model.remove(scene.id); selected = null; changed(); }, actions);
      editor.append(node('small', text('Süreyi değiştirmek sonraki sahneleri kaydırır. Tekrar üretim mevcut zaman aralığını korur.', 'Changing duration shifts later scenes. Regeneration preserves the current slot.'), 'muted'));
      if (regenerating || submitting) for (const input of editor.querySelectorAll('input, textarea, select, button')) input.disabled = true;
    }
    function sync() {
      drawSpectrum();
      if (!scrubbing) scrub.value = Math.min(audio.currentTime, model.end());
      position.textContent = `${clock(Math.min(audio.currentTime, model.end()))} / ${clock(model.end())}`;
      if (!visible) { preview.pause(); return; }
      if (playing && audio.currentTime >= model.end() - .01) { audio.pause(); playing = false; render(); }
      const previewTime = audio.paused && model.end() > 0 && Math.abs(audio.currentTime - model.end()) < .05
        ? Math.max(0, model.end() - 1 / 24) : audio.currentTime;
      const scene = model.at(previewTime), take = scene && model.selectedTake(scene);
      for (const card of rail.querySelectorAll('.music-edit-scene')) {
        const current = card.dataset.sceneId === scene?.id;
        card.classList.toggle('on', current);
        if (current) card.setAttribute('aria-current', 'true');
        else card.removeAttribute('aria-current');
        if (current && followedScene !== scene.id) {
          const bounds = rail.getBoundingClientRect(), item = card.getBoundingClientRect();
          if (bounds.width > 0 && (item.left < bounds.left || item.right > bounds.right)) {
            rail.scrollTo({
              left: Math.max(0, rail.scrollLeft + item.left - bounds.left - (rail.clientWidth - item.width) / 2),
              behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
            });
          }
        }
      }
      followedScene = scene?.id || null;
      const ready = take?.status === 'done' && take.url;
      preview.hidden = !ready; hint.hidden = Boolean(ready);
      hint.textContent = scene ? text('Bu sahnenin üretimi henüz hazır değil.', 'This scene is not ready yet.') : text('Bir sahne seç veya yeni klip üret.', 'Select a scene or generate a clip.');
      if (!ready) { preview.pause(); return; }
      const target = (take.trimIn || 0) + previewTime - scene.start;
      if (activeUrl !== take.url) { activeUrl = take.url; preview.preload = 'auto'; preview.src = take.url; preview.load(); }
      if (preview.readyState && Math.abs(preview.currentTime - target) > .18) preview.currentTime = target;
      preview.muted = true;
      if (!audio.paused && preview.paused) preview.play().catch(() => {});
      if (audio.paused) preview.pause();
    }
    audio.addEventListener('timeupdate', sync); audio.addEventListener('seeked', sync);
    audio.addEventListener('play', sync); audio.addEventListener('pause', () => { playing = false; preview.pause(); render(); });
    preview.addEventListener('loadedmetadata', sync);
    preview.addEventListener('loadeddata', sync);
    preview.addEventListener('error', () => {
      preview.hidden = true; hint.hidden = false;
      hint.textContent = text('Sahne videosu yüklenemedi. Sahneyi tekrar seç veya dosyanın kullanılabilirliğini kontrol et.', 'Scene video could not load. Select the scene again or check that its file is available.');
    });
    const api = { model, render, snapshot: () => model.snapshot(), restore(data) { model.restore(data); selected = null; activeUrl = ''; render(); sync(); },
      setSubmitting(value) { submitting = value; if (value) for (const input of editor.querySelectorAll('input, textarea, select, button')) input.disabled = true; else render(); },
      setVisible(value) { visible = value; document.getElementById('music-video-edit-stage').hidden = !value; if (!value) { preview.pause(); playing = false; } else sync(); },
      register(job, spec, id) { model.register(job, spec, id); changed(); },
      update(jobs) { if (model.update(jobs)) { changed(); sync(); } },
      importJob(job, spec) { if (model.scenes.some(s => s.takes.some(t => t.id === job.id))) return; model.register(job, spec); model.update([job]); changed(); },
    };
    render(); return api;
  }
  if (typeof module !== 'undefined') module.exports = { createModel };
  if (typeof window !== 'undefined') window.H3MusicTimeline = { createModel, mount };
})();
