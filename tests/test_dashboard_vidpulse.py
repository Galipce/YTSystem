from dashboard.app.vidpulse import PROMPT_PATH, TRANSLATE_SCHEMA


def test_translate_schema_requires_all_turkish_fields():
    assert set(TRANSLATE_SCHEMA["required"]) == {
        "genel_degerlendirme",
        "hook_yorumu",
        "riskli_bolumler",
        "alternatif_hook_onerileri",
        "seo_onerileri",
        "sonraki_video_icin_tavsiye",
        "tempo_analizi",
        "puanlama_notlari",
    }


def test_prompt_template_formats_with_real_report_fields():
    template = PROMPT_PATH.read_text(encoding="utf-8")
    formatted = template.format(
        pulse_score=80.1,
        hook_score=72,
        retention_score=69,
        rhythm_score=97.7,
        clarity_score=94.4,
        audio_score=71.4,
        seo_score=100,
        llm_report_json="{}",
    )
    assert "80.1" in formatted
    assert "Türkçe" in formatted or "Turkish" in formatted
