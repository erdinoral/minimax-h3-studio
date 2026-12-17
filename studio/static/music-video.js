(() => {
  // Music visual contract: no unresolved image labels in scene-only shots.
  function musicVisualPrompt(hasPerformer, mode, styleHint, direction, singing = false) {
    const sectionPrefix = hasPerformer ? "<Picture 1> defines the same performer, face and clothing. " : singing ? "The on-screen performer described in the scene direction sings the song. " : "Scene-only music video, no on-screen performer. ";
    const context = hasPerformer || singing ? "One continuous music video performance. Preserve face, clothing, light and screen direction."
      : "A visual music video sequence. Preserve scene geography, lighting and screen direction. No on-screen performer.";
    const prompt = [
      hasPerformer ? "<Picture 1> is the performer and defines their identity, hair and clothing." : sectionPrefix,
      singing && mode === "continuum" ? "The driving audio is the exact song interval for this scene. The performer sings its vocal syllables and pauses in sync with the advancing audio timeline. Do not restart the song in later sections. No speech or subtitles." : mode === "normal" ? (hasPerformer && singing ? "<Audio 1> is the exact song excerpt the performer is singing." : "<Audio 1> is the soundtrack reference for the scene's mood and rhythm.") : "Visual music video sequence. No speech, text or subtitles.",
      hasPerformer && singing && mode === "normal" ? "One continuous shot. Match the mouth movements to the sung syllables and pauses in <Audio 1> from the first frame." : context,
      !singing && hasPerformer ? "Keep lips gently closed and the jaw relaxed throughout. Quiet natural breathing through the nose, occasional blinking. No singing, lip-sync, speech or rhythmic mouth movements." : "No spoken dialogue or subtitles.", styleHint,
      direction ? `Scene direction: ${direction}` : hasPerformer ? "A cinematic live performance on a dark stage with soft colored light." : "Cinematic scenery with atmospheric lighting and subtle environmental movement.",
    ].join(" ");
    return { prompt, sectionPrefix, context };
  }
  // End music visual contract.
  function musicLyricAt(lines, time) {
    let active = -1;
    lines.forEach((line, index) => {
      if (line.time !== null && Number.isFinite(line.time) && line.time <= time &&
          (active < 0 || line.time >= lines[active].time)) active = index;
    });
    return active;
  }
  function musicLyricClock(view, songTime, clipTime, clipStart) {
    return view === 'result' ? (Number(clipStart) || 0) + clipTime : songTime;
  }
  function musicSingingPrompt(text) {
    return String(text || '').replace(/SILENT VISUAL ONLY for music video:[\s\S]*?One continuous shot, no cuts, no dialogue, silent\./gi, '').trim();
  }
  function musicRequestFromJob(job) {
    if (!job.music_video || !job.steps) return null;
    const result = { mode: job.ref_images?.length ? 'ref' : 't2v', prompt: job.prompt,
      duration: job.duration, quality: job.quality, aspect: job.aspect, steps: job.steps,
      sampler: job.sampler, scheduler: job.scheduler, ref_images: job.ref_images || [],
      lora_name: job.effective_lora_name || job.lora_name || '',
      lora_strengths: job.effective_lora_strength || job.lora_strengths || {},
      music_video: job.music_video, asset_auto_match: false, prompt_rewriter_enabled: false, lane: 'scene' };
    if (job.mode === 'continuum') Object.assign(result, { continuation_method: 'continuum',
      duration: job.continuum_chunk_seconds || 5, continuum_chunks: job.continuum_prompts?.length || 1,
      continuum_segment_prompts: job.continuum_prompts, silent_audio: !job.scene_audio_file,
      ...(job.scene_audio_file ? { scene_audio_file: job.scene_audio_file, scene_audio_mode: 'reference' } : {}) });
    else Object.assign(result, { mode: 'ref', scene_audio_file: job.scene_audio_file,
      scene_audio_mode: 'reference' });
    return result;
  }
  function omitUnusedMusicRefs(payload) {
    const unusedMusicPictures = (text) => {
      const unused = new Set();
      for (const sentence of String(text || "").split(/(?<=[.!;])\s+/)) {
        if (!/\b(?:not used|unused|do not use|don't use)\b/i.test(sentence)) continue;
        for (const group of sentence.match(/Pictures?\s+((?:\d+\s*(?:,|and|&)?\s*)+)/gi) || []) {
          for (const number of group.match(/\d+/g) || []) unused.add(Number(number));
        }
      }
      return unused;
    };
    const segments = payload.continuum_segment_prompts || [];
    const unused = unusedMusicPictures([payload.prompt, payload.continuum_context, ...segments].filter(Boolean).join("\n"));
    const refs = payload.ref_images || [];
    if (!unused.size || !refs.length) return payload;
    const kept = [];
    const remap = new Map();
    refs.forEach((file, index) => {
      const picture = index + 1;
      if (unused.has(picture)) return;
      remap.set(picture, kept.length + 1);
      kept.push(file);
    });
    if (!kept.length || kept.length === refs.length) return payload;
    const rewrite = (text) => {
      if (!text) return text;
      let out = String(text);
      for (const picture of [...unused].sort((a, b) => b - a)) {
        out = out.replace(new RegExp(`<Picture ${picture}> defines a separate character ${picture};[^.]*\\.\\s*`, "g"), "");
      }
      for (const [from, to] of [...remap.entries()].sort((a, b) => b[0] - a[0])) {
        if (from === to) continue;
        out = out.replaceAll(`<Picture ${from}>`, `<Picture ${to}>`);
        out = out.replaceAll(`separate character ${from}`, `separate character ${to}`);
      }
      out = out.replace(/\s*;\s*[^.]*\bPictures?\b[^.]*\bnot used\b/gi, "");
      return out.replace(/[ \t]{2,}/g, " ").trim();
    };
    payload.ref_images = kept;
    payload.prompt = rewrite(payload.prompt);
    if (payload.continuum_context) payload.continuum_context = rewrite(payload.continuum_context);
    if (payload.continuum_segment_prompts) payload.continuum_segment_prompts = segments.map(rewrite);
    return payload;
  }
  function musicAudioWindow(songDuration, start, duration, singing = false) {
    if (!(songDuration > 0) || !(duration > 0)) throw Error('Invalid song or scene duration.');
    if (singing && start + duration > songDuration + .001) throw Error('The song is shorter than this singing scene.');
    const audioStart = Math.max(0, Math.min(start, songDuration - duration));
    return { start: audioStart, end: Math.min(songDuration, audioStart + duration) };
  }
  function musicWavTools() {
    const text = (bytes, offset) => String.fromCharCode(bytes[offset], bytes[offset + 1], bytes[offset + 2], bytes[offset + 3]);
    function layout(bytes, fileSize = bytes.length) {
      if (!bytes || bytes.length < 44 || text(bytes, 0) !== "RIFF" || text(bytes, 8) !== "WAVE") return null;
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      let offset = 12, format = 0, channels = 0, rate = 0, bits = 0, block = 0, dataOffset = 0, dataSize = 0;
      while (offset + 8 <= bytes.length) {
        const id = text(bytes, offset);
        const size = view.getUint32(offset + 4, true);
        const body = offset + 8;
        if (id === "data") {
          if (body > fileSize) return null;
          dataOffset = body;
          dataSize = Math.min(size, fileSize - body);
          break;
        }
        if (size > bytes.length - body) return null;
        if (id === "fmt " && size >= 16) {
          format = view.getUint16(body, true);
          channels = view.getUint16(body + 2, true);
          rate = view.getUint32(body + 4, true);
          block = view.getUint16(body + 12, true);
          bits = view.getUint16(body + 14, true);
          if (format === 0xFFFE && size >= 40) format = view.getUint16(body + 24, true);
        }
        offset += 8 + size + (size & 1);
      }
      if (!format || !channels || !rate || !bits || !block || !dataSize) return null;
      const frames = Math.floor(dataSize / block);
      const width = bits >> 3;
      const playable = format === 1 && (bits === 8 || bits === 16) && channels <= 2 && width && block === channels * width;
      return { format, channels, rate, bits, block, dataOffset, dataSize, frames, playable };
    }
    function sample(view, offset, info) {
      let value = 0;
      if (info.format === 3 && info.bits === 32) {
        const unit = Math.max(-1, Math.min(1, view.getFloat32(offset, true)));
        value = unit < 0 ? Math.round(unit * 32768) : Math.round(unit * 32767);
      } else if (info.bits === 8) value = (view.getUint8(offset) - 128) << 8;
      else if (info.bits === 16) value = view.getInt16(offset, true);
      else if (info.bits === 24) {
        const raw = view.getUint8(offset) | (view.getUint8(offset + 1) << 8) | (view.getUint8(offset + 2) << 16);
        value = (raw & 0x800000 ? raw | ~0xffffff : raw) >> 8;
      } else if (info.bits === 32 && info.format === 1) value = view.getInt32(offset, true) >> 16;
      else return null;
      return Math.max(-32768, Math.min(32767, value));
    }
    function header(channels, rate, frames) {
      const data = frames * channels * 2;
      const out = new Uint8Array(44);
      const view = new DataView(out.buffer);
      out.set([0x52, 0x49, 0x46, 0x46, 0, 0, 0, 0, 0x57, 0x41, 0x56, 0x45, 0x66, 0x6d, 0x74, 0x20], 0);
      view.setUint32(4, 36 + data, true);
      view.setUint32(16, 16, true);
      view.setUint16(20, 1, true);
      view.setUint16(22, channels, true);
      view.setUint32(24, rate, true);
      view.setUint32(28, rate * channels * 2, true);
      view.setUint16(32, channels * 2, true);
      view.setUint16(34, 16, true);
      out.set([0x64, 0x61, 0x74, 0x61], 36);
      view.setUint32(40, data, true);
      return out;
    }
    function pcm16(bytes) {
      const info = layout(bytes);
      if (!info) return null;
      if (info.playable) return bytes;
      const channels = Math.min(info.channels, 2);
      const width = info.bits >> 3;
      if (!width || sample(new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength), info.dataOffset, info) === null) return null;
      const out = new Uint8Array(44 + info.frames * channels * 2);
      out.set(header(channels, info.rate, info.frames));
      const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
      const dest = new DataView(out.buffer);
      for (let frame = 0; frame < info.frames; frame++) {
        for (let ch = 0; ch < channels; ch++) {
          const value = sample(view, info.dataOffset + frame * info.block + ch * width, info);
          if (value === null) return null;
          dest.setInt16(44 + (frame * channels + ch) * 2, value, true);
        }
      }
      return out;
    }
    return { layout, sample, header, pcm16 };
  }
  const $ = (id) => document.getElementById(`music-video-${id}`);
  const form = $("form");
  if (!form) return;

  let chunkDuration = 5;
  let duration = 5;
  let productionMode = "normal";
  let continuumSongAudio = false;
  let stageView = "workspace";
  let timelineView = "song";
  let promptLayout = "single";
  let rewriting = false;
  let preset = "medium";
  let aspect = "16:9";
  let style = "realistic";
  let stemJob = null;
  let stemTimer;
  let stemBusy = false;
  let stemTracks = [];
  const selectedStems = new Set();
  const stemPlayers = new Map();
  let lyrics = [];
  let lyricKey = "";
  let lyricsBusy = false;
  let lyricsJob = null;
  let lyricsTimer;
  let restoringWorkspace = true;
  let projectSaveBusy = false;
  let projectId = "";
  let workspaceVersion = 0;
  const workspaceRevisions = new Map();
  let draftTimer;
  let saveChain = Promise.resolve();
  const projectFileCache = new WeakMap();
  const sections = $("sections");
  const presetOptions = [...$("presets").querySelectorAll("[data-preset]")];
  const audioLimit = 200 * 1024 * 1024;
  const source = $("source");
  const video = $("result");
  const original = $("original");
  const useOriginal = $("use-original");
  const canvas = $("waveform");
  const wave = canvas.parentElement;

  function setTimelineView(view) {
    timelineView = view;
    for (const name of ["song", "edit", "queue"]) {
      const active = view === name;
      $(name + "-tab").classList.toggle("on", active);
      $(name + "-tab").setAttribute("aria-selected", String(active));
      $(name + "-tab").tabIndex = active ? 0 : -1;
    }
    $("song-panel").hidden = view !== "song";
    $("queue").hidden = view !== "queue";
    $("edit-panel").hidden = view !== "edit";
    if (view === "song") requestAnimationFrame(() => window.dispatchEvent(new Event("resize")));
  }
  for (const name of ["song", "edit", "queue"]) {
    $(name + "-tab").addEventListener("click", () => { setTimelineView(name); scheduleWorkspaceSave(); });
    $(name + "-tab").addEventListener("keydown", event => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const tabs = ["song", "edit", "queue"];
      const next = event.key === "Home" ? "song" : event.key === "End" ? "queue" : tabs[(tabs.indexOf(timelineView) + (event.key === "ArrowLeft" ? 2 : 1)) % 3];
      setTimelineView(next); $(next + "-tab").focus(); scheduleWorkspaceSave();
    });
  }

  const labels = {
    tr: {
      title: "Müzik Klibi", song: "Şarkı seç", start: "Başlangıç (sn)",
      development: "Geliştirme aşamasında",
      timeline: "Çalışma ve üretimler", editTab: "Çalışma", none: "Seçilmedi", noPreview: "Henüz önizleme yok",
      loadingWave: "Ses dalgası hazırlanıyor…", badWave: "Ses dalgası okunamadı.",
      listen: "5 saniyeyi dinle", character: "Karakter görseli (isteğe bağlı)", removeCharacter: "Görseli kaldır", direction: "Sahne tarifi",
      directionHint: "Karanlık sahnede yakın plan, mor ışıklar", quality: "Kalite",
      medium: "Orta · 736p", high: "Kaliteli · 1088p", generate: "Performans klibi üret",
      preview: "Performans Önizlemesi", original: "Orijinal şarkıyla dinle",
      empty: "Şarkını seçip sahneyi anlat. Karakter görseli isteğe bağlıdır.",
      tooShort: "Şarkı en az 5 saniye olmalı.", tooLarge: "Şarkı en fazla 200 MB olabilir.",
      preparing: "Şarkı oynatıcıya hazırlanıyor…",
      badAudio: "Bu ses dosyası tarayıcıda açılamadı.", uploading: "Referanslar hazırlanıyor…",
      queued: "Üretim sırada…", rendering: "Performans üretiliyor", done: "Klip hazır. Orijinal şarkıyla senkronu kontrol et.",
      cancelled: "Üretim iptal edildi.", failed: "Üretim tamamlanamadı.",
    },
    en: {
      title: "Music Video", song: "Choose song", start: "Start (s)",
      development: "In development",
      timeline: "Workspace and production", editTab: "Sequence", none: "No file selected", noPreview: "No preview yet",
      loadingWave: "Reading waveform…", badWave: "Could not read the waveform.",
      listen: "Play 5-second selection", character: "Character image (optional)", removeCharacter: "Remove image", direction: "Scene direction",
      directionHint: "Close-up on a dark stage with violet lights", quality: "Quality",
      medium: "Medium · 736p", high: "Quality · 1088p", generate: "Generate performance",
      preview: "Performance preview", original: "Play with original song",
      empty: "Choose a song and describe the scene. A character image is optional.",
      tooShort: "The song must be at least 5 seconds long.", tooLarge: "The song must be 200 MB or smaller.",
      preparing: "Preparing the song for playback…",
      badAudio: "This audio file could not be opened in the browser.", uploading: "Preparing references…",
      queued: "Waiting in the queue…", rendering: "Generating performance", done: "Clip ready. Check the sync with the original song.",
      cancelled: "Generation cancelled.", failed: "Generation did not complete.",
    },
  };
  Object.assign(labels.tr, {
    newRecord: "Yeni kayıt", saveProject: "Çalışmayı kaydet", deleteProject: "Sil", deleteProjectTitle: "Çalışmayı sil",
    deleteProjectConfirm: "“{name}” çalışması silinsin mi?",
    projectName: "Çalışma adı",
    projectSaving: "Çalışma kaydediliyor…", projectSaved: "Çalışma kaydedildi.", projectDeleting: "Çalışma siliniyor…", projectDeleted: "Çalışma silindi.",
    projectAutosaved: "Son durum otomatik kaydedildi.", projectLoading: "Çalışma yükleniyor…",
    songTab: "Şarkı", productionQueue: "Üretim kuyruğu", queueEmpty: "Henüz müzik klibi üretimi yok.",
    queueWaiting: "Bekliyor", queueRunning: "Üretiliyor", queueDone: "Tamamlandı", queueError: "Hata", queueCancelled: "İptal edildi", queueOpen: "Sonucu aç", queueClip: "Performans klibi",
    extractLyrics: "Otomatik çıkar", lyricsStarting: "Söz çıkarma başlatılıyor…",
    lyricsModel: "Yerel Whisper modeli hazırlanıyor. İlk kullanımda indirilir…",
    lyricsTranscribing: "Sözler çıkarılıyor", lyricsDone: "Zamanlı sözler eklendi. Düzenle ile kontrol edebilirsin.",
    lyricsNone: "Anlaşılabilir söz bulunamadı. Mevcut sözler korundu.",
    remainingAudio: "İmleçten sonra klip için yeterli ses kalmadı. Daha erken bir konuma geç.",
    experimental: "Deneysel", singlePrompt: "Tek prompt", perSection: "Bölüm bölüm", sectionCount: "Bölüm sayısı",
    continuitySettings: "Tutarlılık ayarları", sharedContext: "Ortak karakter ve ortam", transitionContext: "Geçiş bağlamı",
    balancedContext: "Dengeli · 22 kare", strongContext: "Güçlü · 39 kare (deneysel)", extendable: "Sonradan uzatılabilir kaydet",
    extendableHint: "Açıkken bu iş Spectrum olmadan üretilir. Kapalıyken mevcut Spectrum ayarı kullanılır.",
    generate: "Üret", rewriting: "Prompt düzenleniyor…", rewritten: "Prompt düzenlendi.", needPrompt: "Önce bir prompt yaz.",
    directionHint: "Sahneyi, kamerayı ve performansı anlat… (Ctrl+Enter = sıraya ekle)",
    workspace: "Çalışma alanı", result: "Sonuç", workspaceEmpty: "Şarkını seçip sahneyi anlat. Karakter görseli isteğe bağlıdır.", resultEmpty: "Henüz üretilmiş klip yok.", resultBusy: "Klip üretiliyor. Hazır olduğunda burada görünecek.",
    fullscreen: "Tam ekran", exitFullscreen: "Tam ekrandan çık",
    transportPlay: "Oynat", transportPause: "Duraklat", transportBack: "5 saniye geri", transportForward: "5 saniye ileri",
    preset: "Kalite ön ayarı", draft: "Taslak", medium: "Orta", high: "Kaliteli",
    style: "Görsel tarz", duration: "Bölüm süresi", seconds: "saniye", aspect: "Görüntü oranı",
    advanced: "Üretim ayarları", quality: "Çözünürlük", steps: "Adım", normal: "Normal",
    addSection: "+ Devam bölümü", removeSection: "Sil", section: "Bölüm",
    lyrics: "Şarkı sözleri", editLyrics: "Düzenle", saveLyrics: "Sözleri göster",
    importLyrics: "LRC / TXT aç", stampLyric: "Dinlenen anı ekle",
    lyricsHint: "Zamanlı sözlere tıklayarak o ana geç. Satır başına [00:12.50] ekleyebilir veya Dinlenen anı ekle düğmesini kullanabilirsin.",
    lyricsEmpty: "Şarkı sözlerini ekle veya bir LRC dosyası aç.",
    separate: "Stemleri ayır", stemHint: "Model ilk kullanımda indirilir · en fazla 10 dk",
    stemDevice: "İşlemci", stemQuality: "Ayrıştırma kalitesi", stemFast: "Hızlı", stemHigh: "Kaliteli",
    stemChannels: "Kanallar", stemFour: "4 kanal", stemSix: "6 kanal", guitar: "Gitar", piano: "Piyano",
    stemSixFastInfo: "HTDemucs 6s · tek geçiş", stemSixHighInfo: "HTDemucs 6s · iki geçiş · daha fazla örtüşme",
    stemSixHint: "Piyano ayrıştırması deneysel, diğer enstrümanlardan sızıntı olabilir.",
    stemFastInfo: "HDemucs MUSDB · tek geçiş", stemHighInfo: "HDemucs MUSDB+ · iki geçiş · daha fazla örtüşme",
    separating: "Stemler ayrıştırılıyor", loading_model: "Yerel model hazırlanıyor / ilk kullanımda indiriliyor…",
    starting: "Stem işlemi başlatılıyor…", stemDone: "Ayrı ses kanalları hazır.",
    mix: "Şarkı", vocals: "Vokal", drums: "Davul", bass: "Bas", other: "Diğer",
    normalHint: "Klip, bu zaman aralığındaki şarkıyı performans referansı olarak kullanır.",
    continuumHint: "Bölümler tek bir Continuum videosu oluşturur. Şarkı önizlemede eşlenir. Bu modda şarkıya bağlı dudak senkronu desteklenmiyor.",
    tooShort: "Şarkı klip süresinden kısa.",
    listenSelection: "Seçimi dinle", modeDirection: "Sahne ve kamera tarifi",
  });
  Object.assign(labels.en, {
    newRecord: "New save", saveProject: "Save workspace", deleteProject: "Delete", deleteProjectTitle: "Delete workspace",
    deleteProjectConfirm: "Delete “{name}”?",
    projectName: "Project name",
    projectSaving: "Saving workspace…", projectSaved: "Workspace saved.", projectDeleting: "Deleting workspace…", projectDeleted: "Workspace deleted.",
    projectAutosaved: "Latest state saved automatically.", projectLoading: "Loading workspace…",
    songTab: "Song", productionQueue: "Production queue", queueEmpty: "No music video jobs yet.",
    queueWaiting: "Queued", queueRunning: "Generating", queueDone: "Completed", queueError: "Error", queueCancelled: "Cancelled", queueOpen: "Open result", queueClip: "Performance clip",
    extractLyrics: "Extract lyrics", lyricsStarting: "Starting lyrics extraction…",
    lyricsModel: "Loading local Whisper model. It downloads on first use…",
    lyricsTranscribing: "Extracting lyrics", lyricsDone: "Timed lyrics added. Use Edit to review them.",
    lyricsNone: "No recognizable lyrics found. Existing lyrics were kept.",
    remainingAudio: "There is not enough audio after the playhead for this clip. Seek to an earlier position.",
    experimental: "Experimental", singlePrompt: "Single prompt", perSection: "Per section", sectionCount: "Sections",
    continuitySettings: "Continuity settings", sharedContext: "Shared characters and setting", transitionContext: "Transition context",
    balancedContext: "Balanced · 22 frames", strongContext: "Strong · 39 frames (experimental)", extendable: "Save so it can be extended later",
    extendableHint: "When on, this run skips Spectrum. When off, your existing Spectrum setting is used.",
    generate: "Generate", rewriting: "Rewriting prompt…", rewritten: "Prompt rewritten.", needPrompt: "Write a prompt first.",
    directionHint: "Describe the scene, camera and performance… (Ctrl+Enter = queue)",
    workspace: "Workspace", result: "Result", workspaceEmpty: "Choose a song and describe the scene. A character image is optional.", resultEmpty: "No generated clip yet.", resultBusy: "Your clip is being generated. It will appear here when ready.",
    fullscreen: "Fullscreen", exitFullscreen: "Exit fullscreen",
    transportPlay: "Play", transportPause: "Pause", transportBack: "Back 5 seconds", transportForward: "Forward 5 seconds",
    preset: "Quality preset", draft: "Draft", medium: "Medium", high: "Quality",
    style: "Visual style", duration: "Section duration", seconds: "seconds", aspect: "Aspect ratio",
    advanced: "Generation settings", quality: "Resolution", steps: "Steps", normal: "Normal",
    addSection: "+ Continuation section", removeSection: "Remove", section: "Section",
    lyrics: "Lyrics", editLyrics: "Edit", saveLyrics: "Show lyrics", importLyrics: "Open LRC / TXT",
    stampLyric: "Insert playback time",
    lyricsHint: "Click timed lyrics to seek. Add [00:12.50] at the start of a line, or insert the current playback time.",
    lyricsEmpty: "Add lyrics or open an LRC file.",
    separate: "Separate stems", stemHint: "Model downloads on first use · up to 10 min",
    stemDevice: "Processor", stemQuality: "Separation quality", stemFast: "Fast", stemHigh: "Quality",
    stemChannels: "Channels", stemFour: "4 channels", stemSix: "6 channels", guitar: "Guitar", piano: "Piano",
    stemSixFastInfo: "HTDemucs 6s · one pass", stemSixHighInfo: "HTDemucs 6s · two passes · more overlap",
    stemSixHint: "Piano separation is experimental and may include other instruments.",
    stemFastInfo: "HDemucs MUSDB · one pass", stemHighInfo: "HDemucs MUSDB+ · two passes · more overlap",
    separating: "Separating stems", loading_model: "Loading local model / downloading on first use…",
    starting: "Starting stem separation…", stemDone: "Separated audio tracks are ready.",
    mix: "Song", vocals: "Vocals", drums: "Drums", bass: "Bass", other: "Other",
    normalHint: "The clip uses the song at this time interval as its performance reference.",
    continuumHint: "Sections produce one Continuum video. Preview plays the matching song excerpt. Song-driven lip sync is unavailable in this mode.",
    tooShort: "The song is shorter than the clip duration.",
    listenSelection: "Play selection", modeDirection: "Scene and camera direction",
  });
  const strings = () => labels[document.documentElement.lang] || labels.en;
  let status = "empty";
  let statusDetail = "";
  let busy = false;
  let sourceUrl;
  let songToken = 0;
  let activeWav = null;
  let ignoreSongError = false;
  const wavFile = musicWavTools();
  let characterUrl;
  let characterFiles = [];
  let lastJob;
  let resultJob;
  let musicJobs = [];
  let editTimeline = null;
  let timelineBanks = {};
  let timelineSongKey = "";
  const songKey = file => file ? [file.name, file.size, file.lastModified].join("|") : "";
  const nextStart = () => editTimeline?.model.end() || 0;
  let musicJobRecords = {};
  try { musicJobRecords = JSON.parse(localStorage.getItem("h3.musicVideoJobs") || "{}"); } catch {}
  if (!musicJobRecords || typeof musicJobRecords !== "object" || Array.isArray(musicJobRecords)) musicJobRecords = {};
  let pollTimer;

  let peaks;
  let waveStatus = "";
  let decoding;

  function showWaveStatus(key) {
    waveStatus = key;
    $("wave-status").textContent = strings()[key] || "";
  }

  function drawTrack(canvas, peaks) {
    const { width, height } = canvas.getBoundingClientRect();
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    const pixelWidth = Math.round(width * ratio);
    const pixelHeight = Math.round(height * ratio);
    if (canvas.width !== pixelWidth) canvas.width = pixelWidth;
    if (canvas.height !== pixelHeight) canvas.height = pixelHeight;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    ctx.clearRect(0, 0, width, height);
    const theme = getComputedStyle(wave);
    const accent = theme.getPropertyValue("--accent-amber").trim() || "#f5a45f";
    const total = source.duration;
    ctx.fillStyle = theme.getPropertyValue("--border");
    ctx.fillRect(0, height / 2, width, 1);
    if (peaks) {
      for (let x = 0; x < width; x += 2) {
        const first = Math.floor(x / width * peaks.length);
        const last = Math.min(peaks.length, Math.ceil((x + 2) / width * peaks.length));
        let peak = 0;
        for (let i = first; i < last; i++) peak = Math.max(peak, peaks[i]);
        const amplitude = Math.max(0.5, peak * (height / 2 - 6));
        ctx.fillStyle = accent;
        ctx.fillRect(x, height / 2 - amplitude, 1.25, amplitude * 2);
      }
    }
    if (hasAudio()) {
      const position = source.currentTime / total * width;
      ctx.fillStyle = theme.getPropertyValue("--text");
      ctx.fillRect(Math.min(width - 1, position), 0, 1, height);
    }
  }

  function drawWave() {
    drawTrack(canvas, peaks);
    for (const track of stemTracks) {
      const target = $("stems").querySelector('[data-stem-canvas="' + track.name + '"]');
      if (target) drawTrack(target, track.peaks);
    }
  }

  async function readWave(file, url) {
    let context;
    const heavy = file.size > 32 * 1024 * 1024;
    if (!heavy) showWaveStatus("loadingWave");
    try {
      if (heavy) return;
      context = new OfflineAudioContext(1, 1, 8000);
      const audio = await context.decodeAudioData(await file.arrayBuffer());
      if (sourceUrl !== url) return;
      const count = Math.min(2400, audio.length);
      const bins = new Float32Array(count);
      for (let ch = 0; ch < audio.numberOfChannels; ch++) {
        const samples = audio.getChannelData(ch);
        for (let bin = 0; bin < count; bin++) {
          const first = Math.floor(bin * samples.length / count);
          const end = Math.floor((bin + 1) * samples.length / count);
          let peak = bins[bin];
          for (let i = first; i < end; i++) peak = Math.max(peak, Math.abs(samples[i]));
          bins[bin] = peak;
        }
      }
      const max = Math.max(...bins);
      peaks = max > 0 ? bins.map((peak) => peak / max) : bins;
      showWaveStatus("");
      drawWave();
    } catch {
      if (sourceUrl === url) showWaveStatus("badWave");
    } finally {
      if (sourceUrl === url) {
        decoding = undefined;
        updateForm();
      }
    }
  }

  function showStatus(key, detail = "") {
    status = key;
    statusDetail = detail;
    $("status").textContent = [strings()[key], detail].filter(Boolean).join(" ");
    if (key === "uploading") showStageProgress({ status: "queued", progress: 0, progress_label: strings()[key] });
  }

  function showStageProgress(job) {
    const box = $("progress");
    if (!box) return;
    box.hidden = false;
    $("progress-track").parentElement.hidden = !job;
    if (!job) {
      $("progress-fill").style.width = '0%';
      $("progress-pct").textContent = '0%';
      $("progress-track").setAttribute('aria-valuenow', '0');
      $("progress-label").textContent = window.h3Lang?.() === 'tr' ? 'Hazır' : 'Ready';
      box.dataset.status = 'idle';
      return;
    }
    const bar = job.status === 'running' && window.H3ProductionBar ? window.H3ProductionBar(job) : null;
    const percent = job.status === "done" ? 100 : Math.min(100, Math.max(0, Math.round(Number(bar?.pct ?? job.progress) || 0)));
    $("progress-fill").style.width = `${percent}%`;
    $("progress-pct").textContent = `${percent}%`;
    $("progress-track").setAttribute("aria-valuenow", String(percent));
    $("progress-label").textContent = job.error || bar?.label || job.progress_label || (job.status === "queued" ? strings().queued : strings().rendering);
    box.dataset.status = job.status;
  }

  function translate() {
    const copy = strings();
    $("lyrics-overlay-label").textContent = document.documentElement.lang === 'tr' ? 'Sözleri videoda göster' : 'Show lyrics on video';
    $("sing-label").textContent = document.documentElement.lang === 'tr' ? 'Şarkıyı söyle · Deneysel' : 'Sing the song · Experimental';
    document.getElementById("ws-music").textContent = copy.title;
    form.closest("main").querySelectorAll("[data-music-text]").forEach((node) => {
      node.textContent = copy[node.dataset.musicText];
    });
    $("direction").placeholder = copy.directionHint;
    $("project-name").placeholder = copy.projectName;
    $("project-delete").title = copy.deleteProjectTitle;
    $("project-delete").setAttribute("aria-label", copy.deleteProjectTitle);
    $("song-name").textContent = $("song").files[0]?.name || copy.none;
    $("character-name").textContent = $("character").files[0]?.name || copy.none;
    showWaveStatus(waveStatus);
    showStatus(status, statusDetail);
    updateControls();
    renderLyrics();
    renderStems();
    refreshStage();
    renderMusicQueue();
  }

  function timestamp(seconds) {
    return `${Math.floor(seconds / 60)}:${(seconds % 60).toFixed(2).padStart(5, "0")}`;
  }

  function hasAudio() {
    return Number.isFinite(source.duration) && source.duration > 0;
  }

  function updateForm() {
    duration = chunkDuration * sectionCount();
    const locked = busy || rewriting || restoringWorkspace || projectSaveBusy;
    const ready = hasAudio();
    $("clock").textContent = timestamp(source.currentTime || 0) + " / " + timestamp(ready ? source.duration : 0);
    wave.setAttribute("aria-valuemax", String(ready ? source.duration : 0));
    wave.setAttribute("aria-valuenow", String(source.currentTime || 0));
    wave.setAttribute("aria-disabled", String(!ready || locked));
    const audioReady = Number.isFinite(source.duration) && source.duration > 0 && Boolean(sourceUrl);
    $("play").disabled = !audioReady;
    $("stop").disabled = !audioReady;
    $("restart").disabled = !audioReady;
    $("generate").disabled = locked || !ready || nextStart() + duration > source.duration + .001;
    $("song").disabled = locked || Boolean(decoding);
    for (const id of ["character", "direction", "sing"]) $(id).disabled = locked;
    $("sing").disabled ||= productionMode === 'continuum' && !continuumSongAudio;
    $("sing").title = productionMode === 'continuum' && !continuumSongAudio ? 'Şarkı desteği için kuyruk bittikten sonra Studio yeniden başlatılmalı.' : '';
    $("remove-character").disabled = locked || !$("character").files.length;
    for (const node of form.querySelectorAll("#music-video-presets button, #music-video-styles button, #music-video-aspects button, #music-video-continuum, #music-video-layout button, #music-video-count, #music-video-context, #music-video-continuity, #music-video-extendable, #music-video-rewrite, #music-video-sections textarea, #music-video-sections button, #music-video-add-section, #music-video-duration, #music-video-quality, #music-video-steps, #music-video-seed")) node.disabled = locked;
    $("separate").disabled = stemBusy || !sourceUrl || busy;
    $("stem-channels").disabled = $("stem-device").disabled = $("stem-preset").disabled = stemBusy;
    $("lyrics-extract").disabled = lyricsBusy || restoringWorkspace || !sourceUrl;
    for (const id of ["lyrics-input", "lyrics-file", "lyrics-edit", "stamp-lyric"]) $(id).disabled = lyricsBusy || restoringWorkspace || projectSaveBusy;
    $("project-save").disabled = restoringWorkspace || projectSaveBusy;
    $("project-delete").disabled = locked || !projectId;
    $("project-select").disabled = locked;
    $("project-name").disabled = restoringWorkspace || projectSaveBusy;
    updateControls();
    drawWave();
  }

  function refreshStage() {
    const preview = $("character-preview");
    const showResult = stageView === "result" && Boolean(video.getAttribute("src"));
    video.hidden = !showResult;
    preview.hidden = stageView !== "workspace" || !characterUrl || Boolean(editTimeline?.model.scenes.length);
    editTimeline?.setVisible(stageView === "workspace");
    $("original-toggle").hidden = !showResult || !original.getAttribute("src");
    $("stage-empty").textContent = stageView === "workspace" ? strings().workspaceEmpty
      : busy ? strings().resultBusy : strings().resultEmpty;
    $("stage-empty").hidden = showResult || !preview.hidden || Boolean(editTimeline);
    $("view").dataset.view = stageView;
    $("view").setAttribute("aria-label", strings().preview);
    for (const tab of $("view").querySelectorAll("[data-music-view]")) {
      const selected = tab.dataset.musicView === stageView;
      tab.classList.toggle("on", selected);
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
    }
    $("stage").classList.toggle("has-video", !preview.hidden || !video.hidden);
    paintFullscreen();
    renderLyricOverlay();
  }

  const fullscreenButton = document.createElement("button");
  fullscreenButton.type = "button";
  fullscreenButton.className = "music-video-fullscreen";
  document.getElementById("music-video-edit-stage")?.append(fullscreenButton);
  function stageFullscreen() {
    return document.fullscreenElement?.id === "music-video-stage";
  }
  function paintFullscreen() {
    const open = stageFullscreen();
    const copy = strings();
    fullscreenButton.textContent = open ? copy.exitFullscreen : copy.fullscreen;
    fullscreenButton.setAttribute("aria-label", fullscreenButton.textContent);
    fullscreenButton.setAttribute("aria-pressed", String(open));
  }
  async function toggleStageFullscreen() {
    const stage = $("stage");
    if (!stage) return;
    if (stageFullscreen()) await document.exitFullscreen?.();
    else await stage.requestFullscreen?.();
  }
  fullscreenButton.addEventListener("click", () => { void toggleStageFullscreen().catch(() => {}); });
  document.getElementById("music-video-edit-preview")?.addEventListener("dblclick", () => { void toggleStageFullscreen().catch(() => {}); });
  document.addEventListener("fullscreenchange", paintFullscreen);

  const stageBar = document.createElement("div");
  stageBar.className = "music-stage-bar";
  const stagePlay = document.createElement("button");
  const stageBack = document.createElement("button");
  const stageForward = document.createElement("button");
  const stageScrub = document.createElement("input");
  const stageTime = document.createElement("span");
  for (const button of [stagePlay, stageBack, stageForward]) button.type = "button";
  stagePlay.className = "music-stage-play";
  stageBack.className = "music-stage-skip";
  stageForward.className = "music-stage-skip";
  stageBack.textContent = "≪";
  stageForward.textContent = "≫";
  stageScrub.type = "range";
  stageScrub.className = "music-stage-scrub";
  stageScrub.min = "0";
  stageScrub.max = "0";
  stageScrub.step = "0.01";
  stageScrub.value = "0";
  stageTime.className = "music-stage-time";
  stageBar.append(stagePlay, stageBack, stageScrub, stageForward, stageTime);
  document.getElementById("music-video-edit-stage")?.append(stageBar);
  let stageScrubbing = false;
  function sequenceEnd() {
    return editTimeline?.model.end() || (Number.isFinite(source.duration) ? source.duration : 0);
  }
  function stageNow() {
    return editTimeline?.playhead ? editTimeline.playhead() : (source.currentTime || 0);
  }
  function stageSeek(time) {
    if (editTimeline?.seek) editTimeline.seek(time);
    else source.currentTime = time;
  }
  function paintStageBar() {
    const copy = strings();
    const end = sequenceEnd();
    const now = Math.min(stageNow(), end || stageNow());
    stageScrub.max = String(end || 0);
    if (!stageScrubbing) stageScrub.value = String(now);
    stageTime.textContent = `${timestamp(now)} / ${timestamp(end || 0)}`;
    const clips = editTimeline?.model.scenes.length;
    const paused = clips ? !editTimeline.isPlaying() : source.paused;
    stagePlay.textContent = paused ? "▶" : "Ⅱ";
    stagePlay.setAttribute("aria-label", paused ? copy.transportPlay : copy.transportPause);
    stageBack.setAttribute("aria-label", copy.transportBack);
    stageForward.setAttribute("aria-label", copy.transportForward);
    stageScrub.setAttribute("aria-label", copy.transportPlay);
  }
  stagePlay.addEventListener("click", () => {
    if (editTimeline?.model.scenes.length) { editTimeline.togglePlay(); return; }
    if (!sourceUrl || !Number.isFinite(source.duration)) return;
    if (!source.paused) { source.pause(); paintStageBar(); return; }
    if (source.currentTime >= source.duration - 0.01) source.currentTime = 0;
    void source.play().then(paintStageBar).catch(() => showStatus("badAudio"));
  });
  stageBack.addEventListener("click", () => stageSeek(Math.max(0, stageNow() - 5)));
  stageForward.addEventListener("click", () => stageSeek(Math.min(sequenceEnd() || source.duration || 0, stageNow() + 5)));
  stageScrub.addEventListener("pointerdown", () => { stageScrubbing = true; });
  stageScrub.addEventListener("input", () => { stageSeek(Number(stageScrub.value) || 0); paintStageBar(); });
  stageScrub.addEventListener("pointerup", () => { stageScrubbing = false; });
  stageScrub.addEventListener("pointercancel", () => { stageScrubbing = false; });
  source.addEventListener("timeupdate", paintStageBar);
  source.addEventListener("play", paintStageBar);
  source.addEventListener("pause", paintStageBar);
  document.addEventListener("fullscreenchange", paintStageBar);

  function selectStage(view) {
    video.pause();
    original.pause();
    if (view === "result") source.pause();
    stageView = view;
    refreshStage();
  }
  const stageTabs = [...$("view").querySelectorAll("[data-music-view]")];
  for (const tab of stageTabs) {
    tab.addEventListener("click", () => selectStage(tab.dataset.musicView));
    tab.addEventListener("keydown", event => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const target = event.key === "Home" ? stageTabs[0] : event.key === "End" ? stageTabs[1]
        : stageTabs[1 - stageTabs.indexOf(tab)];
      selectStage(target.dataset.musicView);
      target.focus();
    });
  }

  function pausePreview() {
    source.pause();
    for (const player of stemPlayers.values()) player.pause();
    video.pause();
    original.pause();
  }

  $("song").addEventListener("change", () => {
    pausePreview();
    clearTimeout(stemTimer);
    stemJob = null;
    stemTracks = [];
    selectedStems.clear();
    syncStemPlayers();
    stemBusy = false;
    clearTimeout(lyricsTimer);
    lyricsJob = null;
    lyricsBusy = false;
    $("lyrics-status").textContent = "";
    $("stem-status").textContent = "";
    renderStems();
    ignoreSongError = true;
    if (sourceUrl) URL.revokeObjectURL(sourceUrl);
    sourceUrl = undefined;
    peaks = undefined;
    showWaveStatus("");
    source.removeAttribute("src");
    source.load();
    const file = $("song").files[0];
    if (!restoringWorkspace) {
      if (timelineSongKey) timelineBanks[timelineSongKey] = editTimeline?.snapshot();
      timelineSongKey = songKey(file);
      editTimeline?.restore(timelineBanks[timelineSongKey]);
    }
    lyricKey = file ? "h3.musicLyrics." + [file.name, file.size, file.lastModified].join(".") : "";
    try { $("lyrics-input").value = lyricKey ? localStorage.getItem(lyricKey) || "" : ""; } catch {}
    parseLyrics();

    const token = ++songToken;
    activeWav = null;
    if (file?.size > audioLimit) {
      $("song").value = "";
      showStatus("tooLarge");
      ignoreSongError = false;
    } else if (file) {
      decoding = loadSong(file, token);
    } else ignoreSongError = false;
    $("song-name").textContent = $("song").files[0]?.name || strings().none;
    updateForm();
  });
  async function probeWav(file) {
    if (!/\.wav$/i.test(file.name || "") && !/wav/i.test(file.type || "")) return null;
    const slice = new Uint8Array(await file.slice(0, Math.min(file.size, 8 * 1024 * 1024)).arrayBuffer());
    return wavFile.layout(slice, file.size);
  }
  async function wavPeaks(file, info, token) {
    const peaksOut = new Float32Array(2400);
    const framesPerBin = Math.max(1, info.frames / peaksOut.length);
    const width = info.bits >> 3;
    const chunkFrames = Math.max(1, Math.floor(262144 / info.block));
    for (let frame = 0; frame < info.frames; frame += chunkFrames) {
      if (token !== songToken) return;
      const count = Math.min(chunkFrames, info.frames - frame);
      const view = new DataView(await file.slice(info.dataOffset + frame * info.block, info.dataOffset + (frame + count) * info.block).arrayBuffer());
      const channels = Math.min(info.channels, 2);
      for (let i = 0; i < count; i++) {
        let peak = 0;
        for (let ch = 0; ch < channels; ch++) peak = Math.max(peak, Math.abs(wavFile.sample(view, i * info.block + ch * width, info) || 0));
        const bin = Math.min(peaksOut.length - 1, Math.floor((frame + i) / framesPerBin));
        peaksOut[bin] = Math.max(peaksOut[bin], peak / 32768);
      }
      await new Promise(resolve => setTimeout(resolve, 0));
    }
    if (token !== songToken) return;
    const max = Math.max(...peaksOut);
    if (max > 0) for (let i = 0; i < peaksOut.length; i++) peaksOut[i] /= max;
    peaks = peaksOut;
    showWaveStatus("");
    drawWave();
  }
  async function convertedSong(file, info) {
    const channels = Math.min(info.channels, 2);
    const width = info.bits >> 3;
    const parts = [wavFile.header(channels, info.rate, info.frames)];
    const peaksOut = new Float32Array(2400);
    const framesPerBin = Math.max(1, info.frames / peaksOut.length);
    const chunkFrames = Math.max(1, Math.floor(262144 / Math.max(1, info.block)));
    for (let frame = 0; frame < info.frames; frame += chunkFrames) {
      const count = Math.min(chunkFrames, info.frames - frame);
      const view = new DataView(await file.slice(info.dataOffset + frame * info.block, info.dataOffset + (frame + count) * info.block).arrayBuffer());
      const pcm = new Uint8Array(count * channels * 2);
      const dest = new DataView(pcm.buffer);
      for (let i = 0; i < count; i++) {
        let peak = 0;
        for (let ch = 0; ch < channels; ch++) {
          const value = wavFile.sample(view, i * info.block + ch * width, info);
          if (value === null) throw Error("unsupported wav");
          dest.setInt16((i * channels + ch) * 2, value, true);
          peak = Math.max(peak, Math.abs(value));
        }
        const bin = Math.min(peaksOut.length - 1, Math.floor((frame + i) / framesPerBin));
        peaksOut[bin] = Math.max(peaksOut[bin], peak / 32768);
      }
      parts.push(pcm);
      await new Promise(resolve => setTimeout(resolve, 0));
    }
    const max = Math.max(...peaksOut);
    if (max > 0) for (let i = 0; i < peaksOut.length; i++) peaksOut[i] /= max;
    return { blob: new Blob(parts, { type: "audio/wav" }), peaks: peaksOut };
  }
  async function loadSong(file, token, force = false) {
    ignoreSongError = true;
    try {
      const info = force ? activeWav : await probeWav(file);
      if (token !== songToken) return;
      activeWav = info;
      if (info && (!info.playable || force)) {
        showStatus("preparing");
        const made = await convertedSong(file, info);
        if (token !== songToken) return;
        if (sourceUrl) URL.revokeObjectURL(sourceUrl);
        sourceUrl = URL.createObjectURL(made.blob);
        peaks = made.peaks;
        activeWav = { ...info, playable: true, converted: true };
        showWaveStatus("");
        drawWave();
      } else {
        sourceUrl = URL.createObjectURL(file);
        if (info) void wavPeaks(file, info, token);
        else decoding = readWave(file, sourceUrl);
      }
      if (token !== songToken) return;
      ignoreSongError = false;
      source.src = sourceUrl;
      source.preload = "auto";
      showStatus("empty");
      source.load();
    } catch {
      if (token === songToken) {
        if (activeWav) activeWav = { ...activeWav, failed: true };
        showStatus("badAudio");
      }
    } finally {
      if (token === songToken) {
        ignoreSongError = false;
        decoding = undefined;
        updateForm();
      }
    }
  }
  source.addEventListener("loadedmetadata", () => {
    if (source.duration < duration) showStatus("tooShort");
    updateForm();
  });
  source.addEventListener("durationchange", updateForm);
  source.addEventListener("error", () => {
    if (ignoreSongError) return;
    const file = $("song").files[0];
    if (sourceUrl && file && activeWav && !activeWav.converted && !activeWav.failed) {
      activeWav = { ...activeWav, playable: false };
      decoding = loadSong(file, songToken, true);
      return;
    }
    if (sourceUrl) showStatus("badAudio");
    updateForm();
  });
  $("character").addEventListener("change", () => {
    if (characterUrl) URL.revokeObjectURL(characterUrl);
    if (!restoringWorkspace) {
      const additions = [...$("character").files];
      for (const file of additions) if (!characterFiles.some(f => f.name === file.name && f.size === file.size && f.lastModified === file.lastModified)) characterFiles.push(file);
      characterFiles = characterFiles.slice(0, 8);
      const transfer = new DataTransfer(); characterFiles.forEach(f => transfer.items.add(f)); $("character").files = transfer.files;
    } else characterFiles = [...$("character").files];
    const file = $("character").files[0];
    characterUrl = file ? URL.createObjectURL(file) : undefined;
    const preview = $("character-preview");
    if (characterUrl) preview.src = characterUrl;
    else preview.removeAttribute("src");
    $("character-name").textContent = file?.name || strings().none;
    refreshStage();
    updateForm();
  });
  let pointer;
  function selectWavePoint(event) {
    const rect = wave.getBoundingClientRect();
    const seconds = (event.clientX - rect.left) / rect.width * source.duration;
    source.currentTime = Math.max(0, Math.min(source.duration, seconds));
    updateForm();
  }
  wave.addEventListener("pointerdown", (event) => {
    if (busy || rewriting || !hasAudio() || event.button !== 0) return;
    source.pause();
    wave.focus({ preventScroll: true });
    pointer = event.pointerId;
    wave.setPointerCapture(pointer);
    selectWavePoint(event);
  });
  wave.addEventListener("pointermove", (event) => {
    if (pointer === event.pointerId && !busy && !rewriting) selectWavePoint(event);
  });
  wave.addEventListener("lostpointercapture", () => { pointer = undefined; });
  wave.addEventListener("keydown", event => {
    if (!hasAudio() || busy || rewriting || !["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const target = event.key === "Home" ? 0 : event.key === "End" ? source.duration
      : source.currentTime + (event.key === "ArrowRight" ? 5 : -5);
    source.currentTime = Math.max(0, Math.min(source.duration, target));
    updateForm();
  });
  async function playSong(restart = false) {
    if (!sourceUrl || !Number.isFinite(source.duration)) return;
    video.pause();
    original.pause();
    if (restart || source.ended) source.currentTime = 0;
    try {
      await source.play();
    } catch {
      showStatus("badAudio");
    }
    updateForm();
  }
  $("play").addEventListener("click", () => { if (!source.paused) source.pause(); else void playSong(); });
  $("stop").addEventListener("click", () => { source.currentTime = Math.max(0, source.currentTime - 5); });
  $("restart").addEventListener("click", () => { source.currentTime = Math.min(source.duration || 0, source.currentTime + 5); });
  source.addEventListener("timeupdate", () => {
    updateForm();
    highlightLyrics(source.currentTime);
  });
  for (const event of ["pause", "ended"]) source.addEventListener(event, updateForm);
  source.addEventListener("play", () => { video.pause(); updateForm(); });

  function syncOriginal(force = false) {
    video.muted = useOriginal.checked;
    if (!useOriginal.checked || video.paused || video.seeking || !original.src) {
      original.pause();
      return;
    }
    const audioTime = video.currentTime + ((resultJob || lastJob)?.audioOffset || 0);
    if (force || Math.abs(original.currentTime - audioTime) > 0.15) {
      original.currentTime = audioTime;
    }
    original.playbackRate = video.playbackRate;
    original.volume = video.volume;
    if (original.paused && !original.ended) {
      original.play().catch(() => {
        useOriginal.checked = false;
        video.muted = false;
      });
    }
  }
  video.addEventListener("play", () => { source.pause(); syncOriginal(true); });
  for (const event of ["playing", "seeked", "ratechange"]) {
    video.addEventListener(event, () => syncOriginal(true));
  }
  video.addEventListener("timeupdate", () => {
    syncOriginal();
    highlightLyrics(((resultJob || lastJob)?.offset || 0) + video.currentTime);
  });
  video.addEventListener("volumechange", () => {
    original.volume = video.volume;
    if (video.muted !== useOriginal.checked) useOriginal.checked = video.muted;
    syncOriginal();
  });
  for (const event of ["waiting", "pause", "seeking", "ended"]) {
    video.addEventListener(event, () => original.pause());
  }
  useOriginal.addEventListener("change", () => syncOriginal(true));

  async function request(url, options) {
    const response = await fetch(url, options);
    const data = await response.json();
    if (!response.ok) {
      const detail = typeof data.detail === "string" ? data.detail : response.statusText;
      const error = new Error(detail || `HTTP ${response.status}`);
      error.status = response.status;
      throw error;
    }
    return data;
  }

  function upload(url, file, fields = {}) {
    const body = new FormData();
    body.append("file", file);
    for (const [name, value] of Object.entries(fields)) body.append(name, String(value));
    return request(url, { method: "POST", body });
  }

  function finish(key, detail) {
    showStatus(key, detail);
    if (key === "failed" || key === "cancelled") showStageProgress({ status: key, progress: 0, error: detail || strings()[key] });
    refreshStage();
    updateForm();
  }

  async function watch(job, failures = 0) {
    if (lastJob?.id !== job.id) return;
    try {
      const result = await request(`/api/jobs/${encodeURIComponent(job.id)}`);
      if (lastJob?.id !== job.id) return;
      updateMusicQueueJob(result);
      if (result.status === "done" && result.output?.url) {
        resultJob = { ...job, output_url: result.output.url };
        video.src = result.output.url;
        original.src = job.audio;
        useOriginal.checked = true;
        video.muted = true;
        stageView = "workspace";
        const owner = editTimeline?.model.scenes.find(item => item.takes.some(take => take.id === result.id) || item.selectedTakeId === result.id);
        if (owner) editTimeline.showScene(owner);
        else if (source.paused) source.currentTime = Math.min(nextStart(), source.duration || nextStart());
        refreshStage();
        finish("done");
        scheduleWorkspaceSave();
        return;
      }
      if (["error", "cancelled", "done"].includes(result.status)) {
        finish(result.status === "cancelled" ? "cancelled" : "failed", result.error);
        return;
      }
      if (result.status === "running") showStatus("rendering", `· ${result.progress || 0}%`);
      else showStatus("queued");
      pollTimer = setTimeout(() => watch(job), 2500);
    } catch (error) {
      if (error.status === 404) { finish("failed", error.message); return; }
      showStatus("failed", error.message);
      pollTimer = setTimeout(() => watch(job, failures + 1), Math.min(30000, 2500 * (failures + 1)));
    }
  }

  function musicRegeneratePlan(mode, steps, extendable = false) {
    // Draft keeps Pika Flex. Every other quality stays LoRA-free and turns the accelerators on.
    // Extendable Continuum removes Spectrum at either quality; honor the visible choice.
    const acceleration = { spectrum_enabled: true, sparse_enabled: true, sage_enabled: true };
    if (mode === 'draft') return { steps: 6, sampler: 'lcm', scheduler: 'simple', speedLora: true, continuum_extendable: Boolean(extendable), acceleration };
    const count = Number(steps);
    return { steps: count > 0 ? count : 20, sampler: 'res_multistep', scheduler: 'simple', speedLora: false, continuum_extendable: Boolean(extendable), acceleration };
  }
  async function musicPresetLora() {
    if (preset === 'draft') return window.H3MusicProduction.speedLora();
    await request('/api/h3-acceleration', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ spectrum_enabled: true, sparse_enabled: true, sage_enabled: true }) });
    return { lora_name: '', lora_strengths: {} };
  }

  async function generatePerformance(event) {
    event?.preventDefault();
    if (busy || rewriting || !hasAudio() || !form.reportValidity()) return;
    const song = $("song").files[0];
    const character = $("character").files[0];
    if (!song) return;
    const offset = nextStart();
    if (!Number.isFinite(offset) || offset < 0 || offset + duration > source.duration + 0.001) {
      showStatus("remainingAudio");
      window.h3Toast?.(strings().remainingAudio);
      return false;
    }
    const direction = $("direction").value.trim();
    if (productionMode === "continuum" && promptLayout === "sections" &&
        (!direction || [...sections.querySelectorAll("textarea")].some(area => !area.value.trim()))) {
      showStatus("needPrompt"); window.h3Toast?.(strings().needPrompt); return false;
    }
    pausePreview();
    stageView = "workspace";
    refreshStage();
    busy = true;
    updateForm();
    showStatus("uploading");
    editTimeline?.setSubmitting(true);
    try {
      const lora = await musicPresetLora();
      const singing = $("sing").checked;
      if (singing && productionMode === 'continuum' && !continuumSongAudio) throw Error('Şarkı desteği için kuyruk bittikten sonra Studio yeniden başlatılmalı.');
      const guidedAudio = productionMode === "normal" || singing;
      const audio = await upload("/api/refs/upload-audio", song,
        guidedAudio ? { start: offset, end: offset + duration } : {});
      const images = [];
      for (const file of $("character").files) images.push(await upload("/api/refs/upload", file));
      const image = images[0] || null;
      const styleHint = window.H3MusicProduction.styleHint(style);
      const visual = musicVisualPrompt(Boolean(image), productionMode, styleHint, direction, singing);
      const bindings = images.slice(1).map((_, i) => `<Picture ${i + 2}> defines a separate character ${i + 2}; preserve their own face and clothing, do not blend identities.`).join(' ');
      const prompt = bindings + ' ' + visual.prompt;
      const musicMetadata = {
        song_name: song.name, start_sec: offset, duration_sec: duration,
        audio_file: audio.filename, audio_offset: guidedAudio ? 0 : offset,
      };
      const payload = {
          mode: image || productionMode === "normal" ? "ref" : "t2v", ref_images: images.map(image => image.name),
          ...(productionMode === "normal"
            ? { scene_audio_file: audio.filename, scene_audio_mode: "reference" }
            : { continuation_method: "continuum", continuum_chunks: sectionCount(),
                continuum_segment_prompts: promptLayout === "single" ? Array(sectionCount()).fill(prompt)
                  : [prompt, ...[...sections.querySelectorAll("textarea")].map(node =>
                    bindings + " " + visual.sectionPrefix + (!singing ? "Keep lips gently closed, jaw relaxed. No singing, speech or lip-sync. " : "") + styleHint + ". " + node.value.trim())],
                continuum_context: $("context").value.trim() || visual.context,
                continuum_continuity: $("continuity").value, continuum_extendable: preset === "draft" && $("extendable").checked }),
          ...(singing ? { scene_audio_file: audio.filename, scene_audio_mode: "reference" } : {}),
          prompt, duration: chunkDuration, quality: $("quality").value, aspect,
          steps: Number($("steps").value), seed: Number($("seed").value),
          sampler: "res_multistep", scheduler: "simple", ...lora,
          silent_audio: !guidedAudio, asset_auto_match: false, prompt_rewriter_enabled: false, lane: "scene",
          music_video: musicMetadata,
      };
      omitUnusedMusicRefs(payload);
      const job = await request("/api/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
      editTimeline.register(job, { id: crypto.randomUUID(), start: offset, duration, prompt, request: payload });
      editTimeline.setSubmitting(false);
      lastJob = { id: job.id, audio: audio.url, offset, audioOffset: guidedAudio ? 0 : offset };
      musicJobRecords[job.id] = { ...lastJob, song_name: song.name, duration_sec: duration, request: payload };
      try { localStorage.setItem("h3.musicVideoJobs", JSON.stringify(musicJobRecords)); } catch {}
      updateMusicQueueJob({ ...job, music_video: musicMetadata });
      try { sessionStorage.setItem("h3.musicVideoJob", JSON.stringify(lastJob)); } catch {}
      scheduleWorkspaceSave();
      busy = false;
      updateForm();
      void watch(lastJob);
      return true;
    } catch (error) {
      busy = false;
      editTimeline?.setSubmitting(false);
      finish("failed", error.message);
      return false;
    }
  }
  form.addEventListener("submit", generatePerformance);
  $("remove-character").addEventListener("click", () => {
    characterFiles = [];
    $("character").value = "";
    $("character").dispatchEvent(new Event("change", { bubbles: true }));
  });

  window.H3MusicProduction.directorContext = () => ({
    workspace: "music", visual_style: style, clip_duration: chunkDuration,
    quality: $("quality").value, aspect, prompt_mode: productionMode,
    section_count: sectionCount(), song: $("song").files[0]?.name || "",
    performer_selected: Boolean($("character").files.length), start: nextStart(),
    end: nextStart() + duration, current_prompt: $("direction").value,
    section_prompts: [...sections.querySelectorAll("textarea")].map(area => area.value),
  });
  window.H3MusicProduction.setDirectorSettings = (settings) => {
    if (settings.style) {
      style = settings.style;
      markChoice($("styles"), "[data-style]", style, "style");
    }
    if (settings.duration) {
      $("duration").value = settings.duration;
      $("duration").dispatchEvent(new Event("change"));
    }
    updateForm();
    scheduleWorkspaceSave();
  };
  window.H3MusicProduction.applyDirector = async (prompts, { queue = false } = {}) => {
    if (busy || rewriting) throw Error(document.documentElement.lang === "tr" ? "Müzik klibi işlemi devam ediyor." : "A music video operation is already running.");
    if (!prompts.length || prompts.length > 16) throw Error("Continuum: 1–16");
    $("direction").value = prompts[0];
    if (prompts.length > 1) {
      productionMode = "continuum";
      promptLayout = "sections";
      $("continuum").checked = true;
      sections.replaceChildren();
      for (const prompt of prompts.slice(1)) {
        addSection();
        sections.lastElementChild.querySelector("textarea").value = prompt;
      }
    } else {
      productionMode = "normal";
      $("continuum").checked = false;
    }
    updateForm();
    scheduleWorkspaceSave();
    if (!queue) return true;
    if (!hasAudio() || !$("song").files.length) {
      showStatus("empty");
      window.h3Toast?.(strings().empty);
      return false;
    }
    return Boolean(await generatePerformance());
  };

  async function projectAsset(file) {
    if (!file) return null;
    if (!projectFileCache.has(file)) {
      const pending = upload("/api/music-workspace/project-files", file).then(asset => ({
        ...asset, last_modified: file.lastModified,
      })).catch(error => { projectFileCache.delete(file); throw error; });
      projectFileCache.set(file, pending);
    }
    return projectFileCache.get(file);
  }

  async function captureWorkspace() {
    const [song, character] = await Promise.all([
      projectAsset($("song").files[0]), projectAsset($("character").files[0]),
    ]);
    return {
      edit_timeline: { tracks: { ...timelineBanks, [timelineSongKey]: editTimeline?.snapshot() } },
      version: 2, project_id: projectId, project_name: $("project-name").value,
      characters: await Promise.all([...$("character").files].map(projectAsset)),
      song, character, position: source.currentTime || 0,
      settings: { preset, aspect, style, chunk_duration: chunkDuration, production_mode: productionMode, singing: $("sing").checked,
        prompt_layout: promptLayout, quality: $("quality").value, steps: $("steps").value, seed: $("seed").value,
        count: $("count").value, continuity: $("continuity").value, context: $("context").value,
        extendable: $("extendable").checked, stem_device: $("stem-device").value,
        stem_preset: $("stem-preset").value, stem_channels: $("stem-channels").value },
      direction: $("direction").value,
      sections: [...sections.querySelectorAll("textarea")].map(area => area.value),
      lyrics: $("lyrics-input").value, editing_lyrics: !$("lyrics-input").hidden, lyric_overlay: $("lyrics-overlay-toggle").checked,
      stem_job: stemJob, selected_stems: [...selectedStems], lyrics_job: lyricsBusy ? lyricsJob : null,
      timeline_view: timelineView, stage_view: stageView, last_job: lastJob, result: resultJob, use_original: useOriginal.checked,
      result_position: video.currentTime || 0, job_records: musicJobRecords,
    };
  }

  async function persistWorkspace(id, state, name) {
    const record = await request(`/api/music-workspace/projects/${id}`, {
      method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name, state, expected_revision: workspaceRevisions.get(id) ?? null }),
    });
    workspaceRevisions.set(id, record.revision || 0);
    return record;
  }

  async function assertWorkspaceCurrent() {
    await saveChain;
    if (!projectId) return;
    const record = await request(`/api/music-workspace/projects/${projectId}`);
    if ((record.revision || 0) !== workspaceRevisions.get(projectId)) {
      throw Error('Çalışma başka bir sayfada değişti. Yeni kaydı korumak için üretim başlatılmadı; sayfayı yenile.');
    }
  }

  async function saveWorkspaceDraft(version) {
    if (restoringWorkspace || version !== workspaceVersion) return;
    try {
      const state = await captureWorkspace();
      if (restoringWorkspace || version !== workspaceVersion) return;
      if (state.song || state.character || state.direction || projectId) {
        const created = !projectId;
        const id = projectId || crypto.randomUUID().replaceAll('-', '').slice(0, 12);
        const name = $("project-name").value.trim() || await nextFilmName();
        if (restoringWorkspace || version !== workspaceVersion) return;
        state.project_id = id; state.project_name = name;
        await persistWorkspace(id, state, name);
        projectId = id; $("project-name").value = name;
        if (created) await loadProjectList();
      }
      await persistWorkspace("draft", state, state.project_name || "Yeni kayıt");
      if (version === workspaceVersion) $("project-status").textContent = strings().projectAutosaved;
    } catch (error) {
      $("project-status").textContent = error.message;
    }
  }

  function scheduleWorkspaceSave() {
    if (restoringWorkspace || projectSaveBusy) return;
    const version = ++workspaceVersion;
    clearTimeout(draftTimer);
    draftTimer = setTimeout(() => {
      saveChain = saveChain.catch(() => {}).then(() => saveWorkspaceDraft(version));
    }, 600);
  }

  async function loadProjectList() {
    const data = await request("/api/music-workspace/projects");
    const select = $("project-select");
    select.replaceChildren();
    const empty = new Option(strings().newRecord, "");
    select.append(empty);
    for (const item of data.projects) select.append(new Option(item.name, item.id));
    select.value = projectId;
  }

  async function restoreProjectAsset(asset, input) {
    if (!asset) { input.value = ""; return; }
    const response = await fetch(`/api/music-workspace/project-files/${encodeURIComponent(asset.file_id)}`);
    if (!response.ok) throw Error("Project file is missing: " + asset.filename);
    const file = new File([await response.blob()], asset.filename, {
      type: asset.type, lastModified: asset.last_modified || 0,
    });
    projectFileCache.set(file, Promise.resolve(asset));
    const transfer = new DataTransfer();
    transfer.items.add(file);
    input.files = transfer.files;
  }

  async function restoreWorkspace(record) {
    workspaceRevisions.set(record.id, record.revision || 0);
    const state = record.state;
    if (!state || ![1, 2].includes(state.version)) throw Error("Unsupported music project version");
    restoringWorkspace = true;
    ++workspaceVersion;
    clearTimeout(draftTimer);
    clearTimeout(pollTimer);
    pausePreview();
    updateForm();
    try {
      const settings = state.settings || {};
      $("sing").checked = Boolean(settings.singing);
      preset = ["draft", "medium", "high"].includes(settings.preset) ? settings.preset : "medium";
      aspect = settings.aspect || "16:9";
      style = settings.style || "realistic";
      chunkDuration = Number(settings.chunk_duration) || 5;
      productionMode = settings.production_mode === "continuum" ? "continuum" : "normal";
      promptLayout = settings.prompt_layout === "sections" ? "sections" : "single";
      for (const [id, value] of Object.entries({ duration: chunkDuration, quality: settings.quality || "736",
        steps: settings.steps || "8", seed: settings.seed ?? "-1", count: settings.count || "2",
        continuity: settings.continuity || "balanced", context: settings.context || "",
        "stem-device": settings.stem_device || "cpu", "stem-preset": settings.stem_preset || "fast",
        "stem-channels": settings.stem_channels || "4" })) $(id).value = value;
      $("continuum").checked = productionMode === "continuum";
      $("extendable").checked = settings.extendable !== false;
      $("direction").value = state.direction || "";
      sections.replaceChildren();
      for (const prompt of (state.sections || []).slice(0, 15)) {
        addSection();
        sections.lastElementChild.querySelector("textarea").value = prompt;
      }
      markChoice($("styles"), "[data-style]", style, "style");
      markChoice($("aspects"), "[data-aspect]", aspect, "aspect");
      timelineBanks = state.edit_timeline?.tracks || {};
      await restoreProjectAsset(state.song, $("song"));
      const transfer = new DataTransfer();
      for (const asset of (state.characters || (state.character ? [state.character] : []))) {
        const input = document.createElement('input'); input.type = 'file';
        await restoreProjectAsset(asset, input); if (input.files[0]) transfer.items.add(input.files[0]);
      }
      $("character").files = transfer.files;
      if (state.song) {
        await new Promise(resolve => {
          const finish = () => {
            clearTimeout(timer);
            source.removeEventListener("loadedmetadata", finish);
            source.removeEventListener("error", finish);
            resolve();
          };
          const timer = setTimeout(finish, 20000);
          source.addEventListener("loadedmetadata", finish);
          source.addEventListener("error", finish);
          $("song").dispatchEvent(new Event("change", { bubbles: true }));
        });
      } else $("song").dispatchEvent(new Event("change", { bubbles: true }));
      $("character").dispatchEvent(new Event("change", { bubbles: true }));
      timelineSongKey = songKey($("song").files[0]);
      editTimeline?.restore(timelineBanks[timelineSongKey]);
      if (hasAudio()) source.currentTime = Math.min(source.duration, Math.max(0, Number(state.position) || 0));
      $("lyrics-input").value = state.lyrics || "";
      $("lyrics-overlay-toggle").checked = state.lyric_overlay !== false;
      saveLyrics();
      $("lyrics-input").hidden = $("stamp-lyric").hidden = !state.editing_lyrics;
      $("lyrics").hidden = Boolean(state.editing_lyrics);
      musicJobRecords = { ...musicJobRecords, ...(state.job_records || {}) };
      lastJob = state.last_job || null;
      resultJob = state.result || null;
      setTimelineView(["song", "edit", "queue"].includes(state.timeline_view) ? state.timeline_view : "song");
      stageView = state.stage_view === "result" ? "result" : "workspace";
      video.removeAttribute("src");
      original.removeAttribute("src");
      if (resultJob?.output_url) {
        video.src = resultJob.output_url;
        if (resultJob.audio) original.src = resultJob.audio;
        useOriginal.checked = Boolean(resultJob.audio) && state.use_original !== false;
        video.muted = useOriginal.checked;
        video.addEventListener("loadedmetadata", () => { video.currentTime = Math.min(video.duration || 0, state.result_position || 0); }, { once: true });
      }
      stemJob = state.stem_job || null;
      if (stemJob) {
        for (const name of state.selected_stems || []) selectedStems.add(name);
        stemBusy = true;
        await watchStems(stemJob);
      }
      if (state.lyrics_job) {
        lyricsJob = state.lyrics_job;
        lyricsBusy = true;
        await watchLyrics(lyricsJob, lyricKey);
      }
      projectId = record.id === "draft" ? state.project_id || "" : record.id;
      $("project-select").value = projectId;
      $("project-name").value = record.id === "draft" ? state.project_name || "" : record.name;
      refreshStage();
      renderMusicQueue();
    } finally {
      restoringWorkspace = false;
      busy = false;
      updateForm();
    }
    if (lastJob?.id && lastJob.audio) {
      try {
        const job = await request(`/api/jobs/${encodeURIComponent(lastJob.id)}`);
        updateMusicQueueJob(job);
        if (["queued", "running"].includes(job.status)) {
          busy = false;
          updateForm();
          void watch(lastJob);
        }
      } catch (error) { showStatus("failed", error.message); }
    }
  }

  async function initializeMusicWorkspace() {
    $("project-status").textContent = strings().projectLoading;
    try {
      await loadProjectList();
      let draft;
      try { draft = await request("/api/music-workspace/projects/draft"); }
      catch (error) { if (error.status !== 404) throw error; }
      if (draft) {
        workspaceRevisions.set('draft', draft.revision || 0);
        let latest = draft;
        if (draft.state?.project_id) {
          try { latest = await request(`/api/music-workspace/projects/${draft.state.project_id}`); }
          catch (error) { if (error.status !== 404) throw error; }
        }
        await restoreWorkspace(latest);
      }
      else {
        try { lastJob = JSON.parse(sessionStorage.getItem("h3.musicVideoJob") || "null"); } catch {}
        if (lastJob?.id && lastJob.audio) { void watch(lastJob); }
      }
      $("project-status").textContent = draft ? strings().projectAutosaved : "";
    } catch (error) { $("project-status").textContent = error.message; }
    finally { restoringWorkspace = false; updateForm(); }
  }

  form.addEventListener("input", scheduleWorkspaceSave);
  form.addEventListener("change", scheduleWorkspaceSave);
  form.addEventListener("click", event => {
    if (event.target.closest("button") && !event.target.closest("#music-video-project-save, #music-video-project-delete")) scheduleWorkspaceSave();
  });
  source.addEventListener("pause", scheduleWorkspaceSave);
  source.addEventListener("seeked", scheduleWorkspaceSave);
  video.addEventListener("pause", scheduleWorkspaceSave);
  video.addEventListener("seeked", scheduleWorkspaceSave);
  async function nextFilmName() {
    const data = await request('/api/music-workspace/projects');
    const names = new Set(data.projects.map(p => p.name));
    let number = 1; while (names.has(`Film ${number}`)) number++;
    return `Film ${number}`;
  }
  $("project-select").addEventListener("change", async () => {
    const id = $("project-select").value;
    if (!id) {
      restoringWorkspace = true; ++workspaceVersion; clearTimeout(draftTimer); updateForm();
      try {
        await saveChain;
        const previous = await captureWorkspace();
        if (previous.song || previous.character || previous.direction || projectId) {
          const previousId = projectId || crypto.randomUUID().replaceAll('-', '').slice(0, 12);
          const name = $("project-name").value.trim() || await nextFilmName();
          previous.project_id = previousId; previous.project_name = name;
          await persistWorkspace(previousId, previous, name);
        }
        const state = blankWorkspaceState();
        await restoreWorkspace({ id: 'draft', name: '', state });
        await persistWorkspace('draft', state, 'Yeni kayıt');
        await loadProjectList();
      } catch (error) { $("project-status").textContent = error.message; }
      finally { restoringWorkspace = false; updateForm(); }
      return;
    }
    restoringWorkspace = true;
    ++workspaceVersion;
    clearTimeout(draftTimer);
    updateForm();
    $("project-status").textContent = strings().projectLoading;
    try {
      await saveChain;
      await restoreWorkspace(await request(`/api/music-workspace/projects/${id}`));
      $("project-status").textContent = strings().projectSaved;
      scheduleWorkspaceSave();
    } catch (error) { $("project-status").textContent = error.message; }
    finally { restoringWorkspace = false; updateForm(); }
  });
  $("project-save").addEventListener("click", async () => {
    if (restoringWorkspace || projectSaveBusy) return;
    projectSaveBusy = true;
    clearTimeout(draftTimer);
    ++workspaceVersion;
    pausePreview();
    updateForm();
    $("project-status").textContent = strings().projectSaving;
    try {
      await saveChain;
      const state = await captureWorkspace();
      const id = projectId || crypto.randomUUID().replaceAll("-", "").slice(0, 12);
      const name = $("project-name").value.trim() || await nextFilmName();
      state.project_id = id;
      state.project_name = name;
      await persistWorkspace(id, state, name);
      await persistWorkspace("draft", state, name);
      projectId = id;
      $("project-name").value = name;
      await loadProjectList();
      $("project-status").textContent = strings().projectSaved;
    } catch (error) { $("project-status").textContent = error.message; }
    finally { projectSaveBusy = false; updateForm(); }
  });
  function blankWorkspaceState() {
    return { version: 2, project_id: "", project_name: "", settings: {},
      song: null, character: null, edit_timeline: { tracks: {} }, lyrics: "", direction: "", sections: [],
      timeline_view: "edit", stage_view: "workspace", last_job: null, result: null };
  }
  $("project-delete").addEventListener("click", async () => {
    if (restoringWorkspace || projectSaveBusy || busy || rewriting || !projectId) return;
    const id = projectId;
    const name = $("project-name").value.trim() || $("project-select").selectedOptions[0]?.textContent?.trim() || strings().deleteProject;
    if (!window.confirm(strings().deleteProjectConfirm.replaceAll("{name}", name))) return;
    projectSaveBusy = true;
    clearTimeout(draftTimer);
    ++workspaceVersion;
    pausePreview();
    updateForm();
    $("project-status").textContent = strings().projectDeleting;
    try {
      await saveChain;
      await request(`/api/music-workspace/projects/${encodeURIComponent(id)}`, { method: "DELETE" });
      const state = blankWorkspaceState();
      await restoreWorkspace({ id: "draft", name: "", state });
      await persistWorkspace("draft", state, "Yeni kayıt");
      projectId = "";
      await loadProjectList();
      $("project-status").textContent = strings().projectDeleted;
    } catch (error) { $("project-status").textContent = error.message; }
    finally { projectSaveBusy = false; updateForm(); }
  });

  function isMusicJob(job) {
    return Boolean(job.music_video || musicJobRecords[job.id] || lastJob?.id === job.id ||
      String(job.prompt || "").includes("is the performer and defines their identity, hair and clothing."));
  }

  function updateMusicQueueJob(job) {
    if (!job?.id || !isMusicJob(job)) return;
    const index = musicJobs.findIndex(item => item.id === job.id);
    if (index < 0) musicJobs.push(job);
    else musicJobs[index] = { ...musicJobs[index], ...job };
    renderMusicQueue();
  }

  function openMusicQueueResult(job) {
    if (!job.output?.url) return;
    pausePreview();
    const metadata = job.music_video;
    const saved = musicJobRecords[job.id] || (lastJob?.id === job.id ? lastJob : {});
    const audio = metadata?.audio_file ? `/api/ref-audio/${encodeURIComponent(metadata.audio_file)}`
      : saved.audio || (job.scene_audio_file ? `/api/ref-audio/${encodeURIComponent(job.scene_audio_file)}` : "");
    resultJob = { id: job.id, audio, output_url: job.output.url, offset: metadata?.start_sec ?? saved.offset ?? 0,
      audioOffset: metadata?.audio_offset ?? saved.audioOffset ?? 0 };
    video.src = job.output.url;
    if (audio) original.src = audio;
    else { original.removeAttribute("src"); original.load(); }
    useOriginal.checked = Boolean(audio);
    video.muted = Boolean(audio);
    stageView = "result";
    refreshStage();
    scheduleWorkspaceSave();
  }

  function renderMusicQueue() {
    editTimeline?.update(musicJobs);
    const active = musicJobs.find(job => job.status === "running") || musicJobs.find(job => job.status === "queued");
    showStageProgress(active);
    const holder = $("queue-list");
    if (!holder) return;
    const copy = strings();
    const queued = musicJobs.filter(job => job.status === "queued").length;
    const running = musicJobs.filter(job => job.status === "running").length;
    $("queue-count").textContent = [running ? `${running} ${copy.queueRunning.toLowerCase()}` : "",
      queued ? `${queued} ${copy.queueWaiting.toLowerCase()}` : ""].filter(Boolean).join(" · ") || String(musicJobs.length);
    const order = { running: 0, queued: 1 };
    const sorted = [...musicJobs].sort((a, b) => {
      const difference = (order[a.status] ?? 2) - (order[b.status] ?? 2);
      if (difference) return difference;
      return a.status === "queued" ? (a.created_at || 0) - (b.created_at || 0)
        : (b.created_at || 0) - (a.created_at || 0);
    });
    const signature = sorted.map(job => `${job.id}:${job.status}:${job.error || ""}`).join("|");
    if (signature === holder.dataset.signature && holder.childElementCount) {
      for (const job of sorted) {
        const row = holder.querySelector(`[data-job-id="${CSS.escape(job.id)}"] progress`);
        if (row) row.value = Math.min(100, Math.max(0, Number(job.progress) || 0));
      }
      return;
    }
    holder.dataset.signature = signature;
    holder.replaceChildren();
    if (!musicJobs.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = copy.queueEmpty;
      holder.append(empty);
      return;
    }
    for (const job of sorted) {
      const metadata = job.music_video || {};
      const saved = musicJobRecords[job.id] || {};
      const row = document.createElement("article");
      row.className = "music-video-queue-item";
      row.dataset.status = job.status;
      row.dataset.jobId = job.id;
      row.setAttribute("role", "listitem");
      const title = document.createElement("strong");
      title.textContent = metadata.song_name || saved.song_name || copy.queueClip;
      const status = document.createElement("span");
      status.className = "music-video-queue-status";
      status.textContent = ({ queued: copy.queueWaiting, running: copy.queueRunning, done: copy.queueDone,
        error: copy.queueError, cancelled: copy.queueCancelled })[job.status] || job.status;
      const detail = document.createElement("small");
      const offset = metadata.start_sec ?? saved.offset;
      const seconds = metadata.duration_sec || saved.duration_sec || job.planned_duration ||
        (job.continuum_prompts?.length || 1) * (job.duration || 5);
      detail.textContent = [offset != null ? timestamp(offset) : "", `${seconds} s`,
        job.mode === "continuum" ? "Continuum" : copy.normal, job.quality ? job.quality + "p" : ""].filter(Boolean).join(" · ");
      row.append(title, status, detail);
      if (["queued", "running"].includes(job.status)) {
        const progress = document.createElement("progress");
        progress.max = 100;
        progress.value = Math.min(100, Math.max(0, Number(job.progress) || 0));
        progress.setAttribute("aria-label", status.textContent);
        row.append(progress);
      }
      if (job.error) {
        const error = document.createElement("p");
        error.className = "music-video-queue-error";
        error.textContent = String(job.error).slice(0, 220);
        error.title = job.error;
        row.append(error);
      }
      if (job.status === "done" && job.output?.url) {
        const actions = document.createElement("div"); actions.className = "music-video-queue-actions";
        const add = document.createElement("button"); add.type = "button"; add.className = "btn-secondary";
        add.textContent = document.documentElement.lang === "tr" ? "Çalışmaya ekle" : "Add to sequence";
        add.addEventListener("click", () => {
          if (metadata.song_name && metadata.song_name !== $("song").files[0]?.name) {
            window.h3Toast?.("Choose this clip's song first."); return;
          }
          editTimeline.importJob(job, { id: crypto.randomUUID(), start: nextStart(), duration: Number(seconds),
            name: metadata.song_name || copy.queueClip, prompt: job.prompt || "", request: saved.request || musicRequestFromJob(job) });
          stageView = "workspace"; refreshStage();
        }); actions.append(add);
        const open = document.createElement("button");
        open.type = "button";
        open.className = "btn-secondary";
        open.textContent = copy.queueOpen;
        open.addEventListener("click", () => openMusicQueueResult(job));
        actions.append(open); row.append(actions);
      }
      holder.append(row);
    }
  }
  document.addEventListener("h3-jobs", event => {
    musicJobs = (event.detail.jobs || []).filter(isMusicJob);
    renderMusicQueue();
  });

  function markChoice(container, selector, value, key) {
    for (const button of container.querySelectorAll(selector)) {
      const on = button.dataset[key] === value;
      button.classList.toggle("on", on);
      button.setAttribute("aria-pressed", String(on));
    }
  }

  function updateControls() {
    const copy = strings();
    const sixChannels = $("stem-channels").value === "6";
    const highQuality = $("stem-preset").value === "quality";
    const profile = sixChannels ? (highQuality ? copy.stemSixHighInfo : copy.stemSixFastInfo)
      : (highQuality ? copy.stemHighInfo : copy.stemFastInfo);
    $("stem-profile").textContent = profile + (sixChannels ? " · " + copy.stemSixHint : "");
    const tr = document.documentElement.lang === "tr";
    const transport = tr ? { play: source.paused ? "Oynat" : "Duraklat", stop: "5 saniye geri", restart: "5 saniye ileri" }
      : { play: source.paused ? "Play" : "Pause", stop: "Back 5 seconds", restart: "Forward 5 seconds" };
    $("play").textContent = source.paused ? "▶" : "Ⅱ"; $("stop").textContent = "≪"; $("restart").textContent = "≫";
    for (const [id, label] of Object.entries(transport)) {
      $(id).title = label;
      $(id).setAttribute("aria-label", label);
    }
    $("play").parentElement.setAttribute("aria-label", tr ? "Şarkı oynatıcısı" : "Song player");
    $("mode-hint").textContent = hasAudio() && nextStart() + duration > source.duration + .001
      ? copy.remainingAudio : `${tr ? "Sonraki sahne" : "Next scene"}: ${timestamp(nextStart())} – ${timestamp(nextStart() + duration)}. ` + ($("sing").checked ? (tr ? 'Bu aralıktaki şarkı sesi üretimi yönlendirir. Dudak senkronu deneysel; sonucu kontrol et.' : 'This song interval drives generation. Lip sync is experimental; review the result.') : productionMode === "normal" ? copy.normalHint : copy.continuumHint);
    $("preset-summary").textContent = `${$("quality").value}p · ${$("steps").value} ${copy.steps.toLowerCase()}${preset === "draft" ? " · Pika Flex" : " · LoRA yok"}`;
    const perSection = productionMode === "continuum" && promptLayout === "sections";
    $("continuum-settings").hidden = productionMode !== "continuum";
    $("continuum-state").textContent = productionMode === "continuum" ? "ON" : "OFF";
    $("count-label").hidden = promptLayout !== "single";
    $("first-section").hidden = !perSection;
    $("first-section").textContent = copy.section + " 1";
    $("add-section").hidden = sections.hidden = !perSection;
    $("count").required = productionMode === "continuum" && promptLayout === "single";
    for (const area of sections.querySelectorAll("textarea")) area.required = perSection;
    $("total").textContent = sectionCount() + " × " + chunkDuration + " " + copy.seconds + " = " + duration + " " + copy.seconds;
    markChoice($("layout"), "[data-layout]", promptLayout, "layout");
    $("rewrite").hidden = perSection;
    $("add-section").disabled = busy || rewriting || restoringWorkspace || projectSaveBusy || sections.children.length >= 15;
    for (const node of sections.querySelectorAll("label span")) {
      node.textContent = `${copy.section} ${Number(node.dataset.section) + 2}`;
    }
    markChoice($("presets"), "[data-preset]", preset, "preset");

    $("lyrics-edit").textContent = $("lyrics-input").hidden ? copy.editLyrics : copy.saveLyrics;
    document.dispatchEvent(new Event("h3-music-settings"));
  }

  // Use the main workspace's style choices and its actual prompt descriptions.
  for (const original of document.querySelectorAll("#scene-style-chips [data-style]")) {
    const button = original.cloneNode(true);
    button.removeAttribute("data-group");
    button.addEventListener("click", () => {
      style = button.dataset.style;
      markChoice($("styles"), "[data-style]", style, "style");
    });
    $("styles").append(button);
  }
  markChoice($("styles"), "[data-style]", style, "style");
  function applyPreset(name) {
    preset = name;
    $("quality").value = ({ draft: "480", medium: "736", high: "1088" })[name];
    $("steps").value = ({ draft: "6", medium: "14", high: "20" })[name];
    updateForm();
  }
  for (const button of presetOptions) button.addEventListener("click", () => applyPreset(button.dataset.preset));
  for (const button of $("aspects").querySelectorAll("[data-aspect]")) {
    button.addEventListener("click", () => {
      aspect = button.dataset.aspect;
      markChoice($("aspects"), "[data-aspect]", aspect, "aspect");
    });
  }
  for (const id of ["quality", "steps"]) $(id).addEventListener("input", updateForm);
  $("duration").addEventListener("change", () => {
    pausePreview();
    chunkDuration = Number($("duration").value);
    updateForm();
  });
  function addSection() {
    if (sections.children.length >= 15) return;
    const row = document.createElement("div");
    row.className = "continuum-segment";
    const label = document.createElement("label");
    const title = document.createElement("span");
    const input = document.createElement("textarea");
    input.rows = 3;
    input.maxLength = 8000;
    input.required = true;
    input.placeholder = strings().modeDirection;
    label.append(title, input);
    const remove = document.createElement("button");
    remove.type = "button";
    remove.className = "btn-ghost";
    remove.textContent = strings().removeSection;
    remove.addEventListener("click", () => {
      row.remove();
      renumberSections();
      updateForm();
    });
    row.append(label, remove);
    sections.append(row);
    renumberSections();
    updateForm();
  }
  function renumberSections() {
    sections.querySelectorAll("label span").forEach((title, index) => { title.dataset.section = index; });
  }
  $("add-section").addEventListener("click", addSection);
  function sectionCount() {
    if (productionMode !== "continuum") return 1;
    return promptLayout === "sections" ? 1 + sections.querySelectorAll("textarea").length
      : Math.max(1, Math.min(16, Number($("count").value) || 1));
  }
  $("continuum").addEventListener("change", () => {
    pausePreview();
    productionMode = $("continuum").checked ? "continuum" : "normal";
    updateForm();
  });
  $("count").addEventListener("input", updateForm);
  $("count").addEventListener("change", () => {
    $("count").value = sectionCount();
    updateForm();
  });
  for (const button of $("layout").querySelectorAll("[data-layout]")) {
    button.addEventListener("click", () => {
      pausePreview();
      promptLayout = button.dataset.layout;
      if (promptLayout === "sections" && !sections.children.length) addSection();
      updateForm();
    });
  }
  $("rewrite").addEventListener("click", async () => {
    const input = $("direction");
    if (!input.value.trim()) { showStatus("needPrompt"); return; }
    const before = input.value;
    rewriting = true;
    updateForm();
    showStatus("rewriting");
    try {
      const result = await request("/api/prompt/rewrite", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          prompt: before, prompt_rewriter_enabled: true,
          context: "Music video. Preserve the selected performer, scene actions and camera direction. No additional spoken dialogue. " +
            window.H3MusicProduction.styleHint(style),
        }),
      });
      if (result.prompt) input.value = result.prompt;
      showStatus("rewritten");
    } catch (error) {
      showStatus("failed", error.message);
    } finally {
      rewriting = false;
      updateForm();
    }
  });
  $("direction").addEventListener("keydown", event => {
    if (event.ctrlKey && event.key === "Enter") {
      event.preventDefault();
      if (!$("generate").disabled) form.requestSubmit($("generate"));
    }
  });

  function parseLyrics() {
    lyrics = [];
    for (const line of $("lyrics-input").value.split(/\r?\n/)) {
      const matches = [...line.matchAll(/\[(\d+):([0-5]?\d(?:\.\d+)?)\]/g)];
      const text = line.replace(/\[[^\]]*\]/g, "").trim();
      if (!text && !matches.length) continue;
      if (!matches.length) lyrics.push({ text, time: null });
      for (const match of matches) lyrics.push({ text, time: Number(match[1]) * 60 + Number(match[2]) });
    }
    if (lyrics.every(line => line.time !== null)) lyrics.sort((a, b) => a.time - b.time);
    renderLyrics();
  }
  function renderLyrics() {
    const list = $("lyrics");
    list.replaceChildren();
    if (!lyrics.length) {
      const empty = document.createElement("p");
      empty.className = "muted";
      empty.textContent = strings().lyricsEmpty;
      list.append(empty);
    }
    lyrics.forEach((lyric, index) => {
      const row = document.createElement(lyric.time === null ? "p" : "button");
      row.className = "music-video-lyric";
      row.dataset.lyric = index;
      if (lyric.time !== null) {
        row.type = "button";
        const time = document.createElement("span");
        time.textContent = timestamp(lyric.time);
        row.append(time);
        row.addEventListener("click", () => {
          if (!sourceUrl || busy || !hasAudio()) return;
          pausePreview();
          source.currentTime = Math.min(source.duration, lyric.time);
          updateForm();
          highlightLyrics(lyric.time);
        });
      }
      row.append(document.createTextNode(lyric.text));
      list.append(row);
    });
    highlightLyrics(musicLyricClock(stageView, source.currentTime || 0, video.currentTime || 0, (resultJob || lastJob)?.offset));
  }
  function highlightLyrics(time) {
    const active = musicLyricAt(lyrics, time);
    for (const row of $("lyrics").children) {
      const selected = Number(row.dataset.lyric) === active;
      const newlySelected = selected && row.getAttribute('aria-current') !== 'true';
      row.classList.toggle("on", selected);
      if (selected) row.setAttribute("aria-current", "true");
      else row.removeAttribute("aria-current");
      if (newlySelected && !$("lyrics").hidden) {
        const list = $("lyrics");
        const bounds = list.getBoundingClientRect();
        const line = row.getBoundingClientRect();
        if (bounds.height > 0) list.scrollTo({
          top: Math.max(0, list.scrollTop + line.top - bounds.top - (list.clientHeight - line.height) / 2),
          behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth',
        });
      }
    }
    renderLyricOverlay();
  }
  function renderLyricOverlay() {
    const overlay = $("lyric-overlay");
    const time = musicLyricClock(stageView, source.currentTime || 0, video.currentTime || 0, (resultJob || lastJob)?.offset);
    const index = musicLyricAt(lyrics, time);
    const scene = stageView === 'workspace' && editTimeline?.model.at(time);
    const take = scene && editTimeline.model.selectedTake(scene);
    const hasVideo = stageView === 'result' ? Boolean(video.getAttribute('src')) : take?.status === 'done' && Boolean(take.url);
    const text = index >= 0 ? lyrics[index].text : '';
    if (overlay.textContent !== text) overlay.textContent = text;
    overlay.hidden = !$("lyrics-overlay-toggle").checked || !hasVideo || !text;
  }
  let lyricFrame = 0;
  function animateLyrics() {
    cancelAnimationFrame(lyricFrame);
    renderLyricOverlay();
    const media = stageView === 'result' ? video : source;
    if (!media.paused && !media.ended) lyricFrame = requestAnimationFrame(animateLyrics);
  }
  for (const media of [source, video]) {
    for (const event of ['play', 'pause', 'seeked', 'seeking', 'ended', 'loadedmetadata']) media.addEventListener(event, animateLyrics);
  }
  $("lyrics-overlay-toggle").addEventListener('change', () => { renderLyricOverlay(); scheduleWorkspaceSave(); });
  window.addEventListener('pagehide', () => cancelAnimationFrame(lyricFrame));
  function saveLyrics() {
    try { if (lyricKey) localStorage.setItem(lyricKey, $("lyrics-input").value); } catch {}
    parseLyrics();
    scheduleWorkspaceSave();
  }
  $("lyrics-input").addEventListener("input", saveLyrics);
  $("lyrics-edit").addEventListener("click", () => {
    const editing = $("lyrics-input").hidden;
    $("lyrics-input").hidden = $("stamp-lyric").hidden = !editing;
    $("lyrics").hidden = editing;
    updateControls();
  });
  $("stamp-lyric").addEventListener("click", () => {
    const input = $("lyrics-input");
    const position = input.selectionStart;
    const lineStart = input.value.lastIndexOf("\n", Math.max(0, position - 1)) + 1;
    const now = !video.paused ? ((resultJob || lastJob)?.offset || 0) + video.currentTime : source.currentTime;
    input.setRangeText(`[${timestamp(now)}] `, lineStart, lineStart, "end");
    saveLyrics();
    input.focus();
  });
  $("lyrics-file").addEventListener("change", async () => {
    const file = $("lyrics-file").files[0];
    if (!file) return;
    if (file.size > 1024 * 1024) { showStatus("failed", "LRC / TXT: max 1 MB"); return; }
    $("lyrics-input").value = await file.text();
    saveLyrics();
  });

  async function watchLyrics(id, songKey) {
    try {
      const job = await request(`/api/music-workspace/lyrics/${id}`);
      if (lyricsJob !== id || lyricKey !== songKey) return;
      if (job.status === "error") throw Error(job.error);
      if (job.status === "done") {
        lyricsBusy = false;
        if (job.lrc?.trim()) {
          $("lyrics-input").value = job.lrc;
          saveLyrics();
          $("lyrics-input").hidden = $("stamp-lyric").hidden = true;
          $("lyrics").hidden = false;
          $("lyrics-status").textContent = strings().lyricsDone;
        } else {
          $("lyrics-status").textContent = strings().lyricsNone;
        }
        updateForm();
        return;
      }
      $("lyrics-status").textContent = job.phase === "transcribing"
        ? `${strings().lyricsTranscribing} · ${job.progress || 0}%`
        : job.phase === "loading_model" ? strings().lyricsModel : strings().lyricsStarting;
      lyricsTimer = setTimeout(() => watchLyrics(id, songKey), 2000);
    } catch (error) {
      if (lyricsJob !== id || lyricKey !== songKey) return;
      lyricsBusy = false;
      $("lyrics-status").textContent = error.message;
      updateForm();
    }
  }
  $("lyrics-extract").addEventListener("click", async () => {
    const file = $("song").files[0];
    if (!file || lyricsBusy) return;
    const songKey = lyricKey;
    lyricsBusy = true;
    updateForm();
    $("lyrics-status").textContent = strings().lyricsStarting;
    try {
      const job = await upload("/api/music-workspace/lyrics", file, { stem_job: stemJob || "" });
      if (lyricKey !== songKey) return;
      lyricsJob = job.id;
      scheduleWorkspaceSave();
      await watchLyrics(job.id, songKey);
    } catch (error) {
      if (lyricKey !== songKey) return;
      lyricsBusy = false;
      $("lyrics-status").textContent = error.message;
      updateForm();
    }
  });

  function syncStemPlayback(force = false) {
    for (const [name, player] of stemPlayers) {
      if (player.readyState) {
        const target = Math.min(source.currentTime || 0, player.duration || 0);
        if (Math.abs(player.currentTime - target) > (force ? .01 : .1)) player.currentTime = target;
      }
      player.playbackRate = source.playbackRate;
      player.volume = source.volume;
      if (source.paused || source.ended || source.seeking) {
        player.pause();
      } else if (player.readyState && player.paused && !player.ended) {
        player.play().then(() => {
          if (stemPlayers.get(name) !== player || source.paused) player.pause();
        }).catch(error => {
          if (error.name === "AbortError" || stemPlayers.get(name) !== player) return;
          source.pause();
          showStatus("badAudio");
        });
      }
    }
  }

  function syncStemPlayers() {
    const tracks = new Map(stemTracks.map(track => [track.name, track]));
    for (const name of selectedStems) if (!tracks.has(name)) selectedStems.delete(name);
    for (const [name, player] of stemPlayers) {
      if (!selectedStems.has(name) || player.dataset.trackUrl !== tracks.get(name)?.url) {
        player.pause();
        player.removeAttribute("src");
        player.load();
        player.remove();
        stemPlayers.delete(name);
      }
    }
    for (const name of selectedStems) {
      if (stemPlayers.has(name)) continue;
      const track = tracks.get(name);
      const player = new Audio(track.url);
      player.preload = "auto";
      player.hidden = true;
      player.dataset.musicStem = name;
      player.dataset.trackUrl = track.url;
      player.addEventListener("loadedmetadata", () => syncStemPlayback(true));
      player.addEventListener("canplay", () => syncStemPlayback(true));
      player.addEventListener("error", () => {
        if (stemPlayers.get(name) !== player) return;
        source.pause();
        selectedStems.delete(name);
        syncStemPlayers();
        renderStems();
        showStatus("badAudio");
      });
      source.after(player);
      stemPlayers.set(name, player);
    }
    source.muted = selectedStems.size > 0;
    syncStemPlayback(true);
  }

  function selectStem(name) {
    if (restoringWorkspace) return;
    if (!name) selectedStems.clear();
    else if (selectedStems.has(name)) selectedStems.delete(name);
    else selectedStems.add(name);
    syncStemPlayers();
    renderStems();
  }
  for (const event of ["play", "playing", "pause", "ended", "seeking", "seeked", "ratechange", "volumechange"]) {
    source.addEventListener(event, () => syncStemPlayback(event === "seeked"));
  }
  source.addEventListener("timeupdate", () => syncStemPlayback());

  function renderStems() {
    const holder = $("stems");
    holder.replaceChildren();
    if (!stemTracks.length) return;
    const mix = document.createElement("button");
    mix.type = "button";
    mix.className = "chip" + (!selectedStems.size ? " on" : "");
    mix.textContent = strings().mix;
    mix.setAttribute("aria-pressed", String(!selectedStems.size));
    mix.addEventListener("click", () => selectStem(""));
    holder.append(mix);
    for (const name of ["vocals", "drums", "bass", "guitar", "piano", "other"]) {
      const track = stemTracks.find(item => item.name === name);
      if (!track) continue;
      const row = document.createElement("div");
      row.className = "music-video-stem";
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chip" + (selectedStems.has(name) ? " on" : "");
      button.textContent = strings()[name];
      button.setAttribute("aria-pressed", String(selectedStems.has(name)));
      button.addEventListener("click", () => selectStem(name));
      const wave = document.createElement("canvas");
      wave.dataset.stemCanvas = name;
      wave.setAttribute("aria-label", strings()[name]);
      wave.addEventListener("pointerdown", event => {
        if (busy || !hasAudio() || event.button !== 0) return;
        const bounds = wave.getBoundingClientRect();
        source.currentTime = Math.min(source.duration, Math.max(0, (event.clientX - bounds.left) / bounds.width * source.duration));
        updateForm();
      });
      const download = document.createElement("a");
      download.href = track.url;
      download.download = `${name}.wav`;
      download.textContent = "WAV ↓";
      row.append(button, wave, download);
      holder.append(row);
    }
    drawWave();
  }
  async function watchStems(id) {
    try {
      const job = await request(`/api/music-workspace/stems/${id}`);
      if (stemJob !== id) return;
      if (job.status === "error") throw Error(job.error);
      if (job.status === "done") {
        stemBusy = false;
        stemTracks = job.tracks;
        syncStemPlayers();
        renderStems();
        $("stem-status").textContent = strings().stemDone + " " + stemRunInfo(job);
        updateForm();
        scheduleWorkspaceSave();
        return;
      }
      const progress = job.phase === "separating"
        ? `${strings().separating} · ${job.progress}%` : strings()[job.phase] || strings().starting;
      $("stem-status").textContent = progress + " " + stemRunInfo(job);
      stemTimer = setTimeout(() => watchStems(id), 2000);
    } catch (error) {
      if (stemJob !== id) return;
      stemBusy = false;
      $("stem-status").textContent = error.message;
      updateForm();
    }
  }
  function stemRunInfo(job) {
    const device = job.device === "cuda" ? "GPU" : job.device === "cpu" ? "CPU" : "";
    const channels = job.channels === 6 ? strings().stemSix : strings().stemFour;
    return [device, channels, job.model, job.preset === "quality" ? strings().stemHigh : job.preset === "fast" ? strings().stemFast : ""].filter(Boolean).join(" · ");
  }
  $("stem-preset").addEventListener("change", updateControls);
  $("stem-channels").addEventListener("change", updateControls);
  $("separate").addEventListener("click", async () => {
    const file = $("song").files[0];
    if (!file || stemBusy) return;
    stemBusy = true;
    updateForm();
    $("stem-status").textContent = strings().starting;
    const songUrl = sourceUrl;
    try {
      const result = await upload("/api/music-workspace/stems", file, {
        device: $("stem-device").value, preset: $("stem-preset").value, channels: $("stem-channels").value,
      });
      if (songUrl !== sourceUrl) return;
      stemJob = result.id;
      scheduleWorkspaceSave();
      await watchStems(result.id);
    } catch (error) {
      stemBusy = false;
      $("stem-status").textContent = error.message;
      updateForm();
    }
  });

  document.addEventListener("h3-workspace", (event) => {
    if (event.detail.workspace !== "music") pausePreview();
  });
  new MutationObserver(translate).observe(document.documentElement, { attributeFilter: ["lang"] });
  new MutationObserver(drawWave).observe(document.documentElement, { attributeFilter: ["data-theme"] });
  new ResizeObserver(drawWave).observe(wave);
  window.addEventListener("pagehide", () => {
    clearTimeout(pollTimer);
    clearTimeout(stemTimer);
    clearTimeout(lyricsTimer);
    pausePreview();
  });
  $("sing").addEventListener('change', () => { updateForm(); scheduleWorkspaceSave(); });
  editTimeline = window.H3MusicTimeline.mount($("edit-timeline"), {
    canSing: scene => scene.request?.continuation_method !== 'continuum' || continuumSongAudio,
    audio: source,
    peaks: () => peaks,
    onChange: () => { updateForm(); scheduleWorkspaceSave(); },
    showWorkspace: () => { stageView = "workspace"; refreshStage(); },
    onTick: () => paintStageBar(),
    onNext: () => {
      $("direction").value = "";
      for (const area of sections.querySelectorAll("textarea")) area.value = "";
      $("direction").focus(); scheduleWorkspaceSave();
    },
    productionLabel() {
      const plan = musicRegeneratePlan(preset, $("steps").value);
      const quality = $("quality").value;
      const tr = document.documentElement.lang === "tr";
      if (plan.speedLora) return tr ? `${quality}p · Pika Flex · ${plan.steps} adım` : `${quality}p · Pika Flex · ${plan.steps} steps`;
      return tr ? `${quality}p · ${plan.steps} adım · Spectrum, Sol, Sage` : `${quality}p · ${plan.steps} steps · Spectrum, Sol, Sage`;
    },
    productionTarget() {
      return { quality: $("quality").value, steps: musicRegeneratePlan(preset, $("steps").value).steps };
    },
    async prepareQuality() {
      if (!$("song").files[0]) throw Error(document.documentElement.lang === "tr" ? "Önce şarkıyı seç." : "Choose the original song first.");
      clearTimeout(draftTimer);
      ++workspaceVersion;
      await saveChain;
      await assertWorkspaceCurrent();
      if (projectId) await persistWorkspace(projectId, await captureWorkspace(), $("project-name").value);
    },
    async regenerate(scene, { singing = false } = {}) {
      if (busy || restoringWorkspace) throw Error("Wait for the current production to finish.");
      await assertWorkspaceCurrent();
      const song = $("song").files[0]; if (!song) throw Error("Choose the original song first.");
      const payload = JSON.parse(JSON.stringify(scene.request));
      const isContinuum = payload.continuation_method === "continuum";
      if (isContinuum && singing && !continuumSongAudio) throw Error('Şarkı desteği için kuyruk bittikten sonra Studio yeniden başlatılmalı.');
      const guidedAudio = !isContinuum || singing || Boolean(payload.scene_audio_file);
      const renderDuration = payload.duration * (isContinuum ? (payload.continuum_chunks || 1) : 1);
      const audioWindow = musicAudioWindow(source.duration, scene.start, renderDuration, singing);
      busy = true; updateForm();
      try {
        const audio = await upload("/api/refs/upload-audio", song, guidedAudio ? audioWindow : {});
        const plan = musicRegeneratePlan(preset, $("steps").value, $("extendable").checked);
        await request('/api/h3-acceleration', { method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(plan.acceleration) });
        const lora = plan.speedLora ? await window.H3MusicProduction.speedLora() : { lora_name: '', lora_strengths: {} };
        Object.assign(payload, {
          quality: $("quality").value, aspect, seed: Number($("seed").value),
          steps: plan.steps, sampler: plan.sampler, scheduler: plan.scheduler, ...lora,
        });
        // Match new production: today's extendable choice, not the saved take's.
        if (isContinuum) payload.continuum_extendable = plan.continuum_extendable;
        // Older saved requests must not override the newly selected preset.
        delete payload.lora_id;
        delete payload.lora_strength;
        payload.prompt = scene.prompt;
        if (singing) {
          const singingDirection = `The on-screen performer sings the vocal syllables and pauses in ${isContinuum ? 'the driving audio' : '<Audio 1>'} in sync. Continue through the song timeline without restarting. Preserve identity, clothing and scene. No dialogue or subtitles.`;
          payload.prompt = singingDirection + ' ' + musicSingingPrompt(payload.prompt);
          payload.continuum_context = musicSingingPrompt(payload.continuum_context);
          if (isContinuum) payload.continuum_segment_prompts = (payload.continuum_segment_prompts || [scene.prompt]).map(p => singingDirection + ' ' + musicSingingPrompt(p));
        }
        if (isContinuum) {
          const parts = payload.continuum_segment_prompts || [];
          payload.continuum_segment_prompts = parts.every(p => p === parts[0]) ? Array(payload.continuum_chunks).fill(payload.prompt) : [payload.prompt, ...parts.slice(1)];
        } else { payload.scene_audio_file = audio.filename; payload.scene_audio_mode = "reference"; }
        if (guidedAudio) { payload.scene_audio_file = audio.filename; payload.scene_audio_mode = 'reference'; payload.silent_audio = false; }
        payload.music_video = { song_name: song.name, start_sec: scene.start, duration_sec: renderDuration,
          audio_file: audio.filename, audio_offset: guidedAudio ? 0 : audioWindow.start };
        omitUnusedMusicRefs(payload);
        const job = await request("/api/generate", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload) });
        editTimeline.register(job, { prompt: payload.prompt, request: payload, replacePrevious: true }, scene.id);
        editTimeline.showScene(scene);
        lastJob = { id: job.id, audio: audio.url, offset: scene.start, audioOffset: guidedAudio ? 0 : audioWindow.start };
        musicJobRecords[job.id] = { ...lastJob, song_name: song.name, duration_sec: renderDuration };
        updateMusicQueueJob(job); scheduleWorkspaceSave();
        busy = false; updateForm(); void watch(lastJob);
      } catch (error) { busy = false; finish("failed", error.message); throw error; }
    },
    async export(clips) {
      const song = await projectAsset($("song").files[0]); if (!song) throw Error("Choose a song first.");
      return request("/api/music-edit/export", { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ song_file: song.file_id, clips }) });
    },
  });
  const songCard = $("song").closest('.studio-upload-card');
  const songRemove = document.createElement('button'); songRemove.type = 'button'; songRemove.className = 'music-song-remove'; songRemove.textContent = '×'; songRemove.setAttribute('aria-label', 'Şarkıyı kaldır'); songCard.append(songRemove);
  songRemove.addEventListener('click', () => { $("song").value = ''; $("song").dispatchEvent(new Event('change')); });
  const assetThumb = document.createElement('div'); assetThumb.className = 'music-character-gallery'; $("character").closest('.studio-upload-card').append(assetThumb);
  function refreshUploads() {
    const loaded = Boolean($("song").files.length); songCard.classList.toggle('has-song', loaded); songRemove.hidden = !loaded;
    for (const img of assetThumb.querySelectorAll('img')) URL.revokeObjectURL(img.src);
    assetThumb.replaceChildren();
    [...$("character").files].forEach((file, index) => {
      const card = document.createElement('div'); const img = document.createElement('img'); img.className = 'music-asset-thumb'; img.src = URL.createObjectURL(file); img.alt = `Picture ${index + 1}: ${file.name}`;
      const label = document.createElement('small'); label.textContent = `Picture ${index + 1} · ${file.name}`;
      const remove = document.createElement('button'); remove.type = 'button'; remove.textContent = '×'; remove.setAttribute('aria-label', `Remove Picture ${index + 1}`);
      remove.onclick = () => { characterFiles.splice(index, 1); const transfer = new DataTransfer(); characterFiles.forEach(f => transfer.items.add(f)); $("character").files = transfer.files; $("character").dispatchEvent(new Event('change', {bubbles:true})); };
      card.append(img, label, remove); assetThumb.append(card);
    });
  }
  new MutationObserver(refreshUploads).observe($("song-name"), {childList:true,subtree:true});
  $("song").addEventListener('change', refreshUploads); $("character").addEventListener('change', refreshUploads); refreshUploads();
  translate();
  updateForm();
  request('/api/health').then(health => {
    continuumSongAudio = Boolean(health.continuum_song_audio);
    updateForm(); editTimeline.render();
  }).catch(() => {});
  void initializeMusicWorkspace();
})();
