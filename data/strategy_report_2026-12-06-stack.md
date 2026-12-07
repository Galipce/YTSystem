# Uyumlu, düşük maliyetli model düzeni — araştırma raporu (2026-12-06)

> Araştırma ajanının kaynaklı raporunun özeti; Claude fiyatları ayrıca Anthropic'in güncel model tablosundan
> doğrulandı. Neden: build.nvidia.com deneme şartları üretim kullanımını yasaklıyor (`docs/open-questions.md` #9).
> Rakamların çoğu koddan çıkarılmış **tahmindir**; karar kanal sahibinindir.

## Önerilen düzen

| Adım | Birincil | Yedek | Aylık maliyet (tahmin, 2 kanal × günde 1 video ≈ 60 video/ay) |
|---|---|---|---|
| Metin | Claude Haiku 5.5 (`claude-haiku-5-5`); isteğe bağlı yalnız script_gen için Sonnet 5.5 | Gemini 2.5 Flash-Lite (ücretli) veya Mistral Small 4 | $1–2 (Haiku) · $5–7 (script'te Sonnet) |
| Vision | Claude Haiku 5.5 — **benchmark'ı geçerse** (`nvidia_vision_models` yorumundaki test) | Ministral 3 14B veya Gemini Flash-Lite (ücretli) | ~$1 |
| TTS | Kokoro-82M, VPS'te self-host (Apache-2.0) | Google Cloud TTS Chirp 3 HD (1M karakter/ay ücretsiz), kodda karakter sınırıyla | $0 |
| **Toplam** | | | **~$2–4/ay** (Sonnet ile ~$7–9) |

Doğrulanmış fiyatlar (Anthropic, 2026-11-03 model tablosu): Haiku 5.5 $0.10 / $0.50 per MTok (100K token'a kadar
prompt; üstü $0.50 / $2.50) · Sonnet 5.5 $2 / $10. Haiku 5.5'te thinking varsayılan açık, effort varsayılanı
`medium`; JSON işlerinde `effort="low"` maliyeti düşürür.

## Gerekçeler (resmi metinlerden)

- **Anthropic Commercial Terms** (yürürlük 2025-06-17): müşteri çıktının sahibi ("owns its Outputs"); Anthropic
  müşteri içeriğiyle model eğitmez. Ücretsiz katman yok (minimum $5 ön ödeme).
- **Kokoro-82M:** model kartı "License: apache-2.0", izinli/telifsiz ses verisiyle eğitilmiş. 4 çekirdekli Xeon'da
  ONNX RTF 0.64 (tek kaynak, kendi benchmark'ı). 11 dk ses için 2 çekirdek sınırıyla ~12–15 dk (tahmin).
  espeak-ng (GPL) ayrı süreç olarak çalışıyor — çıktı kullanımını etkilemediği yorumdur.
- **Gemini ücretsiz katman:** ticari kullanımı yasaklamıyor ama girdiler insan incelemesine ve ürün geliştirmeye
  açık, limitleri yayımlanmamış → üretim için önerilmedi.
- **ElevenLabs ücretsiz plan:** "doesn't include a commercial license" → para kazanan kanalda kullanılamaz.
- **OpenRouter `:free`:** değişken; repo geçmişinde 402/410 hataları, model lisansları tek tek doğrulanmadı.
- **Self-host LLM (8B, CPU):** video başına ~1–2,5 saat CPU (tahmin), kalite zayıf → önerilmedi.

## Maliyet ADR'si önerisi

- Anthropic API: **aylık tavan $15** (beklenenin ~4 katı), ön ödemeli kredi, otomatik yükleme kapalı (tavan
  fiziksel olarak uygulanır), harcamanın %70'inde Telegram uyarısı.
- Google Cloud TTS yedek kullanılırsa: $5 bütçe uyarısı + kodda 900k karakter/ay durdurma.

## Entegrasyon (koddan)

- Claude metin yolu yapılandırma değişikliği: `ANTHROPIC_BASE_URL` boş, `ANTHROPIC_API_KEY`,
  `ANTHROPIC_TEXT_MODEL=claude-haiku-5-5`, `NVIDIA_API_KEY` boş → NIM zincirden düşer. Dikkat: doğrudan yolda yedek
  model yok; `generate_json` varsayılan `effort="high"` + adaptive thinking gönderiyor (thinking çıktı olarak
  faturalanır) — JSON işlerinde `low`.
- Vision çağrısını azaltma (kapıyı gevşetmeden): yerel CLIP/SigLIP ile ön sıralama, görselleri ~512 px'e küçültme,
  sabit sistem promptunda prompt caching.
- Kokoro adaptörü `shared/nvidia_tts.py` arayüzüyle; ayrı container, `cpus: 1.5–2`; `asset_gen/generator.py`
  içindeki sabit `NvidiaTTS() if configured() else TTSClient()` seçimi ayarla belirlenen sağlayıcıya dönüşür;
  yedeğe geçiş video bazında (sesler karışmasın).

## Riskler

1. Haiku 5.5'in relevance/coherence doğruluğu ölçülmedi — benchmark'sız devreye girmez; kapı gevşetilmez.
2. Ses değişimi (Magpie Jason → Kokoro): kanal sahibi örnekleri dinleyip karar verir.
3. VPS CPU: Kokoro, canlı yayın ve VidPulse ile paylaşır — `cpus` sınırı şart.
4. Doğrudan Claude yolunda tek sağlayıcı — küçük bir yedek zinciri işi.
5. Fiyat değişimleri (Gemini 3.x 2027-01-01'de iki katı; Haiku 100K üstü prompt 5 kat).
6. Doğrulanamayanlar: Groq/Gemini ücretsiz limitleri, OpenRouter model lisansları, Chirp'in §20(d) kapsamı.
7. Kapsam dışı ama kontrol edilmeli: VidPulse'un kendi Claude vision çağrısı hangi sağlayıcıda.

## Kaynaklar
Anthropic pricing https://platform.claude.com/docs/en/about-claude/pricing · Anthropic Commercial Terms
https://www.anthropic.com/legal/commercial-terms · Gemini terms https://aistudio.google.com/docs/terms · Gemini pricing
https://aistudio.google.com/docs/pricing · Groq Services Agreement https://console.groq.com/docs/legal/services-agreement ·
OpenRouter terms https://openrouter.ai/terms · Mistral Commercial ToS https://legal.mistral.ai/terms/commercial-terms-of-service ·
Kokoro https://huggingface.co/hexgrad/Kokoro-82M · Kokoro benchmark
https://raw.githubusercontent.com/gauravvij/kokoro-tts-vs-supertonic-3-tts/main/results/benchmark_report.md · Piper
https://github.com/OHF-Voice/piper1-gpl · ElevenLabs publishing terms
https://elevenlabs.io/docs/help-center/legal/can-i-publish-the-content-i-generate-on-the-platform · Google Cloud TTS
pricing https://cloud.google.com/text-to-speech/pricing · Google Cloud Service Terms https://cloud.google.com/terms/service-terms
