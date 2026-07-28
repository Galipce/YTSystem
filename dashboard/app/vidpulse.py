"""Manual VidPulse trigger + Turkish result view, wired into the YTSystem
dashboard per explicit user request (2026-07-27): analyze any video via a
YouTube link or a direct file upload, and read the result in Turkish
without needing to open VidPulse's own UI. Reuses shared/vidpulse_client.py
(the same client quality_gate uses for the automated pipeline gate) -
this route never blocks on the analysis itself, it submits + redirects to
a status page that polls.
"""

import json
import logging
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from shared.llm_client import LLMClient
from shared.vidpulse_client import VidPulseClient

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
PROMPT_PATH = BASE_DIR.parents[1] / "prompts" / "vidpulse_dashboard" / "v1.md"

templates = Jinja2Templates(directory=BASE_DIR / "templates")
router = APIRouter()

TRANSLATE_SCHEMA = {
    "type": "object",
    "properties": {
        "genel_degerlendirme": {"type": "string"},
        "hook_yorumu": {"type": "string"},
        "riskli_bolumler": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "zaman": {"type": "string"},
                    "sorun": {"type": "string"},
                    "cozum": {"type": "string"},
                },
                "required": ["zaman", "sorun", "cozum"],
                "additionalProperties": False,
            },
        },
        "alternatif_hook_onerileri": {"type": "array", "items": {"type": "string"}},
        "seo_onerileri": {"type": "string"},
        "sonraki_video_icin_tavsiye": {"type": "string"},
        "tempo_analizi": {"type": "string"},
        "puanlama_notlari": {
            "type": "object",
            "properties": {
                "retention": {"type": "string"},
                "rhythm": {"type": "string"},
                "clarity": {"type": "string"},
                "audio": {"type": "string"},
            },
            "required": ["retention", "rhythm", "clarity", "audio"],
            "additionalProperties": False,
        },
    },
    "required": [
        "genel_degerlendirme",
        "hook_yorumu",
        "riskli_bolumler",
        "alternatif_hook_onerileri",
        "seo_onerileri",
        "sonraki_video_icin_tavsiye",
        "tempo_analizi",
        "puanlama_notlari",
    ],
    "additionalProperties": False,
}


async def _translate_to_turkish(analysis: dict) -> dict:
    template = PROMPT_PATH.read_text(encoding="utf-8")
    prompt = template.format(
        pulse_score=analysis.get("pulse_score"),
        hook_score=analysis.get("hook_score"),
        retention_score=analysis.get("retention_score"),
        rhythm_score=analysis.get("rhythm_score"),
        clarity_score=analysis.get("clarity_score"),
        audio_score=analysis.get("audio_score"),
        seo_score=analysis.get("seo_score"),
        llm_report_json=json.dumps(analysis.get("llm_report_json") or {}, ensure_ascii=False, indent=2),
    )
    client = LLMClient()
    return await client.generate_json(prompt=prompt, schema=TRANSLATE_SCHEMA, max_tokens=4096)


@router.get("/vidpulse", response_class=HTMLResponse)
async def vidpulse_form(request: Request):
    return templates.TemplateResponse(request, "vidpulse.html", {})


@router.post("/vidpulse/analyze")
async def vidpulse_analyze(request: Request, source_url: str = Form(None), file: UploadFile = File(None)):
    if not source_url and (file is None or not file.filename):
        return templates.TemplateResponse(
            request, "vidpulse.html", {"error": "Bir YouTube linki girin veya bir video dosyası yükleyin."}
        )

    client = VidPulseClient()
    try:
        if file is not None and file.filename:
            video_bytes = await file.read()
            video_id = await client.submit_video(video_bytes, filename=file.filename)
        else:
            video_id = await client.submit_video_url(source_url)
        analysis_id = await client.start_analysis(video_id)
    except Exception as exc:
        return templates.TemplateResponse(
            request, "vidpulse.html", {"error": f"VidPulse'a gönderilemedi: {exc}"}
        )

    return RedirectResponse(f"/vidpulse/{analysis_id}", status_code=303)


@router.get("/vidpulse/{analysis_id}", response_class=HTMLResponse)
async def vidpulse_result(request: Request, analysis_id: str):
    client = VidPulseClient()
    try:
        analysis = await client.get_analysis(analysis_id)
    except Exception as exc:
        return templates.TemplateResponse(
            request,
            "vidpulse_result.html",
            {"analysis_id": analysis_id, "error": f"VidPulse'a ulaşılamadı: {exc}"},
        )

    if analysis["status"] == "failed":
        return templates.TemplateResponse(
            request,
            "vidpulse_result.html",
            {"analysis_id": analysis_id, "status": "failed", "error": analysis.get("error_message")},
        )

    if analysis["status"] != "done":
        return templates.TemplateResponse(
            request, "vidpulse_result.html", {"analysis_id": analysis_id, "status": analysis["status"]}
        )

    try:
        turkish = await _translate_to_turkish(analysis)
    except Exception as exc:
        logger.error("vidpulse: Turkish translation failed for analysis %s: %s", analysis_id, exc)
        return templates.TemplateResponse(
            request,
            "vidpulse_result.html",
            {
                "analysis_id": analysis_id,
                "error": (
                    "Analiz tamamlandı ama Türkçe özet oluşturulamadı - sayfayı yenilemeyi deneyin. "
                    f"({exc})"
                ),
            },
        )

    return templates.TemplateResponse(
        request,
        "vidpulse_result.html",
        {
            "analysis_id": analysis_id,
            "status": "done",
            "analysis": analysis,
            "report_url": client.report_url(analysis_id),
            "turkish": turkish,
        },
    )
