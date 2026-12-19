# Sinematografi başvuru rehberi — film hazırlayan AI ve insanlar için

Sürüm: 1 · 29 Kasım 2026. Bu dosya çekim kararları içindir; H3 üretim yetenekleri veya render ayarları için garanti değildir. Terimler aramayı kolaylaştırmak için Türkçe / İngilizce birlikte kullanılır. Örnekler özgün çalışma önerileridir, kaynaklardan alıntı değildir.

## İçindekiler / arama

1. Karar sırası ve çekim sözleşmesi
2. Plan ölçekleri, kamera yüksekliği ve bakış açısı
3. Kadraj, kompozisyon ve oyuncu yerleşimi
4. Lens, perspektif, netlik ve hareket görünümü
5. Kamera hareketleri
6. Aks, ekran yönü, coverage ve süreklilik
7. Işık, renk, sanat yönetimi ve ses
8. Kurgu, ritim ve geçişler
9. Türlere göre çekim reçeteleri
10. AI/H3 uygulaması, örnek plan ve kontrol listesi
11. Kaynaklar

## 1. Önce anlatım kararı

Film, storyboard, sahne veya Cinema JSON hazırlarken bu bölüm ile son kontrol listesini oku; sonra yalnız gereken teknik bölümüne git. Her sahneye tüm teknikleri doldurma. Kullanıcının özellikle istediği kadraj veya anlatım dili genel önerilerden önceliklidir.

Karar sırası:

1. Seyirci bu anda neyi öğrenecek, kimden yana hissedecek, hangi bilgiyi henüz görmeyecek?
2. Karakterin gözlenebilir amacı, engeli ve sahnenin değişen durumu nedir?
3. Mekân planı, karakterlerin başlangıç konumları, hareket yolu ve etkileşim aksı nedir?
4. Gerekli bilgiye uygun ölçek ve bakış açısı seç. Sonra kamera mesafesi/lens hissi ve hareketi belirle.
5. Eylem → karşılık → sonuç için yeterli coverage planla. Her kesmenin bilgi, duygu, zaman veya mekân gerekçesi olsun.
6. Başlangıç/son durum, devamlılık ve sonraki plana bağlantıyı kaydet; üretim biçimini bundan sonra seç.

Her shot için kısa sözleşme:

```text
Amaç / seyircinin öğrendiği:
Ölçek ve bakış: MS, göz hizası, A'nın sol üç çeyreğinden.
Coğrafya: A solda sağa bakar; B sağda sola bakar. Kapı arka sağda.
Eylem: başlangıç durumu → tek ana hareket → gözlenebilir son durum.
Kamera: başlangıç kadrajı → tek baskın hareket → bitiş kadrajı.
Lens / netlik: görünüş tercihi; dikkat hangi yüz/nesnede?
Işık / renk / dekor:
Ses / tam diyalog / sessizlik:
Giriş ve çıkış bağlantısı: kesme veya aynı planın devamı; kesme nedeni.
Korunacaklar: yüz, kıyafet, el, nesne, konum, ışık, hasar/ıslaklık.
Süre ve uygulama: mevcut şemadaki alanlar; render ayarı ayrı.
```

Bu sözleşme düşünme/inceleme şablonudur; uygulamanın JSON şemasına yeni alan uydurma izni değildir.

## 2. Plan ölçeği / shot size

- **Aşırı genel / extreme wide (EWS):** coğrafya, ölçek, yalnızlık veya çevresel tehdit. Küçük yüz ifadelerini burada okutmaya çalışma.
- **Genel / wide-long shot (WS/LS):** beden ve mekân ilişkisi. Aksiyon, giriş/çıkış, mesafe ve temasın okunması için uygundur.
- **Boy / full shot:** baştan ayağa beden. Ayak hareketi, kostüm ve denge önemliyse ayaklara hareket payı bırak.
- **Diz üstü / medium-long, cowboy:** beden dili ile yüze dengeli erişim; silah/eldeki nesne kadrajda kalabilir.
- **Bel plan / medium shot (MS):** konuşma, el hareketi ve ilişki. Gereksiz her repliği yakın plana taşıma.
- **Göğüs plan / medium close-up (MCU):** yüz tepkisi ve bir miktar beden dili.
- **Yakın / close-up (CU):** karar, duygusal kırılma veya kritik nesne. Seyirciyi kime yaklaştırdığına karar ver.
- **Ayrıntı / extreme close-up (ECU):** göz, düğme, tetik, çatlak. Bağlamı önce veya hemen sonra kur.
- **Insert:** ana eylemin içindeki önemli ayrıntı; ölçek adı değil, kurgu işlevidir.
- **Cutaway:** ana eylem dışındaki ilgili görüntü; zaman atlamak veya tepki göstermek için kullanılabilir.
- **Single / two-shot / group:** bir, iki veya daha çok kişinin kadraj ilişkisi. İki kişilik planda güç farkını mesafe ve derinlikle de anlat.

Bakış ve kamera yüksekliği:

- **Eye-level:** göz hizası; gözlem veya eşit ilişki için başlangıç seçeneği.
- **High angle / low angle:** yukarıdan/aşağıdan bakış. Kırılganlık veya güç hissi verebilir; anlamı sahne bağlamı belirler, evrensel duygu kodu değildir.
- **Top-down / overhead:** mekânın düzeni, koreografi, nesneler veya soyut desenler.
- **Worm's-eye / ground-level:** çok alçak bakış; beden ve çevreyi baskınlaştırır.
- **Dutch angle / canted frame:** ufuk eğik; dengesizliği gerekçeli kullan, varsayılan sinematik süs yapma.
- **OTS / omuz üstü:** öndeki omuz ve karşıdaki yüzle ilişki kurar. Omuzun sahibi, kameranın tarafı ve karşı kişinin bakışı açık yazılmalı.
- **POV / öznel:** karakterin gördüğü bakış. Önceki bakış planı ile baktığı şeyin yüksekliği/yönü eşleşsin.
- **Reaction / tepki:** söylenenin etkisini dinleyende gösterir. Konuşan kişinin yüzünü sürekli göstermek zorunlu değildir.
- **Profile / three-quarter / frontal:** profil, üç çeyrek veya karşıdan bakış. Yüz okunabilirliği ile görsel gerilimi birlikte değerlendir.

## 3. Kadraj, kompozisyon, blocking

- **Üçler / rule of thirds:** dikkat noktalarını düzenleyen seçenek; her konuyu zorla üçte bire koyma.
- **Merkez ve simetri:** törensellik, düzen, yüzleşme veya sıkışmışlık. Karakter hareket edince simetri bilinçli bozulabilir.
- **Negative space / boş alan:** beklenen giriş, yalnızlık veya görünmeyen tehdide yer açar. Boş alanın nerede ve neden olduğu belirtilmeli.
- **Headroom:** baş üstü pay; ölçeğe göre ayarla. Yakın planda saç tepesi kesilebilir; göz/çene kesilmesi karar olmalı.
- **Look room / lead room:** bakış ve hareket yönünde alan. Ters boşluk gerilim için bilinçli tercih olabilir.
- **Leading lines:** yol, koridor, ışık veya mimari dikkat yönlendirir; konuya çıkan görsel yollar kur.
- **Foreground / midground / background:** ön-orta-arka katmanlarla derinlik. Ön plan nesnesi bilgi saklayabilir veya kamera hareketinde parallax yaratabilir.
- **Frame within frame:** kapı/pencere ile çerçeveleme; sıkışma veya gözlem hissi. Yüz üzerinde rastlantısal kesişmelerden kaçın.
- **Silhouette / separation:** konu arka plandan ton, renk, ışık veya netlikle ayrılır. Yüz okunması gerekiyorsa tam siluet isteme.
- **Derinlikte yerleşim / staging in depth:** yakın-uzak konumla ilişki kur; herkes aynı düzlemde dizilmek zorunda değil.
- **Blocking:** kim nerede duruyor, hangi eli kullanıyor, hangi yoldan kime yaklaşıyor? Oyuncu hareketi kadrajı ve aksı değiştirebilir; kamerayı sonradan rastgele ekleme.
- **Aspect ratio:** 16:9, geniş perde veya dikey kararını baştan ver. H3'te desteklenen oranı kullan; yazılı “2.39:1” ifadesi API oranını değiştirmez. Dikey uyarlamada iki kişilik yatay düzeni tekrar kur.

## 4. Lens, perspektif, netlik, hareket görünümü

**Perspektifi esas olarak kamera konumu/mesafesi belirler.** Aynı kamera konumunda odak uzaklığını değiştirmek görüş alanını ve görüntü ölçeğini değiştirir. Aynı konu boyunu korumak için kamera mesafesini de değiştirince perspektif değişir. “Tele lens kendi başına mekânı sıkıştırır” ifadesini bu bağlam olmadan kullanma.

- **Geniş açı hissi:** çevreyi vurgular, yakın ön planı belirginleştirir; çok yakında yüz oranları abartılabilir.
- **Normal açı hissi:** beden/mekân ilişkisi için ölçülü başlangıç.
- **Tele hissi:** uzaktan dar kadraj, seçici arka plan ve gözlem hissi. Dar görüş alanı mekânı tanıtmak için yetersiz olabilir.
- 24/35/50/85 mm gibi değerler sensör/format belirtilmezse kesin görüş açısı tanımlamaz. AI promptunda önce istenen görünümü tarif et; mm değerini yardımcı ipucu olarak kullan.
- **Shallow focus:** konu net, diğer katmanlar yumuşak. El-nesne temasının da net görülmesi gerekiyorsa aşırı sığ alan seçme.
- **Deep focus:** birden fazla derinlik katmanı okunur; mekân ve eşzamanlı eylemler için yararlı.
- **Rack focus / netlik aktarımı:** dikkat bir netlik düzleminden diğerine gider. Başlangıç ve bitiş nesnesini adlandır; kamera hareketiyle karıştırma.
- **Split diopter:** uzak iki düzlemin aynı anda keskin görünmesi için özel optik estetik; her katmanı rastgele keskinleştirme değildir.
- **Anamorphic görünüm:** yatay flare, oval bokeh veya kenar karakteri estetik tercihlerdir; geniş oran tek başına anamorfik optik kanıtı değildir.
- **Motion blur / shutter:** gerçek çekimde 24 fps ve 180° obtüratör yaklaşık 1/48 sn pozlamadır. Daha dar açı daha kısa pozlama ve daha keskin hareket verir. AI'da bu ifade doğrulanmış kamera ayarı değildir; görünüş talebidir.
- **Slow motion:** karakter hareketi, çevresel hareket ve sesin nasıl değişeceği planlanmalı. 48 fps çıktı veya interpolasyon tek başına gerçek yüksek hızlı çekim değildir.

## 5. Kamera hareketi / camera movement

Her hareketi başlangıç, yön, hız, takip edilen konu, açığa çıkan bilgi ve bitiş kadrajıyla tarif et. Kısa planda tek baskın hareket tercih et; birleşik hareket gerekiyorsa fiziksel yolunu açıkla.

- **Locked-off / sabit:** kamera yerinden oynamaz; hareketi oyuncu veya çevre sağlar. Gerilim, komedi ve ayrıntılı el işi için güçlü seçenek.
- **Pan:** kamera aynı noktadan sağa/sola döner. “Sağa pan” ile sağa fiziksel kaymayı ayır.
- **Tilt:** aynı noktadan yukarı/aşağı döner. Karakterin elinden yüzüne bilgi açabilir.
- **Push-in / dolly-in:** kamera konuya yaklaşır; dikkat veya duygusal baskı artabilir, perspektif değişir.
- **Pull-out / dolly-out:** uzaklaşarak bağlamı, yalnızlığı veya yeni bilgiyi açar.
- **Truck / lateral track:** kamera yana taşınır; katmanlar farklı hızda kayar. Kimi kaynaklarda tracking genel takip hareketi anlamındadır; fiziksel yönü ayrıca belirt.
- **Follow / lead:** karakteri arkadan takip veya önünden geri giderek izleme. Mesafe, hız ve ekran yönü sabitliği tanımlansın.
- **Arc / orbit:** özne çevresinde yay çizmek. 30–60° kısa yay ile tam 360° dönüş aynı zorlukta değildir; aks geçişini planla.
- **Pedestal / boom / crane / jib:** tüm kamera yükselir/alçalır veya bir yay üzerinde taşınır; tilt gibi sadece dönmez.
- **Zoom-in/out:** kamera yerinde, odak uzaklığı değişir; dolly ile eş anlamlı değildir.
- **Dolly zoom:** kamera mesafesi ve lens değişimi karşılıklı ayarlanır; konu boyu yaklaşık sabitken çevrenin perspektifi değişir. AI'da kontrollü test gerektirir.
- **Handheld:** bedensel küçük düzensizlikler; her yerde sert sallantı değildir. Belgesel gözlem veya kriz için miktarı belirt.
- **Gimbal / Steadicam benzeri:** dengeli akış, yürüyüş veya dolaşım; araç marka adı yerine hareket görünümünü tarif et.
- **Whip pan:** hızlı dönüş, yönlü blur ve duruş; kurgu geçişinde iki planın yön/hızını eşleştir.
- **Roll:** kamera optik ekseni çevresinde döner; pan/orbit değildir.
- **Drone / aerial:** fiziksel konum ve yükselti tarifidir. Yol üzeri takip, tepe çekim veya yükselen reveal gibi amacını belirt.
- **Reveal:** nesne arkasından, hareketle veya kadraj açılmasıyla bilgi görünür olur; sürpriz önceki kadrajda bulunmamalı.

## 6. Aks, coverage ve süreklilik

**180° aksı:** iki kişinin bakış/etkileşim çizgisinin bir tarafını seç. A solda sağa, B sağda sola bakıyorsa karşı açılarda bu ilişkiyi koru. Aks aşılacaksa kesintisiz görünür kamera hareketi, açık yeniden kurucu genel plan veya başka okunabilir yönlendirme kullan. Kural bilinçli bozulabilir; kazara bozulmasın.

- **Eyeline match:** bakış yönü, yüksekliği ve hedefi karşı planla uyumlu olsun. Oturanın karşısındaki ayakta kişiye bakışı düz karşıya değildir.
- **Screen direction:** soldan sağa giden nesne sonraki açıda sebepsiz ters yöne gitmesin. Pusula yönü ile ekran yönünü ayır.
- **30° yaklaşımı:** aynı öznenin ardışık benzer planları arasında belirgin açı veya ölçek farkı istemsiz sıçramayı azaltır. Her kesme için mekanik zorunluluk veya kesin başarı garantisi değildir.
- **Master:** mekânı ve ilişkiyi okunur tutan ana plan. **Coverage:** seçilmiş genel, iki kişilik, tekli, karşı açı, insert ve tepkiler. Her sahnede hepsi şart değil.
- **Shot/reverse-shot:** karşı açılarda ölçek, kamera yüksekliği ve bakış payı ilişkisinin bilinçli olması gerekir. Güç değişimi için asimetri kullanılabilir.
- **Match on action:** el kapıyı iterken kesildiğinde sonraki planda aynı el, kapı açıklığı, hareket evresi ve yön devam etmeli. Tek hareketi iki kez başlatma.
- **Continuity ledger:** yüz/saç, kostüm varyantı, nesne sahibi ve eli, beden duruşu, konum, bakış, ışık kaynağı, hava, hasar ve ses kaydet.
- **Kıyafet değişimi:** aynı kimliğin yeni kıyafet referansı hazırlanır; yeni yüz icat edilmez. Zaman atlaması/soyunma-giyinme bağlamı varsa planlanır.
- **Temas aksiyonu:** yaklaşma → temas → kuvvete uygun karşılık → son durum açık olsun. Kaza veya darbe gerekiyorsa sadece yaklaşma görüntüsünü sonuç yerine kabul etme; fiziksel inandırıcılığı çıktıda doğrula.
- **Edit handles:** kurgu için eylem öncesi ve sonrası kısa nefes payı bırak; her planı hareketin tam ortasında kesmeye zorlamadan üretim bütçesine sığdır.

## 7. Işık, renk, sanat yönetimi, ses

- **Motivated light:** pencere, lamba, ekran veya ateş ışığı hangi yönden gelir? Karşı açıda kaynağı tersine çevirme.
- **Key / fill / back-rim:** ana ışık hacim verir, dolgu kontrastı yönetir, kenar ışığı ayrım sağlar. Her sahneyi otomatik üç ışıklı stüdyo yapma.
- **Hard / soft:** gölge sınırı ve kaynak boyutu hissi; soft ışık “gölgesiz” demek değildir.
- **High-key / low-key:** genel ton ve kontrast tercihleri. Low-key görüntüde kritik eylem yine okunmalı.
- **Negative fill:** yansıyan ışığı azaltarak gölge tarafını koyulaştırma; ayrı ışık kaynağı değildir.
- **Practical / volumetric:** kadraj içi ışık ve havadaki huzmeler mekânı destekler. Her sahneye sis, yağmur ve neon ekleme.
- **Renk senaryosu:** başlangıç paleti ve değişimin hikâye nedeni; ten rengi ve kostüm ayrımı korunur. “Sinematik” tek bir LUT veya turuncu-mavi reçete değildir.
- **Production design:** dönem, malzeme, kullanım izi, nesne boyutu ve mekân mimarisi aynı dünyaya ait olsun.
- **Ses:** diegetic ortam/eylem, diyalog ve non-diegetic müzik ayrı yazılır. Yakın/uzak ses perspektifi, oda yankısı ve offscreen ses anlatımın parçasıdır.
- Onaylanmayan diyalog ekleme. Sessiz sahnede “no dialogue” açık olsun; müzik yokluğu ortam seslerinin yokluğu değildir.

## 8. Kurgu, ritim, geçişler

- **Hard cut:** bilgi veya duygunun değiştiği yerde doğrudan kesme; varsayılan güvenilir geçiş.
- **J-cut:** sonraki planın sesi görüntüsünden önce başlar. **L-cut:** önceki planın sesi yeni görüntü üzerinde sürer. Bunlar ses kurgusudur, kamera hareketi değildir.
- **Graphic match:** şekil/renk/hareket benzerliği ile bağlantı. İki uç kadrajda benzerliğin konumu planlansın.
- **Match cut:** eylem veya görsel ilişkiden bağlantı; her benzer açı match cut değildir.
- **Cut on action:** hareket içinde kesme; hareket evresi, hız ve yön eşleşmeli.
- **Cross-cutting:** farklı yerlerdeki eylemler arasında ilişki/gerilim; eşzamanlılık ima ediliyorsa zaman tutarlı olmalı.
- **Montage:** seçili eylemlerle zaman veya düşünce sıkıştırma; tek kesintisiz plan diye etiketleme.
- **Ellipsis / jump cut:** zaman atlaması veya bilinçli süreksizlik. İstemeden oluşan yüz/kostüm değişimi bu teknik değildir.
- **Dissolve / fade:** zaman, anı veya kapanış için gerekçeli kullanım; bozuk fiziksel devamlılığı gizleme yöntemi değil.
- **Long take / plan-sekans:** kesmeden gelişen blocking ve kamera; her bölümde eylem ilerler. Uzunluk tek başına sinematik kalite değildir.
- **Ritim:** eşit süreli rastgele kesmeler yerine bakış, nefes, eylem tamamlanması, tepki ve bilgi açılmasına göre süre seç. Müzik klibinde her vuruşta kesmek zorunda değilsin.

## 9. Anlatım amacına göre kısa reçeteler

- **Diyalog / güç ilişkisi:** ilişkiyi kuran two-shot → karar anında MCU → diğerinin gerçek tepkisi → ilişkiyi değiştiren son two-shot. Replik sırasında beden eylemini küçük tut.
- **Gerilim / reveal:** küçük işaret → dinleyen yüz → görünmeyen alandan ses → bekleme → genel/OTS ile açığa çıkarma. Tehdidi ilk karede yanlışlıkla gösterme.
- **Aksiyon:** okunur genel coğrafya → tek hamle ve net temas → sonuç/tepki → yeni konum. Hız için her an yakın plan veya sallantı kullanma.
- **Duygusal kırılma:** önce davranış → kontrollü yaklaşma veya sabit yakın plan → tepkiye alan. Ağlamayı tek duygu göstergesi yapma.
- **El işi / ASMR:** eller ve malzeme birlikte okunur → kritik işlem ayrıntısı → değişmiş malzemenin sonucu. Kamera ve ışık sabitliği, temas sesleri ve el/alet sürekliliği öncelikli.
- **Ürün / reklam / demo:** ilk iki saniyede ürün veya kullanım görünür → tek bağlı işlem → tutulan sonuç. Ayrıntı [ad-direction.md](ad-direction.md) içindedir. Yazı/logo doğruluğu gerekiyorsa sonradan grafik ekleme planı yap.
- **Anime:** çizgi kalınlığı, gölge sınırı, boyalı arka plan, efekt katmanı ve hareketin akıcılık tercihlerini belirt. 2D görünüm otomatik olarak düşük kare hızına veya 3D kullanılmadığına kanıt değildir.
- **Müzik klibi:** verse/chorus/bridge farkı, performans ve anlatı dengesi, aynı kimlik/kostüm varyantları. Şarkı düzenini ve görsel parçaların zaman aralığını beraber planla.

## 10. AI ve H3'e çeviri

1. Tekniğin adını değil görünen sonucunu da yaz: “slow push-in from a waist-up two-shot to a chest-up single of A; B leaves frame on the right.”
2. Kamera ile oyuncu hareketini ayrı cümlelere koy. “Kamera sabit” ve “kamera çevresinde döner” gibi çelişkileri temizle.
3. Kısa örnekte az özne, tek ana aksiyon, tek baskın kamera hareketi kullan. Bir klibe olay örgüsünün tamamını yükleme. Birden fazla kurulum varsa [shot coverage](shot-coverage.md) kuralını kullan. Aynı beş satır normal promptta ve Continuum bölümünde geçerlidir.
4. Yeni açı/mekân için yeni shot/kesme; aynı planın zamansal devamı için Continuum. Bir Continuum grubunun kullanıcıya tek nihai çıktı vermesi gerekir; ayrı videoları sonradan birleştirmek yerel Continuum üretimi değildir.
5. Continuum bölümünün başlangıcı önceki bitişle uyuşsun; her bölüm aynı eylemi yeniden başlatmasın. İstemli kesmeler varsa grup anlamı ve şema ayrıca kontrol edilmeli.
6. Görsel referans rolünü belirt: kimlik mi, kostüm mü, mekân mı, tam açılış kadrajı mı? Var olmayan Picture indeksine atıf yapma. Aynı yüzün yeni kıyafetini ayrı onaylı varyantla bağla.
7. H3 base/ref prompt yapısı ve Cinema şeması için authoring/prompt-design rehberlerini kullan. Bu katalogdan alan adları kopyalayıp şema icat etme.
8. Shot list ve JSON'da süre toplamı, konuşma süresi, eylem yoğunluğu, referanslar ve kesme/devam ilişkisini doğrula. Modelin süre ve prompt zamanlarını kesin animasyon anahtarları gibi uygulayacağını varsayma.
9. Sonuçta kadrajı, teması, yüzü, yönü ve son durumu izle. Metinde tarif edilmesi uygulandığı anlamına gelmez. Ayrı örnekler başarı göstermezse bütün filme yayma.

### Örnek: kapı arkasındaki sesi araştırma

Üç ayrı kesmeli shot; süreler anlatım taslağıdır, otomatik render emri değildir.

- **A / genel, 5 sn:** kadın solda, kapı arka sağda; sağ pencere soğuk ışık verir. Kilitli kamera. Kadın masadaki anahtarı sağ eliyle alır; kapı arkasından tek darbe duyulur; kapıya döner. Bitiş: anahtar sağ elde, kapı kapalı.
- **B / MCU, 5 sn:** aynı aks tarafı, göz hizası, yüz sağa dönük. Kadın kısa süre dinler, bakışı kapı koluna iner. Hafif push-in; yeni diyalog veya ikinci darbe yok. Bitiş: el kadraj dışında, anahtar hâlâ sağ elde.
- **C / kapı kolu insert, 5 sn:** aynı kapı ve ışık. Sağ el anahtarla kadraja girer, anahtar kilide yerleşir ve bir kez döner. Kamera sabit. Bitiş: kapı henüz açılmamıştır; içerideki bilgi sonraki plana saklanır.

Kontrol: kapı konumu ve ışık sabit; anahtar el değiştirmiyor; ses tekrarlanmıyor; reveal erken gösterilmiyor; kamera hareketi her planda değişmiyor.

### Üretim öncesi son kontrol

- Her planın anlatı amacı ve kesme nedeni var mı? Aynı bilgiyi tekrar eden plan çıkarılabilir mi?
- Ölçek/konum/hareket tarifleri birbirini tutuyor mu? Eylem kadraj içinde okunuyor mu?
- Aks, ekran yönü, bakış yüksekliği ve hareket evresi karşı planla eşleşiyor mu?
- Kimlik, kıyafet, el/nesne ve mekân ledger'ı hazırlanmış mı?
- Işık kaynağı ve ses kaynağı karşı açıya taşınmış mı?
- Diyalog tam onaylı mı, istenmeyen konuşma/müzik eklenmiş mi?
- Kesme ile devam ayrılmış mı? Süre ve eylem yükü uygulanabilir mi?
- Modelin desteklemediği kontrol veya kurgu işlemi varmış gibi sunuluyor mu?
- İzlenecek başarı ölçütü belli mi? Üretim için güncel kullanıcı izni var mı?

## 11. Seçilmiş kaynaklar ve kapsam

Bu belge özgün bir karar rehberidir; aşağıdaki kaynakların tam metin kopyası değildir. Genel sinema ilkeleri ile H3'e özel çalışma önerileri ayrı tutulmuştur. Kaynak kontrolü: 29 Kasım 2026.

- Adobe, aks ve coverage: https://www.adobe.com/ph_fil/creativecloud/video/discover/what-is-the-180-degree-rule.html
- Adobe, reveal ve sequence: https://www.adobe.com/creativecloud/video/production/cinematography/camera-shots-and-angles/sequence-shot.html
- Adobe, ses köprüleri ve kesmeler: https://www.adobe.com/creativecloud/video/post-production/cuts-in-film.html
- ARRI, lens/konum karşılaştırmaları: https://www.arri.com/resource/blob/225644/c83fcb0e41b5a241e75cdc399ade586e/signature-brochure-data.pdf
- ARRI, obtüratör ve hareket bulanıklığı: https://www.arri.com/resource/blob/186770/ad23969317dafff402f0902d47bb4ab7/alexa-studio-electronic-and-mirror-shutter-white-paper-data.pdf
- NSW Department of Education, kamera hareketleri: https://artsunit.nsw.edu.au/creative-resource/lights-camera-action/camera/camera-movement
- H3 prompt biçimleri: [Prompt design](prompt-design.md), [Continuity](continuity.md), [Workspace routing](workspaces.md).

AI erişimi: repo dosyalarını okuyabilen asistan bu bağlantılar üzerinden rehberi yükler. Uygulama içi Director/Rewrite'ın bunu otomatik kullandığı iddia edilmez; o entegrasyon ayrıca doğrulanmalıdır.
