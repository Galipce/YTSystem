from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select

from shared.db import get_session
from shared.models import NicheScore, PolicyUpdate, TrendSnapshot

LOOKBACK = timedelta(days=7)

BASE_DIR = Path(__file__).resolve().parent

app = FastAPI(title="YTSystem Dashboard")
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
templates = Jinja2Templates(directory=BASE_DIR / "templates")


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/api/niches")
async def niches():
    """Latest niche_analyzer run's scored candidates, highest first."""
    async with get_session() as session:
        max_computed_at = await session.scalar(select(func.max(NicheScore.computed_at)))
        if max_computed_at is None:
            return []
        result = await session.execute(
            select(NicheScore)
            .where(NicheScore.computed_at == max_computed_at)
            .order_by(NicheScore.total_score.desc())
        )
        rows = result.scalars().all()
    return [
        {
            "niche": r.niche,
            "geo": r.geo,
            "total_score": r.total_score,
            "demand_score": r.demand_score,
            "competition_score": r.competition_score,
            "rpm_score": r.rpm_score,
            "producibility_score": r.producibility_score,
            "policy_risk_score": r.policy_risk_score,
            "multilingual_score": r.multilingual_score,
            "computed_at": r.computed_at.isoformat(),
        }
        for r in rows
    ]


@app.get("/api/trends")
async def trends(limit: int = 15):
    """Recent trend_snapshots (last 7 days), highest value first."""
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(TrendSnapshot)
            .where(TrendSnapshot.collected_at >= since)
            .order_by(TrendSnapshot.value.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
    return [
        {
            "source": r.source,
            "geo": r.geo,
            "category": r.category,
            "keyword": r.keyword,
            "metric_type": r.metric_type,
            "value": r.value,
            "collected_at": r.collected_at.isoformat(),
        }
        for r in rows
    ]


@app.get("/api/policy-updates")
async def policy_updates(limit: int = 15):
    """Recent platform/policy changelog entries (last 7 days)."""
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(PolicyUpdate)
            .where(PolicyUpdate.collected_at >= since)
            .order_by(PolicyUpdate.collected_at.desc())
            .limit(limit)
        )
        rows = result.scalars().all()
    return [
        {
            "source": r.source,
            "title": r.title,
            "url": r.url,
            "published_at": r.published_at.isoformat() if r.published_at else None,
        }
        for r in rows
    ]


@app.get("/api/pipeline")
async def pipeline():
    """Populated once the M2 production pipeline exists. Empty for now."""
    return {"videos_by_state": {}}


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {})
