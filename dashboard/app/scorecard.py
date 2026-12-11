"""Spec 0021 - the distribution scorecard page (/scorecard).

Shows the fixed window, thresholds and decision rule (read-only: there is no route that edits
them - they live in shared/measurement.py and change only with the spec), each channel's latest
Studio export, the last scorecard that reached Telegram (its stored payload, so the page and the
message carry the same numbers), the week-8 report once sent, and the weekly upload form.
"""

import logging
from datetime import timedelta
from pathlib import Path
from urllib.parse import quote

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select

from shared import measurement as m
from shared import scorecard as sc
from shared.db import get_session
from shared.models import Channel, ScorecardSend, StudioExport
from shared.studio_export import MAX_BYTES, StudioExportError, parse

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=BASE_DIR / "templates")
router = APIRouter()


def _state(today) -> str:
    if today < m.WINDOW_START:
        return "not started"
    if today > m.WINDOW_END:
        return "ended"
    return f"week {m.week_of(today)} of {m.WEEKS}"


async def _page(request: Request, error: str | None = None, msg: str | None = None, status_code: int = 200):
    today = sc.today_local()
    async with get_session() as session:
        channels = (await session.execute(
            select(Channel).where(Channel.status == "active").order_by(Channel.slug)
        )).scalars().all()
        exports = {}
        for ch in channels:
            exports[ch.slug] = (await session.execute(
                select(StudioExport).where(StudioExport.channel_id == ch.id)
                .order_by(StudioExport.uploaded_at.desc()).limit(1)
            )).scalars().first()
        weekly = (await session.execute(
            select(ScorecardSend).where(ScorecardSend.kind == "weekly").order_by(ScorecardSend.week.desc()).limit(1)
        )).scalars().first()
        final = (await session.execute(
            select(ScorecardSend).where(ScorecardSend.kind == "final").limit(1)
        )).scalars().first()
    first_send = m.WINDOW_START + timedelta(weeks=1)
    return templates.TemplateResponse(
        request,
        "scorecard.html",
        {
            "m": m,
            "sc": sc,
            "today": today,
            "state": _state(today),
            "first_send": first_send,
            "channels": channels,
            "exports": exports,
            "stale_before": today - timedelta(days=7),
            "weekly": weekly,
            "final": final,
            "error": error or request.query_params.get("error"),
            "msg": msg or request.query_params.get("msg"),
            "max_mb": MAX_BYTES // (1024 * 1024),
        },
        status_code=status_code,
    )


@router.get("/scorecard", response_class=HTMLResponse)
async def scorecard_page(request: Request):
    return await _page(request)


@router.post("/scorecard/upload")
async def upload_export(request: Request, channel: str = Form(...), file: UploadFile = File(...)):
    """The week's Studio "Content" export. Refused = the reason is shown and nothing is stored."""
    data = await file.read(MAX_BYTES + 1)
    async with get_session() as session:
        target = (await session.execute(
            select(Channel).where(Channel.slug == channel, Channel.status == "active")
        )).scalars().first()
        if target is None:
            return await _page(request, error=f"Upload refused: unknown channel {channel!r}", status_code=400)
        try:
            parsed = parse(file.filename or "", data)
            await sc.store_export(session, target, file.filename or "", parsed)
        except StudioExportError as exc:
            await session.rollback()
            return await _page(request, error=f"Upload refused: {exc}", status_code=400)
    logger.info("scorecard: Studio export for %s stored (%s rows, to %s)", channel, len(parsed.rows), parsed.range_end)
    msg = f"{target.name}: {len(parsed.rows)} videos, Studio data as of {parsed.range_end}"
    return RedirectResponse(f"/scorecard?msg={quote(msg)}", status_code=303)
