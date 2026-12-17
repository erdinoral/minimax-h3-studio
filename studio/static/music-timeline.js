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
        if (!scene.takes.some(t => t.id === job.id)) {
          const previous = scene.takes.find(t => t.id === scene.selectedTakeId);
          scene.takes.push({ id: job.id, status: job.status || 'queued', progress: 0, trimIn: previous?.trimIn || 0,
            prompt: spec.prompt || scene.prompt, request: copy(spec.request || scene.request) });
        }
        if (!scene.selectedTakeId) scene.selectedTakeId = job.id;
        if (sceneId && spec.replacePrevious) scene.pendingReplacement = job.id;
        return scene;
      },
      update(jobs) {
        let structural = false, progress = false;
        for (const scene of scenes) for (const take of scene.takes) {
          const job = jobs.find(j => j.id === take.id);
          if (!job) continue;
          const url = job.output?.url || take.url || '';
          const error = job.error || '';
          const label = job.progress_label || '';
          const nextProgress = job.progress || 0;
          const same = take.status === job.status && take.url === url && (take.error || '') === error &&
            (take.progress || 0) === nextProgress && (take.label || '') === label;
          if (same) continue;
          const selected = scene.selectedTakeId === take.id;
          const urlChanged = selected && (take.url || '') !== url;
          const errorChanged = selected && Boolean(error) && (take.error || '') !== error;
          Object.assign(take, { status: job.status, progress: nextProgress, error, url, label });
          if (urlChanged || errorChanged) structural = true;
          else progress = true;
        }
        for (const scene of scenes) {
          const replacement = scene.takes.find(t => t.id === scene.pendingReplacement);
          if (replacement?.status === 'done' && replacement.url) {
            scene.selectedTakeId = replacement.id;
            scene.prompt = replacement.prompt || scene.prompt;
            scene.request = replacement.request ? copy(replacement.request) : scene.request;
            scene.takes = [replacement];
            delete scene.pendingReplacement;
            structural = true;
          }
        }
        return structural ? 'structural' : progress ? 'progress' : '';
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
      reorder(id, index) {
        const from = scenes.findIndex(s => s.id === id);
        if (from < 0) return;
        const to = Math.max(0, Math.min(scenes.length - 1, index));
        if (from === to) return;
        const [item] = scenes.splice(from, 1);
        scenes.splice(to, 0, item);
        let at = 0; for (const s of scenes) { s.start = at; at += s.duration; }
      },
      remove(id) { scenes = scenes.filter(s => s.id !== id); let at = 0; for (const s of scenes) { s.start = at; at += s.duration; } },
      at(time) { return scenes.find(s => time >= s.start && time < s.start + s.duration); },
      scenesToQueue({ quality, steps, resume = false } = {}) {
        return scenes.filter(scene => {
          if (!scene.request || scene.takes.some(take => take.status === 'queued' || take.status === 'running')) return false;
          if (!resume) return true;
          const selected = selectedTake(scene);
          const ready = selected && selected.status === 'done' && selected.url;
          const same = String(scene.request.quality ?? '') === String(quality ?? '') && Number(scene.request.steps) === Number(steps);
          return !(ready && same);
        });
      },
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
    let editorOpen = false, followedScene = null, dragMode = false, dragId = null, dragMoved = false;
    const audio = options.audio;
    let tail = false, tailFrom = 0, tailAt = 0, tailRaf = 0, parked = null, holdPause = false;
    const songLength = () => Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : Infinity;
    function playhead() {
      if (tail) return tailFrom + (performance.now() - tailAt) / 1000;
      if (parked != null) return parked;
      return audio.currentTime || 0;
    }
    function stopTail() {
      const now = tail ? tailFrom + (performance.now() - tailAt) / 1000 : (parked != null ? parked : audio.currentTime || 0);
      tail = false;
      if (tailRaf) cancelAnimationFrame(tailRaf);
      tailRaf = 0;
      return now;
    }
    function startTail(from) {
      tailFrom = from;
      tailAt = performance.now();
      tail = true;
      parked = null;
      const step = () => {
        if (!tail || !playing) return;
        if (playhead() >= model.end() - 0.01) {
          parked = model.end();
          stopTail();
          playing = false;
          holdPause = true;
          audio.pause();
          holdPause = false;
          if (!preview.paused) preview.pause();
          paintTransport();
          sync();
          return;
        }
        sync();
        tailRaf = requestAnimationFrame(step);
      };
      tailRaf = requestAnimationFrame(step);
    }
    function seekPlayhead(time) {
      const end = model.end();
      const target = Math.max(0, Math.min(end > 0 ? end : 0, Number(time) || 0));
      const song = songLength();
      stopTail();
      if (!(target > song + 0.001)) {
        parked = null;
        const clamped = Math.min(song, target);
        if (Math.abs((audio.currentTime || 0) - clamped) > 0.02) audio.currentTime = clamped;
        if (playing && audio.paused) void audio.play().catch(() => {});
      } else {
        parked = target;
        holdPause = true;
        if (!audio.paused) audio.pause();
        if (Number.isFinite(song) && (audio.currentTime || 0) < song - 0.05) audio.currentTime = song;
        holdPause = false;
        if (playing) startTail(target);
      }
      sync();
    }
    const tr = () => document.documentElement.lang === 'tr';
    const text = (a, b) => tr() ? a : b;
    const node = (tag, label, cls) => { const n = document.createElement(tag); if (label) n.textContent = label; if (cls) n.className = cls; return n; };
    const clock = n => `${Math.floor(n / 60)}:${(n % 60).toFixed(2).padStart(5, '0')}`;
    const preview = document.getElementById('music-video-edit-preview');
    const hint = document.getElementById('music-video-edit-empty');
    const controls = node('div', '', 'music-edit-toolbar');
    const button = (label, action, parent = controls) => { const b = node('button', label, 'btn-secondary'); b.type = 'button'; b.addEventListener('click', () => Promise.resolve().then(action).catch(e => status.textContent = e.message)); parent.append(b); return b; };
    const play = button('', async () => {
      if (playing) {
        parked = stopTail();
        if (!(parked > songLength() + 0.001)) parked = null;
        playing = false;
        holdPause = true;
        audio.pause();
        holdPause = false;
        if (!preview.paused) preview.pause();
        paintTransport();
        return;
      }
      if (!model.scenes.length) return;
      let now = playhead();
      if (now >= model.end() - 0.01) { now = 0; parked = null; audio.currentTime = 0; }
      options.showWorkspace();
      playing = true;
      if (now < songLength() - 0.03) await audio.play();
      else startTail(now);
      paintTransport();
      sync();
    });
    play.classList.add('music-edit-play');
    button('≪', () => seekPlayhead(playhead() - 5));
    button('≫', () => seekPlayhead(playhead() + 5));
    const next = button('', () => { selected = null; audio.currentTime = Math.min(model.end(), audio.duration || model.end()); options.onNext(); render(); });
    const exportButton = button('', async () => {
      const clips = model.exportClips(); exportButton.disabled = true; status.textContent = text('Dışa aktarılıyor…', 'Exporting…');
      try { const result = await options.export(clips); link.href = result.url; link.download = 'H3-Music-Video.mp4'; link.hidden = false; link.textContent = text('MP4 indir', 'Download MP4'); status.textContent = text('Video hazır. MP4 indir ile kaydet.', 'Video ready. Save it with Download MP4.'); }
      finally { exportButton.disabled = false; }
    });
    const link = node('a', '', 'btn-secondary'); link.hidden = true; link.download = ''; controls.append(link);
    const summary = node('span', '', 'muted'); controls.append(summary);
    const menu = button('☰', () => { selected ||= model.scenes[0]?.id; editorOpen = !editorOpen; render(); });
    const dragToggle = button('', () => {
      dragMode = !dragMode;
      status.textContent = dragMode
        ? text('Sürükleme açık. Videoyu tutup yeni yerine bırak.', 'Drag mode is on. Hold a video and drop it in its new place.')
        : text('Sürükleme kapalı.', 'Drag mode is off.');
      render();
    });
    dragToggle.classList.add('music-edit-drag-toggle');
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
      options.showWorkspace(); seekPlayhead(target);
    };
    scrub.addEventListener('input', seek);
    scrub.addEventListener('change', () => { seek(); scrubbing = false; sync(); });
    scrub.addEventListener('pointerup', () => { scrubbing = false; sync(); });
    scrub.addEventListener('pointercancel', () => { scrubbing = false; sync(); });
    const rail = node('div', '', 'music-edit-rail'); rail.setAttribute('role', 'list');
    rail.addEventListener('scroll', () => pumpThumbs(), { passive: true });
    rail.addEventListener('dragover', event => {
      if (!dragMode || !dragId) return;
      event.preventDefault();
      const bounds = rail.getBoundingClientRect();
      if (event.clientX > bounds.right - 40) rail.scrollLeft += 18;
      else if (event.clientX < bounds.left + 40) rail.scrollLeft -= 18;
    });
    const editor = node('div', '', 'music-edit-editor');
    editor.id = 'music-edit-scene-settings'; editor.hidden = true;
    const status = node('p', '', 'muted'); status.setAttribute('role', 'status');
    next.hidden = true;
    const spectrum = node('canvas', '', 'music-edit-spectrum');
    spectrum.height = 64;
    spectrum.addEventListener('click', e => { const r = spectrum.getBoundingClientRect(); seekPlayhead((e.clientX - r.left) / r.width * model.end()); });
    const footer = node('div', '', 'music-edit-footer');
    const resumeAll = node('button', '', 'btn-secondary music-edit-resume');
    const redoAll = node('button', '', 'btn-secondary music-edit-redo-all');
    resumeAll.type = 'button';
    redoAll.type = 'button';
    footer.append(resumeAll, redoAll, exportButton, link);
    const queueScenes = (resume) => Promise.resolve().then(async () => {
      const target = options.productionTarget ? options.productionTarget() : {};
      const scenes = model.scenesToQueue({ ...target, resume });
      if (!scenes.length || regenerating || submitting) {
        if (resume && !regenerating && !submitting) status.textContent = text('Seçili kalitede bütün sahneler hazır.', 'Every scene is already ready at the selected quality.');
        return;
      }
      const spec = options.productionLabel ? options.productionLabel() : "";
      const kept = model.scenes.length - scenes.length;
      const accepted = window.confirm(resume ? text(
        `${kept} hazır sahne durur. Kalan ${scenes.length} sahne ${spec} olarak tek tek sıraya alınsın mı?`,
        `${kept} ready scenes stay. Queue the remaining ${scenes.length} scenes, one by one, at ${spec}?`
      ) : text(
        `${scenes.length} sahne, aynı prompt ve şarkı aralığıyla ${spec} olarak tek tek yeniden sıraya alınsın mı? Seçili klip, yenisi bitene kadar durur.`,
        `Queue all ${scenes.length} scenes again, one by one, at ${spec} with the same prompts and song ranges? The selected clip stays until its new take finishes.`
      ));
      if (!accepted) return;
      regenerating = true; render();
      try {
        if (options.prepareQuality) await options.prepareQuality();
        for (const scene of scenes) await options.regenerate(scene);
        status.textContent = text(
          `${scenes.length} sahne ${spec} olarak sıraya alındı. Her biri bitince seçili klip onunla değişir.`,
          `${scenes.length} scenes queued at ${spec}. Each selected clip changes when its new take finishes.`
        );
      } finally { regenerating = false; render(); }
    }).catch(error => { status.textContent = error.message; });
    resumeAll.addEventListener('click', () => queueScenes(true));
    redoAll.addEventListener('click', () => queueScenes(false));
    const redoLabel = () => {
      if (regenerating) return;
      const spec = options.productionLabel ? options.productionLabel() : "";
      const target = options.productionTarget ? options.productionTarget() : {};
      const remaining = model.scenesToQueue({ ...target, resume: true }).length;
      resumeAll.textContent = text(`Kaldığı yerden devam${remaining ? " · " + remaining : ""}`, `Continue${remaining ? " · " + remaining : ""}`);
      resumeAll.disabled = submitting || !remaining;
      redoAll.textContent = text(`Tümünü yeniden üret${spec ? " · " + spec : ""}`, `Regenerate all${spec ? " · " + spec : ""}`);
    };
    document.addEventListener("h3-music-settings", redoLabel);
    root.append(spectrum, transport, controls, rail, editor, status, footer);
    let spectrumWidth = 0;
    if (typeof ResizeObserver === 'function') {
      new ResizeObserver(() => { spectrumWidth = Math.max(300, Math.round(spectrum.clientWidth || 300)); }).observe(spectrum);
    }
    function drawSpectrum() {
      if (document.fullscreenElement) return;
      const bins = options.peaks?.();
      if (!bins?.length) return;
      const w = spectrumWidth || Math.max(300, Math.round(spectrum.clientWidth || 300));
      if (spectrum.width !== w) spectrum.width = w;
      const h = spectrum.height || 64;
      const ctx = spectrum.getContext('2d');
      ctx.clearRect(0, 0, w, h);
      const span = model.end() || audio.duration || 1;
      const song = Number.isFinite(audio.duration) && audio.duration > 0 ? audio.duration : span;
      const cover = Math.min(1, song / span);
      const played = playhead() / span;
      for (let x = 0; x < w; x += 3) {
        const along = x / w;
        const v = along <= cover ? (bins[Math.min(bins.length - 1, Math.floor(along / cover * bins.length))] || 0) : 0.08;
        ctx.fillStyle = along <= played ? '#f58230' : '#72849b';
        ctx.fillRect(x, (h - v * h) / 2, 2, Math.max(2, v * h));
      }
    }
    function paintTransport() {
      const paused = audio.paused;
      play.textContent = paused ? '▶' : 'Ⅱ';
      play.setAttribute('aria-label', paused ? text('Oynat', 'Play') : text('Duraklat', 'Pause'));
      play.title = play.getAttribute('aria-label');
      play.setAttribute('aria-pressed', String(!paused));
    }
    const changed = () => { link.hidden = true; options.onChange(); render(); };
    const pending = scene => scene.takes.some(t => ['queued', 'running'].includes(t.status));
    async function regenerate(scene, singing = false) {
      if (regenerating || submitting || pending(scene)) return;
      regenerating = true; showScene(scene);
      try {
        await options.regenerate(scene, { singing });
        status.textContent = text('Yeni alternatif sıraya alındı. Önceki seçim korundu.', 'New take queued. Previous selection was preserved.');
      } finally { regenerating = false; render(); }
    }
    const posters = new Map();
    function takeStatusText(take) {
      return take?.status === 'done' ? text('Hazır', 'Ready') : `${take?.status || ''} · ${take?.progress || 0}%`;
    }
    function paintQueueButtons() {
      const spec = options.productionLabel ? options.productionLabel() : "";
      const target = options.productionTarget ? options.productionTarget() : {};
      const remaining = model.scenesToQueue({ ...target, resume: true }).length;
      resumeAll.textContent = regenerating ? text('Sıraya alınıyor…', 'Queuing…') : text(`Kaldığı yerden devam${remaining ? " · " + remaining : ""}`, `Continue${remaining ? " · " + remaining : ""}`);
      resumeAll.disabled = regenerating || submitting || !remaining;
      redoAll.textContent = regenerating ? text('Sıraya alınıyor…', 'Queuing…') : text(`Tümünü yeniden üret${spec ? " · " + spec : ""}`, `Regenerate all${spec ? " · " + spec : ""}`);
      redoAll.disabled = regenerating || submitting || !model.scenes.some(scene => scene.request && !pending(scene));
      for (const scene of model.scenes) {
        const card = rail.querySelector(`.music-edit-card:has([data-scene-id="${CSS.escape(scene.id)}"])`);
        const locked = regenerating || submitting || !scene.request || pending(scene);
        card?.querySelectorAll('[data-lock="queue"]').forEach(button => {
          button.disabled = locked || button.dataset.forceDisabled === '1';
        });
      }
    }
    function paintTakeStatus() {
      for (const scene of model.scenes) {
        const label = rail.querySelector(`.music-edit-scene[data-scene-id="${CSS.escape(scene.id)}"] .music-edit-status`);
        if (label) label.textContent = takeStatusText(model.selectedTake(scene));
      }
      paintQueueButtons();
    }
    function rememberPoster(id, video) {
      if (!id || posters.has(id) || !(video.videoWidth > 0)) return;
      const draw = () => {
        if (!video.isConnected || posters.has(id) || !(video.videoWidth > 0)) return;
        const canvas = document.createElement('canvas');
        canvas.width = Math.min(320, video.videoWidth);
        canvas.height = Math.max(1, Math.round(canvas.width * video.videoHeight / video.videoWidth));
        canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
        try { posters.set(id, canvas.toDataURL('image/jpeg', 0.7)); if (video.isConnected) video.poster = posters.get(id); }
        catch { /* a tainted frame keeps the video element itself */ }
      };
      if (typeof requestIdleCallback === 'function') requestIdleCallback(draw, { timeout: 1500 });
      else setTimeout(draw, 0);
    }
    function sceneThumb(take) {
      const video = node('video');
      video.muted = true; video.playsInline = true; video.preload = 'none'; video.dataset.takeId = take.id;
      video.dataset.boundUrl = take.url;
      if (posters.has(take.id)) video.poster = posters.get(take.id);
      video.dataset.src = take.url + '#t=0.1';
      const release = () => { delete video.dataset.loading; pumpThumbs(); };
      video.addEventListener('loadeddata', () => { rememberPoster(take.id, video); release(); });
      video.addEventListener('error', release);
      return video;
    }
    function pumpThumbs() {
      let active = rail.querySelectorAll('video[data-loading="1"]').length;
      const bounds = rail.getBoundingClientRect();
      for (const video of rail.querySelectorAll('video[data-src]')) {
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
    function render() {
      if (editor.contains(document.activeElement) && ['INPUT', 'TEXTAREA'].includes(document.activeElement.tagName)) return;
      drawSpectrum();
      paintTransport();
      menu.title = text('Sahne düzenleme menüsü', 'Scene editing menu'); menu.setAttribute('aria-label', menu.title);
      menu.setAttribute('aria-expanded', String(editorOpen)); menu.disabled = !model.scenes.length;
      dragToggle.textContent = dragMode ? text('Sürükleme açık', 'Drag on') : text('Sürükle', 'Drag');
      dragToggle.classList.toggle('on', dragMode);
      dragToggle.setAttribute('aria-pressed', String(dragMode));
      dragToggle.title = text('Videoların yerini sürükleyerek değiştir', 'Drag videos to change their order');
      rail.classList.toggle('is-drag-mode', dragMode);
      editor.hidden = !editorOpen;
      scrub.max = model.end(); scrub.disabled = !model.scenes.length;
      next.textContent = text('Sonraki sahne', 'Next scene'); exportButton.textContent = text('Dışa aktar', 'Export');
      summary.textContent = `${model.scenes.length} ${text('sahne', 'scenes')} · ${clock(model.end())}`;
      const keepScroll = rail.scrollLeft;
      const keptVideos = new Map();
      for (const video of rail.querySelectorAll('video')) {
        if (video.dataset.takeId && video.dataset.boundUrl) keptVideos.set(`${video.dataset.takeId}\n${video.dataset.boundUrl}`, video);
      }
      rail.replaceChildren(); editor.replaceChildren();
      if (!model.scenes.length) rail.append(node('p', text('Üretilen klipler burada sırayla yer alacak.', 'Generated clips will appear here in sequence.'), 'muted'));
      for (const scene of model.scenes) {
        const card = node('div', '', 'music-edit-card'); card.setAttribute('role', 'listitem'); card.dataset.sceneId = scene.id;
        const take = model.selectedTake(scene); const b = node('div', '', 'music-edit-scene');
        b.setAttribute('role', 'button'); b.tabIndex = 0;
        const current = scene.id === model.at(audio.currentTime)?.id;
        b.classList.toggle('on', current); b.dataset.sceneId = scene.id;
        if (current) b.setAttribute('aria-current', 'true');
        b.append(node('strong', scene.name), node('small', `${clock(scene.start)} – ${clock(scene.start + scene.duration)}`));
        if (take?.url) b.append(keptVideos.get(`${take.id}\n${take.url}`) || sceneThumb(take));
        const close = node('button', '×', 'music-edit-remove'); close.type = 'button';
        close.dataset.lock = 'queue';
        close.setAttribute('aria-label', text('Çalışmadan kaldır', 'Remove from sequence'));
        close.title = close.getAttribute('aria-label');
        close.disabled = regenerating || submitting || pending(scene);
        close.addEventListener('click', event => {
          event.stopPropagation();
          if (close.disabled) return;
          if (!window.confirm(text('Kaldırmak istediğinize emin misiniz?', 'Are you sure you want to remove this video?'))) return;
          playing = false; stopTail(); parked = null; holdPause = true; audio.pause(); holdPause = false;
          model.remove(scene.id); if (selected === scene.id) selected = null;
          seekPlayhead(Math.min(playhead(), model.end())); activeUrl = ''; changed(); sync();
        });
        card.append(close);
        const statusLabel = node('small', takeStatusText(take), 'music-edit-status');
        b.append(statusLabel);
        b.addEventListener('click', event => {
          if (dragMoved) { dragMoved = false; return; }
          if (event.target.closest('.music-edit-remove')) return;
          playing = false; stopTail(); holdPause = true; audio.pause(); holdPause = false;
          if (selected !== scene.id) editorOpen = false; selected = scene.id; parked = null;
          seekPlayhead(scene.start); options.showWorkspace(); render(); sync();
        });
        b.addEventListener('keydown', event => {
          if (event.target !== b || (event.key !== 'Enter' && event.key !== ' ')) return;
          event.preventDefault(); b.click();
        });
        card.append(b);
        const quick = node('div', '', 'music-edit-card-actions'); card.append(quick);
        button(text('Düzenle', 'Edit'), () => { selected = scene.id; editorOpen = true; render(); }, quick);
        const retry = button(text('Yeniden üret', 'Regenerate'), () => {
          editorOpen = true;
          showScene(scene);
          editor.querySelector('textarea')?.focus();
          editor.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
        }, quick);
        const sing = button(text('Şarkıyı söyle', 'Sing the song'), () => regenerate(scene, true), quick);
        retry.dataset.lock = sing.dataset.lock = 'queue';
        retry.disabled = sing.disabled = regenerating || submitting || !scene.request || pending(scene);
        if (options.canSing && !options.canSing(scene)) {
          sing.disabled = true;
          sing.dataset.forceDisabled = '1';
          sing.title = text('Şarkı desteği için mevcut kuyruk bittikten sonra Studio yeniden başlatılmalı.', 'Restart Studio after the current queue finishes to enable song guidance.');
        }
        if (dragMode && !regenerating && !submitting) {
          card.draggable = true;
          card.addEventListener('dragstart', event => {
            if (event.target.closest('.music-edit-remove')) { event.preventDefault(); return; }
            dragMoved = true;
            dragId = scene.id;
            event.dataTransfer.effectAllowed = 'move';
            event.dataTransfer.setData('text/plain', scene.id);
            card.classList.add('is-dragging');
          });
          card.addEventListener('dragend', () => {
            dragId = null;
            rail.querySelectorAll('.music-edit-card').forEach(item => item.classList.remove('is-dragging', 'is-drop-before', 'is-drop-after'));
          });
          card.addEventListener('dragover', event => {
            if (!dragId || dragId === scene.id) return;
            event.preventDefault();
            const before = event.clientX < card.getBoundingClientRect().left + card.getBoundingClientRect().width / 2;
            card.classList.toggle('is-drop-before', before);
            card.classList.toggle('is-drop-after', !before);
          });
          card.addEventListener('dragleave', () => card.classList.remove('is-drop-before', 'is-drop-after'));
          card.addEventListener('drop', event => {
            event.preventDefault();
            const from = dragId || event.dataTransfer.getData('text/plain');
            card.classList.remove('is-drop-before', 'is-drop-after');
            if (!from || from === scene.id) return;
            const ids = model.scenes.map(item => item.id);
            const fromIndex = ids.indexOf(from);
            let toIndex = ids.indexOf(scene.id);
            if (fromIndex < 0 || toIndex < 0) return;
            const before = event.clientX < card.getBoundingClientRect().left + card.getBoundingClientRect().width / 2;
            if (!before) toIndex += 1;
            if (fromIndex < toIndex) toIndex -= 1;
            model.reorder(from, toIndex);
            dragId = null;
            changed(); sync();
          });
        }
        rail.append(card);
      }
      rail.scrollLeft = keepScroll;
      paintQueueButtons();
      pumpThumbs();
      requestAnimationFrame(pumpThumbs);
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
        apply(); regenerating = true; showScene(scene);
        try { await options.regenerate(scene); status.textContent = text('Yeni alternatif sıraya alındı. Önceki seçim korundu.', 'New take queued. Previous selection was preserved.'); }
        finally { regenerating = false; render(); }
      }, actions); regen.disabled = regenerating || !scene.request || scene.takes.some(t => ['queued', 'running'].includes(t.status));
      button('←', () => { model.move(scene.id, -1); changed(); }, actions);
      button('→', () => { model.move(scene.id, 1); changed(); }, actions);
      editor.append(node('small', text('Süreyi değiştirmek sonraki sahneleri kaydırır. Tekrar üretim mevcut zaman aralığını korur.', 'Changing duration shifts later scenes. Regeneration preserves the current slot.'), 'muted'));
      if (regenerating || submitting) for (const input of editor.querySelectorAll('input, textarea, select, button')) input.disabled = true;
    }
    function showScene(scene) {
      if (!scene) return;
      selected = scene.id;
      const time = playhead();
      const inside = time >= scene.start - 0.05 && time < scene.start + scene.duration - 0.05;
      if (!inside) {
        playing = false;
        stopTail();
        holdPause = true;
        audio.pause();
        holdPause = false;
        parked = null;
        seekPlayhead(scene.start);
      }
      render();
      sync();
      const card = rail.querySelector(`.music-edit-scene[data-scene-id="${CSS.escape(scene.id)}"]`);
      if (!card) return;
      const bounds = rail.getBoundingClientRect();
      const item = card.getBoundingClientRect();
      if (bounds.width > 0 && (item.left < bounds.left + 8 || item.right > bounds.right - 8)) {
        rail.scrollLeft = Math.max(0, rail.scrollLeft + item.left - bounds.left - (rail.clientWidth - item.width) / 2);
      }
    }
    function sync() {
      if (!document.fullscreenElement) drawSpectrum();
      const now = Math.min(playhead(), model.end() || playhead());
      if (!scrubbing) scrub.value = now;
      const clockLabel = `${clock(now)} / ${clock(model.end())}`;
      if (position.textContent !== clockLabel) position.textContent = clockLabel;
      options.onTick?.();
      if (!visible) { if (!preview.paused) preview.pause(); return; }
      const sequence = model.end();
      if (!tail && playing && sequence > 0 && (audio.currentTime || 0) >= sequence - .01 && sequence <= songLength() + 0.001) {
        playing = false; holdPause = true; audio.pause(); holdPause = false; paintTransport(); return;
      }
      const previewTime = !playing && model.end() > 0 && Math.abs(playhead() - model.end()) < .05
        ? Math.max(0, model.end() - 1 / 24) : playhead();
      const scene = model.at(previewTime), take = scene && model.selectedTake(scene);
      const sceneId = scene?.id || '';
      if (sceneId !== followedScene) {
        for (const card of rail.querySelectorAll('.music-edit-scene')) {
          const current = card.dataset.sceneId === sceneId;
          card.classList.toggle('on', current);
          if (current) card.setAttribute('aria-current', 'true');
          else card.removeAttribute('aria-current');
          if (current) {
            const bounds = rail.getBoundingClientRect(), item = card.getBoundingClientRect();
            if (bounds.width > 0 && (item.left < bounds.left || item.right > bounds.right)) {
              rail.scrollLeft = Math.max(0, rail.scrollLeft + item.left - bounds.left - (rail.clientWidth - item.width) / 2);
            }
          }
        }
        followedScene = sceneId;
      }
      const ready = Boolean(take?.status === 'done' && take.url);
      if (preview.hidden === ready) preview.hidden = !ready;
      if (hint.hidden !== ready) hint.hidden = ready;
      const hintText = scene ? text('Bu sahnenin üretimi henüz hazır değil.', 'This scene is not ready yet.') : text('Bir sahne seç veya yeni klip üret.', 'Select a scene or generate a clip.');
      if (!ready && hint.textContent !== hintText) hint.textContent = hintText;
      if (!ready) { if (!preview.paused) preview.pause(); return; }
      const target = (take.trimIn || 0) + previewTime - scene.start;
      if (activeUrl !== take.url) {
        activeUrl = take.url;
        preview.dataset.sceneId = scene.id;
        preview.preload = 'auto';
        preview.src = take.url;
        preview.load();
        return;
      }
      const drift = Math.abs((preview.currentTime || 0) - target);
      const limit = playing ? 0.45 : 0.08;
      if (preview.readyState >= 1 && (preview.dataset.sceneId !== scene.id || drift > limit)) {
        preview.dataset.sceneId = scene.id;
        preview.currentTime = target;
      }
      preview.muted = true;
      if (playing && preview.paused) preview.play().catch(() => {});
      else if (!playing && !preview.paused) preview.pause();
    }
    audio.addEventListener('timeupdate', () => { if (!tail && !holdPause && !audio.paused) parked = null; sync(); });
    audio.addEventListener('seeked', () => { if (!tail && !holdPause && parked != null && (audio.currentTime || 0) < songLength() - 0.05) parked = null; sync(); });
    audio.addEventListener('play', () => {
      if (!holdPause) stopTail();
      parked = null;
      playing = model.end() > 0;
      paintTransport();
      sync();
    });
    audio.addEventListener('pause', () => {
      if (holdPause || tail) { paintTransport(); return; }
      const song = songLength();
      const atSongEnd = audio.ended || (Number.isFinite(song) && (audio.currentTime || 0) >= song - 0.08);
      if (playing && atSongEnd && model.end() > song + 0.05) {
        startTail(Math.min(model.end(), Math.max(audio.currentTime || 0, song)));
        paintTransport();
        sync();
        return;
      }
      playing = false;
      stopTail();
      if (!preview.paused) preview.pause();
      paintTransport();
    });
    preview.addEventListener('loadedmetadata', sync);
    preview.addEventListener('loadeddata', sync);
    preview.addEventListener('error', () => {
      preview.hidden = true; hint.hidden = false;
      hint.textContent = text('Sahne videosu yüklenemedi. Sahneyi tekrar seç veya dosyanın kullanılabilirliğini kontrol et.', 'Scene video could not load. Select the scene again or check that its file is available.');
    });
    const api = { model, render, snapshot: () => model.snapshot(), restore(data) { model.restore(data); selected = null; activeUrl = ''; render(); sync(); },
      setSubmitting(value) { submitting = value; if (value) for (const input of editor.querySelectorAll('input, textarea, select, button')) input.disabled = true; else render(); },
      setVisible(value) { visible = value; document.getElementById('music-video-edit-stage').hidden = !value; if (!value) { preview.pause(); playing = false; stopTail(); } else sync(); },
      playhead, seek: seekPlayhead, isPlaying: () => playing, togglePlay() { play.click(); },
      register(job, spec, id) { model.register(job, spec, id); changed(); },
      showScene,
      update(jobs) {
        const kind = model.update(jobs);
        if (kind === 'structural') { changed(); sync(); }
        else if (kind === 'progress') paintTakeStatus();
      },
      importJob(job, spec) { if (model.scenes.some(s => s.takes.some(t => t.id === job.id))) return; model.register(job, spec); model.update([job]); changed(); },
    };
    render(); return api;
  }
  if (typeof module !== 'undefined') module.exports = { createModel };
  if (typeof window !== 'undefined') window.H3MusicTimeline = { createModel, mount };
})();
