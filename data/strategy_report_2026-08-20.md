# Strategy Synthesis — 2026-08-20

## Karşılaştırma: içerideki niş skorları vs. dışarıdan pazar araştırması

İki bağımsız kaynak var, ikisi de farklı bir öneri veriyor — ve üçüncü, daha acil bir bulgu her ikisinin de önüne geçiyor.

| Kaynak | Yöntem | Öneri |
|---|---|---|
| **İçerideki `niche_analyzer`** | Kendi skorlama modelimiz (talep + rekabet + RPM + üretilebilirlik + politika riski + çok dillilik) | **Finance Markets Daily** — AU 78.8, US 76.8, CA 74.8 (üçü de pilot eşiği 70'in üzerinde) |
| **Dışarıdan araştırma (youtube-strategist agent, gerçek YouTube verisiyle)** | 19 aday nişi gerçek arama/izlenme/rakip verisiyle test etti | **"AI Reality Check"** — AI ekonomisi/işlerin geleceği, karşı-anlatı gazeteciliği formatında. Economy Media (133K abone) kanalının 5M-15M abonelik devleri 13-170x farkla geçtiğini gösteren somut kanıtla destekleniyor |

**Bu ikisi neden farklı?** İçerideki model "finans" gibi geniş bir kategoriyi RPM/talep üzerinden puanlıyor ama *o kategoride kim kazanıyor* sorusuna bakmıyor. Dışarıdaki araştırma tam tersini yaptı: view-per-subscriber (outlier ratio) ile "izleyici mevcut kanallardan kaçıyor mu" sinyalini ölçtü ve AI-ekonomi nişinde 133K'lık bir kanalın 15M'lik devleri geçtiğini bulup buna odaklandı. İkisi de meşru sinyal, birbirini geçersiz kılmıyor — biz konuyu (finans vs AI-ekonomi) ile alt-açıyı (hangi spesifik format/anlatı kazanıyor) karıştırmamalıyız. Aslında "AI Reality Check" büyük ölçüde bir **finans/ekonomi alt-nişi** — ikisi çelişmiyor, dışarıdaki araştırma içeridekini spesifikleştiriyor.

## Daha acil bulgu: mevcut kanal (Mind Patterns) şu an sıfır dağıtım alıyor

Yeni bir niş tartışmasından önce bunu görmek lazım — kanal denetimi (rapor §6) şunu buldu:

- **1 abone**, kanal ~1 haftadır aktif
- 11 long-form videonun **5'i tam olarak 0 izlenme**, hiçbiri 5'ten fazla değil
- Shorts izlenmeleri çöküyor: eskiden yeniye 984 → 1600 → 1 → 72 → 132 → 22 → 1 → 13 → 686 → 1 → 2
- Haftada 22 video (11 long + 11 Shorts) yükleme temposu, CLAUDE.md §2'nin kendi risk eşiğinde ("günde 20 video = risk sinyali" mantığına yakın)
- Kök sebep dağıtım eksikliği değil, **talep hedefleme hatası**: "bowlby phases of attachment" gibi akademik terimlerle başlıklandırılmış videolar hiç aranmıyor; kanal "transactional analysis ego states" için #2 sırada ama bu sorguyu kimse aramıyor

**Sonuç:** yeni bir niş/kanal tartışması, mevcut kanalın neden hiç izlenmediğini çözmeden anlamsız — aynı hatalar yeni kanalda da tekrarlanır.

## Önerilen sıra

1. **Yükleme durdur** — mevcut tempo hem politika riski hem de sinyal kirliliği yaratıyor (her video "başarısız" olarak öğreniliyor ama gerçek sebep başlık/thumbnail, içerik kalitesi değil).
2. **Başlıkları semptom-diline çevir** (rapor §6.4 — "Bowlby Phases of Attachment" yerine "Why You Keep Checking Their Profile at 2AM" gibi), thumbnail metin konumunu düzelt (alt-orta yerine alt-sol, süre etiketiyle çakışmasın), tek bir vurgu rengi kilitle.
3. **Alt-niş playlist'lerini kur** (`config/sub_niches.yaml` zaten var, kanalda hiç playlist yok).
4. Bunlar düzeldikten ve gerçek bir sinyal alındıktan sonra — **Finance Markets Daily / "AI Reality Check" pilotunu** ayrı bir kanal olarak değerlendir (CLAUDE.md'nin kendi kuralı: skor ≥ 70 → 10 videoluk pilot).

---

# Detaylı Araştırma Raporu (youtube-strategist agent, 2026-08-20)

**Yöntem notu:** aşağıdaki her rakam 2026-08-20'de `yt-dlp` ile canlı çekildi (YouTube arama + kanal + video başına metadata + transkript + thumbnail dosyaları) — hafızadan veya üçüncü taraf tahminlerden değil.

## 1. Niş Keşfi

### 1.1 Ölçülen veri

19 aday faceless kategori gerçek arama sorgularıyla test edildi, medyan izlenme + arz yoğunluğu kaydedildi:

| # | Aday niş | Medyan izlenme (üst sonuçlar) | Farklı kanal / sonuç | Okuma |
|---|---|---|---|---|
| L | Food-industry / "how it's made" | 2,743,955 | 24/30 | Talep büyük ama TV markalarının elinde — faceless için ulaşılamaz |
| A | Havacılık/deniz kazası adli analizi | 1,684,678 | 18/30 | Yüksek talep, yoğun arz — ama izleyici AI'ya düşman |
| F | "Vücuduna ne olur…" | 1,616,692 | 21/30 | Yüksek talep, tıbbi iddia riski + doygunluk |
| SLEEP-ADJ | Uyku/ambiyans long-form | 979,215 | 26/44 | En yüksek watch-time kaldıracı, en yüksek politika riski |
| C | Dolandırıcılık hikayeleri | 744,439 | 28/30 | Güçlü, parçalı |
| J | Siber olay belgeselleri | 703,055 | 19/30 | Yoğun arz, yüksek RPM, hit-odaklı varyans |
| B | Kurumsal çöküş vaka analizleri | 513,152 | 21/30 | Sağlam, orta doygun |
| **AI-JOBS** | **AI ve işlerin geleceği** | **417,522** | **37/44** | **Kimse sahiplenmemiş — bkz 1.2** |
| M | "Uyku için tarih" formatı | 378,878 | 14/30 | En zayıf arz, aktif altın çağ |
| K | Tıbbi vaka açıklayıcılar | 391,250 | 30/30 | Tamamen parçalı |
| G | Ekonomi-çöküş açıklayıcılar | 284,518 | 14/15 | Dar |
| AI-ECON2 | AI balonu / veri merkezi ekonomisi | 267,628 | 42/45 | AI-JOBS ile aynı kategori, parçalanmayı doğruluyor |
| D | AI otomasyon eğitimleri | 213,144 | 22/30 | En yüksek RPM ama uzmanlık gerektiriyor |
| H | Tüketici para mekanikleri | 126,606 | 28/30 | Düşük medyan |
| I | ABD emeklilik / Medicare | 62,823 | 21/30 | En yüksek RPM bandı, düşük medyan |
| PSY | Psikoloji açıklayıcılar *(mevcut nişiniz)* | **42,994** | 35/45 | **Ölçülen en düşük medyan** — bkz §6 |

### 1.2 Belirleyici sinyal: her nişte gerçekte kim kazanıyor

Medyan izlenme talebi gösterir. **Abone başına izlenme, izleyicinin mevcut kanallardan ayrılmaya istekli olup olmadığını gösterir.**

| Kanal | Abone | Video | İzlenme | Outlier oranı |
|---|---|---|---|---|
| **Economy Media** | 133,000 | "How AI Became More Expensive Than The Workers It Replaced" | 2,341,868 | **17.6x** |
| **Economy Media** | 133,000 | "Why Tech Companies Are Quietly Cancelling AI Data Centers" | 1,594,734 | **12.0x** |
| How Money Works | 1,740,000 | "If AI Takes All Of Our Jobs…" | 3,214,849 | 1.8x |
| GEN | 791,000 | "Why Everyone Wants You To Believe AI is a Bubble" | 1,033,125 | 1.3x |
| Mark Tilbury | 8,830,000 | "The AI Bubble Is On The Verge Of Collapse" | 6,066,069 | 0.7x |
| ColdFusion | 5,230,000 | "Why Building AI Data Centres Isn't Working Anymore" | 1,440,496 | 0.3x |
| The Infographics Show | 15,500,000 | "The 7 Trillion AI Gamble Is Failing" | 1,563,704 | 0.1x |

133K abonelik bir faceless kanal, aynı konuda 5M-15M abonelik devleri 13-170x farkla geçiyor. Economy Media'nın son 14 videosu (hepsi 8-13 dk):

- 2,300,000 — "How AI Became More Expensive Than The Workers It Replaced"
- 1,500,000 — "Why Tech Companies Are **Quietly** Cancelling AI Data Centers"
- 662,000 — "Why Companies Are **Quietly** Rehiring Software Engineers"
- 174,000 — "Why Is OpenAI Turning Into a Total Disaster?"
- 96,000 — "Why All 'AI Layoffs' Are Actually a Big Lie"
- 69,000 — "Why the AI Bubble is Worse Than You Think"
- 44,000 — "AI Fails 96% of Times, Study Says"
- 6,400 — "Why Women Are Choosing Blue-Collar Jobs Over College"

**Bir kanal, bir format, bir ekip içinde 360x fark.** Kazananların ortak yapısı: *somut, isimlendirilmiş bir aktör, kamuoyu anlatısının tersini sessizce yapıyor.* Kaybedenler: genel kıyamet ("Worse Than You Think"), çıplak istatistik ("Fails 96%"), veya konu dışı.

### 1.3 Reddedilen iki niş

**Uyku/uzun-form tarih**: en zayıf arz (14 kanal/30 sonuç), en aşırı outlier oranları (Dreamoria 65x). Liderler açıkça AI-üretimli (açıklamalarında `autotube.pro` gibi araçlar linkli). **Reddedildi** çünkü YouTube'un Inauthentic Content politikasının hedeflediği tam profil, CLAUDE.md §2 ile doğrudan çelişiyor.

**Felaket/olay adli analizi**: en yüksek talep (medyan 1.68M) ama **izleyici kitlesi açıkça AI-düşmanı.** Brick Immortar (399K abone, 4.71M izlenme) açıklamasında: *"BRICK IMMORTAR uses ZERO Ai tools"* yazıyor. AI-karşıtlığın rekabet avantajı olduğu bir nişi seçmek, AI-üretim hattı için stratejik intihar.

### 1.4 Üst öneri (Görev 2-5'e taşındı)

> ### **"AI Reality Check" — AI ekonomisi ve işlerin geleceği, karşı-anlatı gazeteciliği olarak.**
> *Her bölüm: AI'nin ne yaptığını iddia ettiği ile ölçülebilir şekilde ne yaptığı arasındaki somut, isimlendirilmiş, doğrulanabilir fark.*

**(a) Temel talep nedeni:** AI, 2026'da her bilgi işçisinin doğrudan finansal çıkarının olduğu, resmi anlatı ile yaşanan deneyimin görünür şekilde ayrıştığı tek makro hikaye.

**(b) En uygun faceless format:** Veri odaklı sesli belgesel, 9-13 dk. Hareketli grafik (capex eğrileri, iş ilanı endeksleri, token fiyatlandırması) + ekran görüntüsü belgeler + sınırlı AI-üretimli sahne görselleri. **Kritik kısıt:** Economy Media'nın 2.3M'lik videosu ~%35 yayın haberi klibi kullanıyor — YTSystem bunu CLAUDE.md §2 altında kullanamaz. Yerine belge-ve-grafik montajı (kaynak atıflı başlık kartları, animasyonlu veri) — daha ucuz, tamamen orijinal.

**(c) Fırsat penceresini doğrulayan sinyaller:**
1. Arz parçalanması: iki bağımsız sorgu setinde 37/44 ve 42/45 farklı kanal — hiçbir otorite kategoriyi konsolide etmemiş.
2. Outlier oranı: Economy Media 17.6x/12.0x vs. 790K+ abonelik her kanal için 0.1-1.8x.
3. Anahtar kelime boşluğu: buradaki liderler *ara sıra AI bölümü yapan jeneralistler*, adanmış kanallar değil.

**Dürüst riskler:** (1) Trend-bağımlılığı — AI anlatısı soğursa talep daralır; kalıcı "işlerin geleceği" omurgası ile dengelenmeli. (2) Faktüel titizlik zorunlu — yanlış finansal iddia hem güven hem politika sorunu. (3) Daha hızlı içerik bayatlaması — kalıcı/haber-reaktif oranı ~70/30 tutulmalı.

## 2. Otuz Video Fikri

Çerçeve anahtarı: **CG** merak boşluğu · **PL** kutuplaştırıcı · **AU** otorite · **TJ** trend-yakalama · **PI** kalıp-kırıcı

### Seri A — "Kanıtlar" (iddia vs. ölçülebilir gerçek)

1. **Why Companies Are Quietly Rehiring the Engineers They Fired** — AI'yı gerekçe gösterip işten çıkardıkları mühendisleri aynı pozisyonlara geri alıyorlar; iş ilanı verisi tam ne zaman çark ettiklerini gösteriyor. (CG)
2. **The AI Layoff That Wasn't: What the Filings Actually Say** — Basın açıklamasında AI'yı suçladılar, SEC dosyalarında tamamen başka bir şeyi. (AU)
3. **AI Costs More Than the Worker It Replaced. Here's the Math.** — Token fiyatlandırması insanın daha ucuz olduğu çizgiyi geçti. (CG)
4. **The Productivity Gains Nobody Can Find** — Üç yıllık AI benimsemesine rağmen üretkenlik verisi kıpırdamıyor. (PL)
5. **The Companies Quietly Removing "AI-Powered" From Their Site** — Arşivlenmiş sayfalar, iki yıl önce satın aldıkları etiketi sildiklerini gösteriyor. (CG)
6. **Your Job Isn't Safe for the Reason You Think** — Hayatta kalan görevler "yaratıcı" olanlar değil; maruziyet verisi tamamen farklı sıralıyor. (PI)

### Seri B — "Capex Dosyaları" (inşaatın arkasındaki para)

7. **The Data Centers That Will Never Be Finished** — 2026 planlanan ABD inşaatlarının yaklaşık yarısı iptal/ertelendi.
8. **Who Actually Pays for the AI Buildout? (You Do)** — Capex, elektrik faturalarına ve belediye bütçelerine yansıtılıyor.
9. **The Circular Deals Holding Up the AI Economy** — Çip üreticisi, kendi çiplerini alan girişime yatırım yapıyor.
10. **Why Big Tech Started Renting Its AI Instead of Owning It** — Bilanço-dışı kiralamaya geçiş ve tarihsel olarak neyin habercisi olduğu.
11. **The Depreciation Question That Breaks the AI Business Model** — GPU'lar 3 yıl dayanıyor ama 6 yıla yayılarak defterleniyor.
12. **The Electricity Math That Caps AI Growth** — Şebeke, modelin kendisi değil, büyümenin tavanı.

### Seri C — "İş İş" (meslek bazlı maruziyet)

13. **What AI Actually Did to Junior Software Jobs**
14. **Translators Were First. Here's What Happened Next.**
15. **The Radiologists Were Supposed to Be Gone by Now**
16. **Why Call Centers Are Hiring Humans Again**
17. **The Jobs AI Created That Nobody Talks About**
18. **Accountants Are the Real Test Case for AI**

### Seri D — "Slop Ekonomisi" (AI'nin medya/güven/dikkat üzerindeki etkisi)

19. **YouTube Changed Its Rules Because of AI Content**
20. **The Business Model Behind AI Slop**
21. **Search Is Getting Worse and It's Measurable**
22. **Why AI Music Is Winning on Streaming**
23. **The Internet Is Now Mostly Bots. Here's the Traffic Data.**

### Seri E — "Emsal" (kalıcı omurga — tarihsel tekrarlar)

24. **The Last Time a Technology Was Going to End Work**
25. **Every Bubble Ends the Same Way. This One Included.**
26. **The Telecom Buildout That Was Right and Still Bankrupted Everyone**
27. **Why Productivity Revolutions Take 20 Years to Show Up**

### Seri F — Reaktif slotlar (72 saat içinde üretim)

28. **What [Company]'s Earnings Call Actually Admitted**
29. **The Study Everyone Is Misquoting This Week**
30. **[Company] Just Quietly Reversed Its Biggest AI Promise**

**Üretim notu:** Seri A/C/E kalıcı ve toplu araştırılabilir (tek veri setinden). Seri B/D tek bir görsel sistemi paylaşıyor. Seri F ~%30'u geçmemeli (bayatlama riski).

## 3. Thumbnail Kalıp Analizi

En yüksek performanslı 10 videonun gerçek `maxresdefault.jpg` dosyaları indirilip incelendi.

### 3.2 Tekrarlanabilir yüksek-performans kalıpları

1. **Konu değil, hüküm cümlesi.** Kazanan metinler 2-4 kelimelik bir *yargı*: "IT'S OVER", "It's Way Worse.", "50% Being Cancelled". Hiçbiri konuyu tarif etmiyor, hepsi bir duruş sunuyor.
2. **İki tonlu metin hiyerarşisi.** En güçlü faceless şablon (Economy Media, 12-17.6x outlier): nötr beyaz kurulum satırı + **kırmızı kutulu** sonuç satırı.
3. **Kırmızı = alarm, ve sadece kırmızı.** 10'da 7'si tek vurgu rengi olarak kırmızı kullanıyor.
4. **Logo = anlık tanınırlık.** Google, OpenAI, Nvidia gibi tanınabilir kurumsal markalar konunun kendisi olarak görünüyor.
5. **Faceless kanallar yüz yerine *durum* kullanıyor.** Gerçek fotoğraf, illüstrasyon veya uydu görüntüsü — yüz gerekmiyor ama insani sonuç ima etmek gerekiyor.
6. **Tek konu, tek metin bloğu.** Hiçbiri feed boyutunda 1 saniyeden fazla çözümleme gerektirmiyor.
7. **Düşen ok motifi** her boyutta okunuyor, kategori-yerli, ucuz.

### 3.3 Tekrarlanan hatalar

1. **Hüküm yerine tarif** — "AI DATA CENTERS" gibi bir başlık tıklama nedeni sunmuyor.
2. **Metin ve konunun rekabet etmesi** — merkez hem görsel hem metin olursa ikisi de kaybediyor.
3. **4 kelimeden fazla metin.**
4. **Alt-orta metin yerleşimi** — süre etiketi/izleme çubuğu alt kenarı kapatıyor. Kazananlar alt-**sol** veya üst kullanıyor. *Mind Patterns'ın şu anki tam hatası — bkz §6.*
5. **Yüklemeler arası palet kayması** — her yüksek performanslı kanal renkten/yerleşimden tek başına tanınabiliyor.
6. **Jenerik düz-vektör stok illüstrasyon** — üst 10'da yok, düşük emek sinyali.

### 3.4 Uygulanabilir üretim sistemi

**Üç modüler yerleşim şablonu:**
- **T1 — "Verdict Split"** (birincil): Tam kare fotoğrafik/render sahne. Alt-sol metin bloğu: satır 1 beyaz ~90px kurulum; satır 2 **kırmızı kutulu** ~110px sonuç. Kanal monogramı üst-sol %8.
- **T2 — "Named Actor + Collapse"**: Tanınabilir logo/konu sağ-orta %40 yükseklik. Kırmızı düşen ok. 2-3 kelimelik kırmızı-kutulu hüküm, üst-sol.
- **T3 — "Comparison Split"**: Dikey %50/50 bölüm: iddia (sol, soluk) vs gerçek (sağ, doygun).

**Tasarım prensipleri:** 1280×720 kanvas, 320×180 önizlemede test et. Max 4 kelime. Kanal genelinde tam 2 vurgu rengi (1 nötr + 1 alarm, kırmızının hex kodu sabitlenmeli). Alt-sağ 220×80px bölgesi boş kalmalı (süre etiketi). Yüz opsiyonel, insani sonuç zorunlu.

**Üretim kontrol listesi:** başlığı önce yaz → hüküm cümlesini seç → şablon seç ve döndür → konu kaynağı bul (logo > gerçek fotoğraf > render, asla jenerik vektör) → kompoze et → iki-tonlu kuralı uygula → 1280×720 render, 320×180'e küçültüp test et → gerçek rakip thumbnail'leriyle yan yana feed testi yap → **A/B varyantı üret ve Test & Compare'e gönder (şu an pipeline'da tamamen eksik)** → kazanan varyantı logla.

## 4. Senaryo Mimarisi Analizi

Gerçek 500K+ izlenmeli 3 videonun transkriptinden çıkarıldı.

### 4.4 Çıkarılan çerçeve: CEP-R

> **Concede → Escalate → Pivot → Resolve** (Kabul et → Tırmandır → Çevir → Çöz)
> İzleyicinin zaten inandığı şeyi kabul et (savunmayı kaldırır) → somut isimlendirilmiş kanıt yığ (ivme kazandırır) → tek düz bir cümleyle tersine çevir (kalıp kırma) → gövdeyi tersine çevirmeyi kaynaklı veriyle kanıtlamaya ayır → "bu zaten oluyor" ile çöz, sonra ileriye dönük bir döngü aç.

**Satır seviyesi kalıplar:**
- *Kabul-içinde-şüphe*: "…ve **tam da bu yüzden** [iyi şey], [sorun] başladı."
- *Düz dönüş*: kısa, çekimsiz özne-yüklem-nesne cümlesi. "AI çok pahalılaşıyor." Asla "bazıları öne sürüyor ki..." değil.
- *Ön-savunma*: "[X] [geçerli eleştiri] için alay konusu oldu — **ama** [tamamen kabul et], [iddia hâlâ geçerli]."
- *Tahmin-çöküşü sonucu*: "Bu bir tahmin değil. Bu zaten oluyor."
- *Kaynaklı sayı çifti*: her zaman öncesi/sonrasını kaynağıyla birlikte ver.

**Tespit edilen izleyici-tutma teknikleri:** açık-döngü istifleme (ana döngü ~%20'de açılır, ~%85'te kapanır + her 60-90sn mikro döngüler), kontrast çerçeveleme (vaat vs kanıt), tırmanan bahis ("what's even worse"), yeniden-kancalama (her 60-90sn yeni isimlendirilmiş aktör), bilişsel geri-çağırma (kapanış, ~2dk'daki soruyu birebir tekrarlıyor).

### 4.5 Modüler senaryo şablonu (9-12 dk, ~1400-1800 kelime)

| Bölüm | Süre | Kelime | Yön |
|---|---|---|---|
| 1. Kabul | 0:00-0:25 | 60-75 | Konsensüsü *doğru* olarak belirt. Soru yok, kanal tanıtımı yok. |
| 2. Şüphe tohumu | 0:25-0:40 | 35-45 | Tek cümle, sonradan tersine çevrilecek mekanizmayı ek. |
| 3. Kanıt merdiveni | 0:40-1:45 | 160-200 | 4-6 isimlendirilmiş aktör, ≤12 kelime, hızlanan. Grafik/belge kartı — asla yayın klibi (CLAUDE.md §2). |
| 4. Dönüş | 1:45-2:00 | 20-30 | Tek düz cümle. Tam durak. |
| 5. Ana açık döngü | 2:00-2:15 | 25-35 | Tüm videonun cevaplayacağı soru. |
| 6. Mekanizma sıfırlama | 2:15-4:00 | 250-320 | Köken/nasıl-çalışır. En yavaş tempo. |
| 7. Veri tırmanışı I | 4:00-6:00 | 300-360 | 2-3 kaynaklı sayı çifti, ~75sn'de bir yeni aktör. |
| 8. Bahis tırmandırıcı | 6:00-6:30 | 70-90 | Açık "what's even worse" işareti. |
| 9. Veri tırmanışı II | 6:30-8:30 | 300-360 | En güçlü kanıt, ikinci yarı için saklı. |
| 10. Döngü çözümü | 8:30-9:45 | 190-240 | §5'teki soruyu **birebir** tekrarla, cevapla. |
| 11. İleri açık döngü | 9:45-10:30 | 110-150 | Sert abone çağrısı yok. Sıradaki çözülmemiş değişkeni adlandır. |

**Tempo kısıtları:** hiçbir şey kabulden önce gelmez (logo/karşılama yok). Ana döngü çalışma süresinin %18-22'sinde açılır (ilk 15sn değil). Her 60-90sn'de yeni isimlendirilmiş varlık. ~150 kelime/dk faceless TTS. Görsel kaynak tipi en az her 25sn'de değişmeli. Döngü çözümü %82-88'de. Sert CTA yok — ileri açık döngü kullan.

## 5. Rakip Analizi

| Kanal | Abone | Format | Süre | En iyi outlier | Konumlandırma |
|---|---|---|---|---|---|
| Economy Media | 133,000 | Faceless VO + haber klibi + grafik | 8-13dk | **17.6x** (2.34M) | Uzman: karşı-anlatı AI-işgücü ekonomisi |
| How Money Works | 1,740,000 | Faceless VO + hareketli grafik | 17-22dk | 1.8x | Sistem-açıklayıcı |
| ColdFusion | 5,230,000 | Faceless VO + arşiv | 17-29dk | 0.3x | Prestijli teknoloji belgeseli |
| Kurzgesagt | ~24M | Animasyon | 9-15dk | — | Bilim-otoritesi |
| Infographics Show | 15,500,000 | Animasyon | 25dk | 0.1x | Hacim oyunu |
| GEN | 791,000 | Faceless VO | 21dk | 1.3x | Karşıt-karşıtlar |
| Mark Tilbury | 8,830,000 | Kamera önü | 15-25dk | 0.7x | Kişilik finansı |

### 5.2 Piyasa genelinde işe yarayan taktikler (kopyala)

1. **"Neden…" soru başlıkları** — Economy Media'nın son 14 yüklemesi neredeyse tamamen "Why [Aktör] [Şaşırtıcı Eylem]".
2. **"Quietly" (sessizce) zarfı** — Economy Media'nın en iyi 2 videosu da kullanıyor, bilgi-asimetrisi vaadi yaratıyor.
3. **CEP-R yapısı** — 3 farklı kanal, 3 farklı bütçede doğrulandı.
4. **9-13dk süre** yeni uzman kanallar için; 17-29dk zaten otorite sahibi kanallar için.
5. **Kilitli iki-renk kırmızı-vurgu thumbnail sistemi.**
6. **İsimlendirilmiş kaynak anlatımı** — "Bloomberg'e göre…", "Reuters'a göre…" sesli olarak.
7. **Sert CTA yok.**

### 5.3 Kopyalanmaması gerekenler

- Economy Media'nın yayın-klibi montajı (CLAUDE.md §2 ihlali, telif riski).
- Kurzgesagt'ın animasyon maliyet tabanı.
- Yüz-güveni (Hank Green/Mark Tilbury) — faceless kanal belge/veri güvenirliğiyle ikame etmeli.
- Infographics Show'un hacim stratejisi (0.1x outlier).

### 5.4 Stratejik boşluklar

1. **Kimse adanmış otorite değil** — herkes ara sıra AI bölümü yapan jeneralist.
2. **Yapılandırılmış seri mimarisi yok** — hiçbir kanal indeksli, süregelen bir seri işletmiyor. En büyük kullanılmamış kaldıraç.
3. **Her şey kıyamet-yönlü** — GEN'in karşıt-pozisyonu (1.03M) talep olduğunu kanıtlıyor, arz neredeyse yok.
4. **Kimse kaynaklarını yayınlamıyor** — doğrulanabilir, atıflı bir kanal güven pozisyonunu varsayılan olarak alır.
5. **Yavaş tepki süresi** — 72 saatlik dönüş kimsenin savunmadığı bir şerit.
6. **Sıfır çok dillilik.**

## 6. Kanal Denetimi — Mind Patterns (@MindPatternsPsych)

### 6.1 Canlı kanaldan çekilen sert veri

**Bu, her şeyden daha önemli bulgu ve brifin çerçevesiyle çelişiyor.**

| Metrik | Ölçülen değer |
|---|---|
| Abone | **1** |
| Long-form video | 11 |
| Shorts | 11 |
| Long-form süreleri | 2:57 – 7:50 (5'i 4:00'ın altında) |
| Yükleme penceresi | ~2026-08-13 → 2026-08-19 (~1 haftalık kanal) |
| Playlist | **1** — "Mind Patterns — All Episodes" |

**Long-form izlenme sayıları (11'i de):** `0, 0, 0, 0, 0, 1, 0, 0, 0, 5, 3`

**Shorts izlenme sayıları (yeniden → eskiye):** `2, 1, 686, 13, 1, 22, 132, 72, 1, 1600, 984`

1. **Long-form neredeyse sıfır gösterim almış.** Düşük CTR değil — hiç dağıtım yok.
2. **Shorts dağıtımı sert şekilde çöküyor.** En eski 2 Short gerçek bir soğuk-başlangıç gösterim havuzu aldı (1,600 ve 984). Yeniler 1-2 izlenme alıyor. YouTube kanalı test etti, dönüşüm olmadı, gösterimi geri çekti.

**Ekarte edilebilen bir şey:** CLAUDE.md §6'daki unlisted→public iş akışı sorun DEĞİL — YouTube'un kendi yardım sayfasına göre bir video ilk kez public yapıldığında abone bildirimi ve abonelik akışı yerleşimi hâlâ tetikleniyor.

**Başlık tutarsızlığı:** Brifteki başlıklar canlıdakiyle eşleşmiyor. Brif: *"Work Failure Psychology: Why You Double Down on a Failing Plan..."* Canlı: *"Why You Double Down on a Failing Plan — Cialdini's Principle."* `metadata_gen` başlıkları akademik jargona doğru yeniden yazıyor ve bu onları kötüleştiriyor.

### 6.2 Arama-görünürlüğü teşhisi

| Sorgu | Mind Patterns sırası | Sayfa 1'de başka ne var |
|---|---|---|
| `transactional analysis ego states procrastination` | **#2** | 149 – 95,791 izlenmeli rakipler |
| `bowlby phases of attachment` | **Sırada değil** | Psychology Unlocked (386,715), Sprouts (11.7M), School of Life (804,514) |
| `why you double down on a failing plan` | **Sırada değil** | Alakasız videolar — YouTube bunu tutarlı bir sorgu olarak tanımıyor |

**Teşhis: kanal, talep olmayan bir sorguda #2 sırada, talep olan sorgularda görünmez.** Sıralama sorun değil — **talep hedefleme** sorun.

### 6.3 Marka, konumlandırma, yapı

**Kanal adı — iyi.** "Mind Patterns" kısa, akılda kalıcı, markalanabilir.

**About bölümü — kanaldaki en güçlü varlık.** Farklılaştırıcıyı açıkça adlandırıyor ("grounded in named research, not generic self-help"), gerçek araştırmacıları isimlendiriyor (Kahneman, Ainsworth, Cialdini). **Sorun: bunun dışında hiçbir şey bu konumlandırmayı ifade etmiyor** — thumbnail, başlık, banner jenerik herhangi bir AI-psikoloji kanalına ait olabilir.

**Banner — zayıf.** Soyut AI-üretimli ağ-düğümü grafiği, binlerce benzer kanalla görsel olarak ayırt edilemez. About bölümünden hiçbir şey iletmiyor.

**Playlist yapısı — gerçek, düzeltilebilir boşluk.** Tek playlist var. `config/sub_niches.yaml`'da zaten tanımlı alt-niş taksonomisi (depresyon, erteleme, sosyal kaygı, kalp kırıklığı, imposter sendromu, tükenmişlik…) playlist olarak kanalda yok.

**Yükleme temposu — bir haftada 11 long-form + 11 Shorts.** CLAUDE.md §2'nin tanımladığı risk eşiğinde ("Kalite > hacim"). Tek görsel şablonlu, tekdüze ~3-8dk formatla birleşince, Inauthentic Content politikasının taradığı tam parmak izi.

### 6.4 Video bazlı analiz

**Başlıklar — birincil dönüşüm hatası.** Canlı başlıklar en değerli karakter pozisyonlarında akademik jargonla başlıyor:
- "Transactional Analysis Ego States Explained: Why You Stall"
- "Bowlby Phases of Attachment: The 3-Stage Heartbreak Sequence"
- "Social comparison theory: why you feel like a fraud"

Her biri, izleyicinin asla aramayacağı bir terimin arkasına duygusal/aranabilir yarıyı gömüyor. Gece 2'de biri "Bowlby phases of attachment" aramaz. "neden onun profilini kontrol etmeyi bırakamıyorum" arar. Karşılaştırma: Psych2Go'nun canlı başlıkları saf semptom-dili — *"You Don't Know What You Feel Anymore"* (321K), *"Why You Cry At Random Times"* (33K).

**Thumbnail'ler — yetkin işçilik, yanlış sistem.** Düz vektör illüstrasyon, beyaz büyük harf metin, alt-orta.
- *Çalışan:* 3-4 kelime disiplini, okunabilir tipografi.
- *Hata #1:* alt-orta yerleşim — süre etiketi bölgesine giriyor.
- *Hata #2:* renk sistemi yok — 5 video, 5 alakasız palet.
- *Hata #3:* tutarsız tip ölçeği.
- *Hata #4:* jenerik düz-vektör estetik.
- *Hata #5:* belirsiz hüküm cümleleri ("YOUR INNER ARGUMENT" bir sonuç belirtmiyor).
- *Hata #6:* yüz/göz yok — psikoloji kitlesi insani duygusal ipuçlarına tepki verir.

**Kancalar — gerçekten iyi. Bunları değiştirmeyin.** Transkriptten (`vhcl2SW7cDs`): *"It's 2:00 a.m. You've read the same three messages maybe 10 times now... You're in stage one of three."* Ders kitabı kalitesinde bir faceless kanca: somut sahne → ikinci şahıs → kendini-suçlamadan uzaklaştırma → numaralı açık döngü → otorite açıklaması. **Senaryo kalitesi sorununuz değil.** Kancalar, biri görse çalışır.

**Süre ve izleyici-tutma yapısı.** 11 videonun 5'i 4:00'ın altında. 2027 YPP eşiklerinde (365 günlük pencerede 8,000 izleme-saati) verimsiz bir yol.

### 6.5 Kendi nişindeki gerçek rakiplerle karşılaştırma

| Kanal | Medyan izlenme | Format | Okuma |
|---|---|---|---|
| **Psych2Go** | 32,000 (biri 321,000) | 2-7dk, illüstre karakterler, semptom-dili başlıklar | Kategori lideri, doğru kıyas noktası |
| **BRAINY DOSE** | 7,550 | 8-11dk liste | Düşüşte |
| **Thynksee** | **923** | 20-23dk Jung/Nietzsche AI anlatımı | **Uyarı vakası: 3.25M'lik bir hit vardı, şimdi 1000 altı. AI-felsefe-monolog formatı çöktü.** |
| **Mind Patterns** | 0 | 3-8dk, düz-vektör, jargon başlıklar | Dağıtım yok |

**Yapısal rüzgar:** psikoloji-açıklayıcı arama seti 35 farklı kanalda 45 sonuç için medyan **42,994 izlenme** döndürdü — ölçülen 19 kategorinin en düşük medyanı ve en parçalı olanlarından biri. Tavan kurumların elinde (TED 61.7M). Bu niş neredeyse her alternatiften yapısal olarak daha zor — terk etmek anlamına gelmiyor ama farklılaşma çıtası konu çekiciliğinin ima ettiğinden yüksek.

**Mind Patterns'a özgü kullanılmamış fırsatlar:**
1. **Araştırma-temelli konumlandırma gerçek ve sahiplenilmemiş.** Thynksee'nin çöküşü, piyasanın kaynaksız AI-felsefe içeriğini reddettiğini gösteriyor. "İsimlendirilmiş çalışma, isimlendirilmiş araştırmacı, ekranda" bu katmanda kimsenin işgal etmediği bir güven pozisyonu.
2. **Shorts tek çalışan dağıtım kanalı** (1,600/984 vs long-form için 0). YouTube'un resmi Shorts→long-form dönüştürme yöntemi (İlgili Videolar linki, son 5sn'de sözlü+görsel çağrı) kanalda hiç uygulanmamış.
3. **Alt-niş playlist'leri** zaten `config/sub_niches.yaml`'da tanımlı ama kanalda yok.
4. **Semptom-dili başlıklandırma** Psych2Go tarafından kanıtlanmış, başlıklarda tamamen yok.

### 6.6 Aşamalı optimizasyon yol haritası

**Aşama 1 — Acil düzeltmeler (bu hafta, yeni mühendislik gerektirmez)**

1. **Yüklemeyi durdur.** 1 haftada 22 video, 1 abone, neredeyse sıfır izlenmeyle, ek yüklemeler hem politika riski hem sinyal kirliliği ekliyor.
2. **11 long-form başlığını semptom-önce'ye çevir.** Kural: ilk 30 karakter sıfır teknik terim içermeli, izleyicinin yazacağı bir duygu/davranışı belirtmeli.
3. **Thumbnail metin konumunu düzelt** — hepsini alt-sola taşı, alt-sağ 220×80px bölgeyi temizle.
4. **Tek vurgu rengini kilitle** — mevcut 11'e de uygula.
5. **Alt-niş playlist'lerini kur** (`config/sub_niches.yaml`'dan).
6. **Banner'ı yeniden kur** — About bölümünün kendi cümlesi mevcut bannerdan daha iyi bir metin.
7. **5:30 minimum süreyi zorunlu kıl.**

**Aşama 2 — Sıradaki A/B testleri**

1. **Başlık çerçeveleme testi (en yüksek beklenen değer)** — semptom-dili vs teori-dili.
2. **Thumbnail A/B (Test & Compare) — şu an hiç uygulanmıyor.**
3. **Shorts→long-form dönüştürme testi** — gerçek izlenmesi olan 3 Short'ta (1,600/984/686) resmi 4 adımlı yöntemi uygula.
4. **Kanca-uzunluğu testi** — mevcut kancalar otorite açıklamasını ~0:42'ye erteliyor; 0:20 vs 0:42 test et.
5. **Süre testi** — 6dk vs 9dk, izlenme yerine üretilen izleme-saati üzerinden ölç.

**Aşama 3 — Ölçeklenme için ağırlık verilmesi gerekenler**

1. **Hacmi artırmadan önce geri besleme döngüsünü kapat.** `performance_analyzer` var ama `vidpulse_score` + `hook_score` + gerçek tutma + abone-dönüşümünü format/alt-niş etiketli tek bir kayıtta birleştiren hiçbir şey yok. Bu olmadan her yükleme izlenmeyen bir hipotez, hacim gürültü üretiyor.
2. **Her metrikte izleme-saatini izlenme sayısından ağır tut.** 2027 YPP eşiği 8,000 izleme-saati; %40 tutma ile 9dk'lık video, aynı tutmayla 3dk'lık videonun ~4 katı değerinde.
3. **Araştırma pozisyonunu tıklama-öncesi görünür kıl.** Araştırmacının adını/çalışma yılını thumbnail'de küçük kalıcı bir rozet olarak koy.
4. **Şimdilik önce Shorts, sonra long-form.** Shorts, kanalın dağıtım aldığı tek yer.
5. **Bir video 1,000 izlenmeyi geçmeden ikinci kanala ölçeklenme.**

---

*Kaynak: youtube-strategist agent, gerçek YouTube verisi (`yt-dlp`) ile 2026-08-20'de derlendi. Tam ham veri: transkriptler, thumbnail görüntüleri, tarama script'leri agent'ın çalışma dizininde.*

