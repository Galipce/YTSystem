# CLAUDE.md — YouTube Automation & Intelligence System

> Bu dosya Claude Code için proje anayasasıdır. Her oturumda önce bu dosyayı oku.
> Dil: Kullanıcıyla Türkçe konuş; kod, commit mesajları ve dokümantasyon İngilizce.

---

## 1. Mission

Sürekli çalışan, veri odaklı, kendi kendini optimize eden bir YouTube içerik sistemi:
1. **Phase 1 — Intelligence:** Dünya standartlarında bir araştırma/analiz agent grubu. Niş seçimi, coğrafi hedefleme ve içerik stratejisini veriyle belirler. Çıktı: dashboard + haftalık bülten.
2. **Phase 2 — Production Pipeline:** Video üretimi → metadata → thumbnail → upload → publish → analytics → feedback loop. Tamamen otomatik, ama başlangıçta human-in-the-loop onay kapısı ile.

**Nihai hedef:** Monetize edilebilir, politika-uyumlu, çok dilli, kârlı ve sürdürülebilir kanallar.

---

## 2. NON-NEGOTIABLE: Policy & Authenticity Guardrails

Bu bölüm her tasarım kararında önceliklidir. İhlali sistemin varlık sebebini yok eder.

- **Inauthentic Content Policy (15 Temmuz 2025'te "repetitious content"tan yeniden adlandırıldı):** Kitlesel üretilmiş, template'den türeyen, videodan videoya neredeyse aynı olan içerik YPP'de para kazanamaz. Enforcement kanal bazında çalışır: yükleme sıklığı, format benzerliği, edit/yorum eksikliği risk sinyalidir.
- **Sonuç → Originality Engine zorunlu:** Her video için (a) özgün açı/tez, (b) senaryo düzeyinde gerçek varyasyon (sadece isim/başlık değişimi YASAK), (c) video başına farklılaşan görsel dil, pacing ve yapı. Pipeline'da `originality_score` hesaplanır; eşik altındaki videolar üretimden çıkamaz (embedding benzerliği: yeni script vs. kanalın son N scripti).
- **AI Disclosure:** Sentetik ses/görsel/gerçekçi AI sahneler içeren videolarda YouTube Studio "altered or synthetic content" beyanı zorunlu. Upload servisinde bu otomatik işaretlenir (`status.containsSyntheticMedia`).
- **Reused content:** Başkasının materyalini okumak/derlemek yasak. Tüm scriptler orijinal, tüm görseller üretilmiş ya da lisanslı.
- **Yükleme temposu:** İnsan-benzeri, nişe uygun kadans. Günde 20 video basmak = risk sinyali. Kalite > hacim.
- Kesinlikle yapılmayacaklar: clickbait-yanıltıcı thumbnail/başlık, sub4sub, view botlama, telifli müzik/klip, scraped metin okuma kanalları.

---

## 3. Current Infrastructure (mevcut)

- `docker-compose` ile: **redis** (queue + cache), **worker** (video jobs), **scheduler** (cron/periodic tasks) + diğer containerlar.
- Claude Code bu repo içinde çalışır; mevcut compose yapısını KORU, yeni servisleri üzerine ekle.
- İlk oturumda: `docker-compose.yml` dosyasını oku, mevcut servisleri ve env değişkenlerini envanterle, `docs/current-state.md` olarak raporla.

## 4. Target Architecture

```
┌─────────────────────────── PHASE 1: INTELLIGENCE ───────────────────────────┐
│ trend-collector   → Google Trends (pytrends), YouTube trending, geo bazlı   │
│ platform-watcher  → YouTube resmi blog/Creator Insider/Neal Mohan konuşma   │
│                     ları, policy changelog'ları (RSS + scrape + summarize)  │
│ competitor-scout  → Niş bazlı kanal/video taraması (YouTube Data API)       │
│ niche-analyzer    → Skorlama modeli (aşağıda), coğrafya × dil × RPM matrisi │
│ ai-model-scout    → Video/ses/görsel üretiminde SOTA model & maliyet takibi │
│ report-builder    → Haftalık bülten (md/html) + canlı dashboard             │
└──────────────────────────────────┬──────────────────────────────────────────┘
                                   │ (niş kararları, içerik briefleri)
┌──────────────────────────────────▼──────────── PHASE 2: PIPELINE ───────────┐
│ idea-gen → script-gen → originality-gate → asset-gen (görsel/ses/müzik)     │
│ → assembler (ffmpeg/remotion) → thumbnail-gen → metadata-gen (SEO)          │
│ → [HUMAN REVIEW GATE] → uploader → publisher → analytics-collector          │
│ → performance-analyzer → feedback loop (idea-gen'e geri besler)             │
└─────────────────────────────────────────────────────────────────────────────┘
Ortak altyapı: redis (streams/queues), postgres (state + metrics),
scheduler, dashboard (FastAPI + frontend), object storage (asset'ler).
```

**Video state machine:** `IDEA → SCRIPTED → ORIGINALITY_PASSED → ASSETS_READY → ASSEMBLED → METADATA_READY → PENDING_REVIEW → APPROVED → UPLOADED → PUBLISHED → ANALYZED`. Her geçiş loglanır, her state'ten retry mümkün.

---

## 5. Phase 1 — Intelligence Spec

### 5.1 Veri kaynakları (öncelik sırasıyla)
1. **YouTube resmi kaynakları:** Creator Insider videoları, YouTube Official Blog, Help Center policy changelog'ları, Neal Mohan'ın yıllık mektupları/konuşmaları. → `platform-watcher` bunları toplayıp özetler ve "algoritma/politika değişiklik günlüğü" tutar.
2. **YouTube Data API v3 + Analytics API:** trending listeleri (ülke bazlı), arama sonuçları, rakip kanal istatistikleri, kendi kanal metrikleri.
3. **Google Trends (pytrends):** son 6 ay + 12 ay, ülke ve kategori kırılımlı; rising queries öncelikli.
4. **İkincil:** Reddit/X sinyalleri, vidIQ/SocialBlade tarzı public veriler (TOS'a uygun şekilde).

### 5.2 Niche Scoring Model (0–100)
| Kriter | Ağırlık | Ölçüm |
|---|---|---|
| Talep (arama + trend ivmesi) | 25 | Trends rising %, YT arama hacmi proxy'si |
| Rekabet zayıflığı | 20 | Top sonuçlardaki kanal gücü, "outlier" video oranı |
| RPM / coğrafya değeri | 20 | Niş × ülke tahmini RPM (finans/US ≫ eğlence/genel) |
| Üretilebilirlik | 15 | AI araçlarıyla kalite/maliyet/sürat fizibilitesi |
| Politika riski (ters puan) | 10 | Inauthentic/reused/advertiser-friendly risk tahmini |
| Çok dile ölçeklenebilirlik | 10 | Lokalizasyon kolaylığı, kültürel taşınabilirlik |

Karar kuralı: skor ≥ 70 → pilot kanal (10 video deneyi) → gerçek metriklerle revize.

### 5.3 Coğrafya & izleme alışkanlıkları
- Ülke bazlı prime-time yayın saatleri tablosu tut (`data/geo-schedule.yaml`); Analytics API'den gelen gerçek izleyici saatleriyle sürekli güncelle.
- Dil × ülke × cihaz (TV/mobil) kırılımı: uzun video CTV'de, Shorts mobilde optimize edilir.

### 5.4 Çıktılar
- **Haftalık bülten:** trend değişimleri, niş skorları, rakip hareketleri, platform/policy haberleri, aksiyon önerileri.
- **Dashboard:** canlı niş skor tablosu, kanal metrikleri, pipeline durumu, gelir takibi.

---

## 6. Phase 2 — Pipeline Spec

- **Script-gen:** Her brief için tez + anlatı yayı + hook (ilk 15 sn ≥ %70 tutma hedefi). Retention odaklı yapı: open loop'lar, pattern interrupt'lar.
- **Asset-gen:** SOTA modellerle görsel/ses; `ai-model-scout` hangi modelin hangi iş için en iyi/ucuz olduğunu `config/models.yaml`'da günceller. Model çağrıları adapter pattern ile soyutlanır (model değişimi tek satır config).
- **Assembler:** ffmpeg + (uzun video için) remotion/moviepy şablonları — ama şablonlar video başına parametrik varyasyon üretir, birebir tekrar etmez.
- **Metadata-gen (SEO):** Başlık (≤60 karakter, anahtar kelime önde), açıklama (ilk 2 satır kritik), bölümler/chapters, hedef dilde doğal yazım. A/B test edilebilir başlık/thumbnail çiftleri üret (YouTube "Test & Compare" için).
- **Thumbnail-gen:** 1280×720, mobilde okunur, ≤3 kelime, yüz/emosyon veya güçlü kontrast; kanal içi görsel kimlik tutarlı ama kare kare farklı.
- **Multi-language:** Öncelik 1: aynı videoya **çoklu ses parçası (multi-language audio tracks)** — tek video, tüm izlenme tek yerde birikir. Öncelik 2: kültürel adaptasyon gereken nişlerde ülkeye özel ayrı kanal. Çeviri değil lokalizasyon: örnekler, para birimi, referanslar hedef kültüre uyarlanır.
- **Analytics feedback loop:** Publish + 48h ve + 7g'de çek: CTR, ortalama izlenme süresi/oranı, retention eğrisi, trafik kaynakları, abone dönüşümü. `performance-analyzer` düşük performans nedenini sınıflandırır (hook mu, thumbnail mı, konu mu) ve `idea-gen`'e yapılandırılmış ders olarak geri yazar.
- **Human review gate:** İlk 90 gün her video insan onayından geçer (dashboard'da tek tık onay/ret+neden). Metrikler ve politika güveni oturunca kademeli otomatikleştir.
- **İlk 10 video — publish süreci (karar 2026-08-04):** `uploader` her zaman `privacyStatus: unlisted` yükler, otomatik public yapma yok. OAuth consent screen'in "Testing" modundan çıkarılması ve kanalın telefon doğrulaması bilinçli olarak ertelendi (doğrulama süreci külfetli); kanal sahibi bunun yerine refresh token'ı ~haftalık elle yeniliyor (`config/get_youtube_token.py`). Onaylanıp yüklenen her videoyu kanal sahibi YouTube Studio'dan bizzat inceleyip public'e kendisi alır. İlk 10 video sonrası bu manuel adımın otomatikleştirilip otomatikleştirilmeyeceği yeniden değerlendirilir.

---

## 7. Repo Structure (hedef)

```
/
├── CLAUDE.md
├── docker-compose.yml
├── services/
│   ├── trend_collector/      ├── platform_watcher/
│   ├── competitor_scout/     ├── niche_analyzer/
│   ├── ai_model_scout/       ├── report_builder/
│   ├── idea_gen/             ├── script_gen/
│   ├── originality_gate/     ├── asset_gen/
│   ├── assembler/            ├── thumbnail_gen/
│   ├── metadata_gen/         ├── uploader/
│   ├── analytics_collector/  └── performance_analyzer/
├── dashboard/                # FastAPI + frontend
├── shared/                   # queue, db, model adapters, prompts
├── config/                   # models.yaml, niches.yaml, geo-schedule.yaml
├── prompts/                  # tüm agent promptları versiyonlu
├── data/                     # raporlar, cache (gitignore büyük dosyalar)
├── docs/                     # current-state.md, ADR'ler, bültenler
└── tests/
```

## 8. Conventions & Rules for Claude Code

- **Stack:** Python 3.12, FastAPI, Celery veya arq (redis üstünde), PostgreSQL, ffmpeg. Mevcut yapıyla çelişirse mevcut olanı tercih et, ADR yaz.
- Her yeni servis: kendi Dockerfile'ı, healthcheck'i, `README.md`'si ve en az smoke test.
- Secrets asla commit edilmez; `.env` + `.env.example` düzeni. YouTube OAuth token'ları volume'de şifreli saklanır.
- API kotaları: YouTube Data API günlük 10.000 unit — tüm çağrılar `shared/quota.py` üzerinden geçer, cache-first.
- Her mimari karar için `docs/adr/NNN-title.md` (kısa, 10 satır yeter).
- Promptlar koda gömülmez; `prompts/` altında versiyonlanır.
- Küçük, tek amaçlı commit'ler; conventional commits (`feat:`, `fix:`, `docs:`).
- Bilinmeyen bir platform/policy detayı gerekirse: uydurma, web'den doğrula veya `docs/open-questions.md`'ye yaz.

## 9. Roadmap / Milestones

- **M0 (gün 1–2):** Mevcut compose envanteri → `docs/current-state.md`; postgres + shared queue katmanı; dashboard iskeleti.
- **M1 (hafta 1–2):** Phase 1 MVP — trend-collector + platform-watcher + niche-analyzer + ilk bülten. 3 aday niş üret.
- **M2 (hafta 3–4):** Phase 2 MVP — seçilen 1 niş için uçtan uca pipeline (review gate dahil), ilk 5 pilot video.
- **M3 (ay 2):** Analytics feedback loop, A/B başlık/thumbnail, originality-gate sıkılaştırma.
- **M4 (ay 3+):** Multi-language audio tracks, 2. niş/kanal, otomasyon oranını kademeli artırma.

## 10. Definition of Done (her video için)

1. Originality score eşiği geçildi, 2. AI disclosure doğru işaretlendi, 3. Metadata SEO checklist tamam, 4. Thumbnail mobil önizlemede test edildi, 5. Doğru geo prime-time'a zamanlandı, 6. 48h ve 7g analytics job'ları kuyruğa alındı.
