/* Product guidance: keep descriptions aligned with the Scene/Director UI. */
(() => {
  const sections = [
    ['continuum', 'Continuum • Deneysel kesintisiz üretim', 'Continuum • Experimental continuous generation',
      'Sahne’de Continuum anahtarını ON yap. OFF normal tek klip üretimidir. Tek prompt seçeneğinde ana prompt, seçtiğin bölüm sayısı kadar kullanılır: 3 bölüm × 5 saniye = tek 15 saniyelik video. Bölüm bölüm seçeneğinde her karta ayrı prompt yaz; her kart bir bölüm üretir, bölüm sayısı kartlardan belirlenir. Örneğin kırmızı savaşçı girişi, mavi savaşçı girişi ve dövüş için üç kart toplam 15 saniye üretir; her prompt üç kez tekrarlanmaz. Bölümler sırayla işlenir ve önceki bölümün üretim kayıtları sonraki bölümde kullanılır; bütün süre tek seferde hesaplanmaz. Continuum anahtarı yeni video veya devam seçimini değiştirmez: Yeni video yeni bir seri başlatır, Videoyu devam ettir önceki seriye yeni bölümleri ekler. İlk klibi başlangıç görselinle üret. Devam modunda kaynak olarak bu Continuum kaydını seç; sistem aynı run kaydını, seed ve üretim ayarlarını kullanır. Eski standart MP4 bir Continuum kaydı değildir. Continuum’da Spectrum kullanılmaz: eski bölümlerin güvenilir şekilde tekrar kullanılması önceliklidir. Spectrum ile kaydedilmiş eski Continuum serilerine devam etmek yerine yeni seri başlat. Tutarlılık ayarlarında ortak karakter ve ortam metni yazabilirsin; her yeni bölümün başına eklenir. Dengeli geçiş 22, Güçlü geçiş 39 önceki kareyi kullanır; Güçlü deneysel olup daha fazla bellek kullanabilir ve tutarlılık garantisi değildir. Devamda ortak metin ve geçiş ayarı kaynak kayıttan korunur. Bölümler 4–15 saniye, toplam en fazla 16 bölümdür. Yeni galeri videosu tamamlanmış diziyi içerir; önceki kayıt korunur. Direktör’de Continuum anahtarını aç; bölümler tek take olarak üretilir. Karakter ve mekân kartlarındaki görseller, yalnız ilgili sahnenin bölümüne bağlanır; take başına en fazla 9 farklı görsel kullanılır. Görsel varsa Ref2VA modeli seçilir. Sahneye özel ilk kare için Continuum’u kapatıp ayrı sahne üretimini seç. Yeni serilerde görsel referanslar Max Identity ile işlenir; devamda kaynak serinin referans ayarı korunur. Önce 480p’de birkaç bölümü kontrol et; uzun ve yüksek çözünürlüklü üretim bellek sınırına takılabilir.',
      'In Scene, turn the Continuum switch ON. OFF uses ordinary single-clip generation. Single prompt repeats the main prompt for the selected number of sections: 3 sections × 5 seconds produces one 15-second video. Per section uses a separate prompt in each card; each card generates one section and determines the section count. For example, red warrior entrance, blue warrior entrance and combat need three cards for 15 seconds, without repeating each prompt three times. Sections are processed sequentially, using saved generation data from the preceding section; the entire duration is not computed at once. The switch does not change New video or Continue mode: New video starts a new series, while Continue appends new sections to the selected series. Render the first clip using your starting image. In Continue mode, select that Continuum record; its run, seed and generation settings are reused. An existing standard MP4 is not a Continuum record. Spectrum is bypassed in Continuum to keep safe reuse of saved sections. Start a new run instead of continuing a legacy Spectrum-enabled Continuum series. Continuity settings offer shared character/setting text, prepended to each new section. Balanced retains 22 prior frames; Strong retains 39 and is experimental, may require more memory and does not guarantee consistency. Continuing preserves the source context and preset. Chunks are 4–15 seconds, with up to 16 chunks total. The new Gallery video contains the completed sequence; the earlier record is preserved. In Director, turn Continuum on to generate sections as one take. Character and location card images are assigned only to their relevant sections, with up to 9 unique images per take. Visual references select Ref2VA. Turn Continuum off for explicit per-scene first-frame guides. New runs process references with Max Identity; continuations retain their source reference setting. Test several chunks at 480p first; long high-resolution runs may exceed memory limits.'],
    ['start', 'Nereden başlamalı?', 'Where should I start?',
      'Sahne, tek bir klibi hazırlamak ve test etmek içindir. Direktör, karakterleri ve mekânları saklamak, bir hikâyeyi bölümlere ve sahnelere ayırmak, üretimi sıraya almak ve klipleri birleştirmek içindir. Önce tek klipte görünümü ve konuşmayı doğrula; uzun bir kuyruğu bundan sonra başlat.',
      'Scene prepares and tests one clip. Director stores characters and locations, organizes a story into chapters and scenes, queues production and merges clips. Validate the appearance and speech in one clip before starting a long queue.'],
    ['scene', 'Sahne • Yeni video ve devam videosu', 'Scene • New video and continuation',
      'Yeni video bağımsız bir çekim oluşturur. Aynı referansla birkaç Yeni video üretmek, onları birbirinin devamı yapmaz. Devam videosunda kaynak klibi açıkça seç: üretim onun son karesinden başlar. Tek konuşmanın parçaları için ilk klip Yeni video, sonraki klipler sırayla bir öncekinin Devam videosu olmalıdır. Kamera açısını veya mekânı değiştireceksen Yeni video seç. Devam bağlantısı tutarlılığı hedefler; kusursuz hareket veya aynı ses garantisi değildir.',
      'New video creates an independent shot. Several new videos using the same reference are not continuations. For Continue, explicitly select the source clip: generation starts from its final frame. For one presentation, make the first clip new and each later clip a continuation of the previous one. Choose New video for a camera or location change. Continuation aims for consistency; it does not guarantee seamless motion or an identical voice.'],
    ['references', 'Sahne • Başlangıç karesi ve referanslar', 'Scene • Starting frame and references',
      'Başlangıç karesi yeni çekimin nereden başlayacağını tarif eder. Görsel referans karakterin, kıyafetin veya ortamın görünümünü yönlendirir; her pikselin aynısını üretme garantisi vermez. Yüz referansı kimliği hedefler. Motion Transfer için hareket videosu ve gerekiyorsa hedef görünüm görseli kullanılır. Dosya seçmek üretimi başlatmaz; yükleme ve önizlemeyi kontrol edip Üret’e bas. Devam modunda başlangıç, seçtiğin kaynak videonun son karesidir. Aynı referansı kullanmak ile gerçek devam zinciri kurmak farklı işlemlerdir.',
      'A starting frame specifies where a new shot begins. Visual references guide the character, clothing or setting; they do not guarantee pixel-perfect reproduction. Face reference targets identity. Motion Transfer uses a motion video and, when needed, an image for the target appearance. Selecting a file does not start generation: check upload and preview, then Generate. In Continue, the starting point is the selected source video’s final frame. Reusing a reference and creating a continuation chain are different operations.'],
    ['prompt', 'Sahne • İyi bir prompt nasıl hazırlanır?', 'Scene • How to prepare a prompt',
      'Sırayla karakteri, ortamı, tek temel aksiyonu, kadrajı, kamera hareketini ve sesi anlat. Sabit sunucu için göz hizasında orta plan, kilitli tripod, kamera hareketi yok, az baş/el hareketi yaz. Konuşulacak cümleyi tırnak içinde ver; dili, ses tonunu ve müzik isteyip istemediğini belirt. Örnek: “The presenter looks into the camera. Locked tripod, no zoom or cuts. He says in English: \'Today we explore a remarkable true story.\' No music or captions.” Beş saniyelik klibe birkaç olay veya uzun bir paragraf sıkıştırma. 12–15 kelime yalnızca başlangıç tahminidir; konuşma hızıyla test et.',
      'Describe the character, setting, one main action, framing, camera motion and audio in that order. For a fixed presenter, request an eye-level medium shot, locked tripod, no camera movement and minimal head/hand motion. Quote the spoken sentence and specify language, vocal tone and whether music is wanted. Example: “The presenter looks into the camera. Locked tripod, no zoom or cuts. He says in English: \'Today we explore a remarkable true story.\' No music or captions.” Avoid several events or a long paragraph in five seconds. Twelve to fifteen words is only an initial estimate; test the speaking speed.'],
    ['settings', 'Sahne • Süre, çözünürlük ve üretim ayarları', 'Scene • Duration, resolution and generation settings',
      'Oran kadrajı belirler: yatay içerikte 16:9, dikey içerikte 9:16 seç. Süre klibin hedef uzunluğudur; modelin kare aralığı yüzünden çıktı biraz daha uzun olabilir. Çözünürlük ve süre yükseldikçe bellek ihtiyacı artar. İlk denemeyi 480p/5 saniyede yap; başarılı sonucu daha yüksek çözünürlükte dene. Adım sayısı hesaplama miktarıdır, daha fazlası her zaman daha iyi değildir. Seed rastgele başlangıcı belirler; aynı seed farklı prompt/ayarlarla aynı sonuç anlamına gelmez. Sampler ve scheduler üretim yöntemini değiştirir; karşılaştırma yapmıyorsan varsayılanları koru.',
      'Aspect ratio controls framing: use 16:9 for landscape and 9:16 for portrait. Duration is the requested clip length; the model’s frame grid may make the output slightly longer. Higher resolution and longer duration increase memory requirements. Start at 480p/five seconds, then try higher resolution after a successful result. Steps control computation; more is not always better. Seed controls the random starting point; identical seeds with different prompts/settings do not imply identical results. Sampler and scheduler change the generation method; keep defaults unless making a controlled comparison.'],
    ['engine', 'Sahne • Video motoru, Spectrum ve LoRA', 'Scene • Video engine, Spectrum and LoRA',
      'MiniMax H3 ve Singularity seçimi kullanılan model ailesini değiştirir; isteğe bağlı modeller kurulu olmalıdır. Bir zincirin ortasında motor değiştirmek görünümü etkileyebilir. Spectrum deneysel hızlandırmadır; LoRA değildir ve sonuç davranışını değiştirebilir. Önce açık/kapalı küçük deneme yap. LoRA karakter, stil veya hareket gibi ek yönlendirme sağlar; zorunlu değildir. Uyumlu ve indirilmiş LoRA seç, birden çok LoRA’nın birlikte sonucu değiştirebileceğini unutma. İyi bir temel video için gereksiz LoRA ekleme.',
      'MiniMax H3 and Singularity select different model families; optional models must be installed. Changing engines during a chain can change appearance. Spectrum is experimental acceleration, not a LoRA, and can change output behavior. Test it on/off with a short clip. LoRAs add guidance such as character, style or motion and are optional. Select compatible downloaded LoRAs; combinations can alter the result. Avoid unnecessary adapters when establishing a good baseline.'],
    ['audio', 'Sahne • Ses ve konuşmanın devamı', 'Scene • Audio and speech continuity',
      'Ses seç, gerekirse başlangıç/bitiş aralığını belirt, Sesi hazırla’ya bas ve önizle. “Üretilen sese referans ver” modeli yönlendirir; kelimeleri, ses kimliğini veya dudak senkronunu garanti etmez. “Kaydımı videoya ekle” üretilen sesi kaydınla değiştirir; uzun ses kesilir, kısa sesin sonrası sessiz kalır ve otomatik dudak senkronu oluşmaz. Bu kart Sahne’deki tek klip üretimine aittir. Devam modundaki önceki ses atmosferi seçeneği, desteklenen akışta önceki klibin sesini referans alır; aynı sesi birebir kopyalamaz. Konuşma cümlesini yine promptta açıkça yaz.',
      'Select audio, set optional start/end times, Prepare audio and preview it. “Guide generated audio” conditions the model; exact words, voice identity and lip sync are not guaranteed. “Add my recording” replaces generated audio; longer recordings are cut, shorter recordings leave silence and no automatic lip sync is created. This card belongs to Scene’s single-clip generation. The previous-audio atmosphere option in Continue uses the source clip’s sound as a reference in supported workflows; it does not clone the voice exactly. Still write the required sentence explicitly in the prompt.'],
    ['director', 'Direktör • Proje, kütüphane ve varlık kartları', 'Director • Project, library and asset cards',
      'Projene bir başlık ve hikâye ver. Karakter, mekân, yaratık ve araç kartları tekrar kullanacağın varlıkları tutar. İsimleri sahne metninde ve kartlarda aynı yaz; benzer veya farklı isimler eşleşmeyi bozabilir. Kartta açıklamayı ve referans görseli hazırla. Kütüphaneye kaydet, varlığı başka projelerde tekrar kullanmak içindir; proje kaydıyla aynı işlem değildir. Bir karta görsel seçmek veya sahneye varlık bağlamak tek başına video üretmez.',
      'Give the project a title and story. Character, location, creature and vehicle cards store reusable assets. Use the same names in cards and scene descriptions; different or ambiguous names can break matching. Prepare descriptions and reference images in each card. Save to library makes assets reusable in other projects; it is distinct from saving the current project. Selecting a card image or binding an asset to a scene does not itself generate video.'],
    ['chapters', 'Direktör • Bölümler ve sahne sırası', 'Director • Chapters and scene order',
      'Bölüm birden çok sahneyi düzenleyen gruptur. Sahne bir klibin aksiyonunu, süresini ve üretim türünü tanımlar. Önce hikâyeyi kısa çekimlere böl, sonra sahneleri doğru bölümlere ve sıraya yerleştir. Her sahnenin Yeni video mu Devam mı olduğunu ayrı kontrol et. Tüm sahneler Yeni video ise aynı karakter kullanılsa bile bağımsız çekimler oluşur. Konuşma zincirinde ilk sahne Yeni video, sonraki sahneler Devam olmalı; önce iki sahnenin geçişini doğrula.',
      'A chapter groups scenes. A scene describes one clip’s action, duration and generation type. Split the story into short shots, then arrange them in the correct chapters and order. Check New video versus Continue for every scene. If all scenes are New video, they remain independent shots even with the same character. For a speaking chain, the first scene should be new and subsequent scenes should continue; validate the transition between two scenes first.'],
    ['editor', 'Direktör • Sahne editöründeki parçalar', 'Director • Parts of the scene editor',
      'Başlık sahneyi bulmanı sağlar; video türü bağımsız çekim/devam ayrımını yapar; süre hedef klip uzunluğudur. Karakter çağırmaları kullanılacak kişileri, Mekân/durum ortamı, Prompt görsel aksiyonu anlatır. Açılır Referanslar ve süreklilik bölümü varlıkların çekimdeki görevini tanımlar. Kamera ve kurgu bölümünde kadraj, açı, hareket, hedef, mesafe ve hız bulunur. Çekim içi akış ve ses bölümünde zamanlı aksiyon, diyalog, ortam sesi ve müzik vardır. Stil ve diğer ayrıntılarda görünüm, sabit ayrıntılar ve diyalog dili belirlenir. Ek alanlar isteğe bağlıdır; aynı talimatı çelişkili biçimde birkaç alana yazma. Prompt önizlemesi birleştirilmiş talimatı gösterir.',
      'Title identifies the scene; video type selects a new shot or continuation; duration is the requested clip length. Character calls name the people, Location/situation describes the setting, and Prompt describes visual action. Expand References and continuity to describe asset roles. Camera and editing covers framing, angle, movement, target, distance and speed. Action and audio covers timed beats, dialogue, ambient sound and music. Style and other details controls appearance, fixed details and dialogue language. Extra fields are optional: avoid contradictory instructions across fields. Prompt preview shows the compiled instructions.'],
    ['planning', 'Direktör • AI Yönetmen ve JSON', 'Director • AI Director and JSON',
      'AI Yönetmen’e hikâyeyi, toplam süreyi, klip süresini, dili ve istediğin görsel yaklaşımı ver. Ortaya çıkan plan taslaktır: isimleri, diyalog uzunluğunu, kamera değişimlerini ve Yeni/Devam türlerini kontrol et. Planı içe aktarmak üretim başlatmak değildir. JSON içe aktarımı mevcut alanlara karakter, mekân ve sahne verisi taşır; önizlemeden sonra uygula. AI Yönetmen için model/API yapılandırmasının hazır olması gerekir. Müzik akışında şarkı, sözler ve zamanlamalarla plan hazırlanır; otomatik söz zamanlarını elle doğrula. Müzikli finalin şarkıyı eklemesi dudak senkronu garantisi vermez.',
      'Give AI Director the story, total duration, clip duration, language and visual approach. Its plan is a draft: review names, dialogue length, camera changes and New/Continue types. Importing a plan does not start generation. JSON import brings character, location and scene data into the project; preview before applying. AI Director requires its model/API configuration to be ready. The music workflow plans from a song, lyrics and timings; manually check automatic lyric timings. Adding the song to the final video does not guarantee lip sync.'],
    ['saving', 'Direktör • Otomatik kayıt ve Kaydet', 'Director • Autosave and Save',
      'Ana proje alanlarında değişiklikler alanı terk ettiğinde veya ilgili ayarı değiştirdiğinde otomatik kaydedilir; her tuş vuruşunun anında kaydedildiğini varsayma. Kaydediliyor/Kaydedildi/Kaydedilemedi göstergesini kontrol et. Sahne editöründeki değişiklikler Kaydet’e basınca projeye uygulanır; pencereyi İptal ile kapatmak değişikliği uygulamaz. Ana Kaydet düğmesiyle kaydı tekrar tetikleyebilirsin. Kaydedilemedi görünürse sayfayı kapatmadan bağlantıyı kontrol et ve yeniden Kaydet’e bas.',
      'Main project fields save when you leave the field or change the relevant setting; do not assume every keystroke is saved instantly. Check Saving/Saved/Could not save. Changes inside the scene editor are applied to the project when you press Save; Cancel does not apply them. The main Save button triggers saving again. If saving fails, check the connection and retry Save before closing the page.'],
    ['production', 'Direktör • Üretim, kuyruk ve birleştirme', 'Director • Production, queue and merging',
      'Önce bir sahneyi üretip yüzü, kadrajı ve konuşmayı izle. Devam kullanıyorsan ikinci sahneyi de üretip geçişi değerlendir. Sonra bölüm Üret veya Tümünü üret ile istediğin kapsamı sıraya al; sahne sırasını ve üretim türlerini önceden kontrol et. Kuyruk işleri sırayla çalıştırır. Kaynak klibi başarısız olan devam sahnesi doğru devam edemez; önce kaynağı düzelt. Klipleri birleştir tamamlanan çekimleri sırayla tek dosyada toplar; farklı yüzü, kamera sıçramasını veya sesi düzeltmez. Galeri’den klipleri izle/indir. Bilgisayar kapanırsa aktif üretim durur; kuyruğun kaydı tamamlanmış render anlamına gelmez.',
      'Generate one scene and inspect identity, framing and speech. For continuations, generate the second scene and evaluate the transition too. Then use chapter Generate or Produce all for the desired scope; check order and scene types first. The queue runs jobs sequentially. A continuation cannot correctly proceed from a failed source; fix the source first. Merge clips assembles completed shots in order into one file; it does not repair changing faces, camera jumps or voices. Preview/download clips in Gallery. Shutting down stops active generation; a saved queue does not mean a completed render.'],
    ['troubleshooting', 'Sorun giderme ve son kontrol listesi', 'Troubleshooting and final checklist',
      'CUDA OOM/VRAM hatasında süreyi veya çözünürlüğü düşür ve GPU kullanan diğer üretimleri kapat. Adımları azaltmak bellek sorununu her zaman çözmez. Yüz/ortam değişiyorsa referansı, Yeni/Devam türünü ve gerçek kaynak bağlantısını kontrol et. Kamera hareket ediyorsa prompttaki hareket ve kadraj talimatlarını sadeleştir. Konuşma sığmıyorsa cümleyi kısalt veya süreyi artır. Kuyruğu başlatmadan önce: doğru motor, süre, çözünürlük, referans, her sahnenin türü, konuşma dili, kaynak klip ve kaydetme durumu. Uzun üretimlerde bilgisayarı açık ve uyku dışında tut. Otomatik çözünürlük düşüşü veya yeniden deneme her kuyrukta varsayılan bir özellik değildir.',
      'For CUDA OOM/VRAM errors, reduce duration or resolution and close other GPU generation workloads. Fewer steps do not always solve memory errors. If identity or setting changes, check references, New/Continue type and the actual source link. For unwanted camera motion, simplify movement and framing instructions. If speech does not fit, shorten it or increase duration. Before queuing, check engine, duration, resolution, references, each scene’s type, speech language, source clip and save status. Keep the computer running and awake for long production. Automatic resolution reduction or retry is not a default feature of every queue.']
  ];

  const fold = (s) => String(s || "")
    .toLocaleLowerCase("tr")
    .normalize("NFD")
    .replace(/\p{M}/gu, "");

  window.h3StudioGuideSections = sections;

  window.h3StudioGuideHTML = (turkish) => {
    const title = turkish ? "H3 Studio • Sahne ve Direktör rehberi" : "H3 Studio • Scene and Director guide";
    const searchPh = turkish ? "Konu ara… (ör. Continuum, ses, LoRA)" : "Search topics… (e.g. Continuum, audio, LoRA)";
    const close = turkish ? "Kapat" : "Close";
    const navLabel = turkish ? "Rehber bölümleri" : "Guide sections";
    const empty = turkish ? "Eşleşen konu yok" : "No matching topics";
    return `<header class="studio-guide-header">
        <div class="studio-guide-heading">
          <h2>${title}</h2>
          <label class="studio-guide-search">
            <span class="visually-hidden">${turkish ? "Ara" : "Search"}</span>
            <input type="search" id="studio-guide-search" placeholder="${searchPh}" autocomplete="off" enterkeyhint="search" />
          </label>
          <p class="muted studio-guide-search-status" id="studio-guide-search-status" hidden></p>
          <div class="studio-guide-search-hits" id="studio-guide-search-hits" hidden role="listbox" aria-label="${turkish ? "Arama sonuçları" : "Search results"}"></div>
        </div>
        <button type="button" class="btn-secondary" data-guide-close>${close}</button>
      </header>
      <nav class="studio-guide-nav" aria-label="${navLabel}">${sections.map((s) =>
        `<a href="#guide-${s[0]}" data-guide-jump="${s[0]}">${s[turkish ? 1 : 2]}</a>`
      ).join("")}</nav>
      <p class="muted studio-guide-empty" id="studio-guide-empty" hidden>${empty}</p>
      ${sections.map((s) =>
        `<section id="guide-${s[0]}" class="studio-guide-section" data-guide-id="${s[0]}" data-guide-title="${fold(s[1] + " " + s[2])}" data-guide-body="${fold(s[3] + " " + s[4])}"><h3>${s[turkish ? 1 : 2]}</h3><p>${s[turkish ? 3 : 4]}</p></section>`
      ).join("")}`;
  };

  /** Wire search + in-dialog anchors after the guide dialog is shown. */
  window.h3StudioGuideBind = (dialog, turkish) => {
    if (!dialog) return;
    const jump = (id) => {
      const target = dialog.querySelector(`#guide-${CSS.escape(id)}`);
      if (!target) return;
      dialog.querySelectorAll(".studio-guide-section.is-guide-target").forEach((el) =>
        el.classList.remove("is-guide-target")
      );
      target.classList.remove("is-guide-hidden");
      target.classList.add("is-guide-target");
      target.scrollIntoView({ behavior: "smooth", block: "start" });
      try {
        history.replaceState(null, "", `#guide-${id}`);
      } catch (_) {
        /* ignore */
      }
    };

    dialog.querySelectorAll("[data-guide-jump]").forEach((a) => {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        jump(a.getAttribute("data-guide-jump"));
      });
    });

    const input = dialog.querySelector("#studio-guide-search");
    const hits = dialog.querySelector("#studio-guide-search-hits");
    const status = dialog.querySelector("#studio-guide-search-status");
    const empty = dialog.querySelector("#studio-guide-empty");
    const nav = dialog.querySelector(".studio-guide-nav");

    const applyFilter = () => {
      const q = fold((input?.value || "").trim());
      const tokens = q.split(/\s+/).filter(Boolean);
      let matchCount = 0;
      const ranked = [];

      sections.forEach((s, index) => {
        const el = dialog.querySelector(`#guide-${s[0]}`);
        const navA = dialog.querySelector(`[data-guide-jump="${s[0]}"]`);
        const hay = fold(`${s[1]} ${s[2]} ${s[3]} ${s[4]}`);
        const ok = !tokens.length || tokens.every((t) => hay.includes(t));
        if (el) el.classList.toggle("is-guide-hidden", !ok);
        if (navA) navA.classList.toggle("is-guide-hidden", !ok);
        if (ok) {
          matchCount += 1;
          if (tokens.length) {
            const titleHit = tokens.every((t) => fold(`${s[1]} ${s[2]}`).includes(t));
            ranked.push({ id: s[0], title: s[turkish ? 1 : 2], score: titleHit ? 2 : 1, index });
          }
        }
      });

      if (empty) empty.hidden = matchCount > 0;
      if (nav) nav.classList.toggle("is-guide-filtered", !!tokens.length);

      if (hits) {
        hits.replaceChildren();
        if (!tokens.length) {
          hits.hidden = true;
        } else {
          ranked.sort((a, b) => b.score - a.score || a.index - b.index);
          ranked.slice(0, 8).forEach((row, i) => {
            const btn = document.createElement("button");
            btn.type = "button";
            btn.className = "studio-guide-hit";
            btn.setAttribute("role", "option");
            btn.textContent = row.title;
            btn.addEventListener("click", () => {
              jump(row.id);
              if (input) input.focus();
            });
            if (i === 0) btn.dataset.first = "1";
            hits.appendChild(btn);
          });
          hits.hidden = ranked.length === 0;
        }
      }

      if (status) {
        if (!tokens.length) {
          status.hidden = true;
          status.textContent = "";
        } else {
          status.hidden = false;
          status.textContent = turkish
            ? `${matchCount} konu`
            : `${matchCount} topic${matchCount === 1 ? "" : "s"}`;
        }
      }

      // Live typing: jump to the best title match when unique enough
      if (tokens.length && ranked.length === 1) jump(ranked[0].id);
    };

    input?.addEventListener("input", applyFilter);
    input?.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        const first = hits?.querySelector(".studio-guide-hit");
        if (first) first.click();
      } else if (e.key === "Escape" && input.value) {
        e.stopPropagation();
        input.value = "";
        applyFilter();
      }
    });

    // Open with hash anchor if present
    const hash = (location.hash || "").replace(/^#guide-/, "");
    if (hash && dialog.querySelector(`#guide-${CSS.escape(hash)}`)) {
      requestAnimationFrame(() => jump(hash));
    }

    applyFilter();
    setTimeout(() => input?.focus(), 30);
  };
})();
