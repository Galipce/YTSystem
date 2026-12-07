# AI dizi kanalı — araştırma raporu (2026-12-06)

> youtube-strategist ajanının kaynaklı raporu. Kanal verileri 2026-12-06'da yt-dlp + RSS ile çekildi
> (YouTube Data API kotası harcanmadı); politika bölümü YouTube'un resmi sayfalarına dayanır. Görüntülenme
> sayıları o günün kümülatif değerleridir. Karar sahibi: kanal sahibi.

**Doğrulanamayanlar:** (a) kazanan kanalların hareketli video mu yoksa hareketlendirilmiş sabit görsel mi
kullandığı — sıfır maliyet sorusu için kritik bilinmeyen; (b) kanalların izleyici coğrafyası ve RPM'i
(yalnızca sahiplerinin Studio'sunda görünür).

## 0. Özet karar

**Koşullu "evet".** İlk pilot formatı: **ABD yetişkinlerine yönelik, anlatıcı ağırlıklı, sabit kadrolu drama
dizisi** — her bölüm kendi içinde kapanır, sezon boyunca hafif bir ana yay akar; 15–25 dk bölümler, stilize
ve hafif hareketlendirilmiş görseller, Magpie TTS ile çok sesli seslendirme.

BR-11 skoru bugün **68/100** (eşik 70). ≥70'e giden sıfır maliyetli doğrulama yolu §4.2'de; o geçmeden pilot
başlamaz. Saf "AI anime/bilimkurgu destanı", gerçekçi insanlı AI romans ve kedi/hayvan hikâyeleri: **hayır**.

## 1. Format kanıtı

### 1.1 Pazarın taban oranı
- GhostCut H1 2026 raporu (satıcı raporu, GrowData kütüphanesi; ihtiyatla): YouTube'da 9.227 ShortDrama kanalı.
  2026 yeni içeriklerinde video başına ortalama izlenme: canlı çekim 95.871 · AI destekli canlı çekim 41.956 ·
  **AI çizgi/komik stili 5.815 (medyan 2.854)**.
- Kanalların %74,6'sı en alt (D) katmanda, yalnızca 13'ü (%0,14) S katmanında; son altı ayın büyümesinin
  %68,2'si yeni kanallardan, ilk 10 kanal izlenmelerin yalnızca %3,3'ünü alıyor (dağınık pazar). %93,4'ü yatay format.
- İngilizce yorumların %26,5'i olumsuz: AI'ya tepki gerçek.

### 1.2 Kanal verisi (2026-12-06, yt-dlp + RSS)

| Kanal (format) | Abone | Kadans | Son videoların izlenmesi | Süre |
|---|---|---|---|---|
| Gossip Goblin — tek seferlik AI kısa filmler, ortak "garip dünya" evreni | 1.620.000 | ~2,7/hafta | 135K – 4,26M (medyan ~650K) | çoğu kısa |
| Neural Viz — sabit karakterli mockumentary/komedi evreni | 237.000 | 2026'da 2 video | 54K – 454K | 1,5–11 dk |
| CA Daily English — sabit karakter "Leo", A2 İngilizce hikâyeleri (Education) | 37.800 | ~1,6/gün | 346K – 1,04M (medyan ~540K) | 35–57 dk |
| Nightfall Drama — ABD yetişkinlerine anlatılı intikam/iyilik dramaları (antoloji) | 146.000 | uzun video + 3 dikey kesit | 49K – 6,4M | 30–58 dk |
| Sapphic Desire — AI GL romans dizisi, gerçekçi insanlar | 21.200 | ~2/hafta | bölümler 24K–164K; "Full Ep 1-2-3" derlemeleri 154K/205K/408K | 8–11 dk |
| Secret Hearts Studio — AI GL dizisi | 34.100 | ~3/hafta | 47K – 178K | 8–12 dk |
| Silver Blush — AI GL dizisi | 6.480 | yeni | Bölüm 1: 412K | ~8 dk |
| BigFootBoyz VLOGS — sabit karakter, numaralı vlog | 145.000 | ~1,3/ay | 22K – 475K | 10–20 dk |
| LAKSHVEDA AI VFX — Hint mitolojisi dizisi | 37.100 | sezon bazlı | S3 B1 863K, B2 3,13M | ~25 dk |
| Lord Skiff, *SPOOKS* — özgün canavar avcısı dizisi | 31.100 | ~haftalık | B1 287K → B2 354K → B3 125K → B4 100K; derleme 1,47M | 21–27 dk |
| Ogini Studios — Nijeryalı AI bilimkurgu | 20.900 | düzensiz | sezon derlemesi 601K, pilot 396K, diğerleri 1,7–8,6K | 7–68 dk |
| Golden Realms, *The Awakening* — fantastik destan | 6.160 | ~2/ay | B2 87K, B3 14,6K, B4 279K, B6 96K, B7–B10 9–16K | ~25 dk |
| REVIVAL_365, *SHUGOTAI* — özgün AI anime | 923 | ~2/ay | B1 43,7K → 15K → 8,1K → 9,2K; tanıtım Shorts'ları 105–553 | ~17 dk |
| The NEOM Cycle — bilimkurgu dizisi | 4.690 | ~2/hafta | B1 114K → B2 31K → B3 13K → B4 3,4K | 6–57 dk |
| Art In Tale — AI sitcom | 3.820 | düzensiz | S1B1 5,2K → S1B2 834 | ~9 dk |
| PawHaven Stories — "Mama Cat & Ginger Kitten" | 2.130 | günlük | 10K – 81K | 3–13 dk |

### 1.3 Kazananların ortak noktaları
1. **Sıkı ardışık süreklilik bölüm izlenmesini eritir** (B2/B1: NEOM %27, SHUGOTAI %34). **Bağımsız bölüm + sabit
   kadro** (Neural Viz, Bigfoot, Leo, Nightfall) sistematik erime göstermez: her bölüm giriş kapısıdır.
2. **Derleme ve pilot videoları taşır** (Ogini sezon derlemesi 601K, SPOOKS derlemesi 1,47M, "Full Ep 1-2-3" 408K).
3. **Önceden var olan tür açlığı, "AI" yeniliğinden belirleyicidir** (GL romans, Hint mitolojisi, İngilizce
   öğrenenler, ABD'li yaşlı izleyicinin dramaları). Genel "AI dizisi" bilimkurgu/fantastik işler kırılgandır.
4. **Gövde long-form, Shorts huni.** İçeriksiz tanıtım Shorts'ları çalışmıyor (REVIVAL: 105–553).
5. **Başlık iki kalıp:** "dizi adı + bölüm no + tür etiketi" ya da vaat taşıyan öncül cümlesi.
6. **Kitle oluşunca gelir çeşitlenir** (üyelik, Patreon).
7. **Uyarı:** *Fruit Love Island* (2–4 dk × 28 bölüm) 300M+ izlenmeye ulaştı, "AI slop" diye eleştirildi, TikTok
   bölümleri kaldırmaya başladı, dizi 15 gün sonra (2026-03-28) durdu.

## 2. Politika riski

### 2.1 Resmi metin (channel monetization policies, support.google.com/youtube/answer/1311392)
- **İzinli:** *"Similar content, like a series following a set of characters across episodes"*; *"Same intro and
  outro for your videos, but the bulk of your content is different"*; kendi icat ettiğin karakter ve anlatıyı AI
  ile görselleştirmek — son ürün yaratıcının vizyonunu ve değerini göstermeli.
- **Yasak:** *"templated storylines … with minimal or no narrative"*; *"AI-generated content made with generic or
  unoriginal templates giving the impression of mass production"*; bağlantısız AI kliplerini dikmek; abartılı
  sıkıntıdaki hayvan sahnelerinin tekrarı; anlatısız şiddet/kayıp temaları.
- **İnceleme neye bakar:** ana tema, en çok izlenen ve en yeni videolar, izlenme süresini taşıyanlar, başlık/
  thumbnail/açıklama, Hakkında bölümü.
- **Uygulama:** Mohan'ın 2026 mektubu "AI slop" ile mücadeleyi öncelik ilan etti; Ocak 2026'da 16+ slop kanalı
  kapatıldı (Tubefilter, 2026-01-29).

### 2.2 AI beyanı (support.google.com/youtube/answer/14328491)
Beyan yalnızca **gerçekçi** içerik için zorunlu; animasyon/stilize içerik zorunlu değil. **BR-6 daha katıdır:**
sentetik ses için `containsSyntheticMedia=true` korunur.

### 2.3 YPP eşiği (blog.youtube)
1 Şubat 2027'den itibaren yeni başvuranlar: **365 günde 8.000 izlenme saati** veya **90 günde 20M Shorts
izlenmesi**. 20 dk bölüm, %35 izlenme oranı → izlenme başına ~7 dk → yılda ~68.600 izlenme; haftada 2 bölümle
bölüm başına ortalama ~660. Shorts yolu gerçekçi değil: format long-form olmalı.

### 2.4 Yap / yapma
**YAP:** series bible (karakter kartları, evren kuralları, sezon yayı), Hakkında ve playlist'ler bunu yansıtsın ·
her bölüm kendi çatışması ve çözümüyle; varyasyon olay örgüsünde (invariant 2b) · kurgu/tempo/kamera dili bölüme
göre değişsin, intro/outro sabit olabilir · Shorts bölümden kesilsin ve Related Video ile bağlansın · açıklamada
süreç dürüstçe anlatılsın, `containsSyntheticMedia=true`.
**YAPMA:** aynı başlık şablonuyla günde çok yükleme · başka kanalların ortak karakter kalıpları ("Mama Cat & Ginger
Kitten" tipi, "poor kitten" sıkıntı teması yasak örneğe denk) · mevcut bir dizinin/IP'nin karakterleri ya da
görünümü · gerçek kişilerin gerçekçi deepfake'i · sağlık/finans/hukuk tavsiyesi veren AI "uzman" karakter ·
çocuklara hitap eden karakterler (made-for-kids) · odakta AI müzik (TechCrunch, 2026-12-05).

## 3. Sıfır / düşük maliyetli üretim

| Adım | Ücretsiz/ucuz seçenek | Kalite sınırı | Mevcut pipeline | Bölüm başı maliyet |
|---|---|---|---|---|
| Senaryo + series bible | NIM `nemotron-3-super` | Uzun bağlamda süreklilik hatası; bible + bölüm özeti beslenmeli | `idea_gen` → bölüm planlayıcı; `script_gen` için konuşmacı etiketli yeni prompt sürümü | $0 |
| **Karakter tutarlılığı (asıl zor problem)** | Karakter başına bir referans sayfası, sahne başına 1–3 referansla düzenleme: Kie nano-banana edit ~$0,02/görsel. FLUX.1 Kontext [dev] build.nvidia.com'da var ama API Trial şartları + BFL ticari lisans. Qwen-Image-Edit ~40GB VRAM, VPS'te olmaz | Yüz kayması sürer. Gözleme dayalı ucuz çözümler: stilize çizim, ayırt edici siluet/renk kodu, insan-dışı tasarım, az yakın plan | `asset_gen`'e referanslı düzenleme modu | 40–60 görsel → **$0,80–2,40** |
| Hareket | ffmpeg zoompan/parallax (ücretsiz). Kie Kling ~$0,07/sn (20 dk ≈ $84) | Lip-sync yok → format anlatıcı ağırlıklı | `assembler` olduğu gibi | $0 |
| Çok karakterli ses | NVIDIA Magpie TTS: 13 ses, 7 duygu stili (26.10 dokümanı) | Kaba duygu; anlatıcı + 2–4 karakter yönetilebilir | TTS adaptörü, konuşmacı etiketine göre ses | $0 |
| Müzik/SFX | YouTube Audio Library, Pixabay | Jenerik; tema müziği sabit kalabilir | Pixabay entegrasyonu | $0 |
| Montaj/Shorts/thumbnail/metadata | ffmpeg, Shorts kesimi, Kie thumbnail, `metadata_gen` | — | Mevcut; playlist + "Bölüm N" eklenmeli | ~$0,02–0,04 |

**Toplam:** bölüm başı ~$1–3, 10 bölümlük pilot ~$10–30 (tek ücretli kalem Kie). Cost principle gereği kanal için
aylık tavanlı ADR; öneri **$15/ay**.

**Kritik çakışma — `originality_gate`:** dizide karakter adları/mekân/ton bilerek tekrarlanır; senaryo embedding
benzerliği yapısal olarak yüksek çıkar ve meşru bölümler bloklanır. Kapı gevşetilmez (invariant); **ölçülen şey
değişmeli** (sabit bible öğeleri maskelenip olay örgüsü/beat özeti üzerinden benzerlik). Ayrı spec + ADR.

**Açık yasal soru — NVIDIA API Trial şartları:** build.nvidia.com erişimi "NVIDIA API Trial Terms"e tabi; NVIDIA
forumunda bir temsilci üretim kullanımının NVIDIA AI Enterprise lisansı gerektirdiğini yazmış. **Mevcut iki
kanalın** metin/TTS hattını da etkiler. Asıl metin doğrulanamadı → `docs/open-questions.md` #9.

**Claude skill'leri:** "Claude + MCP ile AI sitcom/animasyon" videolarına ilgi var (10K–272K), ama hangi skill'in
hangi aşamanın yerine geçeceğine dair doğrulanmış veri yok → spec başına karar.

## 4. Öneri

### 4.1 BR-11 skorları (0–100)

| Aday | Talep 25 | Rekabet 20 | RPM/geo 20 | Üretilebilirlik 15 | Politika (ters) 10 | Çok dil 10 | **Toplam** |
|---|---|---|---|---|---|---|---|
| **A. Sabit kadrolu anlatılı drama, ABD yetişkin, bağımsız bölüm + sezon yayı** | 18 | 12 | 12 | 12 | 6 | 8 | **68** |
| B. Yetişkin İngilizce öğrenenler için hikâye dizisi | 20 | 12 | 8 | 13 | 7 | 6 | 66 |
| C. Mockumentary/komedi evreni | 15 | 14 | 8 | 6 | 9 | 5 | 57 |
| D. Gerçekçi insanlı AI romans | 20 | 12 | 8 | 5 | 5 | 8 | 58 |
| E. Kedi/hayvan duygusal hikâyeleri | — | — | — | — | politika örneğiyle çakışır | — | **elendi** |

Gerekçeler: A talep — Nightfall 146K abonede 1,2M–6,4M, küçük dizi kanalları 50–400K; taban oran (5.815) puanı
düşürür. A rekabet — 9.227 kanal ama %74,6 D katmanı, büyümenin %68'i yeni kanallardan. A RPM — kaynaklar
tutarsız (autonolab β: Storytelling $6,6, AI Storytelling $11,2). A üretilebilirlik — anlatıcı + sabit görsel
mevcut hattın doğal formatı. A politika — "karakter takip eden dizi" açıkça korunuyor, ama tür en çok taranan
profil. B — en güçlü talep kanıtı ama düşük RPM'li coğrafya olasılığı, verisi yok. C, D — sıfır maliyetle
üretilemez (performans aktarımı / gerçekçi video + lip-sync).

### 4.2 A'yı ≥70'e taşıyan yol (pilottan önce, sıfır maliyet)
Bir alt-tür seç (ör. tek kasabadaki gece vardiyası çalışanları; bir apartmanın sakinleri — mevcut hiçbir dizinin
kurgusu/karakteri/görünümü değil). O alt-türün arama sonuçlarını yt-dlp ile tara. **Kriter:** ilk 30 sonuçta
≥20 farklı kanal ve 50K altı aboneli en az 3 kanalda izlenme/abone ≥5x outlier → rekabet 12→14, toplam **70**.
Sağlanmazsa pilot başlamaz, sıradaki alt-tür denenir.

### 4.3 Pilot tasarımı
- **Ön koşullar:** §4.2 ≥70 · `originality_gate` dizi uyarlaması (ADR) · Kie için $15/ay tavanlı ADR · NIM
  şartları açık sorusu kayıtlı · yeni kanal ayrı `channels` satırı ve kendi in-flight hedefiyle (öncelik 1
  mevcut kanallar; onların kapasitesini yemez).
- **Kapsam:** 10 bölüm (BR-11); bible + 10 bölümlük beat sheet ilk yüklemeden önce; ilk 4 bölüm yayından önce hazır.
- **Kadans:** haftada 2 bölüm (ABD prime time) + bölüm başına 2 dikey kesit; ~6 yükleme/hafta, 5 hafta.
- **Bölüm yapısı:** 15–25 dk; ilk 15 sn'de bölümün çatışması (BR-16); her bölüm kapanır, ana yay için 1 açık
  döngü; 5. bölümden sonra "Bölüm 1–5" derlemesi.
- **Başarı (+7 gün, BR-10)** — tasarım kararı, YPP matematiğinden türetildi: bölüm başı 7 günlük izlenme medyanı
  ≥1.000 · en az 1 bölüm ≥10.000 · ortalama izlenme oranı ≥%35 · B(n+1)/B(n) medyanı ≥0,5 · 10. bölümde ≥300 abone.
- **Kill:** 6. bölümde medyan <150 ve hiçbir bölüm 1.000'i geçmemiş → dur · üst üste 3 bölümde izlenme oranı
  <%20 → format durur · herhangi bir inauthentic/reused uyarısı veya videoların >%30'unda sınırlı reklam →
  derhal duraklat · Kie harcaması >$15/ay → dur, ADR yeniden değerlendirilir.

### 4.4 Ana riskler
1. Taban oran (AI çizgi stili ortalama 5.815, medyan 2.854); mevcut iki kanal long-form'da ~0 izlenme — 2026-08-20
   raporunun kök nedeni (talep hedeflemesi, başlık dili) çözülmeden yeni kanal aynı hatayı tekrarlar.
2. Hareketli video vs sabit görsel bilinmeyeni — pilotun asıl test ettiği hipotez.
3. Karakter kayması ve "özensiz AI" algısı.
4. Anlatılı drama türü kitlesel üretim profiline yakın; ayırt edici olan bible, gerçek olay örgüsü varyasyonu,
   düşük hacim.
5. YPP 8.000 saat eşiği (2027-02-01).
6. NIM deneme şartları — tüm sistemi ilgilendiren yasal belirsizlik.
7. `originality_gate` yanlış kalibrasyonu.

## Kaynaklar
- YouTube channel monetization policies: https://support.google.com/youtube/answer/1311392
- Disclosing use of altered or synthetic content: https://support.google.com/youtube/answer/14328491
- Determining if your content is made for kids: https://support.google.com/youtube/answer/9528076
- YPP updates 2027: https://blog.youtube/news-and-events/youtube-partner-program-updates-2027-new-opportunities-earn/
- Made on YouTube 2025: https://blog.youtube/news-and-events/generative-ai-creation-tools-made-on-youtube-2025/
- Bloomberg, AI slop a top priority in 2026: https://www.bloomberg.com/news/articles/2026-01-21/youtube-ceo-says-battling-ai-slop-a-top-priority-in-2026
- Tubefilter, AI slop crackdown (2026-01-29): https://tubefilter.com/2026/01/29/youtube-ai-slop-channel-crackdown-bans/
- Kapwing, AI Slop Report: https://www.kapwing.com/blog/ai-slop-report-the-global-rise-of-low-quality-ai-videos/
- TechCrunch, "fully AI" tracks and subscription payouts (2026-12-05): https://techcrunch.com/2026/12/05/youtube-says-its-cutting-off-fully-ai-tracks-from-subscription-payouts
- GhostCut, H1 2026 AI ShortDrama report: https://jollytoday.com/youtube-ai-short-drama-report-2026-06/
- OutlierKit, Vertical micro drama: https://outlierkit.com/resources/vertical-micro-drama-youtube-shorts/
- Wikipedia, Fruit Love Island: https://en.wikipedia.org/wiki/Fruit_Love_Island
- WIRED profile (Neural Viz), republished: https://streamingmeme-main.vercel.app/articles/the-future-of-ai-isnt-just-slop-wired
- Kie.ai pricing: https://kie.ai/pricing
- NVIDIA, FLUX.1 Kontext dev: https://build.nvidia.com/black-forest-labs/flux_1-kontext-dev.md
- NVIDIA, Magpie TTS voices (26.10): https://docs.nvidia.com/nim/speech/26.10.0/tts/voices.html
- NVIDIA forum, trial API use: https://forums.developer.nvidia.com/t/clarification-on-trial-api-use/334275
- the-decoder, Qwen image edit consistency: https://the-decoder.com/qwen-updates-image-editing-model-with-better-character-consistency/
- autonolab, RPM by niche (β): https://blog.autonolab.com/blog/2026-09-07-youtube-rpm-by-niche-98-faceless-niches-data/
- Channel data (yt-dlp + RSS, 2026-12-06), `https://www.youtube.com/channel/<id>`: Neural Viz `UCC84bgs01Qv2S7byU2rUYig`,
  Gossip Goblin `UC4oOA0pU7YvHPGOHubo2chg`, CA Daily English `UCAhO1nYlhTbGcV2j8xdPe6A`, Nightfall Drama
  `UCLWaAExPB3GJRgJNW6FdMRw`, Sapphic Desire `UCA4jJCzbT1qZszbJpRzpnew`, Secret Hearts Studio `UCkXgQPBoEt7auLupQbfGn_g`,
  BigFootBoyz VLOGS `UCHIGAyUR5t3TErUSv1bfwqw`, Lord Skiff `UCGhZcikrJuNvwaWT3V0rv7A`, Ogini Studios
  `UCU-Wd2z0aepr6VKApZmPRWA`, Golden Realms `UCugPV_929PR2TuMlZfITiAg`, REVIVAL_365 `UCVOGudCTISSzM9Tlfh6jCmw`,
  The NEOM Cycle `UCa3-po2N-94Tl-sLi9R8vQA`, LAKSHVEDA `UCV5dX0EYUjkdbGm4eKD1PrQ`, PawHaven `UCu50KpE0kKpIoKaJZhMgsEg`
