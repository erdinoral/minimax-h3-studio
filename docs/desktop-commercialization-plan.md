# H3 Studio — Masaüstü uygulaması, Community / Pro ve ödeme planı

Tarih: 24 Kasım 2026
Durum: Plan / kapsam tanımı. Uygulandı veya satışa hazır anlamına gelmez.

## Kullanıcının kararı ve sınırlar

- H3 Studio bağımsız kurulabilir masaüstü uygulamasına dönüştürülecek.
- Ücretsiz ve ücretli erişim olacak. Motion, Game/Sprites ve AI Influencer ticari paket adaylarıdır.
- Mevcut açık kaynak depo silinmeyecek. Daha önce MIT ile verilen haklar geri alınmayacak.
- Hangi mevcut işlevin hangi yeni pakette yer alacağı henüz kesinleşmedi; bugün uygulamaya kilit eklenmeyecek.
- Bu belge geliştirme planıdır; ödeme hesabı açma, şirket kurma, ücret tahsil etme, model indirme veya yayınlama talimatı değildir.
- Önceki yüksek/orta/düşük ürün öncelikleri değişmez. Masaüstü ve ticari geçiş ayrı bir iş akışıdır; başlangıç sırası kullanıcıyla netleştirilecek.

## 1. Lisans ve ürün envanteri

1. Son herkese açık sürüm/tag/commit tespit edilecek; o sürümdeki özellikler ve lisanslar kaydedilecek. Bugünkü yerel çalışma ağacı yayımlanan sürüm sayılmayacak.
2. Kendi kodumuz, üçüncü taraf katkılar, kopyalanmış bileşenler ve bağımlılıklar ayrı envantere alınacak. Kapalı paket için katkı hakları ayrıca doğrulanacak.
3. Mevcut MIT sürümlerinin kullanım/dağıtım hakları korunacak. Ücretli paket yapılması eski kopyaların kullanımını veya forklarını engellemez.
4. Community kodu ile gelecekteki özel Pro modülleri için paket/lisans sınırı belirlenecek. Sadece arayüz düğmesi gizlemek erişim sistemi sayılmayacak.
5. MiniMax H3, H3 Image, her LoRA, ComfyUI, FFmpeg ve diğer paketlerin dağıtım koşulları sürüm bazında incelenecek. MIT üst depo lisansı bunların yerine geçmez. GPL bileşenlerinin dağıtımı ve kaynak sağlama yükümlülükleri paket mimarisiyle birlikte değerlendirilecek; ayrı süreç tek başına lisans çözümü değildir.
6. H3 model lisansındaki bölgesel kapsam, ticari arayüz bildirimi, lisans/NOTICE, kullanıcı koşulları ve gerekiyorsa özel izin tamamlanmadan ilgili ülkeye satış/erişim açılmayacak. Türkiye merkezli ödeme hesabı, model için dünya çapında izin sağlamaz. H3 Image şartları ayrıca kontrol edilecek.
7. Ürün adı, MiniMax ile resmî ortaklık izlenimi vermeden uygulamanın bağımsız kimliğini anlatacak.

Çıkış ölçütü: sürümlenmiş özellik envanteri, hak sahipliği ve dağıtılabilir bileşen listesi; belirsiz lisanslar çözümlenmiş.

## 2. Community / Pro taslağı

- Community: açık kaynak kurulum yolu, yayımlanmış temel üretim işlevleri ve mevcut projelere erişim. Ücretsiz sürüme geçişte kullanıcı dosyaları kaybolmayacak.
- Pro adayları: gelişmiş Motion düzenleme/maske/takip/toplu işler; Game/Sprites gelişmiş düzenleme, atlas ve motorlara dışa aktarma; tamamlandığında AI Influencer kimlik ve seri üretim iş akışları.
- Bu örnekler henüz uygulanmış yetenek veya kesin paket taahhüdü değildir. Özellikle AI Influencer önizleme sekmesi tam ürün sayılmayacak.
- Mevcut Motion/Sprites özelliklerinin ücretli resmî pakette bulunması mümkün olabilir; geçmiş MIT sürümünün ücretsiz kurulabildiği açıkça anlatılacak. Kullanıcıya hangi ek değeri satın aldığı gösterilecek.
- İlk çıkışta çok sayıda ayrı modül aboneliği yerine Community + tek Pro paketi değerlendirilecek. İç erişim izinleri yine modül bazında tutulacak.
- Yerel GPU üretimi için bulut üretim kredisi satıldığı izlenimi verilmeyecek. Bulut işlem eklenirse ayrı ürün ve maliyet hesabı yapılacak.
- Fiyatlar henüz belirlenmedi. Aylık/yıllık abonelik ile tek seferlik sürüm lisansı karşılaştırılacak. Sürekli özellik geliştirme için abonelik ilk aday; tek seferlik lisans varsa güncelleme ve destek süresi açıkça yazılacak.

Çıkış ölçütü: her özelliğin Community/Pro durumu, destek kapsamı, abonelik sona erme davranışı ve fiyat modeli onaylı.

## 3. Bağımsız masaüstü mimarisi

- İlk hedef Windows + desteklenen NVIDIA GPU. Diğer platformlar doğrulanmadan destek sözü verilmeyecek.
- Mevcut HTML/CSS/JS arayüz korunacak; Electron veya Tauri kabuğu küçük bir paketleme deneyiyle seçilecek. Boyut, video oynatma, WebView bağımlılığı, güncelleme ve süreç yönetimi karşılaştırılacak.
- Studio Python sunucusu ile ComfyUI ayrı yerel süreçler olarak uygulama tarafından yönetilecek. Sabit Pinokio yolları ve portlar kaldırılıp yapılandırılabilir kök/dinamik port/sağlık kontrolü kullanılacak.
- Yerel API yalnızca loopback üzerinde dinleyecek; rastgele oturum anahtarı, origin kontrolü ve kabuk iletişim sınırları eklenecek. Uzak web içeriğine yerel dosya veya terminal yetkisi verilmeyecek.
- Program dosyaları, modeller, projeler, çıktılar ve önbellek ayrı dizinlerde tutulacak. Program güncellemesi kullanıcı verisini değiştirmeyecek.
- İlk kurulumda Python/ComfyUI ve uyumlu bağımlılık sürümleri sabit manifest ile hazırlanacak; hata günlükleri ve onarım akışı sunulacak.
- Model ağırlıkları küçük kurulum dosyasına gömülmeyecek. Lisans kabulünden sonra model yöneticisi üzerinden seçmeli indirme, boyut/boş disk kontrolü, devam ettirme ve checksum doğrulaması yapılacak.
- GPU/VRAM/RAM/driver kontrolü yapılacak; desteklenmeyen cihazda anlaşılır sonuç verilecek. Donanım hatası ödeme yapıldıktan sonra ilk kez ortaya çıkmamalı.
- Pinokio kurulumu isteğe bağlı içe aktarılacak: mevcut modeller kullanıcı onayıyla yeniden kullanılabilecek. Aktif kurulum taşınmayacak/silinmeyecek; proje kopyalarıyla geçiş doğrulanacak.
- Kapatırken aktif üretim için bekleme/iptal davranışı kullanıcıya gösterilecek; uygulama yalnızca kendi başlattığı süreçleri yönetecek.

Çıkış ölçütü: temiz Windows makinede Pinokio olmadan kurulum, açılış, model indirme, üretim, kapanış ve mevcut proje içe aktarma çalışıyor.

## 4. Ödeme sağlayıcısı ve işletme hazırlığı

İlk aday: Paddle Merchant of Record. Türkiye işletmelerine yönelik hizmeti mevcut; hesap, ürün ve işletme doğrulaması kabul garantisi değildir. AI yazılımı, lisanslı model dağıtımı ve hedef ülkeler sağlayıcıya doğru açıklanacak.

- Merchant of Record alıcıya satışın kayıtlı satıcısı olarak ödeme, satış vergisi/KDV ve ilgili ticari süreçlerin bir kısmını yönetir. Türkiye'deki kendi gelir/kurumlar vergisi, muhasebe ve işletme yükümlülüklerimizi ortadan kaldırmaz. Yerel mali müşavir ile işletme türü ve kayıt düzeni netleştirilecek.
- Alternatif: iyzico Sanal POS. Türkiye odaklı tahsilat için değerlendirilecek; şirket/başvuru belgeleri, yabancı kart/para birimi/abonelik uygunluğu ayrıca doğrulanacak. MoR ile aynı vergi ve satıcı sorumluluğu modeli varsayılmayacak.
- Lemon Squeezy yeni proje için seçilmeyecek: resmî duyuruya göre 16 Kasım 2026'da yeni kayıtları durdurdu, 31 Mart 2027'de işlemleri sonlandıracak. Stripe Managed Payments'a geçiş Türkiye uygunluğu otomatik kabul edilmeyecek.
- Komisyon, kur dönüşümü, ödeme aktarma takvimi, iade/itiraz masrafı ve destek şartları sözleşme gününde tekrar kontrol edilip net gelir hesabına işlenecek; bu belgede sabit oran/fiyat taahhüdü yok.
- Ürün sitesi, paket açıklaması, destek adresi, gizlilik, kullanım/lisans koşulları, iade ve abonelik iptal politikaları hazırlanacak.
- Sağlayıcının satış yapabildiği ülkeler ile model lisansının izin verdiği ülkeler ayrı kontrol edilecek. Sağlayıcı onayı model izni değildir.

## 5. Satın alma → Pro erişim akışı

1. Kullanıcı Pro ekranında paketi, fiyatı, yenileme koşullarını, desteklenen donanımı ve ülke uygunluğunu görür.
2. Satın al düğmesi sistem tarayıcısında sağlayıcının barındırılan ödeme sayfasını açar. Kart bilgisi Studio'ya veya kendi sunucumuza gelmez.
3. Ödeme sağlayıcısı herkese açık HTTPS lisans sunucumuza imzalı webhook yollar. Kullanıcının bilgisayarındaki localhost webhook hedefi olamaz.
4. Sunucu imzayı ve olay kimliğini doğrular; tekrarlı/sırasız bildirimleri güvenle işler. Tarayıcıdaki “ödeme başarılı” dönüşü tek başına Pro açmaz.
5. Doğrulanmış tahsilat/abonelik durumundan modül erişim hakları oluşturulur; kullanıcı hesabına veya lisans anahtarına bağlanır. Ödeme sağlayıcısı kimlikleriyle izlenebilir kayıt tutulur.
6. Uygulama kısa ömürlü tarayıcı giriş akışı veya lisans anahtarıyla aktivasyon yapar. Hesap/anahtar seçimi ürün kararıdır; ilk taslak e-posta girişi + hesapta cihaz yönetimidir.
7. Lisans sunucusu uygulamanın doğrulayabildiği imzalı erişim belgesi verir. İmzalama özel anahtarı ve ödeme API sırları yalnızca sunucuda; istemcide sadece doğrulama anahtarı bulunur.
8. Pro modülleri yetki doğrulamasından sonra indirilir; paket imzası ve hash doğrulanır. Sadece JS'de bir boolean erişim koruması sayılmaz; yerel yazılımın mutlak kopya koruması olmadığı kabul edilir.
9. Kullanıcı yenileme/iptal/fatura/cihaz işlemlerini hesap ekranından yapabilir; ödeme sağlayıcısının müşteri portalına bağlantı verilir.

## 6. Lisans yaşam döngüsü

- Öneri: iki cihaz aktivasyonu; sayı kesin karar değil. Kullanıcı eski cihazı kaldırabilmeli, destek ekibi yeniden aktivasyon yapabilmeli.
- Öneri: son başarılı doğrulamadan sonra 14 gün çevrimdışı kullanım; süre ve periyodik yenileme ürün kararıyla kesinleşecek. Uygulama ilk aktivasyonda internet gerektiğini açıkça söyler.
- İptalde ücretli dönem sonuna kadar hak korunur. Başarısız tahsilatta tanımlı ek süre ve anlaşılır uyarı olur. İade/chargeback/sona erme ayrı durumlar olarak ele alınır.
- Erişim kaybı proje veya çıktıları silmez. Mevcut çalışmaların açılması ve kullanıcı dosyalarının dışarı alınması korunur. Başlamış yerel üretim, periyodik lisans kontrolü nedeniyle ortasında kesilmez; yeni Pro işleri duruma göre engellenir.
- Lisans sunucusu kesintisi ilk anda tüm müşterileri kilitlemez; çevrimdışı politika uygulanır. Süresiz lisans teklif edilirse abonelik kuralları ona uygulanmaz.
- Veriler: gerekli müşteri/ödeme referansı, erişim durumu ve minimum cihaz aktivasyon bilgisi. Videolar, yüzler ve promptlar lisans doğrulaması için yüklenmez. Gizli anahtarlar, ödeme bilgileri ve kişisel veriler günlüklerden ayıklanır.

## 7. Güncelleme, dağıtım ve işletim

- İmzalı Windows kurulum ve uygulama dosyaları, sürümlenmiş indirme manifesti; Community/Pro aynı proje biçimini okuyabilmeli.
- Güncelleme aktif üretim sırasında uygulanmaz. Önce proje yedeği ve şema geçişi; bozuk sürümden geri dönüş yolu bulunur.
- Uygulama kabuğu, Studio, ComfyUI, custom node ve modeller ayrı uyumluluk manifestiyle takip edilir. Her açılışta en son upstream kodu çekilmez.
- Pro paketleri, güncelleme dosyaları ve lisans hizmeti ayrı erişim kontrolleriyle barındırılır. Açık GitHub deposuna özel Pro kodu veya sırlar yanlışlıkla eklenmez.
- Lisans sunucusu için yedek, izleme, webhook yeniden işleme, hesap kurtarma ve destek prosedürü hazırlanır.
- Sabit giderler: alan adı, lisans sunucusu/veritabanı, paket barındırma ve trafik, kod imzalama, e-posta, muhasebe ve destek. Yerel GPU kullanımı bu giderleri sıfırlamaz.

## 8. Uygulama sırası ve kabul testleri

1. Envanter ve lisans kararı: yayımlanmış sürüm, katkı hakları, ülke kapsamı ve Community/Pro listesi.
2. Masaüstü teknik deneme: Pinokio'suz temiz makinede mevcut ücretsiz akış; henüz ödeme kilidi yok.
3. Kurulum/model yöneticisi/geçiş: kesilen indirme, yetersiz disk, unsupported GPU ve eski proje testleri.
4. Sağlayıcı başvurusu ve fiyat kararı: ürün incelemesi, mali müşavir görüşü, politika sayfaları; canlı tahsilattan önce tamamlanır.
5. Sandbox ödeme ve lisans hizmeti: başarılı/başarısız ödeme, sahte imza, tekrarlı ve sırasız webhook, iptal, yenileme, iade, chargeback, sunucu kesintisi testleri.
6. Pro paketleme: UI ve yerel API'de aynı yetkiler; Community'nin Pro API'yi doğrudan çağırması; bozuk/yanlış imzalı paket ve geçersiz lisans reddi.
7. Kapalı beta: izin verilen pazarlarda az sayıda test kullanıcısı; cihaz değişimi, çevrimdışı açılış, süre sonu, proje koruma ve güncelleme geri dönüş testi.
8. Satışa çıkış: ücretler, ülke sınırları, donanım, yenileme/iptal ve eski ücretsiz sürümün durumu açık; gerçek küçük ödeme/iade uçtan uca doğrulanmış.

## Kesinleştirilecek kararlar

- Şahıs işletmesi/şirket ve ödeme sağlayıcısı kabul durumu.
- Paket sınırı, fiyat, abonelik veya sürüm lisansı; mevcut kullanıcıya geçiş indirimi olup olmayacağı.
- İlk desteklenen ülkeler ve gereken MiniMax izinleri.
- Electron/Tauri seçimi; ayrı Pro paket mimarisinin bağımlılık lisanslarıyla uyumu.
- Hesap veya anahtar, cihaz sayısı, çevrimdışı süre ve destek taahhüdü.

## Kontrol edilen resmî kaynaklar

24 Kasım 2026 kontrolü; satışa geçmeden tekrar doğrulanacak:

- H3 model lisansı: https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE
- Paddle Türkiye: https://www.paddle.com/billing/turkey
- Paddle ülke desteği: https://www.paddle.com/help/start/intro-to-paddle/which-countries-are-supported-by-paddle
- Paddle webhook imza doğrulaması: https://developer.paddle.com/webhooks/about/signature-verification/
- iyzico Sanal POS başvurusu: https://www.iyzico.com/isim-icin/sanal-pos
- Lemon Squeezy kapanış duyurusu: https://docs.lemonsqueezy.com/migration

Bu çalışmada plan belgesi dışında paketleme, ödeme entegrasyonu, erişim kilidi veya yayın işlemi yapılmadı.
