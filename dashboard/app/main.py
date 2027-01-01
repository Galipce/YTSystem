import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

from fastapi import Form, FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, or_, select, update

from dashboard.app import home
from dashboard.app.auth import require_operator
from dashboard.app.diagnosis import router as diagnosis_router
from dashboard.app.scorecard import router as scorecard_router
from dashboard.app.vidpulse import router as vidpulse_router
from shared import fact_check
from shared.db import get_channel, get_session
from shared.config import settings
from shared import channel_changes as cc
from shared.models import ChannelChangeProposal
from shared.models import Channel, ImageSpendMonth, LlmSpendMonth, NicheScore, PolicyUpdate, StateTransition, TrendSnapshot, Video, VideoState
from shared.queue import trigger_idea_gen_if_room
from shared.youtube_metadata import NOTE_MAX, with_note
from shared.stored_rules import stored_concept, stored_topic
from services.uploader.generator import upload_shorts_by_id, upload_video_by_id

logger = logging.getLogger(__name__)

LOOKBACK = timedelta(days=7)

BASE_DIR = Path(__file__).resolve().parent
MEDIA_ROOT = BASE_DIR.parents[1] / "data" / "media"
MEDIA_ROOT.mkdir(parents=True, exist_ok=True)

def _humanize_seconds(seconds: float) -> str:
    """Coarsest-unit-first duration for the video-detail timeline (e.g.
    "2 gün 3 sa", "45 dk 0 sn") - a bare timestamp list doesn't answer "which
    step took how long," this does."""
    seconds = max(0, int(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    if days:
        return f"{days} gün {hours} sa"
    if hours:
        return f"{hours} sa {minutes} dk"
    if minutes:
        return f"{minutes} dk {secs} sn"
    return f"{secs} sn"


app = FastAPI(title="YTSystem Dashboard")
app.middleware("http")(require_operator)  # spec 0001: everything but the public pages needs the operator
app.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")
app.mount("/media", StaticFiles(directory=MEDIA_ROOT), name="media")
templates = Jinja2Templates(directory=BASE_DIR / "templates")
templates.env.globals["facts_card"] = fact_check.card  # spec 0030, _facts.html
templates.env.globals.update(local_time=home.local_time, state_label=home.state_name)  # spec 0034
app.include_router(vidpulse_router)
app.include_router(diagnosis_router)
app.include_router(scorecard_router)  # spec 0021


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/about", response_class=HTMLResponse)
async def about(request: Request):
    """Google OAuth verification requires a homepage explaining what the
    app does and why it needs each requested scope - see CLAUDE.md's
    OAuth verification notes."""
    return templates.TemplateResponse(request, "about.html", {})


@app.get("/privacy", response_class=HTMLResponse)
async def privacy(request: Request):
    """Google OAuth verification requires a hosted, publicly reachable
    privacy policy for any app requesting sensitive scopes - see
    CLAUDE.md's OAuth verification notes."""
    return templates.TemplateResponse(request, "privacy.html", {})


# Per-channel about/privacy pages for additional channels' own OAuth
# verification - additive only, the bare /about and /privacy above stay
# untouched (Google's already-approved verification for Mind Patterns
# points at those exact URLs; changing them in place would break it).
# Explicit dict, not a dynamic filename-from-URL, so an unknown slug 404s
# instead of trying to load an arbitrary template path.
_CHANNEL_ABOUT_TEMPLATES = {"delta_ledger": "about_delta_ledger.html"}
_CHANNEL_PRIVACY_TEMPLATES = {"delta_ledger": "privacy_delta_ledger.html"}


@app.get("/about/{slug}", response_class=HTMLResponse)
async def about_channel(request: Request, slug: str):
    template = _CHANNEL_ABOUT_TEMPLATES.get(slug)
    if template is None:
        return RedirectResponse("/about", status_code=303)
    return templates.TemplateResponse(request, template, {})


@app.get("/privacy/{slug}", response_class=HTMLResponse)
async def privacy_channel(request: Request, slug: str):
    template = _CHANNEL_PRIVACY_TEMPLATES.get(slug)
    if template is None:
        return RedirectResponse("/privacy", status_code=303)
    return templates.TemplateResponse(request, template, {})


STRATEGY_REPORTS_DIR = BASE_DIR.parents[1] / "data"


@app.get("/strategy", response_class=HTMLResponse)
async def strategy(request: Request):
    """Renders the most recent data/strategy_report_*.md as HTML - these
    are one-off deep research reports (youtube-strategist agent output),
    not a live-queried table like the rest of the dashboard."""
    import markdown

    reports = sorted(STRATEGY_REPORTS_DIR.glob("strategy_report_*.md"), reverse=True)
    if not reports:
        body_html = "<p>No strategy report yet.</p>"
        report_date = None
    else:
        report_date = reports[0].stem.replace("strategy_report_", "")
        body_html = markdown.markdown(
            reports[0].read_text(encoding="utf-8"),
            extensions=["tables", "fenced_code"],
        )
    return templates.TemplateResponse(
        request, "strategy.html", {"body_html": body_html, "report_date": report_date}
    )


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
            "ai_summary": r.ai_summary,
            "relevance": r.relevance,
        }
        for r in rows
    ]


@app.get("/api/pipeline")
async def pipeline(channel: str | None = None):
    """Video counts by state (M2 production pipeline). `channel` is a
    channel slug - omit for the system-wide count (unchanged default
    behavior for any existing caller)."""
    async with get_session() as session:
        query = select(Video.state)
        if channel:
            query = query.join(Channel, Video.channel_id == Channel.id).where(Channel.slug == channel)
        result = await session.execute(query)
        states = [row[0].value for row in result.all()]
    counts: dict[str, int] = {}
    for state in states:
        counts[state] = counts.get(state, 0) + 1
    return {"videos_by_state": counts}


@app.get("/api/videos")
async def videos(limit: int = 20, channel: str | None = None):
    """Recent pipeline videos, newest first. `channel` is a channel slug -
    omit for the system-wide list (unchanged default behavior)."""
    async with get_session() as session:
        query = select(Video).order_by(Video.created_at.desc())
        if channel:
            query = query.join(Channel, Video.channel_id == Channel.id).where(Channel.slug == channel)
        result = await session.execute(query.limit(limit))
        rows = result.scalars().all()
    return [
        {
            "id": str(r.id),
            "title": r.title,
            "niche": r.niche,
            "sub_niche": r.sub_niche,
            "state": r.state.value,
            "originality_score": r.originality_score,
            "video_path": r.video_path,
            "shorts_video_path": r.shorts_video_path,
            "thumbnail_path": r.thumbnail_path,
            "metadata_titles": r.metadata_titles,
            "metadata_description": r.metadata_description,
            "metadata_tags": r.metadata_tags,
            "metadata_chapters": r.metadata_chapters,
            "contains_synthetic_media": r.contains_synthetic_media,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


async def _spend_this_month() -> dict | None:
    """Spec 0023 (plan R-7): this UTC month's Anthropic and image-model spend, next to each other.
    None when the database cannot be read - the home page still renders."""
    month = datetime.now(timezone.utc).strftime("%Y-%m")
    try:
        async with get_session() as session:
            text = await session.scalar(select(LlmSpendMonth.total_usd).where(LlmSpendMonth.month == month))
            images = await session.scalar(select(ImageSpendMonth.total_usd).where(ImageSpendMonth.month == month))
    except Exception as exc:
        logger.warning("dashboard: spend figures unavailable: %r", exc)
        return None
    return {
        "month": month,
        "anthropic": float(text or 0), "anthropic_cap": settings.anthropic_monthly_cap_usd,
        "images": float(images or 0), "images_cap": settings.image_monthly_cap_usd,
    }


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {
        "spend": await _spend_this_month(), "o": await home.overview(get_session), "today": home.today_line()})


@app.get("/research", response_class=HTMLResponse)
async def research(request: Request):
    return templates.TemplateResponse(request, "research.html", {})


PAGE_SIZE = 25


@app.get("/videos", response_class=HTMLResponse)
async def videos_page(request: Request, state: str | None = None, channel: str | None = None, page: int = 1):
    """Compact table, not full cards - this list only grows (4 new videos/
    day now that production runs every 6h), so it needs to stay scannable
    at any size rather than getting heavier per video. Per-video detail
    (players, full metadata, upload buttons) lives at /videos/{id}."""
    page = max(1, page)
    async with get_session() as session:
        query = select(Video).order_by(Video.created_at.desc())
        if state:
            query = query.where(Video.state == VideoState(state))
        if channel:
            query = query.join(Channel, Video.channel_id == Channel.id).where(Channel.slug == channel)
        count_query = select(func.count()).select_from(query.subquery())
        total = (await session.execute(count_query)).scalar_one()
        result = await session.execute(query.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE))
        rows = result.scalars().all()
        channels = (await session.execute(select(Channel).order_by(Channel.name))).scalars().all()
    return templates.TemplateResponse(
        request,
        "videos.html",
        {
            "videos": rows,
            "state_filter": state,
            "all_states": [s.value for s in VideoState],
            "channels": channels,
            "channel_filter": channel,
            "page": page,
            "has_next": page * PAGE_SIZE < total,
            "total": total,
        },
    )


@app.get("/videos/{video_id}", response_class=HTMLResponse)
async def video_detail_page(request: Request, video_id: str, msg: str | None = None, error: str | None = None):
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None:
            return RedirectResponse("/videos", status_code=303)
        channel = await session.get(Channel, video.channel_id)
        result = await session.execute(
            select(StateTransition)
            .where(StateTransition.video_id == video.id)
            .order_by(StateTransition.created_at)
        )
        transitions = result.scalars().all()

    # Duration each step actually took: time between this transition and
    # the previous one (i.e. how long the video sat in from_state before
    # this stage picked it up and moved it on) - this is what answers
    # "which step took how long," not just a bare timestamp list.
    timeline = []
    prev_at = video.created_at
    for t in transitions:
        timeline.append({
            "from_state": t.from_state, "to_state": t.to_state,
            "reason": t.reason, "at": t.created_at,
            "duration": _humanize_seconds((t.created_at - prev_at).total_seconds()),
        })
        prev_at = t.created_at

    return templates.TemplateResponse(
        request, "video_detail.html", {"v": video, "channel": channel, "msg": msg, "error": error, "timeline": timeline}
    )


@app.post("/videos/{video_id}/upload")
async def upload_video_now(video_id: str):
    """Manual "Upload to YouTube" button - uploads immediately (in-request,
    not queued) so the dashboard can show a real success/failure result
    right away, rather than the daily cron / approval-triggered async job."""
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None:
            return RedirectResponse("/videos?error=" + quote("Video bulunamadı"), status_code=303)
        if video.youtube_video_id:
            return RedirectResponse(f"/videos/{video_id}?error=" + quote("Uzun video zaten yüklenmiş"), status_code=303)
        if not video.video_path:
            return RedirectResponse(f"/videos/{video_id}?error=" + quote("Uzun video henüz hazır değil"), status_code=303)

    try:
        youtube_id = await upload_video_by_id(uuid.UUID(video_id))
    except Exception as exc:
        return RedirectResponse(f"/videos/{video_id}?error=" + quote(f"Uzun video yüklenemedi: {exc}"), status_code=303)
    return RedirectResponse(f"/videos/{video_id}?msg=" + quote(f"Uzun video yüklendi: {youtube_id}"), status_code=303)


@app.post("/videos/{video_id}/upload-shorts")
async def upload_shorts_now(video_id: str):
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None:
            return RedirectResponse("/videos?error=" + quote("Video bulunamadı"), status_code=303)
        if video.shorts_youtube_video_id:
            return RedirectResponse(f"/videos/{video_id}?error=" + quote("Short zaten yüklenmiş"), status_code=303)
        if not video.shorts_video_path:
            return RedirectResponse(f"/videos/{video_id}?error=" + quote("Short henüz hazır değil"), status_code=303)

    try:
        youtube_id = await upload_shorts_by_id(uuid.UUID(video_id))
    except Exception as exc:
        return RedirectResponse(f"/videos/{video_id}?error=" + quote(f"Short yüklenemedi: {exc}"), status_code=303)
    return RedirectResponse(f"/videos/{video_id}?msg=" + quote(f"Short yüklendi: {youtube_id}"), status_code=303)


@app.post("/videos/{video_id}/upload-all")
async def upload_all_now(video_id: str):
    """Spec 0012: one button uploads the long-form cut, then the Shorts cut.
    A cut already on YouTube or not made is skipped, so a second click only
    fills in what is missing; a long-form failure stops before the Short."""
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None:
            return RedirectResponse("/videos?error=" + quote("Video bulunamadı"), status_code=303)
        cuts = [
            ("Uzun video", video.video_path, video.youtube_video_id, upload_video_by_id),
            ("Short", video.shorts_video_path, video.shorts_youtube_video_id, upload_shorts_by_id),
        ]

    outcomes = []
    for label, path, youtube_id, upload in cuts:
        if not path:
            outcomes.append(f"{label}: hazır değil")
            continue
        if youtube_id:
            outcomes.append(f"{label}: zaten YouTube'da")
            continue
        try:
            new_id = await upload(uuid.UUID(video_id))
        except Exception as exc:
            outcomes.append(f"{label} yüklenemedi: {exc}")
            return RedirectResponse(
                f"/videos/{video_id}?error={quote(' · '.join(outcomes))}", status_code=303
            )
        outcomes.append(f"{label}: yüklendi ({new_id})")
    return RedirectResponse(f"/videos/{video_id}?msg={quote(' · '.join(outcomes))}", status_code=303)


@app.get("/related-videos", response_class=HTMLResponse)
async def related_videos_page(request: Request):
    """Spec 0015, requirement 6: Shorts uploaded since deploy, now public, whose
    "Related video" the owner has not marked as set - the API cannot set it."""
    now = datetime.now(timezone.utc)
    async with get_session() as session:
        rows = (await session.execute(
            select(Video)
            .where(
                Video.related_video.in_(["pending", "reminded"]),
                Video.shorts_scheduled_publish_at <= now,
                Video.youtube_video_id.is_not(None),
                Video.scheduled_publish_at <= now,  # its long-form is public too (review r1, L-1)
            )
            .order_by(Video.shorts_scheduled_publish_at.asc())
        )).scalars().all()
    return templates.TemplateResponse(request, "related_videos.html", {"videos": rows})


@app.post("/related-videos/{video_id}/set")
async def mark_related_video_set(video_id: str):
    """The owner's statement that "Related video" is set in Studio; nothing checks YouTube."""
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is not None and video.related_video in ("pending", "reminded"):
            video.related_video = "set"
            session.add(
                StateTransition(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    from_state=video.state,
                    to_state=video.state,
                    reason="owner: Related video set on the Short (spec 0015)",
                )
            )
            await session.commit()
    return RedirectResponse("/related-videos", status_code=303)


@app.get("/review", response_class=HTMLResponse)
async def review_page(request: Request, channel: str | None = None, note_for: str | None = None,
                      note_error: str | None = None):
    """Human review gate (CLAUDE.md: first 90 days, every video needs a
    one-click approve/reject+reason before it can be uploaded)."""
    async with get_session() as session:
        query = select(Video).where(Video.state == VideoState.PENDING_REVIEW).order_by(Video.created_at.asc())
        if channel:
            query = query.join(Channel, Video.channel_id == Channel.id).where(Channel.slug == channel)
        result = await session.execute(query)
        rows = result.scalars().all()
        channels = (await session.execute(select(Channel).order_by(Channel.name))).scalars().all()
    return templates.TemplateResponse(
        request, "review.html", {"videos": rows, "channels": channels, "channel_filter": channel,
                                 "note_for": note_for, "note_error": note_error, "note_max": NOTE_MAX}
    )


@app.post("/review/{video_id}/approve")
async def approve_video(video_id: str):
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None or video.state != VideoState.PENDING_REVIEW:
            return RedirectResponse("/review", status_code=303)
        if (getattr(video, "metadata_validation", None) or {}).get("note_hard"):
            # Spec 0019, review r1 L-1: the owner's note blocks the upload and only the note can
            # fix it - approved, the video would sit blocked with its note no longer editable.
            message = "Onaylanmadı: notun yüklemeyi engelliyor. Önce notu düzelt ya da sil."
            return RedirectResponse(f"/review?note_for={video_id}&note_error={quote(message)}", status_code=303)
        video.state = VideoState.APPROVED
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.PENDING_REVIEW,
                to_state=VideoState.APPROVED,
                reason="human review: approved",
            )
        )
        await session.commit()
    # Upload is manual-only (the /videos page's "Upload to YouTube"
    # button) - per user direction, approval just clears the review gate,
    # it doesn't trigger a YouTube upload on its own anymore.
    return RedirectResponse("/review", status_code=303)


@app.post("/review/{video_id}/thumbnail/{n}")
async def select_thumbnail(video_id: str, n: int):
    """Spec 0023, requirement 8: the owner picks one of the three variants (n = 1..3); the upload
    sends the selected one (thumbnail_path follows it). Only while the video waits in review.
    Spec 0025: a video with one thumbnail shows no picker; n other than 1 changes nothing."""
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        variants = (getattr(video, "thumbnail_variants", None) or []) if video is not None else []
        if video is None or video.state != VideoState.PENDING_REVIEW or not 1 <= n <= len(variants):
            return RedirectResponse("/review", status_code=303)
        video.thumbnail_selected = n - 1
        video.thumbnail_path = variants[n - 1]["path"]
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=video.state,
                to_state=video.state,
                reason=f"owner: thumbnail variant {n} selected (spec 0023)",
            )
        )
        await session.commit()
    return RedirectResponse(f"/review#video-{video_id}", status_code=303)


@app.post("/review/{video_id}/note")
async def save_owner_note(video_id: str, note: str = Form("")):
    """Spec 0019, requirement 5: the owner's optional note (at most NOTE_MAX characters) for the
    long-form description. Over the limit it is refused with the limit named and nothing is saved;
    otherwise it is saved and checked like every other description line (with_note)."""
    note = note.strip()
    if len(note) > NOTE_MAX:
        message = f"Not kaydedilmedi: {len(note)} karakter, sınır {NOTE_MAX}."
        return RedirectResponse(f"/review?note_for={video_id}&note_error={quote(message)}", status_code=303)
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None or video.state != VideoState.PENDING_REVIEW:
            return RedirectResponse("/review", status_code=303)
        slug = (await get_channel(session, video.channel_id)).slug
        concept, topic = stored_concept(video, slug), stored_topic(video, slug)
        video.owner_note = note or None
        video.metadata_validation = with_note(video, concept=concept, topic=topic)
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=video.state,
                to_state=video.state,
                reason=f"owner: note {'saved' if note else 'cleared'} (spec 0019)",
            )
        )
        await session.commit()
    return RedirectResponse("/review", status_code=303)


@app.post("/review/{video_id}/reject")
async def reject_video(video_id: str, reason: str = Form(...)):
    async with get_session() as session:
        video = await session.get(Video, uuid.UUID(video_id))
        if video is None or video.state != VideoState.PENDING_REVIEW:
            return RedirectResponse("/review", status_code=303)
        video.state = VideoState.REJECTED
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.PENDING_REVIEW,
                to_state=VideoState.REJECTED,
                reason=f"human review: rejected - {reason}",
            )
        )
        await session.commit()
        channel_id = video.channel_id
    await _start_next_video(channel_id)
    return RedirectResponse("/review", status_code=303)


async def _start_next_video(channel_id) -> None:
    """Spec 0011, requirement 5: the owner's reject starts the channel's next
    video under the limits; after the day's 2 it waits for 00:00 UTC.
    The reject is already saved: if starting the next video fails (Redis
    down), the 10-minute sweep starts it - the owner must not see an error
    for a reject that worked (review round 1, L-1)."""
    try:
        await trigger_idea_gen_if_room(channel_id)
    except Exception:
        logger.exception("reject: saved, but the next video was not started - the sweep will")


# An upload holds the row this long (services/uploader/generator.py, _mark_uploading).
UPLOAD_CLAIM = timedelta(minutes=30)


@app.post("/videos/{video_id}/reject")
async def reject_approved_video(video_id: str, reason: str = Form("")):
    """Spec 0030: an approved video that is not on YouTube can still be rejected. One conditional
    write decides, so an upload that started meanwhile is never overwritten."""
    back = f"/videos/{video_id}"
    reason = reason.strip()
    if not reason:
        return RedirectResponse(f"{back}?error={quote('Reddetme sebebini yaz')}", status_code=303)
    async with get_session() as session:
        result = await session.execute(
            update(Video)
            .where(
                Video.id == uuid.UUID(video_id), Video.state == VideoState.APPROVED,
                Video.youtube_video_id.is_(None), Video.shorts_youtube_video_id.is_(None),
                or_(Video.claimed_at.is_(None), Video.claimed_at < datetime.now(timezone.utc) - UPLOAD_CLAIM),
            )
            .values(state=VideoState.REJECTED, claimed_at=None)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            await session.rollback()
            text = "Reddedilmedi: yalnız onaylanmış, YouTube'da olmayan ve o an yüklenmeyen bir video reddedilebilir"
            return RedirectResponse(f"{back}?error={quote(text)}", status_code=303)
        session.add(StateTransition(
            id=uuid.uuid4(), video_id=uuid.UUID(video_id), from_state=VideoState.APPROVED,
            to_state=VideoState.REJECTED, reason=f"human review: rejected after approval - {reason}",
        ))
        await session.commit()
        channel_id = (await session.get(Video, uuid.UUID(video_id))).channel_id
    await _start_next_video(channel_id)
    return RedirectResponse(f"{back}?msg=Reddedildi", status_code=303)


# --- Spec 0024 (Requirement 12): channel changes need the owner's approval -------------------

@app.get("/channel-changes", response_class=HTMLResponse)
async def channel_changes_page(request: Request):
    """The exact playlist and keyword list per channel, with one Approve and one Decline for the
    lists waiting; applied / declined lists show their outcome. Nothing here calls YouTube."""
    async with get_session() as session:
        rows = (await session.execute(
            select(ChannelChangeProposal).order_by(ChannelChangeProposal.created_at.desc()).limit(10)
        )).scalars().all()
    waiting = [r for r in rows if r.status == cc.WAITING]
    approved = [r for r in rows if r.status == cc.APPROVED]
    latest = [r for r in rows if r.created_at == rows[0].created_at] if rows else []
    return templates.TemplateResponse(request, "channel_changes.html", {
        "cc": cc, "waiting": waiting, "approved": approved,
        "shown": waiting or approved or latest,
        "can_build": not waiting and not approved,
        "msg": request.query_params.get("msg"), "error": request.query_params.get("error"),
    })


@app.post("/channel-changes/decide")
async def channel_changes_decide(action: str = Form(...), ids: list[str] = Form(...)):
    """One-off: Approve or Decline applies to exactly the lists the page showed."""
    if action not in ("approve", "decline"):
        return RedirectResponse("/channel-changes?error=" + quote("unknown action"), status_code=303)
    try:
        proposal_ids = [uuid.UUID(i) for i in ids]
    except ValueError:
        return RedirectResponse("/channel-changes?error=" + quote("unknown list"), status_code=303)
    async with get_session() as session:
        changed = await cc.decide(session, proposal_ids, approve=action == "approve")
    if not changed:
        return RedirectResponse("/channel-changes?error=" + quote("that list was already decided"), status_code=303)
    msg = ("Approved - applied by the daily job at 11:30 UTC, within the quota floor" if action == "approve"
           else "Declined - nothing changes on YouTube")
    return RedirectResponse("/channel-changes?msg=" + quote(msg), status_code=303)


@app.post("/channel-changes/build")
async def channel_changes_build():
    """A fresh list from live YouTube reads (read-only); it again waits for approval."""
    try:
        await cc.build_all()
    except Exception as exc:
        logger.warning("channel_changes: build failed: %s", exc)
        return RedirectResponse("/channel-changes?error=" + quote(f"list not built: {exc}"[:200]), status_code=303)
    return RedirectResponse("/channel-changes?msg=" + quote("New list built - check it, then approve or decline"),
                            status_code=303)


# --- Spec 0026: renew a channel's YouTube connection -------------------------------------------
# The Google side lives in shared/youtube_oauth.py (FD-3). The new refresh token is written only
# after every check there passed; nothing here ever shows or logs a token, secret or code (R-6).

def _renewal_redis():
    from redis.asyncio import Redis

    return Redis.from_url(settings.redis_url)


async def _connection_channels() -> list[Channel]:
    """Channels with YouTube keys (an OAuth client stored), in a stable order."""
    async with get_session() as session:
        result = await session.execute(
            select(Channel).where(Channel.youtube_client_id.is_not(None)).order_by(Channel.slug)
        )
        return list(result.scalars().all())


async def _channel_by_slug(slug: str) -> Channel | None:
    async with get_session() as session:
        result = await session.execute(select(Channel).where(Channel.slug == slug))
        return result.scalar_one_or_none()


async def _store_refresh_token(channel_id, refresh_token: str) -> None:
    async with get_session() as session:
        channel = await session.get(Channel, channel_id)
        channel.youtube_refresh_token = refresh_token
        await session.commit()


async def _connections_page(request: Request, *, msg=None, error=None, consent: dict | None = None):
    import asyncio

    from shared.youtube_oauth import connection_state

    channels = await _connection_channels()
    states = await asyncio.gather(*(connection_state(c) for c in channels))
    consent = consent or {}
    rows = [{"channel": c, "state": s, "consent_url": consent.get(c.slug)} for c, s in zip(channels, states)]
    return templates.TemplateResponse(request, "youtube_connections.html",
                                      {"rows": rows, "msg": msg, "error": error})


@app.get("/youtube-connections", response_class=HTMLResponse)
async def youtube_connections(request: Request, msg: str | None = None, error: str | None = None):
    return await _connections_page(request, msg=msg, error=error)


@app.post("/youtube-connections/{slug}/start", response_class=HTMLResponse)
async def youtube_connection_start(request: Request, slug: str):
    from shared.youtube_oauth import start_renewal

    channel = await _channel_by_slug(slug)
    if channel is None:
        return HTMLResponse("Kanal bulunamadı", status_code=404)
    if not channel.youtube_client_id:
        return RedirectResponse("/youtube-connections?error=" + quote(
            f"{channel.name}: OAuth istemcisi kayıtlı değil, önce kanal kurulumu çalışmalı"), status_code=303)
    redis = _renewal_redis()
    try:
        url = await start_renewal(channel, redis)
    except Exception as exc:
        logger.error("youtube renewal: %s - not started (%s)", slug, type(exc).__name__)
        return RedirectResponse("/youtube-connections?error=" + quote(
            f"{channel.name}: yenileme başlatılamadı ({type(exc).__name__}), tekrar dene"), status_code=303)
    finally:
        await redis.aclose()
    # Rendered, not redirected: the consent link carries the renewal's state.
    return await _connections_page(request, consent={slug: url})


@app.post("/youtube-connections/{slug}/complete")
async def youtube_connection_complete(slug: str, pasted: str = Form("")):
    from shared.youtube_oauth import complete_renewal, finish_renewal

    channel = await _channel_by_slug(slug)
    if channel is None:
        return HTMLResponse("Kanal bulunamadı", status_code=404)
    redis = _renewal_redis()
    try:
        try:
            outcome = await complete_renewal(channel, pasted, redis)
        except Exception as exc:  # the type only, as below
            logger.error("youtube renewal: %s - not finished (%s)", slug, type(exc).__name__)
            return RedirectResponse("/youtube-connections?error=" + quote(
                f"{channel.name}: yenileme bitirilemedi ({type(exc).__name__}); hiçbir şey değişmedi, "
                "yeni bir yenileme başlat"), status_code=303)
        if not outcome.ok:
            return RedirectResponse("/youtube-connections?error=" + quote(f"{channel.name}: {outcome.message}"),
                                    status_code=303)
        try:
            await _store_refresh_token(channel.id, outcome.refresh_token)
        except Exception as exc:
            # Never the exception text: a database error carries every bound value - the new
            # token included (same rule as scripts/bootstrap_channels.py, review 0007 M-1).
            logger.error("youtube renewal: %s - storing the new token failed (%s)", slug, type(exc).__name__)
            return RedirectResponse("/youtube-connections?error=" + quote(
                f"{channel.name}: yeni erişim kaydedilemedi ({type(exc).__name__}); eskisi "
                "duruyor, yeni bir yenileme başlat"), status_code=303)
        message = outcome.message
        try:
            await finish_renewal(channel, redis)
        except Exception as exc:  # the new token is already stored
            logger.error("youtube renewal: %s - renewed, old access not cleared (%s)", slug, type(exc).__name__)
            message += ". Eski erişim temizlenemedi, yüklemeler bir saate kadar hata verebilir"
    finally:
        await redis.aclose()
    return RedirectResponse("/youtube-connections?msg=" + quote(f"{channel.name}: {message}"),
                            status_code=303)
