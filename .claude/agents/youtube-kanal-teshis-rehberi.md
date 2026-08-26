# YouTube Kanalı Teşhis Rehberi

## "Neden izlenmiyor?" — Otomasyonla üretilen içerik için adım adım hata bulma

> **Durum:** 5 Ağustos'tan beri yayında. Uzun videolar 0–1 izlenme, Shorts biraz daha iyi ama etkileşim yok. Videolar otomasyonla üretilip işlenip yükleniyor.
> **Amaç:** Sorunun *nerede* olduğunu tahminle değil, ölçerek bulmak; sonra tek tek düzeltmek.

---

## 0. Önce iki şeyi netleştir

**Üç hafta kısa bir süre.** Sıfır aboneli yeni bir kanalda uzun videoların ilk haftalarda 0–5 izlenmede kalması sık görülür. Bu tek başına "her şey yanlış" demek değil. Ama teşhis edilecek çok şey var ve bunlar şimdi bulunmazsa 3 ay sonra da aynı tablo olur.

**"1 izlenme" büyük ihtimalle sensin.** Kendi izlemelerin de sayılır. Yani uzun videoların gerçek izlenmesi muhtemelen sıfır.

**Shorts'un biraz daha iyi olması önemli bir ipucu.** YouTube her Shorts'u küçük bir test kitlesine gösterir; kitle kaydırıp geçiyorsa dağıtımı durdurur. Yani:

- Shorts'ta durum: *test ediliyor ama testi kaybediyor* → içerik/hook sorunu.
- Uzun videolarda durum: *muhtemelen hiç test edilmiyor* → ayar, kısıtlama, kalıp (spam görünümü) ya da talep sorunu.

Bunlar iki farklı teşhis ve iki farklı tedavi.

---

## 1. Teşhis mantığı: Huni

Her video şu huniden geçer. Hatanı bulmak = huninin **hangi basamağında** koptuğunu bulmak.

```
Gösterim → Tıklama → İzleme (tutma) → Etkileşim → Abone / geri dönüş
```

| Basamak | Metrik (YouTube Studio) | Kopmuşsa ne demek | Sorumlu alan |
|---|---|---|---|
| Gösterim | Gösterimler (Impressions) | Algoritma videoyu kimseye göstermiyor | Kanal/hesap ayarları, kısıtlamalar, kalıp/spam sinyali, niş talebi |
| Tıklama | Gösterim tıklama oranı (CTR) | Gösteriliyor ama kimse tıklamıyor | Başlık + küçük resim |
| İzleme | Ort. izlenme yüzdesi, izleyici tutma eğrisi, Shorts'ta "izlendi / kaydırıldı" | Tıklıyor ama 5–10 saniyede çıkıyor | Hook, senaryo, ses, tempo, görsel |
| Etkileşim | Beğeni / yorum / paylaşım oranı | İzliyor ama tepki vermiyor | Değer ve duygu yok, jenerik içerik, çağrı yok |
| Geri dönüş | Geri dönen izleyici sayısı | Bir kez izleyip unutuyor | Kanal kimliği, seri/format yok |

**Önce tek bir sayıya bak: Gösterim.** Bu sayı hangi bölüme odaklanacağını söyler:

- Gösterim ≈ 0–20 → Bölüm 2, 3, 5 ve 6 (ayar, kısıtlama, kalıp, talep)
- Gösterim var ama CTR < %2 → Bölüm 3 (başlık/küçük resim) + Bölüm 7 Deney B
- CTR iyi ama ort. izlenme < %30 veya Shorts "izlendi" < %50 → Bölüm 5 (senaryo, hook, ses, görsel)
- Her şey "fena değil" ama etkileşim sıfır → Bölüm 5.9 ve Bölüm 8

> Not: Studio'daki sekme adları güncellemelerle değişebiliyor (Erişim/Etkileşim sekmeleri kanal düzeyinde "İçerik" sekmesinde birleşmiş olabilir; video düzeyinde hâlâ ayrı görünebilir). Sekme adına takılma, metrik adını ara.

---

## 2. Adım 1 — Kanal ve hesap sağlığı (tek sefer, ~30 dk)

Bunlar "tek bir yanlış tik" ile bütün kanalı görünmez yapabilen ayarlar. Otomasyon kullananlarda en sık burada sorun çıkar.

### 2.1 Studio → Ayarlar → Kanal

- [ ] **Gelişmiş ayarlar → Kitle:** "Hayır, kanalımı çocuklara özel olarak ayarla**ma**" seçili olmalı. "Çocuklara özel" işaretliyse yorumlar kapanır, bildirim gitmez, öneriler ciddi şekilde kısıtlanır. Otomasyon araçları bunu yanlışlıkla "evet" gönderebiliyor.
- [ ] **İkamet ülkesi** doğru mu?
- [ ] **Kanal anahtar kelimeleri** nişini anlatıyor mu? (5–10 kelime, yığma yok.)
- [ ] **Özellik uygunluğu:** Telefon doğrulaması yapılmış mı? Yapılmadıysa **özel küçük resim yükleyemezsin**, 15 dk'dan uzun video yükleyemezsin. Otomatik küçük resimle CTR ölmesi çok yaygın bir "yeni kanal" hatası. "Gelişmiş özellikler" için de kimlik/geçmiş doğrulaması var; günlük yükleme sınırını etkiler.
- [ ] **Yükleme varsayılanları:** Otomasyonun devraldığı varsayılan görünürlük, dil, kategori, yorum ayarı, lisans. Burada "Liste dışı" ya da "Yorumları devre dışı bırak" kalmış olabilir.

### 2.2 Studio → Pano ve İçerik listesi

- [ ] Kanal ihlal uyarısı var mı? (Topluluk kuralları, spam, yanıltıcı meta veri)
- [ ] İçerik listesindeki **Kısıtlamalar** sütunu: "Telif hakkı", "Çocuklara özel", "Yaş sınırı", "Sınırlı" yazan var mı?
- [ ] Görünürlük sütunu: Hepsi gerçekten **Herkese açık** mı? "Zamanlanmış" ya da "Liste dışı" kalmış olabilir.

### 2.3 Dışarıdan bak (gizli sekme / oturum kapalı)

- [ ] Kanal sayfasına git: profil fotoğrafı, banner, açıklama, bağlantılar, kanal fragmanı var mı? Ziyaretçi 3 saniyede "gerçek bir kanal mı, bot mu?" kararını verir. Boş banner + jenerik ad = kaydırılır.
- [ ] Kanal adı ve @kullanıcı adı nişi anlatıyor mu, akılda kalıyor mu?
- [ ] Videolar oturum kapalıyken görünüyor mu?

### 2.4 Otomasyon YouTube Data API kullanıyorsa

- [ ] **OAuth/API projesi doğrulanmış mı?** Doğrulanmamış (denetimden geçmemiş) API projelerinden `videos.insert` ile yüklenen videolar YouTube tarafından **otomatik olarak "Özel"e kilitlenir.** Videoların herkese açık görünüyorsa bu sorun yok; ama "bazıları özel kalıyor" diyorsan sebebi bu.
- [ ] Özel küçük resim API ile (`thumbnails.set`) yükleniyor mu, yoksa otomasyon bu adımı atlıyor mu?

---

## 3. Adım 2 — Video düzeyinde "incik cincik" (video başına ~5 dk)

İlk 5–10 videoyu tek tek aç ve şu listeyi geç. Sonra bunları otomasyonun **her seferinde** doğru yapıp yapmadığını kontrol et.

### 3.1 Ayarlar sekmesi (Studio → Video ayrıntıları)

- [ ] Görünürlük: Herkese açık
- [ ] Kitle: "Hayır, çocuklara özel değil"
- [ ] **Değiştirilmiş veya sentetik içerik** beyanı: Gerçekçi görünen yapay zeka sesi/görseli/kişisi varsa işaretli olmalı. İşaretlememek politika riski; işaretlemek dağıtımı kısıtlamaz.
- [ ] Dil: Video dili ve başlık/açıklama dili **tutarlı** (Türkçe içerik → Türkçe; İngilizce hedefliyorsan İngilizce). Tutarsızlık yanlış kitleye gösterim demek.
- [ ] Kategori doğru mu?
- [ ] Yorumlar açık mı?
- [ ] Lisans, gömme izni, "istatistikleri herkese açık göster" açık mı?

### 3.2 Meta veri kalitesi

- [ ] **Başlık:** 60 karakter altı, anahtar kelime önde, bir insanın yazdığı gibi. Her videoda aynı kalıp ("X Hakkında 5 Gerçek #17") **yok**. Clickbait ama içerikle alakasız → spam sinyali.
- [ ] **Açıklama:** İlk 2 satır arama sonuçlarında görünür; oraya cümle halinde, anahtar kelimeli bir özet. Her videoda birebir aynı açıklama metni = kalıp sinyali. 30 hashtag, link yığını yok (3–5 hashtag yeter; 60'tan fazlası tamamen yok sayılır).
- [ ] **Etiketler:** 5–10 adet, alakalı. Yığma yok.
- [ ] **Küçük resim:** Özel yüklenmiş mi yoksa otomatik kare mi? Telefonda küçültülmüş halde okunuyor mu? Kural: 1 yüz/nesne + en fazla 3 kelime + yüksek kontrast.
- [ ] **Bölümler (chapters), kartlar, bitiş ekranı** eklenmiş mi? (Uzun videoda)

### 3.3 Teknik kalite — Shorts

- [ ] Dikey 9:16, 3 dakikanın altında (Shorts sınırı Ekim 2024'ten beri 3 dk)
- [ ] İlk **1 saniyede** görsel ve sözel hook var mı? Logo/intro/siyah kare **yok**.
- [ ] Ekranda 1–2 saniyede bir görsel değişim var mı?
- [ ] Altyazı/metin overlay var mı? (Sessiz izleyenler için)
- [ ] Ses seviyesi normal mi (−14 LUFS civarı), müzik konuşmayı bastırmıyor mu?
- [ ] Son saniyeler boş mu? (Boş son = kaydırma)
- [ ] Başa dönecek şekilde (loop) bitiyor mu?

### 3.4 Teknik kalite — Uzun video

- [ ] 1080p+, net ses, ilk 30 saniyede "bu videoda ne kazanacaksın" vaadi
- [ ] "Merhaba, bu videoda … göreceğiz, hadi başlayalım" gibi 20 saniyelik boş giriş **yok**
- [ ] Süre, konunun hak ettiği kadar (şişirilmiş 10 dk yerine dolu 4 dk)

### 3.5 İki dürüst test

- [ ] **5 saniye testi:** Videoyu telefonda aç, izleyici gibi bak. İlk 5 saniyede kaydırır mıydın? Dürüst cevap.
- [ ] **Arama testi:** Gizli sekmede YouTube'da başlığı birebir arat. Çıkmıyorsa: indeksleme/spam sorunu ya da başlık aşırı jenerik (aynı başlıklı binlerce video var).

---

## 4. Adım 3 — Analytics'i doğru okuma (haftalık, ~20 dk)

Video düzeyinde: video → Analiz. Kanal düzeyinde: Studio → Analiz → "Gelişmiş mod" ile videoları yan yana karşılaştır.

### 4.1 Erişim metrikleri

| Metrik | Nerede | Nasıl yorumlanır |
|---|---|---|
| **Gösterimler** | Erişim / İçerik | 0–20: algoritma göstermiyor → Bölüm 2, 3, 5, 6. 100+: gösteriyor, sorun sonraki basamakta. |
| **Gösterim tıklama oranı (CTR)** | Erişim / İçerik | < %2 kötü, %4–10 küçük kanal için normal. Düşükse başlık + küçük resim. |
| **Trafik kaynakları** | Erişim / İçerik | Aşağıdaki tabloya bak. |
| **Gösterim → İzlenme akışı** (huni grafiği) | Erişim sekmesinin altı | Hangi basamakta kaybettiğini tek bakışta gösterir. |

**Trafik kaynağı ne anlatır?**

| Kaynak | Anlamı |
|---|---|
| YouTube araması | İnsanlar bu konuyu arıyor; başlık/açıklama arama için çalışıyor. **En sağlıklı başlangıç kaynağı.** |
| Öneri (Browse) / Ana sayfa | Algoritma seni test ediyor. |
| Önerilen videolar | Başka videoların yanında gösteriliyorsun; nişin oturuyor. |
| Shorts akışı | Shorts test kitlesi. Bu kaynakta "izlendi / kaydırıldı" oranına bak. |
| Harici | Kendi paylaşımların (Reddit, X, Instagram…). Sıfırsa dış dağıtım yapmıyorsun demektir. |
| Kanal sayfası / Doğrudan / Bilinmiyor | Çoğunlukla sen ve tanıdıkların. |

### 4.2 Etkileşim metrikleri

| Metrik | Yorum |
|---|---|
| **Ortalama izlenme süresi / yüzdesi** | Uzun videoda < %30 → ilk 30 saniye ve tempo sorunu. |
| **İzleyici tutma eğrisi** (video düzeyinde) | İlk 30 saniyedeki keskin düşüş = hook yok. Ortadaki ani çukurlar = sıkıcı bölüm / ses sorunu / alakasız görsel. Tepe noktaları = işe yarayan şey; onu çoğalt. |
| **Shorts: "İzlendi / kaydırıldı"** | %70+ izlendi iyi. < %50 = ilk 1–2 saniye kaybediyor. |
| **Shorts: ortalama izlenme yüzdesi** | %80+ (tercihen %100+ yani döngü) hedef. |
| **Beğeni / izlenme oranı** | %4–5 altı zayıf. |
| **Yorum** | Sıfırsa video "cevap verilecek bir şey" sunmuyor ya da yorumlar kapalı. |

### 4.3 Kitle sekmesi

- **Geri dönen vs yeni izleyici:** Şu an hepsi yeni; hedef geri döneni büyütmek.
- **Yaş, cinsiyet, ülke, dil:** Küçük kanalda boş çıkabilir. Çıkmaya başladığında dil/ülke ayarlarınla tutarlı mı diye bak.
- **"İzleyicilerinin izlediği diğer kanallar / videolar":** Veri gelmeye başladığında altın değerinde — rakiplerini ve kitlenin gerçek ilgisini gösterir.

### 4.4 Belirti → Neden → Çözüm tablosu

| Belirti | Muhtemel neden | Bak | Yap |
|---|---|---|---|
| Gösterim ≈ 0, arama testinde çıkmıyor | Kısıtlama, çocuklara özel, spam/kalıp sinyali, doğrulanmamış API | Bölüm 2, 3.1 | Ayarları düzelt, yükleme hızını düşür, kalıbı kır |
| Gösterim ≈ 0, aramada çıkıyor | Konuyu kimse aramıyor; kalıp/jenerik içerik | Bölüm 6 | Niş/talep testi, format değişikliği |
| Gösterim var, CTR < %2 | Küçük resim/başlık | Bölüm 3.2 | Özel küçük resim, başlık yeniden yaz, Deney B |
| CTR iyi, tutma < %30 | Hook/senaryo/ses/tempo | Bölüm 5.2–5.5 | İlk 30 sn'yi yeniden kur, TTS'i değiştir |
| Shorts izlendi < %50 | İlk saniye | Bölüm 3.3, 5.2 | Hook'u öne al, intro sil, Deney C |
| Shorts izlendi iyi ama abone yok | Kanal kimliği yok, seri yok | Bölüm 6, 8 | Format/seri kur, kanal sayfasını düzelt |
| Her şey orta ama etkileşim yok | Jenerik içerik, çağrı yok | Bölüm 5.2, 5.9 | Somut fikir, soru sor, yorumlara cevap ver |

---

## 5. Adım 4 — Otomasyon hattını denetle (asıl şüpheli)

Otomasyonun **her aşaması** bir hata kaynağıdır. Kural: her aşamaya en az bir "insan gözü" kontrol noktası koy.

```
Konu seçimi → Senaryo → Seslendirme → Görsel → Montaj → Meta veri → Yükleme ayarları → Zamanlama/sıklık → Yayın sonrası
```

### 5.0 Politika bağlamı (neden bu kadar önemli)

YouTube 15 Temmuz 2025'te "tekrarlayan içerik" kuralını **"özgün olmayan (inauthentic) içerik"** adıyla yeniledi ve 16 Temmuz 2026'da bunu üç kategoriyle netleştirdi:

1. Jenerik, tekrarlayan, şablona dayalı içerik (yapay zeka/şablonla videodan videoya az değişen "kalıp" videolar)
2. Rahatsız edici / duygusal manipülasyon amaçlı içerik
3. Yapay zeka personalarının sağlık, finans, hukuk gibi hassas konuları anlattığı içerik

Bu kurallar doğrudan **para kazanma (YPP)** için ve YouTube kanalı bir bütün olarak değerlendiriyor. Ama asıl mesele şu: algoritmanın öneri sistemi izleyici memnuniyetine göre çalışır; "aynı promptla başkası da yapabilir" hissi veren videoları izleyici kaydırır, algoritma da durdurur. Yani kalıp içerik hem politika riski hem dağıtım riski.

**Kalıp testi:** Son 10 videonu yan yana koy. Başlık yapısı, açıklama, süre, ses, görsel stil birebir aynı mı? Bir yabancı "bunlar bot" der mi? Diyorsa algoritma da diyor.

### 5.1 Konu seçimi

- Otomasyon "trend" dediği ama kimsenin aramadığı/izlemediği şeyleri mi seçiyor?
- Talep testi: YouTube arama çubuğuna anahtar kelimeyi yaz, otomatik tamamlamalara bak; Google Trends'e bak; nişteki rakiplerin son 30 gündeki en çok izlenen videolarına bak.
- Her konu için tek cümle: **"Bunu kim, hangi durumda, neden izler?"** Cevap yoksa üretme.

### 5.2 Senaryo

- LLM'in ürettiği metin jenerik mi? ("Bu videoda … inceleyeceğiz. Hadi başlayalım.") → ilk cümle silinip yerine somut bir iddia/soru/sürpriz konmalı.
- Somut bilgi, rakam, örnek, karşıt görüş var mı; yoksa Wikipedia özeti mi?
- Aynı bağlaç ve kalıp cümleler bütün videolarda tekrar ediyor mu?
- Bir "anlatıcı sesi" (kişilik, bakış açısı, fikir) var mı? Bu, yeni politikanın tam olarak aradığı şey.
- Kontrol noktası: Senaryoyu yayınlamadan önce **sen** oku, en az ilk 3 cümleyi elle yeniden yaz.

### 5.3 Seslendirme (TTS)

- Ses robotik/monoton mu? Türkçe TTS'te telaffuz ve vurgu hataları çok sık; bir video dinle, hataları say.
- Konuşma hızı doğal mı (Shorts'ta biraz hızlı, uzun videoda normal)?
- Ses seviyesi −14 LUFS civarı mı, müzik konuşmayı bastırıyor mu?
- Alternatif: kendi sesin (telefon mikrofonu bile yeter) ya da daha kaliteli bir TTS + elle düzeltme.

### 5.4 Görsel

- **Stok görüntü + TTS + slayt gösterisi** = YouTube'un "özgün olmayan içerik" tanımının kendisi. Buradaysan format değişmeli.
- Görsel ile anlatılan cümle uyuşuyor mu, yoksa alakasız B-roll mü?
- Ekranda değişim sıklığı: Shorts'ta 1–2 sn, uzun videoda 5–10 sn.
- Altyazı/metin overlay var mı?
- Görsellerde başkasının filigranı, telifli klip, telifli müzik var mı? (Kısıtlamalar sütununda "Telif hakkı" görüyorsan buradan.)

### 5.5 Montaj

- Başta siyah kare, sessizlik, logo animasyonu var mı? → Sil.
- Çözünürlük, en-boy oranı, bitrate doğru mu? (Shorts 1080×1920)
- Sonda boş saniyeler var mı?
- Ses ve görsel senkron mu?

### 5.6 Meta veri üretimi

- Başlıklar şablon mu? ("… Hakkında Bilmeniz Gereken 5 Şey" ×40)
- Açıklama her videoda aynı mı? Hashtag/link yığını var mı?
- Clickbait + alakasız içerik kombinasyonu var mı?
- Küçük resim gerçekten üretilip yükleniyor mu, yoksa otomatik kare mi kalıyor?
- Türkçe karakter/yazım hataları var mı?

### 5.7 Yükleme ayarları (API veya araç) — kontrol edilecek alanlar

```json
{
  "snippet": {
    "title": "İnsan gibi yazılmış, kalıp olmayan başlık",
    "description": "İlk 2 satır anlamlı özet, sonra detay. Hashtag 3-5.",
    "tags": ["alakalı", "5-10", "etiket"],
    "categoryId": "27",
    "defaultLanguage": "tr",
    "defaultAudioLanguage": "tr"
  },
  "status": {
    "privacyStatus": "public",
    "selfDeclaredMadeForKids": false,
    "embeddable": true,
    "publicStatsViewable": true,
    "containsSyntheticMedia": true
  }
}
```

- `selfDeclaredMadeForKids` **false** olmalı (en sık yapılan otomasyon hatası).
- `privacyStatus` "public"; "unlisted" kalmış olabilir.
- `defaultLanguage` / `defaultAudioLanguage` içerik diliyle aynı.
- `containsSyntheticMedia` alanı gerçekçi yapay zeka içeriği için (aracında varsa).
- `publishAt` zamanlaması yanlış saat dilimine mi yazıyor?
- Aynı video iki kez yükleniyor mu? (Tekrar yükleme = tekrarlanan içerik.)
- Küçük resim `thumbnails.set` ile ayrıca yükleniyor mu?
- Kategori kodları: 27 Eğitim, 22 Kişiler ve Bloglar, 24 Eğlence, 28 Bilim ve Teknoloji, 20 Oyun, 10 Müzik.

### 5.8 Sıklık ve zamanlama

- **Yeni kanal + günde 3–10 video = spam kalıbı.** Başlangıç için: günde en fazla 1 Shorts, haftada 1–2 uzun video. Kalite > miktar.
- Otomasyon gece 03:00'te mi yayınlıyor? Hedef kitlenin saatine al (Türkiye için akşam 18:00–22:00 makul başlangıç; veri gelince Kitle sekmesindeki "izleyicilerin YouTube'da olduğu saatler"e göre ayarla).
- Düzenlilik önemli ama düzenlilik ≠ hacim.

### 5.9 Yayın sonrası (otomasyonun genelde hiç yapmadığı kısım)

- Yorumlara ilk saatte cevap veriliyor mu?
- Sabitlenmiş yorumla soru soruluyor mu?
- Topluluk sekmesi (açıldıysa) kullanılıyor mu?
- Video herhangi bir dış platformda paylaşılıyor mu?
- Uzun videodan Shorts kesiti, Shorts'tan uzun videoya bağlantı ("ilgili video") var mı?
- Videolar oynatma listelerine giriyor mu?

---

## 6. Adım 5 — Pazar ve içerik gerçeklik testi

Otomasyon mükemmel çalışsa bile yanlış nişte, yanlış formatta çalışıyorsa sonuç sıfır.

### 6.1 Rakip tablosu

Aynı nişte son 6 ayda **büyümüş, küçük** (1k–50k abone) 5 kanal bul. Her biri için not al:

| Kanal | Format | Süre | Hook tipi | Küçük resim stili | Yükleme sıklığı | En iyi videosu neden tuttu? |
|---|---|---|---|---|---|---|
| | | | | | | |

Sonra sor: **Sen hangi noktada farklısın?** Cevap "hiç" ise fark yaratacak tek bir şey seç (kişisel deneyim, veri, mizah, derinlik, hız, yerel bakış).

### 6.2 "Aynı promptla başkası yapabilir mi?" testi

Videonu başka biri aynı prompt ve aynı stok görsellerle üretebiliyorsa elinde video değil şablon var. Şablona bir şey ekle: senin sesin, senin görüşün, senin verin, senin kurgun.

### 6.3 Talep testi

- YouTube arama çubuğu otomatik tamamlamaları
- Google Trends (Türkiye, son 90 gün)
- Rakip videoların yorumları: İnsanlar ne soruyor, ne eksik diyor? → Video fikri.

### 6.4 Değer önermesi cümlesi

Kanal açıklamasına ve kafana yaz:
> "**[Kim]** için, **[ne]** hakkında, **[nasıl farklı]** videolar."

Bu cümle dolmuyorsa kanal kimliği yok demektir; algoritma da izleyici de kimi hedefleyeceğini bilmez.

---

## 7. Adım 6 — Kontrollü deneyler (2 hafta)

Tek seferde her şeyi değiştirme; **bir değişken değiştir, ölç, yaz.** Her deney için: hipotez → değişken → süre → metrik → sonuç.

| Deney | Ne yap | Ölç | Cevapladığı soru |
|---|---|---|---|
| **A — Elle vs otomasyon** | Otomasyonu durdur, 2–3 videoyu tamamen elle yap (senaryoyu düzelt, kendi sesin ya da iyi TTS, özel küçük resim, elle başlık) | Gösterim, CTR, tutma | Sorun otomasyonun çıktısında mı? |
| **B — Küçük resim/başlık** | Mevcut bir videoya yeni küçük resim + başlık (uygunsan Studio'daki "Test et ve karşılaştır" özelliğini kullan) | CTR | Tıklama sorunu mu? |
| **C — Hook** | Yeni Shorts'larda ilk 2 saniyeyi değiştir (soru, iddia, hareket) | "İzlendi / kaydırıldı" | İlk saniye sorunu mu? |
| **D — Sıklık** | Yüklemeyi günde 1'e (ya da haftada 3'e) düşür, 2 hafta bekle | Video başı gösterim | Spam kalıbı mı? |
| **E — Dış trafik** | 1 videoyu Reddit/X/Instagram/TikTok'ta paylaş | "Harici" kaynak + sonraki gün öneri artışı | Algoritmaya ilk sinyal yetiyor mu? |
| **F — Format** | Bambaşka bir formatta 3 Shorts (ör. stok görüntü yerine ekran kaydı/animasyon/kendi çekimin) | Tutma, etkileşim | Format sorunu mu? |

**Yapma:** İzlenme/abone satın alma, bot, aynı videoyu tekrar tekrar yükleme, panikle her şeyi silme. Kanal bütün olarak değerlendiriliyor; kötü videoları silmek yerine liste dışı yapabilirsin, ama öncelik yenilerini doğru yapmak.

---

## 8. Adım 7 — Dağıtımı tetiklemek

Algoritma sıfır veriyle karar veremez; ilk veriyi sen sağlarsın.

- Aynı Shorts'u **TikTok ve Instagram Reels'e** de koy. Üç platformda da ölüyorsa sorun içerik, YouTube değil — bu da bir teşhis.
- Nişindeki topluluklara (Reddit, Discord, forumlar) satış yapmadan, sorulara cevap vererek gir; videoyu cevabın parçası olarak ver.
- Her yeni videoyu oynatma listesine ekle; kart ve bitiş ekranıyla videoları birbirine bağla.
- Yorumlara hızlı cevap; sabitlenmiş yorumda soru.
- Studio'daki **İlham (Inspiration)** sekmesi: YouTube'un kendi konu/arama verisi.
- Uzun video → 2–3 Shorts kesiti; Shorts → uzun videoya "ilgili video" bağlantısı.

---

## 9. 30 günlük plan

| Hafta | Yap |
|---|---|
| **1 — Teşhis** | Bölüm 2, 3, 4'ü baştan sona geç. Bulduğun her hatayı listele. Otomasyonu **duraklat ya da günde 1'e düşür.** Rakip tablosunu (6.1) doldur. |
| **2 — Düzelt** | Otomasyonun her aşamasına insan kontrol noktası koy (Bölüm 5). Deney A ve D'yi başlat. Kanal sayfasını (banner, açıklama, fragman) düzelt. |
| **3 — Test** | Deney B, C, E, F. Her videoyu dış platformlarda paylaş. Takip tablosunu (Bölüm 10) doldur. |
| **4 — Karar** | Ölç, karşılaştır. Karar: devam / format değiştir / niş değiştir. Çalışan tek bir şeyi bul ve onu çoğalt. |

---

## 10. Takip tablosu şablonu

Her video için bir satır. Haftalık doldur; 4 hafta sonra kalıp görünür.

| Video | Tarih | Tür | Gösterim | CTR % | Ort. izlenme % | Shorts izlendi % | İzlenme | Beğeni | Yorum | 1. trafik kaynağı | Bu videoda ne değişti? | Not |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| | | Shorts / Uzun | | | | | | | | | | |

---

## 11. Tek sayfalık hızlı kontrol listesi

**Kanal**
- [ ] "Çocuklara özel" kapalı
- [ ] Telefon doğrulaması yapıldı (özel küçük resim açık)
- [ ] İhlal / kısıtlama yok
- [ ] Banner, açıklama, fragman, bağlantılar var
- [ ] API projesi doğrulanmış (API kullanıyorsan)

**Her video**
- [ ] Herkese açık
- [ ] Çocuklara özel değil
- [ ] Sentetik içerik beyanı (gerekiyorsa)
- [ ] Dil tutarlı
- [ ] Özel küçük resim yüklendi
- [ ] Başlık kalıp değil, 60 karakter altı
- [ ] Açıklama özgün, 3–5 hashtag
- [ ] İlk 1–3 saniye hook, intro yok
- [ ] Altyazı var
- [ ] Ses seviyesi normal
- [ ] Arama testinde çıkıyor

**Otomasyon**
- [ ] Senaryonun ilk 3 cümlesi elle yazıldı
- [ ] Konu için "kim, ne zaman, neden izler" cevaplandı
- [ ] Stok+TTS+slayt formatından çıkıldı
- [ ] Günde en fazla 1 Shorts, haftada 1–2 uzun video
- [ ] Yayın saati hedef kitleye göre
- [ ] Yayın sonrası yorum/dış paylaşım yapılıyor

**Haftalık**
- [ ] Gösterim → CTR → tutma hunisi okundu
- [ ] Takip tablosu dolduruldu
- [ ] Bir deney başladı / bitti, sonucu yazıldı

---

## 12. Kaynaklar

- YouTube Yardım — YouTube Partner Programı ve "özgün olmayan içerik" politikası: https://support.google.com/youtube/answer/1311392
- YouTube Yardım — Değiştirilmiş veya sentetik içerik beyanı: https://support.google.com/youtube/answer/14328491
- YouTube Data API — Video kaynağı (`status.selfDeclaredMadeForKids`, `privacyStatus`, dil alanları): https://developers.google.com/youtube/v3/docs/videos
- YouTube Data API — Doğrulanmamış projelerden yüklenen videoların "özel" kilitlenmesi: https://developers.google.com/youtube/v3/revision_history
- TechCrunch (20 Temmuz 2026) — YouTube'un özgün olmayan içerik politikasını üç kategoriyle netleştirmesi: https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/
- Google Trends (Türkiye): https://trends.google.com/trends/?geo=TR

---

## 13. Delta Ledger — kanal denetimi notları (2026-08-26)

Bu bölümdeki bulgular, `/channels/delta_ledger/diagnosis` sayfası + doğrudan
YouTube API sorgularıyla canlı doğrulandı (Mind Patterns denetimiyle aynı
gece). Rehberin genel çerçevesini bu kanala özel gerçek verilerle
somutlaştırıyor.

### 13.1 Doğrulanmış ve düzeltilmiş

- **Kanal ülkesi TR → US olarak düzeltildi.** İçerik tamamen İngilizce,
  ABD iş/teknoloji haberleri hedefliyor; `brandingSettings.channel.country`
  hâlâ kanal oluşturma anındaki varsayılan (TR) değerdeydi. `channels.update`
  `part=snippet`'i reddediyor (`ERROR_PART_UNEXPECTED`) — `country` alanı
  GET'te `snippet` altında görünse de yazma işlemi `brandingSettings`
  üzerinden yapılmalı (`shared/youtube_client.py`'nin `apply_channel_country`
  metodu, `apply_channel_keywords` ile aynı merge-first deseni).
- **İlk video (`c214112b`, "Why AI Call-Center Layoffs...") artık YouTube'da
  görünmüyor.** DB'de gerçek bir `youtube_video_id` (`JxIlDd7pQJg`) kayıtlı
  ve state=UPLOADED, ama `videos.list` bu ID için boş dönüyor — video
  silinmiş görünüyor. Kanal sahibi mi sildi, yoksa işleme hiç girmeden mi
  düştü, doğrulanmadı. **Kanal sahibine sorulmalı.**
- **Yorum motoru çalışıyor, kullanılmıyor.** İkinci video
  ("Why YouTube Just Quietly Admitted Its View Counts Are Fake",
  `9gENarhO74s`) üzerinde 1 gerçek yorum var (@tpbungholeYT: "They
  literally did false advertisement with this update.") — videonun
  tezine katılan, olumlu bir etkileşim. Henüz yanıtlanmadı.

### 13.2 Değerlendirilen ama henüz karara bağlanmayan: içerik sütunu değişikliği

Bir üçüncü parti "AI Coach" aracı (muhtemelen vidIQ), kanalın yeni bir
içerik sütununa ("financial mechanics of the AI boom" — kazanç
çağrıları, SEC dosyaları, Nvidia'nın OpenAI'a finansman desteği, "circular
financing" tartışması) odaklanmasını önerdi ve 6 videoluk bir başlatma
planı çıkardı.

**İki önemli çekince, karar vermeden önce göz önünde bulundurulmalı:**

1. **Bu öneri, kanalın mevcut, bilinçli olarak belgelenmiş editoryal
   kapsamıyla doğrudan çelişiyor.** `config/channels/delta_ledger/sources.yaml`
   (2026-08-22 kararı): *"Financial markets/investing is explicitly OUT
   OF SCOPE - a distinct specialty, deliberately kept off this channel...
   the lens here is always 'what is actually happening in tech,' never
   'what should you invest in.'"* Önerilen sütun ("kazanç çağrıları",
   "kısa pozisyon tezleri", "borç yapısı") tam olarak bu çizilen sınırın
   dışında kalıyor. Bu, kanal sahibinin bilerek bu sınırı geri almak
   istediği bir karar olabilir — ama sessizce üzerine yazılmamalı,
   açıkça onaylanmalı.
2. **Aracın kendi verdiği arama hacmi rakamları bir kez zaten hatalı
   çıktı** (araç kendi konuşmasında "I described pulling data without
   actually doing it" diyerek ilk seti geri çekti, ikinci seti "gerçek"
   diye sundu). İkinci setin de bağımsız doğrulanmadan (Google
   Trends/Keyword Planner gibi ayrı bir kaynaktan) plana temel
   yapılması riskli — rehberin kendi Bölüm 6.3'ü zaten "talep testi"ni
   YouTube arama çubuğu + Google Trends + rakip yorumlarından, tek bir
   araca güvenmeden yapmayı öneriyor.

**Önerilen yol:** kanal sahibi editoryal kapsam değişikliğini bilerek
onaylarsa, `sources.yaml`'daki "OUT OF SCOPE" notu güncellenip yeni ADR
yazılır (CLAUDE.md madde 8), script_gen/idea_gen promptları buna göre
revize edilir — ama bu, tek bir üçüncü parti aracın önerisiyle otomatik
yapılmadı.

---

*Son güncelleme: 26 Ağustos 2026. Studio arayüz adları ve politika detayları değişebilir; şüphede kaldığında resmi YouTube Yardım sayfalarını esas al.*
