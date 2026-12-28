# H3 Studio — AI beceri merkezi

Derleme tarihi: 23 Kasım 2026. AI'ların H3 Studio'yu kullanması için başlangıç noktası:

**[H3 Studio Production / SKILL.md](h3-studio-production/SKILL.md)**

Bu paket yerel üretim, referans hazırlama, Direktör, Motion, Continuum, kalite karşılaştırması ve hata inceleme akışlarını bir araya getirir. İlgili diğer sohbetlerden alınan kararlar ve fikirler kaynaklarıyla ayrılmıştır.

## Ne için hangi dosya?

- **Filmde her saniye zorunlu.** [Saniye dökümü ve teslim kontrolü](h3-studio-production/references/shot-coverage.md) tek planlar ve üretim promptları dahil tüm filmi kapsar.
- [Film yönetimi ve H3 örneği](h3-studio-production/references/film-direction.md) beş Higgsfield metninden oyunculuk, aksiyon, gerilim ve tek çekim tekniklerini uyarlar.
- **Reklam, ürün demosu veya sinematik tempo:** [Ad direction](h3-studio-production/references/ad-direction.md). İlk iki saniyede görünür değişim, tek bağlı kullanım, tutulan sonuç.
- **Film/storyboard/çekim listesi hazırlamadan önce:** [Sinematografi rehberi](h3-studio-production/references/cinematography.md). Önce karar sırası ve son kontrol listesini, sonra gereken tekniği oku. Kadraj, lens, hareket, aks, coverage, ışık, ses ve kurgu kararlarını birlikte ele alır.
- **Açı, birden fazla kurulum veya çekim listesi:** [Plan coverage kuralı](h3-studio-production/references/shot-coverage.md). Aynı beş satır normal promptta ve Continuum bölümünde geçerlidir.

- [Bölümler ve doğru kullanım](h3-studio-production/references/workspaces.md): Sahne/Direktör, H3 Image karakter referansları, FaceSwap/Character Swap ayrımı, müzik ve Sprites.
- [Yerel tercihler ve sık hatalar](h3-studio-production/references/local-profile.md): gerçek uygulama yolu, Taslak/kalite, beş saniyelik bölümler, kuyruk ve film koruma.
- [Prompt yazımı](h3-studio-production/references/prompt-design.md): giriş türleri, kamera, diyalog ve ses alanları.
- [Süreklilik](h3-studio-production/references/continuity.md): karakter, kıyafet, mekân ve devam zinciri.
- [El işi süreç videoları](h3-studio-production/references/craft-process.md): tezgâh, atölye ve elde yapım. Yönetmen, Sahne veya Cinema ile bu türü yazmadan önce oku.
- [Üretim reçeteleri](h3-studio-production/references/recipes.md): bushcraft, mekanik dönüşüm, drama ve eğitim videoları. El işi kuralı yukarıdaki dosyadadır.
- [Fikirler ve durumları](h3-studio-production/references/ideas.md): öncelikler, yerel yönetmen/Rewrite, müzik stem kullanımı, oyun, topluluk kütüphanesi ve sınırlı/terk edilmiş denemeler.
- [Kaynaklar](h3-studio-production/references/sources.md): hangi sohbetler ve dosyalar incelendi, incelemenin sınırları.
- [Çalıştırma](h3-studio-production/references/runtime.md) ve [karşılaştırma](h3-studio-production/references/evaluation.md): gerçek API'yi keşfetme, işi kaydetme ve çıktıyı doğrulama.

## Mevcut becerilerle ilişkisi

**Üretimi yürütme:** Yukarıdaki `h3-studio-production` paketi. Çalışan uygulamayı ve gerçek ayarları kontrol eder.

**Senaryo / içe aktarılacak JSON:** [h3-studio-authoring](h3-studio-authoring/SKILL.md). Kamera ve sahne diliyle birlikte [standart](../schemas/h3-cinema-v1.example.json) veya [seamless](../schemas/h3-cinema-seamless-v1.example.json) şema kullanılır. Şablonun `_instructions.production_skills` bloğu saniye kuralı, beş plan maddesi ve film yönetimi özetini JSON içinde taşır; aktarımda AI’ın yalnızca o dosyaya bakması yeterlidir (`beats` = yerel saniye satırları).

**Modelin prompt biçimi:** [H3 Prompt Writing](../prompts/h3_skill/SKILL.md). Base ve Ref2VA rehberleri birbirinin yerine geçirilmez.

**Tür ve görsel dil:** [mevcut katalog](catalog.json) ve `vendor/` altındaki bilimkurgu, reklam, başlık, mikro ifade, müzik videosu, çizim/canlı ve 3D kısa film paketleri. Bunlar haricî servisleri çalıştırma izni vermez; mevcut çalışma biçimleri korunmuştur.

## Başka AI'a verilecek kısa talimat

> Önce `studio/skills/h3-studio-production/SKILL.md` dosyasını oku; yalnızca görevle ilgili referansları aç. Birden fazla kamera kurulumu, çekim listesi veya sinematik açı dizisinde `studio/skills/h3-studio-production/references/shot-coverage.md` dosyasını da oku. Mevcut planları uygulanmış özellik sayma. Üretim için çalışan Studio'yu ve API şemasını doğrula; aktif filmi ve kuyruğu koru. İstenen hazır ayarı LoRA dahil uygula ve gerçekten kullanılan ayarları iş kaydından kontrol et.

Paket dosya okuyabilen AI'lar için taşınabilirdir. Codex'te `h3-studio-production` kişisel beceri kopyası da güncellenmiştir; başka bir sistemde otomatik keşif o sistemin beceri kurulumuna bağlıdır. Bu derlemenin uzun metni uygulamanın iç LLM prompt'una kendiliğinden enjekte edilmez. İç Yönetmen ve Cinema planlayıcısı, reklam, ürün demosu, kısa film ve el yapımı için gereken kısa kuralları `studio/prompts/director_system.md` ve planlayıcı sistem metninden okur. Skill dosyası yolu, dosya açamayan iç modele kural taşımaz.
