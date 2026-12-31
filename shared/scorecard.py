"""Spec 0021 - the weekly distribution scorecard and the week-8 decision report.

Sources, each optional - a missing one shows as "unavailable" / "no Studio data this week",
never as an invented number:
- the latest YouTube Studio "Content" export the owner uploaded (impressions, click-through,
  percentage viewed - shared/studio_export.py);
- the database (which YouTube IDs are long-form or Shorts, and when they went public);
- YouTube Analytics (traffic sources, subscribers, Partner Programme progress) and the Data API
  (a judged video that was deleted or made private/unlisted);
- GitHub's public commits API (what was merged to master during the window).

`send_if_due` runs from the scheduler every day at 06:00 UTC (09:00 Istanbul): it sends the
scorecard of the last completed window week once, so a Monday that failed is sent the next day.
The dashboard shows the stored payload, so page and message carry the same numbers.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

import httpx
from sqlalchemy import select

from shared import measurement as m
from shared.config import settings
from shared.db import get_session
from shared.models import (Channel, MeasurementWindow, PublishedVideo, ScorecardSend, StudioExport, StudioVideoStat,
                           Video)
from shared.notify import notify_telegram
from shared.studio_export import StudioExport as ParsedExport
from shared.studio_export import StudioExportError
from shared.youtube_client import YouTubeClient

logger = logging.getLogger(__name__)

SHORT_MAX_S = 180  # a video unknown to the database counts as a Short up to this length
CHANGES_MAX_PAGES = 10  # 1,000 commits
TELEGRAM_LIMIT = 4000  # Telegram refuses over 4096 characters; a margin for safety
ANALYTICS_LAG_DAYS = 2  # YouTube Analytics is a couple of days behind; the scorecard says so
NO_STUDIO = "no Studio data this week"
NO_RETENTION = "no data yet"  # spec 0024: a video without retention data yet - never a number
RETENTION_AT_S = 30
UNAVAILABLE = "unavailable"
PUBLIC = "public"
# creatorContentType values exactly as the Analytics API returns them (checked live 2026-12-12).
CT_SHORTS = "shorts"
CT_LONG = "videoOnDemand"


@dataclass(frozen=True)
class VideoFact:
    youtube_video_id: str
    kind: str  # "long" | "short"
    published_on: date | None
    title: str


def _local_day(moment: datetime | None) -> date | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(m.TZ).date()


def _day_start_utc(day: date) -> datetime:
    return datetime.combine(day, time(0, 0), tzinfo=m.TZ).astimezone(timezone.utc)


def today_local(now: datetime | None = None) -> date:
    return (now or datetime.now(timezone.utc)).astimezone(m.TZ).date()


async def current_window(session) -> m.Window:
    """Spec 0024 (Requirement 1): the latest restart recorded in measurement_windows, or the
    original spec 0021 window when none is recorded."""
    rows = (await session.execute(
        select(MeasurementWindow.start, MeasurementWindow.reason, MeasurementWindow.recorded_on)
        .order_by(MeasurementWindow.start)
    )).all()
    if not rows:
        return m.ORIGINAL
    previous = m.WINDOW_START if len(rows) == 1 else rows[-2].start
    last = rows[-1]
    return m.Window(start=last.start, restarted_from=previous, reason=last.reason, recorded_on=last.recorded_on)


def window_of(payload: dict) -> m.Window:
    """The window a stored payload was built in (payloads from before spec 0024 have none)."""
    w = payload.get("window")
    if not w:
        return m.ORIGINAL
    return m.Window(start=date.fromisoformat(w["start"]),
                    restarted_from=date.fromisoformat(w["restarted_from"]) if w.get("restarted_from") else None,
                    reason=w.get("reason") or "")


# --- Storing an upload ------------------------------------------------------------------------

def check_export_for(channel: Channel, export: ParsedExport, window: m.Window = m.ORIGINAL) -> None:
    """Refusals that need the channel: the wrong channel's file, or a range that starts after
    the window (impressions are counted over the export's range, so it must cover the window)."""
    if export.channel_name and export.channel_name.strip().lower() != channel.name.strip().lower():
        raise StudioExportError(f"this export is for {export.channel_name!r}, not {channel.name!r}")
    if export.range_start > window.start:
        raise StudioExportError(
            f"the export starts on {export.range_start} - pick a range that starts on or before {window.start}"
        )


async def store_export(session, channel: Channel, file_name: str, export: ParsedExport) -> uuid.UUID:
    """One transaction: the export and all its rows, or nothing."""
    check_export_for(channel, export, await current_window(session))
    row = StudioExport(
        id=uuid.uuid4(), channel_id=channel.id, range_start=export.range_start,
        range_end=export.range_end, file_name=(file_name or "export.zip")[:255],
    )
    session.add(row)
    for r in export.rows:
        session.add(StudioVideoStat(
            id=uuid.uuid4(), export_id=row.id, youtube_video_id=r.youtube_video_id[:32], title=r.title[:512],
            published_on=r.published_on, duration_s=r.duration_s, views=r.views, impressions=r.impressions,
            ctr=r.ctr, viewed_pct=r.viewed_pct,
        ))
    await session.commit()
    return row.id


# --- Reading the database ---------------------------------------------------------------------

async def channel_facts(session, channel: Channel) -> dict[str, VideoFact]:
    facts: dict[str, VideoFact] = {}
    imported = (await session.execute(
        select(PublishedVideo).where(PublishedVideo.channel_id == channel.id)
    )).scalars().all()
    for p in imported:
        facts[p.youtube_video_id] = VideoFact(
            p.youtube_video_id, "short" if p.kind == "short" else "long", _local_day(p.published_at), p.title or ""
        )
    videos = (await session.execute(
        select(Video).where(Video.channel_id == channel.id, Video.youtube_video_id.is_not(None))
    )).scalars().all()
    for v in videos:  # the pipeline's own record wins over an import of the same ID
        facts[v.youtube_video_id] = VideoFact(
            v.youtube_video_id, "long", _local_day(v.scheduled_publish_at or v.uploaded_at), v.title or ""
        )
        if v.shorts_youtube_video_id:
            facts[v.shorts_youtube_video_id] = VideoFact(
                v.shorts_youtube_video_id, "short", _local_day(v.shorts_scheduled_publish_at or v.uploaded_at),
                v.shorts_title or v.title or "",
            )
    return facts


async def latest_export(session, channel: Channel) -> tuple[StudioExport | None, dict[str, StudioVideoStat]]:
    export = (await session.execute(
        select(StudioExport).where(StudioExport.channel_id == channel.id)
        .order_by(StudioExport.uploaded_at.desc(), StudioExport.range_end.desc()).limit(1)
    )).scalars().first()
    if export is None:
        return None, {}
    stats = (await session.execute(
        select(StudioVideoStat).where(StudioVideoStat.export_id == export.id)
    )).scalars().all()
    return export, {s.youtube_video_id: s for s in stats}


# --- The card (pure) --------------------------------------------------------------------------

def window_videos(facts: dict[str, VideoFact], stats: dict, until: date,
                  window: m.Window = m.ORIGINAL) -> list[VideoFact]:
    """Every video published in the window up to `until`: the database's, plus export rows the
    database does not know (kind by length)."""
    seen = dict(facts)
    for vid, s in stats.items():
        if vid not in seen:
            kind = "short" if (s.duration_s or 0) <= SHORT_MAX_S else "long"
            seen[vid] = VideoFact(vid, kind, s.published_on, s.title or "")
    return sorted(
        (f for f in seen.values() if window.in_window(f.published_on) and f.published_on <= until),
        key=lambda f: (f.published_on, f.youtube_video_id),
    )


def retention_at(curve: list[tuple[float, float]] | None, duration_s: int | None,
                 at_s: int = RETENTION_AT_S) -> float | None:
    """Spec 0024 (Requirement 7): the share (%) still watching at `at_s` seconds - the curve's
    point at that moment or the nearest one before it (YouTube reports every 1% of the length:
    a 584 s video -> the 0.05 point, 29.2 s; a 200 s video -> 0.15, 30 s). None = no data yet:
    no curve, no length, or no point at or before `at_s` (a video over 50 minutes)."""
    if not curve or not duration_s or duration_s <= 0:
        return None
    target = at_s / duration_s
    before = [watch for ratio, watch in curve if ratio <= target + 1e-9]
    if not before:
        return None
    return round(100.0 * before[-1], 1)


def retention_lines(card: dict) -> list[str]:
    """The "still watching at 30 s" lines - shared by the message and the page."""
    rows = card.get("retention")
    if rows is None:  # a card built before spec 0024
        return []
    out = []
    for r in rows:
        if r.get("error"):
            value = UNAVAILABLE
        else:
            value = NO_RETENTION if r["pct"] is None else f"{r['pct']:.1f}%"
        out.append(f"Still watching at 30 s - {r['title'] or r['id']}: {value}")
    median = card.get("retention_median")
    out.append(f"Still watching at 30 s - channel median: {NO_RETENTION if median is None else f'{median:.1f}%'}")
    return out


def share(traffic: dict[str, int] | None) -> float | None:
    if not traffic:
        return None
    total = sum(traffic.values())
    if total <= 0:
        return None
    return round(100.0 * sum(traffic.get(k, 0) for k in m.BROWSE_SUGGESTED) / total, 1)


def build_card(
    *, channel: Channel, facts: dict[str, VideoFact], export_as_of: date | None, stats: dict, today: date,
    final: bool, privacy: dict[str, str] | None, traffic: dict[str, int] | None, shorts_views: int | None,
    subscribers_gained: int | None, ypp: dict, window: m.Window = m.ORIGINAL, retention: dict | None = None,
) -> dict:
    """One channel's numbers. `privacy` None = the status check failed (nothing is left out for
    it); `traffic` is over `traffic_ids(card)`; every other None reads "unavailable"."""
    until = today - timedelta(days=1)
    published = window_videos(facts, stats, until, window)
    long_form = [f for f in published if f.kind == "long"]
    shorts = [f for f in published if f.kind == "short"]
    studio_ok = export_as_of is not None and export_as_of >= today - timedelta(days=7)

    candidates = [f for f in long_form if window.in_judged_weeks(f.published_on)] if final else long_form
    left_out = []
    kept = []
    for f in candidates:
        status = None if privacy is None else privacy.get(f.youtube_video_id)
        if privacy is not None and status != PUBLIC:
            left_out.append({"id": f.youtube_video_id, "title": f.title, "reason": status or "deleted"})
            continue
        if studio_ok and f.youtube_video_id not in stats:
            left_out.append({"id": f.youtube_video_id, "title": f.title, "reason": "no row in the Studio export"})
            continue
        kept.append(f)

    if studio_ok:
        rows = [stats[f.youtube_video_id] for f in kept]
        impressions = m.median(r.impressions for r in rows)
        ctr = m.median(r.ctr for r in rows)
        viewed = m.median(r.viewed_pct for r in rows)
    else:
        impressions = ctr = viewed = None
    metrics = m.Metrics(impressions=impressions, ctr=ctr, viewed_pct=viewed, browse_suggested=share(traffic),
                        count=len(kept))
    card = {
        "slug": channel.slug,
        "channel": channel.name,
        "long_published": len(long_form),
        "shorts_published": len(shorts),
        "shorts_views": shorts_views,
        "subscribers_gained": subscribers_gained,
        "studio_as_of": export_as_of.isoformat() if export_as_of else None,
        "studio_ok": studio_ok,
        "counted": len(kept),
        "kept_ids": [f.youtube_video_id for f in kept],
        "metrics": {"impressions": impressions, "ctr": ctr, "viewed_pct": viewed,
                    "browse_suggested": metrics.browse_suggested},
        "statuses": m.statuses(metrics),
        "left_out": left_out,
        "ypp": ypp,
        "missing": missing_inputs(studio_ok, privacy, metrics),
    }
    if retention is not None:
        # Spec 0024 (Requirement 7): every long-form video in the window; the median ignores a
        # video with no data yet (and one whose read failed).
        rows = []
        for f in long_form:
            value = retention.get(f.youtube_video_id, {"pct": None})
            rows.append({"id": f.youtube_video_id, "title": f.title, "pct": value.get("pct"),
                         "error": bool(value.get("error"))})
        card["retention"] = rows
        card["retention_median"] = (
            None if m.median(r["pct"] for r in rows if not r["error"]) is None
            else round(m.median(r["pct"] for r in rows if not r["error"]), 1)
        )
    if final and channel.slug == m.DECIDING_CHANNEL:
        card["decision"] = m.decide(metrics)
    return card


def missing_inputs(studio_ok: bool, privacy: dict | None, metrics: m.Metrics) -> list[str]:
    """What this card could not check (review r1, H-2 / M-1). The week-8 decision is only
    recorded when its card has none; a weekly card shows them as notes."""
    missing = []
    if not studio_ok:
        missing.append("this week's Studio export")
    if privacy is None:
        missing.append("the removed-video check (YouTube Data API)")
    if metrics.count and metrics.browse_suggested is None:
        missing.append("traffic sources (YouTube Analytics)")
    if studio_ok and metrics.count and (metrics.ctr is None or metrics.viewed_pct is None):
        missing.append("click-through or % viewed (empty cells in the Studio export)")
    return missing


# --- Rendering --------------------------------------------------------------------------------

def num(value, suffix="", digits=0):
    if value is None:
        return UNAVAILABLE
    return f"{value:,.{digits}f}{suffix}"


def metric_lines(card: dict) -> list[tuple[str, str, str]]:
    """(label, value, status) per threshold - shared by the message and the page."""
    mt, st = card["metrics"], card["statuses"]
    lines = []
    for key, label, rule in m.THRESHOLDS:
        value = mt.get(key)
        if key in ("impressions", "ctr", "viewed_pct") and not card["studio_ok"]:
            shown = NO_STUDIO
        elif key == "impressions":
            shown = num(value)
        elif value is None:
            shown = UNAVAILABLE
        else:
            shown = num(value, "%", 1)
        lines.append((f"{label} ({rule})", shown, st[key]))
    return lines


def ypp_lines(ypp: dict) -> list[str]:
    return [
        f"Subscribers: {num(ypp.get('subscribers'))} / 1,000",
        f"Long-form watch hours, last 365 days (YouTube Analytics): {num(ypp.get('watch_hours'), digits=1)} / 8,000",
        f"Shorts views, last 90 days: {num(ypp.get('shorts_views_90d'))} / 20,000,000",
    ]


def render_text(payload: dict) -> str:
    final = payload["kind"] == "final"
    head = "📊 YTSystem - week-8 decision report" if final else f"📊 YTSystem scorecard - week {payload['week']} of {m.WEEKS}"
    window = window_of(payload)
    out = [head, f"Window {window.start} - {window.end} · YouTube Analytics as of {payload['analytics_as_of']}"]
    if window.restarted:
        out.append(window.restart_note())
    for card in payload["cards"]:
        out.append("")
        role = " (decides)" if card["slug"] == m.DECIDING_CHANNEL else " (comparison only)" if final else ""
        out.append(f"■ {card['channel']}{role}")
        out.append(f"Studio data as of {card['studio_as_of']}" if card["studio_ok"] else
                   f"Studio data: {NO_STUDIO} - upload the Content export on /scorecard")
        scope = f"judged videos (long-form, weeks 1-{m.JUDGED_WEEKS})" if final else "long-form so far"
        out.append(f"Long-form published: {card['long_published']} · counted ({scope}): {card['counted']}")
        for label, value, status in metric_lines(card):
            out.append(f"- {label}: {value} → {status}")
        out.extend(retention_lines(card))
        out.append(f"Shorts published: {card['shorts_published']} · Views of those Shorts: {num(card['shorts_views'])}")
        out.append(f"Subscribers gained in the window: {num(card['subscribers_gained'])}")
        out.append("Partner Programme: " + " · ".join(ypp_lines(card["ypp"])))
        for item in card["left_out"]:
            out.append(f"Left out: {item['title'] or item['id']} - {item['reason']}")
        unchecked = [x for x in card.get("missing", []) if not x.startswith("this week's Studio")]
        if unchecked:
            out.append("Not available this run: " + "; ".join(unchecked))
        if "decision" in card:
            out.append(f"DECISION: {card['decision'].upper()}")
    out.append("")
    changes = payload["changes"]
    if changes is None:
        out.append("Changes merged to master: change list unavailable")
    elif not changes:
        out.append("Changes merged to master: none")
    elif final:  # the whole window: a count here, the list on the page (review r1, H-1)
        out.append(f"Changes merged to master during the window: {len(changes)} - full list on /scorecard")
    else:
        out.append("Changes merged to master (check none touched the format):")
        out.extend(f"- {c['date']} {c['title']}" for c in changes)
    return "\n".join(out)


def split_message(text: str, limit: int = TELEGRAM_LIMIT) -> list[str]:
    """Telegram refuses a message over 4096 characters (and notify_telegram then returns False,
    it does not raise): split at line breaks, a single overlong line is cut."""
    parts, current = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            if current:
                parts.append(current)
                current = ""
            parts.append(line[:limit])
            line = line[limit:]
        candidate = f"{current}\n{line}" if current else line
        if len(candidate) > limit:
            parts.append(current)
            current = line
        else:
            current = candidate
    if current or not parts:
        parts.append(current)
    return parts


# --- Outside sources --------------------------------------------------------------------------

async def fetch_changes(since: date, until: date) -> list[dict] | None:
    """Commits on master in [since, until) from GitHub's public API; None if unreachable."""
    repo = settings.scorecard_github_repo
    if not repo:
        return None
    url = f"https://api.github.com/repos/{repo}/commits"
    params = {"sha": "master", "since": _day_start_utc(since).isoformat(),
              "until": _day_start_utc(until).isoformat(), "per_page": 100}
    items, truncated = [], False
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            for page in range(CHANGES_MAX_PAGES):  # GitHub pages newest first (review r1, M-2)
                resp = await client.get(url, params=params, headers={"Accept": "application/vnd.github+json"})
                resp.raise_for_status()
                items.extend(resp.json())
                url = (resp.links.get("next") or {}).get("url")
                params = None  # the next link carries the query
                if not url:
                    break
            else:
                truncated = True
    except Exception as exc:
        logger.warning("scorecard: change list unavailable: %s", exc)
        return None
    changes = []
    for item in items:
        commit = item.get("commit", {})
        when = (commit.get("committer") or {}).get("date") or ""
        changes.append({"date": when[:10], "title": (commit.get("message") or "").splitlines()[0][:200]})
    changes.sort(key=lambda c: c["date"])
    if truncated:
        changes.insert(0, {"date": "", "title": f"(list truncated: older changes beyond {len(items)} not shown)"})
    return changes


async def _safe(label: str, coro):
    try:
        return await coro
    except Exception as exc:
        logger.warning("scorecard: %s unavailable: %s", label, exc)
        return None


async def gather_card(session, channel: Channel, today: date, final: bool, client,
                      window: m.Window = m.ORIGINAL) -> dict:
    facts = await channel_facts(session, channel)
    export, stats = await latest_export(session, channel)
    until = today - timedelta(days=1)
    published = window_videos(facts, stats, until, window)
    long_ids = [f.youtube_video_id for f in published if f.kind == "long"
                and (not final or window.in_judged_weeks(f.published_on))]
    privacy = await _safe("privacy", client.get_video_privacy(long_ids)) if long_ids else {}

    analytics_end = (today - timedelta(days=ANALYTICS_LAG_DAYS)).isoformat()
    start = window.start.isoformat()
    public_ids = [vid for vid in long_ids if privacy is None or privacy.get(vid) == PUBLIC]
    traffic = await _safe("traffic", client.get_traffic_source_views(public_ids, start, analytics_end)) \
        if public_ids else None
    shorts_ids = [f.youtube_video_id for f in published if f.kind == "short"]
    shorts_views = await _safe("window Shorts views", client.get_videos_views(shorts_ids, start, analytics_end)) \
        if shorts_ids else 0
    subs_rows = await _safe("subscribers gained", client.channel_report_rows("subscribersGained", start, analytics_end))
    subs_gained = int(subs_rows[0].get("subscribersGained") or 0) if subs_rows else (0 if subs_rows == [] else None)
    year = await _safe("watch hours", client.get_content_type_totals(
        (today - timedelta(days=365)).isoformat(), analytics_end))
    quarter = await _safe("shorts views", client.get_content_type_totals(
        (today - timedelta(days=90)).isoformat(), analytics_end))
    retention = await gather_retention(client, [f for f in published if f.kind == "long"], analytics_end)
    ypp = {
        "subscribers": await _safe("subscriber count", client.get_my_subscriber_count()),
        "watch_hours": None if year is None else
        round(float((year.get(CT_LONG) or {}).get("estimatedMinutesWatched") or 0) / 60.0, 1),
        "shorts_views_90d": None if quarter is None else int((quarter.get(CT_SHORTS) or {}).get("views") or 0),
    }
    return build_card(
        channel=channel, facts=facts, export_as_of=export.range_end if export else None, stats=stats, today=today,
        final=final, privacy=privacy, traffic=traffic, shorts_views=shorts_views, subscribers_gained=subs_gained, ypp=ypp,
        window=window, retention=retention,
    )


async def gather_retention(client, long_form: list[VideoFact], analytics_end: str) -> dict[str, dict]:
    """{video_id: {"pct": float | None, "error": bool}} for every long-form video in the window.
    Lengths: one Data API call per 50 videos; curves: one Analytics call per video, since publish."""
    if not long_form:
        return {}
    ids = [f.youtube_video_id for f in long_form]
    durations = await _safe("video lengths", client.get_video_durations(ids))
    out: dict[str, dict] = {}
    for f in long_form:
        if durations is None:
            out[f.youtube_video_id] = {"pct": None, "error": True}
            continue
        start = f.published_on.isoformat() if f.published_on else analytics_end
        if start > analytics_end:  # published after the last day Analytics has: no data yet
            out[f.youtube_video_id] = {"pct": None, "error": False}
            continue
        curve = await _safe("retention curve", client.get_retention_curve(f.youtube_video_id, start, analytics_end))
        if curve is None:
            out[f.youtube_video_id] = {"pct": None, "error": True}
            continue
        out[f.youtube_video_id] = {"pct": retention_at(curve, durations.get(f.youtube_video_id)), "error": False}
    return out


async def build_payload(session, today: date, week: int, final: bool, changes_since: date,
                        client_factory=YouTubeClient, changes_fetcher=fetch_changes,
                        window: m.Window | None = None) -> dict:
    window = window or await current_window(session)
    channels = (await session.execute(
        select(Channel).where(Channel.status == "active").order_by(Channel.slug)
    )).scalars().all()
    channels = sorted(channels, key=lambda c: c.slug != m.DECIDING_CHANNEL)  # the deciding channel first
    cards = [await gather_card(session, ch, today, final, client_factory(ch), window) for ch in channels]
    until = min(today, window.report_day)
    payload = {
        "kind": "final" if final else "weekly",
        "week": week,
        "sent_on": today.isoformat(),
        "analytics_as_of": (today - timedelta(days=ANALYTICS_LAG_DAYS)).isoformat(),
        "window": window.as_dict(),
        "cards": cards,
        "changes": await changes_fetcher(window.start if final else changes_since, until),
    }
    decision = next((c.get("decision") for c in cards if "decision" in c), None)
    if final:
        payload["decision"] = decision or m.NOT_ENOUGH
    return payload


def final_pending(payload: dict) -> list[str]:
    """What still blocks the week-8 decision: the deciding card's missing inputs (Studio export,
    removed-video check, traffic, empty cells), or a decision still waiting for data."""
    if payload["kind"] != "final":
        return []
    card = next((c for c in payload["cards"] if "decision" in c), None)
    if card is None:
        return []
    if card["decision"] == m.NOT_ENOUGH:
        # A missing privacy check or Studio row can only remove videos from the count. A fresh
        # export could add a long-form ID the database does not know - plan R-5 assumes every
        # window video is the pipeline's own, so that case is not waited for (review r2, Info-4).
        return []
    # STOP and CHANGE are settled by impressions or by a threshold already missed (Low-1):
    # traffic and the two other medians cannot turn them into anything else.
    settled = card["decision"] in (m.STOP, m.CHANGE)
    pending = []
    for item in card["missing"]:
        # the Studio export and the removed-video check decide which videos count, so they always do
        if settled and item.startswith(("traffic", "click-through")):
            continue
        pending.append(item)
    if card["decision"] == m.WAITING and not pending:
        pending = ["a threshold value"]
    return pending


async def send_if_due(now: datetime | None = None, notify=notify_telegram, client_factory=YouTubeClient,
                      changes_fetcher=fetch_changes, session_factory=get_session) -> str | None:
    """Sends the last completed week's scorecard (the final report from REPORT_DAY) once.
    Returns "sent", "failed" or None (nothing due). Never raises: the scheduler must go on."""
    today = today_local(now)
    week = 0
    try:
        async with session_factory() as session:
            # Spec 0024: the current window (a restart recorded by migration 0039); sends are keyed
            # by window, so the original window's rows neither block nor repeat in the new one.
            window = await current_window(session)
            week = window.completed_weeks(today)
            if week == 0:
                return None
            final = today >= window.report_day
            kind = "final" if final else "weekly"
            row = (await session.execute(
                select(ScorecardSend).where(ScorecardSend.window_start == window.start, ScorecardSend.week == week,
                                            ScorecardSend.kind == kind)
            )).scalars().first()
            if row is not None and row.delivered:
                return None
            earlier = (await session.execute(
                select(ScorecardSend.week).where(ScorecardSend.window_start == window.start,
                                                 ScorecardSend.delivered.is_(True))
            )).scalars().all()
            changes_since = window.start + timedelta(weeks=max(earlier, default=0))
            payload = await build_payload(session, today, week, final, changes_since, client_factory, changes_fetcher,
                                          window)
            pending = final_pending(payload)
            if pending:
                # Review r1, H-2 / M-1: the decision is never recorded on a missing input - it
                # waits, says what is missing, and is tried again on the next daily run.
                await notify(f"⏳ YTSystem week-8 decision pending - missing: {'; '.join(pending)}. "
                             "Upload / nothing else to do; tried again on the next daily run (09:00).")
                return "pending"
            text = render_text(payload)
            # Review r1, H-1 / L-1: stored before the send - the page shows it whatever Telegram does.
            if row is None:
                row = ScorecardSend(id=uuid.uuid4(), window_start=window.start, week=week, kind=kind,
                                    payload=payload, text=text)
                session.add(row)
            else:
                row.payload, row.text = payload, text
            await session.commit()
            delivered = True
            for part in split_message(text):
                if not await notify(part):
                    delivered = False
                    break
            if not delivered:
                logger.warning("scorecard: week %s not delivered - tried again on the next daily run", week)
                await notify(f"⚠️ YTSystem scorecard (week {week}) did not reach Telegram - it is on /scorecard; "
                             "tried again on the next daily run")
                return "failed"
            row.delivered = True
            try:
                await session.commit()
            except Exception:  # delivered but not marked: no false alarm, at worst a repeat tomorrow
                logger.exception("scorecard: week %s delivered but not marked", week)
            return "sent"
    except Exception as exc:
        logger.exception("scorecard: week %s failed", week)
        await notify(f"⚠️ YTSystem scorecard (week {week}) failed: {type(exc).__name__}: {str(exc)[:200]} - "
                     "production is not affected; tried again on the next daily run")
        return "failed"
