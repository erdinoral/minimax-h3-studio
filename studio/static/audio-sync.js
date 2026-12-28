/* Audio Sync workspace inside Studio chrome. Uses existing upload and Scene APIs. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  if (!$('sync-form')) return;
  const TEXT = {
    tr: {
      performer: 'Oyuncu', addCharacter: 'Karakter görseli seç', imageRole: 'Bu görseli şöyle kullan',
      roleStart: 'Başlangıç görseli', roleReference: 'Karakter referansı',
      roleStartHint: 'Görseldeki açılış kadrajını korur.', roleRefHint: 'Kadraj değişebilir; karakter kimliğini korur.',
      noImage: 'Görsel seçilmedi', lora: 'LoRA ekle', loraNone: 'Yok — karakter görselini kullan',
      loraStrength: 'LoRA gücü', refreshLoras: 'LoRA listesini yenile',
      loraHint: 'Kurulu bir karakter LoRA seç veya görsel kullan. Tetik kelimesini aşağıdaki yöne yaz.',
      loraPicked: 'LoRA seçildi. Tetik kelimesini yöne ekle. Karakter görseli isteğe bağlı; sese uygun hız ön ayarı açık kalır.',
      loraLoadFail: 'LoRA listesi yüklenemedi: ', recording: 'Kayıt', chooseRecording: 'Kayıt seç',
      recordingHint: 'WAV · MP3 · FLAC · M4A · en fazla 40 MB', excerptStart: 'Kesit başlangıcı', seconds: 'saniye',
      clipLength: 'Klip süresi', sec4: '4 saniye', sec5: '5 saniye', sec6: '6 saniye', sec8: '8 saniye', sec10: '10 saniye', sec15: '15 saniye',
      audition: 'Seçilen kesiti dinle', excerptHint: 'Uzun kayıtlar bu kesite kırpılır. Kısa kayıtların sonu sessizlikle tamamlanır.',
      prepare: 'Sesi hazırla', prepareHint: 'Kaydı numaralı, üretime hazır kliplere ayırır. Orijinal kayıt durur.',
      segmentLength: 'Parça süresi', prepareAction: 'Kaydı dönüştür ve böl', prepareStatus: 'Yukarıda seçilen kaydı kullanır. En fazla 256 MB.',
      downloadZip: 'Tüm ses kliplerini indir', performance: 'Performans', performanceType: 'Performans türü',
      sing: 'Müzik / şarkı', speak: 'Konuşma / sunucu', direction: 'Karakteri yönlendir',
      directionSing: 'Kameraya rahat bir performans, oyuncu ifade, küçük el hareketleri, ritme hafif eşlik.',
      directionSpeak: 'İzleyiciye sıcak konuşan bir sunucu, net ifadeler, doğal açıklama hareketleri, sabit kamera.',
      directionHint: 'İfade, hareket ve kamerayı yaz. Sözleri kayıt verir.', frame: 'Kadraj', resolution: 'Çözünürlük',
      q480: '480p · hızlı deneme', q736: '736p · detaylı', q1088: '1080p · tam HD', fineTune: 'Çekimi ince ayarla',
      preset: 'Üretim ön ayarı', preset4: '4 adım · hızlı önizleme', preset8: '8 adım · detaylı', preset20: '20 adım · temel model',
      seed: 'Seed', presetHint: 'Audio Sync sese uygun modeli kendisi seçer. Seed −1 yeni bir çekim üretir.',
      generate: 'Performansı üret', making: 'Performans üretiliyor…', footer: 'Tek karakter · tek klip · dışa aktarımda orijinal kayıt geri konur',
      monitor: 'Performans izleme', emptyTitle: 'Sonraki performans burada görünür.', emptyHint: 'Karakter ve kayıt ekle. Sonuç bu alanda oynar.',
      readyTake: 'Çekim için hazır', ready: 'Hazır.', cancel: 'Üretimi iptal et', downloadClip: 'Klibi indir',
      lead: 'Kayıt önde gider', leadHint: 'Orijinal ses bitmiş klipte kalır. Ağız, ifade ve hareketin kaydı izleyip izlemediğine bak.',
      experimental: 'Deneysel. Sonuç kayda, kadraja ve karaktere göre değişir. Dudak senkronu garanti değildir.',
      recent: 'Son çekimler', recentEmpty: 'Biten çekimler burada görünür.', take: 'Audio Sync çekimi',
      needRecording: 'Önce bir kayıt seç.', needStart: 'Kayıt içinde bir başlangıç seç.',
      needMedia: 'Önce karakter görseli veya LoRA ve bir kayıt seç.', tooBig: 'Bu kayıt 40 MB sınırını aşıyor. Daha kısa bir kayıt seç.',
      preparingCharacter: 'Karakter hazırlanıyor…', preparingAudio: 'Seçilen ses kesiti hazırlanıyor…',
      sending: 'Çekim Studio’ya gönderiliyor…', startFail: 'Çekim başlatılamadı: ',
      complete: 'Çekim bitti. Oynat ve performansı kontrol et.', cancelled: 'Üretim iptal edildi.',
      queued: 'Kuyrukta. Sıradaki üretimin bitmesi bekleniyor.', preparing: 'Karakter ve kayıt hazırlanıyor…',
      generating: 'Üretiliyor · adım ', of: ' / ', inQueue: 'KUYRUKTA', recordingTake: 'ÇEKİM ALINIYOR',
      reconnect: 'Studio yeniden bağlanana kadar bekleniyor: ', playingSaved: 'Kayıtlı çekim oynatılıyor.',
      needRecordingAbove: 'Önce yukarıdan bir kayıt seç.', converting: 'Kayıt 32 kHz’e dönüştürülüp bölünüyor…',
      clipUnavailable: 'Ses klibi açılamadı.', loadedClip: ' yüklendi. Üretime hazır; son kısa parça sessizlikle doldurulur.',
      useClip: 'Üretimde kullan', saveWav: 'WAV kaydet', clip: 'Klip ',
      prepareFail: 'Ses hazırlanamadı: ', clipsReady: ' klip hazır · 32 kHz stereo WAV · ',
      secondsTotal: ' saniye. Son parça kalan sesi korur.', cancelRequested: 'İptal istendi…',
      loraMissing: 'Seçilen LoRA artık yok. Listeyi yenile ve yeniden seç.',
      speedMissing: 'Sese uygun hız adaptörü bulunamadı.', strengthRange: 'LoRA gücünü 0 ile 2 arasında seç.',
      music: 'Müzik', host: 'Sunucu', padded: 'Son kısa parça sessizlikle doldurulur.',
    },
    en: {
      performer: 'Performer', addCharacter: 'Choose character image', imageRole: 'Use this image as',
      roleStart: 'Starting image', roleReference: 'Character reference',
      roleStartHint: 'Keep the opening composition from your image.', roleRefHint: 'Guide character identity while allowing a new composition.',
      noImage: 'No image selected', lora: 'Add LoRA', loraNone: 'None — use character image',
      loraStrength: 'LoRA strength', refreshLoras: 'Refresh LoRAs',
      loraHint: 'Choose an installed character LoRA, or use an image. Put its trigger word in the direction below.',
      loraPicked: 'LoRA selected. Add its trigger word to the direction. A character image is optional; the audio-compatible speed preset stays active.',
      loraLoadFail: 'Could not load LoRAs: ', recording: 'Recording', chooseRecording: 'Choose recording',
      recordingHint: 'WAV · MP3 · FLAC · M4A · up to 40 MB', excerptStart: 'Excerpt starts at', seconds: 'seconds',
      clipLength: 'Clip length', sec4: '4 seconds', sec5: '5 seconds', sec6: '6 seconds', sec8: '8 seconds', sec10: '10 seconds', sec15: '15 seconds',
      audition: 'Listen to selected excerpt', excerptHint: 'Long recordings are trimmed to this excerpt. Short recordings finish with silence.',
      prepare: 'Prepare audio', prepareHint: 'Split the recording into numbered, generation-ready clips. The original stays intact.',
      segmentLength: 'Segment length', prepareAction: 'Convert and split recording', prepareStatus: 'Uses the recording selected above. Up to 256 MB.',
      downloadZip: 'Download all audio clips', performance: 'Performance', performanceType: 'Performance type',
      sing: 'Music / singing', speak: 'Speech / host', direction: 'Direct the character',
      directionSing: 'A relaxed performance to camera, playful expression, small hand gestures, subtle movement to the beat.',
      directionSpeak: 'A warm host speaking directly to the viewer, clear expressions, natural explanatory gestures, steady camera.',
      directionHint: 'Describe expression, movement and camera. The recording supplies the words.', frame: 'Frame', resolution: 'Resolution',
      q480: '480p · quick test', q736: '736p · detailed', q1088: '1080p · full HD', fineTune: 'Fine-tune the take',
      preset: 'Generation preset', preset4: '4-step · fast preview', preset8: '8-step · detailed', preset20: '20-step · base model',
      seed: 'Seed', presetHint: 'Audio Sync selects the audio-compatible model automatically. A seed of −1 gives a fresh take.',
      generate: 'Generate performance', making: 'Making the performance…', footer: 'Single character · single clip · original soundtrack restored on export',
      monitor: 'Performance monitor', emptyTitle: 'The next performance appears here.', emptyHint: 'Add a character and a recording. The result plays in this area.',
      readyTake: 'Ready for a take', ready: 'Ready.', cancel: 'Cancel generation', downloadClip: 'Download clip',
      lead: 'The recording leads', leadHint: 'The original audio stays in the finished clip. Check that mouth, expression and movement follow it.',
      experimental: 'Experimental. Results vary by recording, framing and character. Lip sync is not guaranteed.',
      recent: 'Recent takes', recentEmpty: 'Finished takes will appear here.', take: 'Audio Sync take',
      needRecording: 'Choose a recording first.', needStart: 'Choose a start time within the recording.',
      needMedia: 'Choose a character image or LoRA, and a recording first.', tooBig: 'This recording exceeds 40 MB. Choose a shorter recording.',
      preparingCharacter: 'Preparing the character…', preparingAudio: 'Preparing the selected audio excerpt…',
      sending: 'Sending the take to Studio…', startFail: 'Could not start this take: ',
      complete: 'Take complete. Play it back and check the performance.', cancelled: 'Generation cancelled.',
      queued: 'Queued. Waiting for the current generation to finish.', preparing: 'Preparing the character and soundtrack…',
      generating: 'Generating · step ', of: ' of ', inQueue: 'IN THE QUEUE', recordingTake: 'RECORDING A TAKE',
      reconnect: 'Waiting for Studio to reconnect: ', playingSaved: 'Playing a saved take.',
      needRecordingAbove: 'Choose a recording above first.', converting: 'Converting to 32 kHz and splitting the recording…',
      clipUnavailable: 'Audio clip is unavailable.', loadedClip: ' loaded. Ready to generate; the final short segment is padded with silence.',
      useClip: 'Use for generation', saveWav: 'Save WAV', clip: 'Clip ',
      prepareFail: 'Could not prepare audio: ', clipsReady: ' clips ready · 32 kHz stereo WAV · ',
      secondsTotal: ' seconds total. The final segment keeps its remaining audio.', cancelRequested: 'Cancellation requested…',
      loraMissing: 'The selected LoRA is no longer available. Refresh LoRAs and select it again.',
      speedMissing: 'The audio-compatible speed adapter could not be found.', strengthRange: 'Choose a LoRA strength between 0 and 2.',
      music: 'Music', host: 'Host', padded: 'The final short segment is padded with silence.',
    },
  };
  const HUB = {
    tr: {
      voiceHub: 'Ses stüdyosu', voiceHubHint: 'Anlatıcı, kayıt ve ses değiştirme burada hazırlanır. Sahne ve diğer bölümler hazır sesi seçer.',
      voiceMode: 'Ses yolu', modeRecord: 'Kayıt', modeSpeak: 'Metinden ses', modeChange: 'Sesi değiştir',
      voiceLang: 'Dil', voiceEngine: 'Motor', narrator: 'Anlatıcı', rvcVoice: 'Ses modeli', voiceRate: 'Hız', voicePitch: 'Perde',
      speakText: 'Anlatım metni', speakPlaceholder: 'Anlatıcının okuyacağı metni yaz.', speakAction: 'Sesi üret',
      speakHint: 'Edge TTS anlatıcıları Türkçe, İngilizce, Almanca, Fransızca, İspanyolca ve Lehçe için hazırdır. RVC seçilirse anlatım seçilen ses modeline çevrilir.',
      chooseMedia: 'Ses veya video seç', changeHint: 'Videodaki konuşma seçilen ses modeline çevrilir.', changeAction: 'Sesi dönüştür',
      savedVoices: 'Kayıtlı sesler', presetName: 'Ayar adı', savePreset: 'Ayarı kaydet', useVoice: 'Bu çekimde kullan',
      voiceReady: 'Ses hazır.', voiceWorking: 'Ses hazırlanıyor…', needText: 'Önce anlatım metnini yaz.', needRvc: 'Önce bir ses modeli seç.',
      needMediaFile: 'Önce bir ses veya video seç.', engineOff: 'Bu motor şu an kullanılamıyor.', clipSaved: 'Hazır ses kaydedildi.',
      presetSaved: 'Ses ayarı kaydedildi.', noVoices: 'Henüz hazır ses yok.',
    },
    en: {
      voiceHub: 'Voice studio', voiceHubHint: 'Narration, recordings and voice changes are prepared here. Scene and other workspaces pick a ready voice.',
      voiceMode: 'Voice path', modeRecord: 'Recording', modeSpeak: 'Text to speech', modeChange: 'Change voice',
      voiceLang: 'Language', voiceEngine: 'Engine', narrator: 'Narrator', rvcVoice: 'Voice model', voiceRate: 'Rate', voicePitch: 'Pitch',
      speakText: 'Narration text', speakPlaceholder: 'Write the lines the narrator should read.', speakAction: 'Make voice',
      speakHint: 'Edge TTS narrators cover Turkish, English, German, French, Spanish and Polish. RVC then turns that reading into the selected voice model.',
      chooseMedia: 'Choose audio or video', changeHint: 'Speech in the video is converted to the selected voice model.', changeAction: 'Convert voice',
      savedVoices: 'Saved voices', presetName: 'Preset name', savePreset: 'Save preset', useVoice: 'Use for this take',
      voiceReady: 'Voice ready.', voiceWorking: 'Preparing the voice…', needText: 'Write the narration first.', needRvc: 'Choose a voice model first.',
      needMediaFile: 'Choose audio or video first.', engineOff: 'This engine is not available right now.', clipSaved: 'Ready voice saved.',
      presetSaved: 'Voice preset saved.', noVoices: 'No ready voices yet.',
    },
    fr: {
      voiceHub: 'Studio voix', voiceHubHint: 'La narration, les enregistrements et le changement de voix se préparent ici. Les autres espaces choisissent une voix prête.',
      voiceMode: 'Mode voix', modeRecord: 'Enregistrement', modeSpeak: 'Texte vers voix', modeChange: 'Changer la voix',
      voiceLang: 'Langue', voiceEngine: 'Moteur', narrator: 'Narrateur', rvcVoice: 'Modèle de voix', voiceRate: 'Débit', voicePitch: 'Hauteur',
      speakText: 'Texte', speakPlaceholder: 'Écrivez le texte du narrateur.', speakAction: 'Créer la voix',
      speakHint: 'Les narrateurs Edge TTS couvrent le turc, l’anglais, l’allemand, le français, l’espagnol et le polonais.',
      chooseMedia: 'Choisir audio ou vidéo', changeHint: 'La parole de la vidéo prend le modèle choisi.', changeAction: 'Convertir la voix',
      savedVoices: 'Voix enregistrées', presetName: 'Nom du réglage', savePreset: 'Enregistrer', useVoice: 'Utiliser pour cette prise',
      voiceReady: 'Voix prête.', voiceWorking: 'Préparation de la voix…', needText: 'Écrivez d’abord le texte.', needRvc: 'Choisissez d’abord un modèle.',
      needMediaFile: 'Choisissez d’abord un fichier.', engineOff: 'Ce moteur est indisponible.', clipSaved: 'Voix prête enregistrée.',
      presetSaved: 'Réglage enregistré.', noVoices: 'Aucune voix prête.',
    },
    es: {
      voiceHub: 'Estudio de voz', voiceHubHint: 'La narración, las grabaciones y el cambio de voz se preparan aquí. Las demás secciones eligen una voz lista.',
      voiceMode: 'Modo de voz', modeRecord: 'Grabación', modeSpeak: 'Texto a voz', modeChange: 'Cambiar voz',
      voiceLang: 'Idioma', voiceEngine: 'Motor', narrator: 'Narrador', rvcVoice: 'Modelo de voz', voiceRate: 'Velocidad', voicePitch: 'Tono',
      speakText: 'Texto', speakPlaceholder: 'Escribe el texto del narrador.', speakAction: 'Crear voz',
      speakHint: 'Los narradores Edge TTS cubren turco, inglés, alemán, francés, español y polaco.',
      chooseMedia: 'Elegir audio o vídeo', changeHint: 'El habla del vídeo pasa al modelo elegido.', changeAction: 'Convertir voz',
      savedVoices: 'Voces guardadas', presetName: 'Nombre del ajuste', savePreset: 'Guardar ajuste', useVoice: 'Usar en esta toma',
      voiceReady: 'Voz lista.', voiceWorking: 'Preparando la voz…', needText: 'Escribe primero el texto.', needRvc: 'Elige primero un modelo.',
      needMediaFile: 'Elige primero un archivo.', engineOff: 'Este motor no está disponible.', clipSaved: 'Voz lista guardada.',
      presetSaved: 'Ajuste guardado.', noVoices: 'Aún no hay voces listas.',
    },
    de: {
      voiceHub: 'Stimmstudio', voiceHubHint: 'Erzählung, Aufnahmen und Stimmwechsel entstehen hier. Andere Bereiche wählen eine fertige Stimme.',
      voiceMode: 'Stimmweg', modeRecord: 'Aufnahme', modeSpeak: 'Text zu Stimme', modeChange: 'Stimme ändern',
      voiceLang: 'Sprache', voiceEngine: 'Engine', narrator: 'Erzähler', rvcVoice: 'Stimmmodell', voiceRate: 'Tempo', voicePitch: 'Tonhöhe',
      speakText: 'Text', speakPlaceholder: 'Schreibe den Text für den Erzähler.', speakAction: 'Stimme erzeugen',
      speakHint: 'Edge-TTS-Erzähler gibt es für Türkisch, Englisch, Deutsch, Französisch, Spanisch und Polnisch.',
      chooseMedia: 'Audio oder Video wählen', changeHint: 'Die Sprache im Video wird zum gewählten Stimmmodell.', changeAction: 'Stimme wandeln',
      savedVoices: 'Gespeicherte Stimmen', presetName: 'Name', savePreset: 'Einstellung speichern', useVoice: 'Für diese Aufnahme nutzen',
      voiceReady: 'Stimme bereit.', voiceWorking: 'Stimme wird vorbereitet…', needText: 'Schreibe zuerst den Text.', needRvc: 'Wähle zuerst ein Stimmmodell.',
      needMediaFile: 'Wähle zuerst eine Datei.', engineOff: 'Diese Engine ist gerade nicht verfügbar.', clipSaved: 'Fertige Stimme gespeichert.',
      presetSaved: 'Einstellung gespeichert.', noVoices: 'Noch keine fertigen Stimmen.',
    },
    pl: {
      voiceHub: 'Studio głosu', voiceHubHint: 'Narracja, nagrania i zmiana głosu powstają tutaj. Inne sekcje wybierają gotowy głos.',
      voiceMode: 'Tryb głosu', modeRecord: 'Nagranie', modeSpeak: 'Tekst na głos', modeChange: 'Zmień głos',
      voiceLang: 'Język', voiceEngine: 'Silnik', narrator: 'Narrator', rvcVoice: 'Model głosu', voiceRate: 'Tempo', voicePitch: 'Wysokość',
      speakText: 'Tekst', speakPlaceholder: 'Napisz tekst dla narratora.', speakAction: 'Utwórz głos',
      speakHint: 'Narratorzy Edge TTS obejmują turecki, angielski, niemiecki, francuski, hiszpański i polski.',
      chooseMedia: 'Wybierz audio lub wideo', changeHint: 'Mowa w filmie przechodzi na wybrany model głosu.', changeAction: 'Przekształć głos',
      savedVoices: 'Zapisane głosy', presetName: 'Nazwa ustawienia', savePreset: 'Zapisz ustawienie', useVoice: 'Użyj w tym ujęciu',
      voiceReady: 'Głos gotowy.', voiceWorking: 'Przygotowywanie głosu…', needText: 'Najpierw napisz tekst.', needRvc: 'Najpierw wybierz model głosu.',
      needMediaFile: 'Najpierw wybierz plik.', engineOff: 'Ten silnik jest teraz niedostępny.', clipSaved: 'Gotowy głos zapisany.',
      presetSaved: 'Ustawienie zapisane.', noVoices: 'Nie ma jeszcze gotowych głosów.',
    },
  };
  function lang() {
    let code = '';
    try { code = String(localStorage.getItem('h3-lang') || '').toLowerCase(); } catch (_) {}
    if (!code) code = String(document.documentElement.lang || 'tr').toLowerCase();
    code = code.slice(0, 2);
    return ['tr', 'en', 'fr', 'es', 'de', 'pl'].includes(code) ? code : 'en';
  }
  function t(key) {
    const code = lang();
    return (HUB[code] || {})[key] || (TEXT[code] || {})[key] || (HUB.en || {})[key] || TEXT.en[key] || TEXT.tr[key] || key;
  }
  function applyLanguage() {
    document.querySelectorAll('[data-audio-text]').forEach(el => { el.textContent = t(el.dataset.audioText); });
    document.querySelectorAll('[data-audio-placeholder]').forEach(el => { el.placeholder = t(el.dataset.audioPlaceholder); });
    document.querySelectorAll('[data-audio-aria]').forEach(el => { el.setAttribute('aria-label', t(el.dataset.audioAria)); });
    if (typeof $('image-role')?.onchange === 'function') $('image-role').onchange();
    if (typeof $('character-lora')?.onchange === 'function') $('character-lora').onchange();
    if ($('generate') && !$('generate').disabled) $('generate').textContent = t('generate');
  }
  let performance = 'sing', image = null, audioFile = null, activeJob = null;
  let auditionEnd = null, imageURL = null, audioURL = null, polling = false;
  let sourceRecording = null;
  const storageKey = 'h3-audio-sync-takes';
  let takes = [];
  try { takes = JSON.parse(localStorage.getItem(storageKey) || '[]'); if (!Array.isArray(takes)) takes = []; } catch (_) {}
  const status = text => { $('status').textContent = text; };
  async function request(url, options) {
    const response = await fetch(url, options);
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail || data.error || `Request failed (${response.status})`));
    return data;
  }
  let installedLoras = [];
  async function refreshLoras() {
    const selected = $('character-lora').value;
    $('refresh-loras').disabled = true;
    try {
      const data = await request('/api/loras');
      installedLoras = (data.loras || []).filter(item => item.ready && item.file &&
        (item.graphs || []).includes('ref2va') && !item.preset && item.category !== 'speed' && !item.required_inputs);
      $('character-lora').replaceChildren(new Option(t('loraNone'), ''));
      for (const item of installedLoras) $('character-lora').add(new Option(item.label || item.file, item.file));
      if (installedLoras.some(item => item.file === selected)) $('character-lora').value = selected;
      $('character-lora').dispatchEvent(new Event('change'));
    } catch (e) { $('lora-hint').textContent = t('loraLoadFail') + e.message; }
    finally { $('refresh-loras').disabled = false; }
  }
  $('character-lora').onchange = () => {
    const item = installedLoras.find(row => row.file === $('character-lora').value);
    $('character-lora-strength').disabled = !item;
    $('character').required = !item;
    $('lora-hint').textContent = item ? t('loraPicked') : t('loraHint');
  };
  $('refresh-loras').onclick = refreshLoras;
  async function upload(file, endpoint, start, end) {
    const body = new FormData(); body.append('file', file);
    if (start !== undefined) { body.append('start', String(start)); body.append('end', String(end)); }
    return request(endpoint, {method:'POST', body});
  }
  function setBusy(busy) {
    $('generate').disabled = busy;
    $('cancel').hidden = !activeJob;
    $('generate').textContent = busy ? t('making') : t('generate');
  }
  function showResult(job) {
    const url = job.output?.url || `/api/clips/${encodeURIComponent(job.id)}/video`;
    $('result-video').src = url; $('result-video').hidden = false;
    $('empty-preview').hidden = true;
    const downloadUrl = url.includes('?') ? `${url}&dl=1` : `${url}?dl=1`;
    $('download').href = downloadUrl;
    $('download').download = job.download_name || `audio-sync-${job.id}.mp4`;
    $('download').hidden = false;
    $('download').textContent = t('downloadClip');
    $('download').onclick = null;
    $('take-label').textContent = `${job.duration || ''}s · ${job.quality || ''}p`;
  }
  function renderTakes() {
    const container = $('recent-takes'); container.replaceChildren();
    if (!takes.length) { const p = document.createElement('p'); p.className='muted'; p.dataset.audioText='recentEmpty'; p.textContent=t('recentEmpty'); container.append(p); }
    for (const take of takes.slice(0,6)) {
      const button = document.createElement('button'); button.type='button';
      const label=document.createElement('span'); label.textContent=take.label || t('take');
      const detail=document.createElement('small'); detail.textContent=`${take.duration}s · ${take.quality}p`;
      button.append(label,detail); button.onclick=()=> {showResult(take); status(t('playingSaved'));}; container.append(button);
    }
  }
  $('character').onchange = () => {
    image = $('character').files[0] || null;
    if (imageURL) URL.revokeObjectURL(imageURL);
    $('character-preview').hidden = !image; $('character-placeholder').hidden = !!image;
    if (image) { imageURL=URL.createObjectURL(image); $('character-preview').src=imageURL; }
    $('image-name').textContent=image?.name || t('noImage');
  };
  $('image-role').onchange = () => { $('role-hint').textContent=$('image-role').value==='start' ? t('roleStartHint') : t('roleRefHint'); };
  $('audio-file').onchange = () => {
    audioFile=$('audio-file').files[0] || null;
    sourceRecording=audioFile;
    if (audioURL) URL.revokeObjectURL(audioURL);
    $('audio-preview').pause(); auditionEnd=null;
    $('audio-preview').hidden=!audioFile;
    if (audioFile) { audioURL=URL.createObjectURL(audioFile); $('audio-preview').src=audioURL; }
    $('audio-name').textContent=audioFile?.name || t('recordingHint');
  };
  $('prepare-audio').onclick = async () => {
    const recording = sourceRecording || audioFile;
    if (!recording) { $('prepare-status').textContent=t('needRecordingAbove'); return; }
    $('prepare-audio').disabled=true;
    $('prepare-status').textContent=t('converting');
    try {
      const body=new FormData();body.append('file',recording);body.append('seconds',$('segment-length').value);
      const batch=await request('/api/audio-sync/prepare',{method:'POST',body});
      $('audio-zip').href=batch.zip_url;$('audio-zip').hidden=false;
      $('audio-segments').replaceChildren();
      for (const clip of batch.segments) {
        const row=document.createElement('div');row.className='segment-row';
        const label=document.createElement('p');label.textContent=`${t('clip')}${String(clip.index).padStart(3,'0')} · ${clip.start.toFixed(2)}–${clip.end.toFixed(2)}s`;
        const player=document.createElement('audio');player.controls=true;player.preload='none';player.src=clip.url;
        const use=document.createElement('button');use.type='button';use.className='btn-secondary';use.textContent=t('useClip');
        use.onclick=async()=> {
          use.disabled=true;
          try {
            const response=await fetch(clip.url);if(!response.ok) throw new Error(t('clipUnavailable'));
            const blob=await response.blob();audioFile=new File([blob],clip.name,{type:'audio/wav'});
            if(audioURL) URL.revokeObjectURL(audioURL);
            audioURL=URL.createObjectURL(audioFile);$('audio-preview').pause();$('audio-preview').src=audioURL;$('audio-preview').hidden=false;
            $('audio-name').textContent=`${recording.name} · ${clip.name} · 32 kHz`;
            $('excerpt-start').value='0';$('duration').value=String(batch.segment_seconds);auditionEnd=null;
            status(`${clip.name}${t('loadedClip')}`);
          }catch(e){status(e.message);}finally{use.disabled=false;}
        };
        const download=document.createElement('a');download.href=clip.url;download.download=clip.name;download.textContent=t('saveWav');download.className='btn-secondary';
        row.append(label,player,use,download);$('audio-segments').append(row);
      }
      $('prepare-status').textContent=`${batch.segments.length}${t('clipsReady')}${batch.duration.toFixed(2)}${t('secondsTotal')}`;
    }catch(e){$('prepare-status').textContent=t('prepareFail')+e.message;}finally{$('prepare-audio').disabled=false;}
  };
  $('audition').onclick = async () => {
    if (!audioFile) { status(t('needRecording')); return; }
    const start=Number($('excerpt-start').value), duration=Number($('duration').value);
    if (!Number.isFinite(start) || start<0 || start >= $('audio-preview').duration) {status(t('needStart')); return;}
    $('audio-preview').currentTime=start; auditionEnd=start+duration;
    try { await $('audio-preview').play(); } catch(e) {status(e.message);}
  };
  $('audio-preview').addEventListener('timeupdate', () => {
    if (auditionEnd !== null && $('audio-preview').currentTime >= auditionEnd) { $('audio-preview').pause(); auditionEnd=null; }
  });
  document.querySelectorAll('[data-performance]').forEach(button => button.onclick = () => {
    performance=button.dataset.performance;
    document.querySelectorAll('[data-performance]').forEach(b=>{
      const on = b===button;
      b.setAttribute('aria-pressed',String(on));
      b.classList.toggle('on', on);
    });
    $('direction').placeholder=performance==='sing' ? t('directionSing') : t('directionSpeak');
    $('direction').dataset.audioPlaceholder = performance==='sing' ? 'directionSing' : 'directionSpeak';
  });
  async function pollJob() {
    if (polling || !activeJob) return;
    polling=true;
    try {
      const job=await request(`/api/jobs/${encodeURIComponent(activeJob)}`);
      $('progress').hidden=false; $('progress').value=job.progress || 0;
      if (job.status==='done') {
        showResult(job); status(t('complete'));
        takes=takes.filter(item=>item.id!==job.id); takes.unshift({...job,label:sessionStorage.getItem('h3-audio-sync-label') || t('take')}); takes=takes.slice(0,6);
        try {localStorage.setItem(storageKey,JSON.stringify(takes));} catch (_) {}
        renderTakes(); activeJob=null; sessionStorage.removeItem('h3-audio-sync-active'); setBusy(false);
      } else if (['error','cancelled','canceled'].includes(job.status)) {
        status(job.error || t('cancelled')); activeJob=null; sessionStorage.removeItem('h3-audio-sync-active'); setBusy(false);
      } else {
        $('take-label').textContent=job.status==='queued' ? t('inQueue') : t('recordingTake');
        status(job.comfy_step_max ? `${t('generating')}${job.comfy_step || 0}${t('of')}${job.comfy_step_max}` : job.status==='queued' ? t('queued') : t('preparing'));
      }
    } catch(e) { status(t('reconnect')+e.message); }
    finally { polling=false; if(activeJob) setTimeout(pollJob,2500); }
  }
  $('sync-form').onsubmit = async event => {
    event.preventDefault(); if(activeJob || $('generate').disabled) return;
    if((!image && !$('character-lora').value) || !audioFile) {status(t('needMedia')); return;}
    const start=Number($('excerpt-start').value), duration=Number($('duration').value);
    if (!Number.isFinite(start) || start<0 || (Number.isFinite($('audio-preview').duration) && start >= $('audio-preview').duration)) {status(t('needStart')); return;}
    if(audioFile.size > 40*1024*1024) {status(t('tooBig')); return;}
    setBusy(true); $('download').hidden=true;
    try {
      status(t('preparingCharacter')); const uploadedImage=image ? await upload(image,'/api/refs/upload') : null;
      const available=$('audio-preview').duration;
      const end=Number.isFinite(available) ? Math.min(start+duration,available) : start+duration;
      status(t('preparingAudio')); const uploadedAudio=await upload(audioFile,'/api/refs/upload-audio',start,end);
      const preset=Number($('preset').value);
      const direction=$('direction').value.trim();
      const prompt=performance==='sing' ? 'The character performs the supplied song, singing its audible vocals with synchronized mouth movements and natural rhythmic gestures. During instrumental gaps, continue moving without mouthing words.' : 'The character speaks the supplied recording directly to the viewer, with synchronized mouth movements, clear expressions and natural explanatory gestures. During pauses, keep the mouth relaxed.';
      const imageName=uploadedImage ? uploadedImage.name || uploadedImage.filename : null;
      const body={prompt:`${prompt} ${direction} One continuous shot. No additional characters.`, mode:imageName && $('image-role').value==='reference' ? 'ref' : 't2v',
        ref_images:imageName && $('image-role').value==='reference' ? [imageName] : [],
        first_frame_name:$('image-role').value==='start' ? imageName : null,
        scene_audio_file:uploadedAudio.filename,scene_audio_mode:'performance',duration,
        aspect:$('aspect').value,quality:$('quality').value,ref_image_size:'match',
        steps:preset,seed:Number($('seed').value),lora_id:preset===4 ? 'lightx2v-ref2v-4step' : preset===8 ? 'ref2v-turbo-8step' : '',lora_strength:preset===4 ? 1 : .8,
        prompt_rewriter_enabled:false,asset_auto_match:false,lane:'scene',sage_attention:'disabled'};
      const characterLora = $('character-lora').value;
      if (characterLora) {
        const weight = Number($('character-lora-strength').value);
        if (!Number.isFinite(weight) || weight < 0 || weight > 2) throw new Error(t('strengthRange'));
        const speedId = body.lora_id;
        const catalog = await request('/api/loras');
        const character = (catalog.loras || []).find(item => item.file === characterLora && item.ready);
        if (!character) throw new Error(t('loraMissing'));
        const speed = speedId ? (catalog.loras || []).find(item => item.id === speedId) : null;
        if (speedId && !speed?.file) throw new Error(t('speedMissing'));
        body.lora_name = [speed?.file, characterLora].filter(Boolean).join('|');
        body.lora_strengths = {[characterLora]: weight};
        if (speed?.file) body.lora_strengths[speed.file] = body.lora_strength;
      }
      status(t('sending')); const job=await request('/api/generate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      activeJob=job.id; sessionStorage.setItem('h3-audio-sync-active',activeJob); sessionStorage.setItem('h3-audio-sync-label',`${performance==='sing' ? t('music') : t('host')} · ${audioFile.name}`);
      setBusy(true); pollJob();
    } catch(e) {status(t('startFail')+e.message);setBusy(false);}
  };
  $('cancel').onclick=async()=> {
    if(!activeJob) return;
    try {await request(`/api/jobs/${encodeURIComponent(activeJob)}/cancel`,{method:'POST'});status(t('cancelRequested'));} catch(e) {status(e.message);}
  };
  let voiceCatalog = { languages: [], edge: {}, rvc: [], engines: {} };
  const voiceStatus = text => { if ($('voice-status')) $('voice-status').textContent = text; };
  function setVoiceMode(mode) {
    document.querySelectorAll('[data-voice-mode]').forEach(button => {
      const on = button.dataset.voiceMode === mode;
      button.classList.toggle('on', on);
      button.setAttribute('aria-pressed', String(on));
    });
    document.querySelectorAll('[data-voice-pane]').forEach(pane => {
      pane.classList.toggle('hidden', pane.dataset.voicePane !== mode);
    });
    const rvcOn = mode === 'change' || $('voice-engine')?.value === 'rvc';
    if ($('voice-rvc-wrap')) $('voice-rvc-wrap').hidden = !rvcOn && mode !== 'change';
  }
  function fillSelect(select, rows, valueKey, labelKey) {
    if (!select) return;
    const current = select.value;
    select.replaceChildren();
    for (const row of rows) select.add(new Option(row[labelKey] || row[valueKey], row[valueKey]));
    if ([...select.options].some(option => option.value === current)) select.value = current;
  }
  function refreshNarrators() {
    const language = $('voice-language')?.value || 'tr';
    fillSelect($('voice-narrator'), voiceCatalog.edge?.[language] || voiceCatalog.edge?.tr || [], 'id', 'label');
    const models = (voiceCatalog.rvc || []).filter(item => !item.lang || item.lang === language || language === 'tr');
    fillSelect($('voice-rvc'), models.length ? models : (voiceCatalog.rvc || []), 'id', 'label');
    const edgeReady = !!voiceCatalog.engines?.edge?.ready;
    const rvcReady = !!voiceCatalog.engines?.rvc?.ready;
    if ($('voice-engine-status')) {
      $('voice-engine-status').textContent = edgeReady
        ? (rvcReady ? '' : t('engineOff') + ' RVC')
        : t('engineOff');
    }
  }
  async function loadVoiceHub() {
    if (!$('voice-language')) return;
    try {
      voiceCatalog = await request('/api/voice/catalog');
      fillSelect($('voice-language'), voiceCatalog.languages || [], 'id', 'label');
      refreshNarrators();
      await renderVoiceLibrary();
    } catch (e) { voiceStatus(e.message); }
  }
  async function useClip(clip) {
    const response = await fetch(clip.url);
    if (!response.ok) throw new Error(t('clipUnavailable'));
    const blob = await response.blob();
    audioFile = new File([blob], `${clip.id}.wav`, { type: 'audio/wav' });
    sourceRecording = audioFile;
    if (audioURL) URL.revokeObjectURL(audioURL);
    audioURL = URL.createObjectURL(audioFile);
    $('audio-preview').src = audioURL;
    $('audio-preview').hidden = false;
    $('audio-name').textContent = clip.name || clip.id;
    $('excerpt-start').value = '0';
    auditionEnd = null;
    if ($('voice-result')) { $('voice-result').src = clip.url; $('voice-result').hidden = false; }
    status(`${clip.name || clip.id}${t('loadedClip')}`);
  }
  async function renderVoiceLibrary() {
    if (!$('voice-clips')) return;
    const data = await request('/api/voice/library');
    const presets = $('voice-presets');
    const clips = $('voice-clips');
    presets.replaceChildren();
    clips.replaceChildren();
    for (const preset of data.presets || []) {
      const button = document.createElement('button');
      button.type = 'button';
      button.textContent = `${preset.name} · ${preset.language} · ${preset.engine}`;
      button.onclick = () => {
        if ($('voice-language')) $('voice-language').value = preset.language || 'tr';
        if ($('voice-engine')) $('voice-engine').value = preset.engine === 'rvc' ? 'rvc' : 'edge';
        refreshNarrators();
        if (preset.voice && $('voice-narrator')) $('voice-narrator').value = preset.voice;
        if (preset.rvc_voice && $('voice-rvc')) $('voice-rvc').value = preset.rvc_voice;
        if ($('voice-rate')) $('voice-rate').value = String(preset.rate || 1);
        if ($('voice-pitch')) $('voice-pitch').value = String(preset.pitch || 0);
        setVoiceMode(preset.engine === 'recording' ? 'record' : 'speak');
      };
      presets.append(button);
    }
    if (!(data.clips || []).length) {
      const empty = document.createElement('p');
      empty.className = 'muted';
      empty.textContent = t('noVoices');
      clips.append(empty);
    }
    for (const clip of data.clips || []) {
      const row = document.createElement('div');
      row.className = 'voice-row';
      const label = document.createElement('span');
      label.textContent = clip.name || clip.id;
      const detail = document.createElement('small');
      detail.textContent = [clip.language, clip.engine, clip.voice].filter(Boolean).join(' · ');
      const use = document.createElement('button');
      use.type = 'button';
      use.className = 'btn-secondary';
      use.textContent = t('useVoice');
      use.onclick = () => useClip(clip).catch(e => voiceStatus(e.message));
      row.append(label, detail, use);
      clips.append(row);
    }
  }
  document.querySelectorAll('[data-voice-mode]').forEach(button => {
    button.onclick = () => setVoiceMode(button.dataset.voiceMode);
  });
  if ($('voice-language')) $('voice-language').onchange = refreshNarrators;
  if ($('voice-engine')) $('voice-engine').onchange = () => setVoiceMode(document.querySelector('[data-voice-mode].on')?.dataset.voiceMode || 'record');
  if ($('voice-speak')) $('voice-speak').onclick = async () => {
    const text = ($('voice-text')?.value || '').trim();
    if (!text) { voiceStatus(t('needText')); return; }
    const engine = $('voice-engine').value;
    if (engine === 'rvc' && !$('voice-rvc').value) { voiceStatus(t('needRvc')); return; }
    $('voice-speak').disabled = true;
    voiceStatus(t('voiceWorking'));
    try {
      const clip = await request('/api/voice/speak', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text, language: $('voice-language').value, engine, voice: $('voice-narrator').value,
          rvc_voice: $('voice-rvc').value, rate: Number($('voice-rate').value || 1),
          pitch: Number($('voice-pitch').value || 0), name: text.slice(0, 48),
        }),
      });
      await renderVoiceLibrary();
      await useClip(clip);
      voiceStatus(t('clipSaved'));
    } catch (e) { voiceStatus(e.message); }
    finally { $('voice-speak').disabled = false; }
  };
  if ($('voice-change-file')) $('voice-change-file').onchange = () => {
    const file = $('voice-change-file').files[0];
    $('voice-change-name').textContent = file?.name || t('changeHint');
  };
  if ($('voice-change')) $('voice-change').onclick = async () => {
    const file = $('voice-change-file').files[0];
    if (!file) { voiceStatus(t('needMediaFile')); return; }
    if (!$('voice-rvc').value) { voiceStatus(t('needRvc')); return; }
    $('voice-change').disabled = true;
    voiceStatus(t('voiceWorking'));
    try {
      const body = new FormData();
      body.append('file', file);
      body.append('rvc_voice', $('voice-rvc').value);
      body.append('pitch', String(Number($('voice-pitch').value || 0)));
      body.append('name', file.name);
      const clip = await request('/api/voice/convert', { method: 'POST', body });
      await renderVoiceLibrary();
      await useClip(clip);
      voiceStatus(t('clipSaved'));
    } catch (e) { voiceStatus(e.message); }
    finally { $('voice-change').disabled = false; }
  };
  if ($('voice-preset-save')) $('voice-preset-save').onclick = async () => {
    try {
      await request('/api/voice/presets', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: $('voice-preset-name').value, language: $('voice-language').value,
          engine: $('voice-engine').value, voice: $('voice-narrator').value,
          rvc_voice: $('voice-rvc').value, pitch: Number($('voice-pitch').value || 0),
          rate: Number($('voice-rate').value || 1),
        }),
      });
      await renderVoiceLibrary();
      voiceStatus(t('presetSaved'));
    } catch (e) { voiceStatus(e.message); }
  };
  setVoiceMode('record');
  applyLanguage();
  document.addEventListener('h3-lang', () => { applyLanguage(); renderVoiceLibrary().catch(() => {}); });
  refreshLoras();
  renderTakes();
  loadVoiceHub();
  activeJob=sessionStorage.getItem('h3-audio-sync-active');
  if(activeJob) {setBusy(true);pollJob();}
})();
