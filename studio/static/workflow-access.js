/* Single-clip audio, persistent themes and a bilingual workflow guide. */
(() => {
  const $ = id => document.getElementById(id);
  const tr = () => window.h3Lang?.() === 'tr';
  const label = (en, turkish) => tr() ? turkish : en;
  let audio = null, busy = false, revision = 0;
  const status = message => { $('scene-audio-status').textContent = message; };
  const clear = () => {
    revision++; audio = null;
    const player = $('scene-audio-preview'); player.pause(); player.removeAttribute('src'); player.load(); player.hidden = true;
    status('');
  };
  function render() {
    $('btn-workflow-guide').textContent = label('Guide', 'Rehber');
    const names = {
      'scene-reference-title': ['Visual references', 'Görsel referanslar'],
      'scene-audio-title': ['Audio', 'Ses'],
      'scene-audio-purpose': ['Pick a voice prepared in Audio Sync. Scene uses that ready clip.', 'Audio Sync’te hazırlanan sesi seç. Sahne hazır klibi kullanır.'],
      'scene-audio-ready-label': ['Ready voice', 'Hazır ses'],
      'scene-audio-use-ready': ['Use saved voice', 'Hazır sesi kullan'],
      'scene-audio-open-hub': ['Open Audio Sync', 'Audio Sync’i aç'],
      'scene-audio-mode-label': ['Use audio as', 'Ses kullanım amacı'],
      'scene-audio-pick': ['Select audio', 'Ses seç'],
      'scene-audio-remove': ['Remove', 'Kaldır'],
      'scene-audio-upload': ['Prepare audio', 'Sesi hazırla'],
      'scene-audio-start-label': ['Start (seconds)', 'Başlangıç (saniye)'],
      'scene-audio-end-label': ['End (seconds; optional)', 'Bitiş (saniye; isteğe bağlı)'],
    };
    for (const [id, words] of Object.entries(names)) { const element = $(id); if (element) element.textContent = label(...words); }
    $('scene-audio-mode').options[0].textContent = label('Guide generated audio', 'Üretilen sese referans ver');
    $('scene-audio-mode').options[1].textContent = label('Add my recording to the video', 'Kaydımı videoya ekle');
    if ($('scene-audio-mode').options[2]) {
      $('scene-audio-mode').options[2].textContent = label('Drive performance with this audio (experimental)', 'Bu sesle performans üret (deneysel)');
    }
    const mode = $('scene-audio-mode').value;
    $('scene-audio-hint').textContent = mode === 'reference'
      ? label('Guides generated voice and sound. Does not guarantee exact words, timing or lip sync. Describe the speech in your prompt. Audio references use the Ref2VA model.', 'Üretilen sesi yönlendirir. Kelimeleri, zamanlamayı veya dudak senkronunu garanti etmez. Konuşmayı promptta yaz. Ses referansı Ref2VA modelini kullanır.')
      : mode === 'performance'
      ? label('Keeps your recording as the target soundtrack while generating the picture. Experimental lip timing — not guaranteed. Prefer the Audio Sync workspace for singing/speech takes. Original audio is restored on export.', 'Kaydını hedef soundtrack olarak korur, görüntüyü üretir. Deneysel dudak zamanlaması — garanti değil. Şarkı/konuşma için Audio Sync alanını tercih et. Dışa aktarımda orijinal ses geri konur.')
      : label('Adds your recording to the result from its beginning and replaces generated audio. Longer audio is cut to video length; shorter audio ends in silence. Does not create lip sync. For song-wide lyric planning, use Director.', 'Kaydını başından itibaren sonuç videoya ekler ve üretilen sesi değiştirir. Uzun ses video süresinde kesilir; kısa sesin sonrası sessizdir. Dudak senkronu oluşturmaz. Şarkının tümüne söz/sahne planı için Direktör kullan.');
    const style = document.documentElement.dataset.uiStyle || 'modern';
    const v2 = style === 'h3-v2';
    const theme = document.documentElement.dataset.theme || (v2 ? 'indigo' : 'orange');
    const themes = v2 ? ['indigo', 'blue', 'graphite', 'teal', 'forest', 'orange'] : ['orange', 'blue', 'graphite', 'teal', 'forest'];
    const styles = [['modern', 'modern'], ['old-school', 'oldSchool'], ['studio', 'studio'], ['soft', 'soft'], ['editorial', 'editorial'], ['h3-v2', 'h3V2']];
    const themeName = id => window.t('settings.theme.' + id);
    const previous = (() => { try { return localStorage.getItem('h3-ui-style-classic') || 'modern'; } catch { return 'modern'; } })();
    $('studio-theme-settings').innerHTML = `<h3>${window.t('settings.tab.appearance')}</h3>
      <div class="appearance-columns">
        <div class="appearance-group"><h4>${window.t('settings.theme.colors')}</h4><div class="ios-segment theme-choices" role="group" aria-label="${window.t('settings.theme.colors')}">${themes.map(id => `<button type="button" data-theme-choice="${id}" aria-pressed="${theme===id}" class="${theme===id?'on':''}"><span class="appearance-swatch swatch-${id}" aria-hidden="true"></span><span>${themeName(id)}</span></button>`).join('')}</div></div>
        <div class="appearance-group"><h4>${window.t('settings.theme.style')}</h4><div class="ios-segment style-choices" role="group" aria-label="${window.t('settings.theme.style')}">${styles.map(([id,key]) => `<button type="button" data-style-choice="${id}" aria-pressed="${style===id}" class="${style===id?'on':''}"><span class="style-sample sample-${id}" aria-hidden="true">Aa</span><span>${themeName(key)}</span></button>`).join('')}</div></div>
      </div>
      <div class="appearance-preview" data-style-preview="${style}"><span class="style-sample sample-${style}" aria-hidden="true">Aa</span><p>${window.t(v2 ? 'settings.theme.v2Preview' : 'settings.theme.preview')}</p></div>
      ${v2 ? `<button type="button" class="btn-secondary" data-style-return>${window.t('settings.theme.returnClassic')}</button>` : ''}
      <p class="muted appearance-hint">${window.t('settings.theme.hint')}</p>`;
  }
  async function loadReadyVoices() {
    const select = $('scene-audio-ready');
    if (!select) return;
    const current = select.value;
    try {
      const response = await fetch('/api/voice/library');
      const data = await response.json();
      select.replaceChildren(new Option(label('No saved voice', 'Hazır ses yok'), ''));
      for (const clip of data.clips || []) select.add(new Option(clip.name || clip.id, clip.id));
      if ([...select.options].some(option => option.value === current)) select.value = current;
    } catch (_) {}
  }
  $('scene-audio-use-ready')?.addEventListener('click', async () => {
    const clipId = $('scene-audio-ready')?.value;
    if (!clipId) return status(label('Choose a saved voice first.', 'Önce hazır bir ses seç.'));
    const token = ++revision;
    busy = true;
    status(label('Attaching saved voice…', 'Hazır ses bağlanıyor…'));
    try {
      const response = await fetch(`/api/voice/library/${encodeURIComponent(clipId)}/attach`, { method: 'POST' });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not attach the saved voice');
      if (token !== revision) return;
      audio = data;
      $('scene-audio-preview').src = data.url;
      $('scene-audio-preview').hidden = false;
      status(label('Ready: ', 'Hazır: ') + ($('scene-audio-ready').selectedOptions[0]?.textContent || clipId));
    } catch (error) { if (token === revision) status(error.message); }
    finally { busy = false; }
  });
  $('scene-audio-open-hub')?.addEventListener('click', () => { $('ws-audio-sync')?.click(); });
  document.addEventListener('h3-workspace', () => { if (!$('view-studio')?.classList.contains('hidden')) loadReadyVoices(); });
  loadReadyVoices();
  $('scene-audio-file').addEventListener('change', clear);
  for (const id of ['scene-audio-start', 'scene-audio-end']) $(id).addEventListener('input', clear);
  $('scene-audio-mode').addEventListener('change', render);
  $('scene-audio-remove').onclick = () => { clear(); $('scene-audio-file').value = ''; };
  $('scene-audio-upload').onclick = async () => {
    if (busy) return;
    const file = $('scene-audio-file').files[0];
    if (!file) return status(label('Select an audio file first.', 'Önce ses dosyası seç.'));
    if (file.size > 40 * 1024 * 1024) return status(label('Maximum file size: 40 MB.', 'En fazla 40 MB.'));
    const start = Number($('scene-audio-start').value || 0), end = $('scene-audio-end').value;
    if (!Number.isFinite(start) || start < 0 || (end && (!Number.isFinite(Number(end)) || Number(end) <= start)))
      return status(label('End must be later than start.', 'Bitiş başlangıçtan sonra olmalı.'));
    const token = ++revision;
    busy = true; $('scene-audio-upload').disabled = true;
    status(label('Preparing audio…', 'Ses hazırlanıyor…'));
    try {
      const form = new FormData(); form.append('file', file); form.append('start', String(start));
      if (end) form.append('end', end);
      const response = await fetch('/api/refs/upload-audio', {method:'POST', body:form});
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Audio upload failed');
      if (token !== revision) return;
      audio = data; $('scene-audio-preview').src = data.url; $('scene-audio-preview').hidden = false;
      status(label('Ready: ', 'Hazır: ') + file.name);
    } catch (error) { if (token === revision) status(error.message); }
    finally { busy = false; $('scene-audio-upload').disabled = false; }
  };
  window.getSceneAudioPayload = () => {
    if (busy || ($('scene-audio-file').files.length && !audio))
      throw new Error(label('Prepare or remove the selected audio before generating.', 'Üretmeden önce seçili sesi hazırla veya kaldır.'));
    return audio ? {scene_audio_file:audio.filename, scene_audio_mode:$('scene-audio-mode').value} : {};
  };
  window.hasPreparedSceneAudioReference = () => !!audio && ['reference', 'performance'].includes($('scene-audio-mode').value);
  $('studio-theme-settings').addEventListener('click', event => {
    const back = event.target.closest('[data-style-return]');
    const button = event.target.closest('[data-theme-choice], [data-style-choice]');
    if (!back && !button) return;
    if (button && button.dataset.themeChoice) {
      document.documentElement.dataset.theme = button.dataset.themeChoice;
      try {
        if ((document.documentElement.dataset.uiStyle || '') === 'h3-v2') localStorage.setItem('h3-v2-theme', button.dataset.themeChoice);
        else localStorage.setItem('h3-theme', button.dataset.themeChoice);
      } catch {}
    } else {
      const next = back ? ((() => { try { return localStorage.getItem('h3-ui-style-classic') || 'modern'; } catch { return 'modern'; } })()) : button.dataset.styleChoice;
      const current = document.documentElement.dataset.uiStyle || 'modern';
      try {
        if (current !== 'h3-v2' && next === 'h3-v2') localStorage.setItem('h3-ui-style-classic', current);
        localStorage.setItem('h3-ui-style', next);
        if (next === 'h3-v2') {
          const saved = localStorage.getItem('h3-v2-theme');
          document.documentElement.dataset.theme = saved || 'indigo';
          if (!saved) localStorage.setItem('h3-v2-theme', 'indigo');
        } else {
          const classic = localStorage.getItem('h3-theme');
          document.documentElement.dataset.theme = ['blue', 'orange', 'graphite', 'teal', 'forest'].includes(classic) ? classic : 'orange';
        }
      } catch {}
      document.documentElement.dataset.uiStyle = next;
      document.dispatchEvent(new CustomEvent('h3-ui-style', { detail: { style: next } }));
    }
    render();
  });
  $('btn-workflow-guide').onclick = () => {
    const old = $('workflow-guide'); if (old) old.remove();
    const dialog = document.createElement('dialog'); dialog.id = 'workflow-guide';
    dialog.setAttribute('aria-label', label('Scene and Director guide', 'Sahne ve Direktör rehberi'));
    dialog.innerHTML = window.h3StudioGuideHTML(tr());
    dialog.querySelector('[data-guide-close]')?.addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => dialog.remove());
    document.body.append(dialog);
    dialog.showModal();
    window.h3StudioGuideBind?.(dialog, tr());
  };
  document.addEventListener('h3-lang', render);
  render();
})();
