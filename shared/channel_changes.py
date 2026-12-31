"""Spec 0024 (Requirements 10-12): playlists and keywords that follow today's topics, applied
only after the owner approves the exact list.

`build_proposal` reads the channel live from YouTube (read-only calls) and writes one
`channel_change_proposals` row per channel, status `waiting`:
- every non-retired sub-niche gets its own public playlist (created when missing, made public
  when it exists but is not public); its English title is `playlist_title` in sub_niches.yaml;
- every published long-form video with a sub-niche goes into its sub-niche's playlist (and one the
  uploader scheduled, so it is there when it is published; never an unlisted or hidden one); a
  published video with no sub-niche (e.g. an imported older video) is not added and is listed
  as "no sub-niche"; Shorts go only into "all episodes", as the uploader does (plan R-13a);
- a retired sub-niche's playlist becomes private - never deleted, its videos stay published;
- the channel keywords are rebuilt from the non-retired sub-niches (and on Mind Patterns its
  concepts) within YouTube's 500-character limit, without retired or clinical terms (R-14).

Nothing reaches YouTube until the owner presses "Approve" on /channel-changes. `apply_approved`
(scheduler, daily) then applies exactly the stored list, item by item, each item marked done
as soon as YouTube accepted it; before each write the channel keeps at least 7,000 units (a full
day of uploads), so a list that does not fit resumes the next day (plan R-13d). An item YouTube
refuses for itself (a video or playlist deleted since the list was built: a Data API 4xx whose
reason is on ITEM_REASONS) is marked failed and skipped, so one bad item never holds the rest of the list or
every later list; the owner gets one Telegram line and the page shows the reason (review round 1
M-2). Any other failure stops the run, alerts the owner and resumes on the next run.
"""

import copy
import logging
import uuid
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.orm.attributes import flag_modified

from shared.audio_backfill import QUOTA_FLOOR
from shared.concepts import load_concepts, load_sub_niches
from shared.db import get_session
from shared.models import Channel, ChannelChangeProposal, PublishedVideo, SubNichePlaylist, Video
from shared.notify import notify_telegram
from shared.youtube_client import API_BASE, COST_PLAYLIST_INSERT, YouTubeClient

logger = logging.getLogger(__name__)

KEYWORDS_MAX = 500  # YouTube's channel keyword limit (scripts/audit_channel.py, CHANNEL_KEYWORDS_MAX)
# R-14: never in a channel keyword, whatever list it comes from.
CLINICAL_WORDS = ("depression", "anxiety", "trauma", "disorder", "ptsd", "therapy")
PUBLIC, PRIVATE = "public", "private"
WAITING, APPROVED, DECLINED, APPLIED = "waiting", "approved", "declined", "applied"
COST = {"create": COST_PLAYLIST_INSERT, "make_public": COST_PLAYLIST_INSERT, "make_private": COST_PLAYLIST_INSERT,
        "add": COST_PLAYLIST_INSERT, "keywords": 51}
PLAYLIST_DESCRIPTION = "Every {channel} video on this topic, newest added as it is published."
# Only these YouTube Data API error reasons belong to one item (a video or playlist gone, or closed
# to us, since the list was built). Anything else - quota, access, a revoked token at the token
# endpoint, a proxy's page, a reason not listed here - is the channel's: the run stops, alerts and
# resumes. An allow-list fails safe (review round 2 M-1).
ITEM_REASONS = ("videoNotFound", "playlistNotFound", "playlistItemsNotAccessible", "playlistForbidden",
                "invalidPlaylistSnippet", "playlistOperationUnsupported", "invalidResourceId")
NO_PLAYLIST = "its sub-niche playlist was not created"


# --- Keywords (R-14) ---------------------------------------------------------------------------

def _is_clinical(term: str) -> bool:
    low = term.casefold()
    return any(word in low for word in CLINICAL_WORDS)


def _quoted(term: str) -> str:
    term = term.replace('"', "").strip()
    return f'"{term}"' if " " in term else term


def build_keywords(slug: str) -> str:
    """Sub-niche keywords first, then (Mind Patterns) the concept names, until the limit."""
    terms: list[str] = []
    for sub in load_sub_niches(slug):
        if sub.get("retired"):
            continue
        terms += [str(k) for k in sub.get("keywords") or []]
    for concept in load_concepts(slug) or []:
        terms.append(concept.name)
    out: list[str] = []
    seen: set[str] = set()
    for term in terms:
        key = term.casefold().strip()
        if not key or key in seen or _is_clinical(term):
            continue
        candidate = " ".join(out + [_quoted(term)])
        if len(candidate) > KEYWORDS_MAX:
            continue  # a shorter term later may still fit
        out.append(_quoted(term))
        seen.add(key)
    return " ".join(out)


# --- The list --------------------------------------------------------------------------------

async def _known_playlist_ids(session, channel: Channel) -> dict[str, str]:
    """sub-niche -> playlist ID: sub_niche_playlists first, then the yaml's playlist_id."""
    ids = {s["name"]: s["playlist_id"] for s in load_sub_niches(channel.slug) if s.get("playlist_id")}
    rows = (await session.execute(
        select(SubNichePlaylist.sub_niche, SubNichePlaylist.playlist_id).where(SubNichePlaylist.channel_id == channel.id)
    )).all()
    ids.update({sub: pid for sub, pid in rows})
    return ids


async def _video_sub_niches(session, channel: Channel) -> tuple[dict[str, tuple[str | None, str]], set[str]]:
    """{youtube id: (sub-niche | None, title)} for long-form videos the database knows, and the
    IDs known to be Shorts."""
    known: dict[str, tuple[str | None, str]] = {}
    shorts: set[str] = set()
    for p in (await session.execute(select(PublishedVideo).where(PublishedVideo.channel_id == channel.id))).scalars():
        if p.kind == "short":
            shorts.add(p.youtube_video_id)
        else:
            known[p.youtube_video_id] = (None, p.title or "")
    videos = (await session.execute(
        select(Video.youtube_video_id, Video.shorts_youtube_video_id, Video.sub_niche, Video.title,
               Video.metadata_titles).where(Video.channel_id == channel.id)
    )).all()
    for yid, short_id, sub, title, variants in videos:
        if short_id:
            shorts.add(short_id)
            known.pop(short_id, None)
        if yid:
            shown = (variants[0].get("text") if variants else None) or title or ""
            known[yid] = (sub, shown)
    return known, shorts


async def _scheduled_ids(session, channel: Channel, now: datetime) -> set[str]:
    """Long-form videos the uploader scheduled for a later publish (private + publishAt)."""
    rows = (await session.execute(
        select(Video.youtube_video_id, Video.scheduled_publish_at)
        .where(Video.channel_id == channel.id, Video.scheduled_publish_at.is_not(None))
    )).all()
    return {yid for yid, at in rows
            if yid and (at if at.tzinfo else at.replace(tzinfo=timezone.utc)) > now}


async def build_proposal(session, channel: Channel, client, now: datetime | None = None) -> dict:
    """The exact list for one channel, from live reads only (no YouTube write)."""
    subs = load_sub_niches(channel.slug)
    active = [s for s in subs if not s.get("retired")]
    retired = [s for s in subs if s.get("retired")]
    known_ids = await _known_playlist_ids(session, channel)
    playlists = {p["id"]: p for p in await client.list_my_playlists()}
    by_title = {p["title"].casefold().strip(): p for p in playlists.values()}

    create, make_public, make_private, target = [], [], [], {}
    for sub in active:
        title = sub.get("playlist_title") or sub["name"]
        live = playlists.get(known_ids.get(sub["name"], "")) or by_title.get(title.casefold().strip())
        if live is None:
            create.append({"sub_niche": sub["name"], "title": title, "playlist_id": None, "done": False})
            target[sub["name"]] = None
        else:
            target[sub["name"]] = live["id"]
            if live["privacy"] != PUBLIC:
                make_public.append({"sub_niche": sub["name"], "playlist_id": live["id"], "title": live["title"],
                                    "description": live.get("description", ""), "done": False})
    for sub in retired:
        live = playlists.get(known_ids.get(sub["name"], ""))
        if live is not None and live["privacy"] != PRIVATE:
            make_private.append({"sub_niche": sub["name"], "playlist_id": live["id"], "title": live["title"],
                                 "description": live.get("description", ""), "done": False})

    members: dict[str, set[str]] = {}
    for pid in {p for p in target.values() if p}:
        members[pid] = set(await client.list_playlist_video_ids(pid))

    upload_ids = await client.list_upload_ids()
    privacy = await client.get_video_privacy(upload_ids) if upload_ids else {}
    known, shorts = await _video_sub_niches(session, channel)
    scheduled = await _scheduled_ids(session, channel, now or datetime.now(timezone.utc))
    add, no_sub_niche, not_public, shorts_left_out = [], [], [], 0
    for vid in upload_ids:
        published = privacy.get(vid) == PUBLIC
        if vid in shorts:
            shorts_left_out += published
            continue
        sub, title = known.get(vid, (None, ""))
        if not sub or sub not in target:
            if published:
                no_sub_niche.append({"video_id": vid, "title": title, "sub_niche": sub})
            continue
        pid = target[sub]
        if pid and vid in members.get(pid, set()):
            continue
        # A video the uploader scheduled (private, publishAt later) goes in too: the uploader adds a
        # video to its sub-niche playlist only at upload, before this list created it (review round 1
        # L-2), and a private video stays hidden in a public playlist until it is published. Any
        # other non-public video - unlisted, or hidden by the owner - is never added: a public
        # playlist would expose an unlisted one (review round 2 L-1). It is listed, not added.
        is_scheduled = privacy.get(vid) == PRIVATE and vid in scheduled
        if not published and not is_scheduled:
            not_public.append({"video_id": vid, "title": title, "sub_niche": sub, "privacy": privacy.get(vid, "")})
            continue
        add.append({"video_id": vid, "title": title, "sub_niche": sub, "playlist_id": pid, "done": False,
                    "scheduled": is_scheduled})

    youtube_channel_id, old_keywords = await client.get_channel_keywords()
    new_keywords = build_keywords(channel.slug)
    return {
        "channel": channel.slug,
        "channel_name": channel.name,
        "youtube_channel_id": youtube_channel_id,
        "create": create,
        "make_public": make_public,
        "make_private": make_private,
        "add": add,
        "no_sub_niche": no_sub_niche,
        "not_public": not_public,
        "shorts_left_out": shorts_left_out,
        "keywords": {"old": old_keywords, "new": new_keywords, "done": old_keywords == new_keywords},
    }


def items(payload: dict) -> list[tuple[str, dict]]:
    """Every change of a list, in the order it is applied."""
    out = [("create", i) for i in payload["create"]] + [("make_public", i) for i in payload["make_public"]]
    out += [("make_private", i) for i in payload["make_private"]] + [("add", i) for i in payload["add"]]
    if payload["keywords"]["old"] != payload["keywords"]["new"]:
        out.append(("keywords", payload["keywords"]))
    return out


def progress(payload: dict) -> tuple[int, int]:
    """(applied, total) changes."""
    all_items = items(payload)
    return sum(1 for _, i in all_items if i.get("done")), len(all_items)


def failed(payload: dict) -> list[tuple[str, dict]]:
    """The items YouTube refused for themselves (each holds its reason in "failed")."""
    return [(kind, i) for kind, i in items(payload) if i.get("failed")]


def item_failure(exc: Exception) -> str | None:
    """The reason when YouTube refused this one item: a Data API request (never the token endpoint)
    answered 4xx with a reason on ITEM_REASONS. None for everything else - the channel's failure
    or one that may pass - and the run then stops, alerts and resumes."""
    if not isinstance(exc, httpx.HTTPStatusError) or not 400 <= exc.response.status_code < 500:
        return None
    if not str(exc.request.url).startswith(API_BASE + "/"):
        return None
    try:
        error = exc.response.json().get("error")
        reasons = [e.get("reason", "") for e in error.get("errors", [])] if isinstance(error, dict) else []
    except (ValueError, AttributeError):
        return None
    reason = next((r for r in reasons if r in ITEM_REASONS), None)
    return f"YouTube {exc.response.status_code} {reason}" if reason else None


async def build_all(session_factory=get_session, client_factory=YouTubeClient) -> list[uuid.UUID]:
    """A fresh waiting list for every active channel with YouTube access. Refused while a list
    is still waiting or being applied, so the owner never approves two lists at once."""
    async with session_factory() as session:
        open_rows = (await session.execute(
            select(ChannelChangeProposal.id).where(ChannelChangeProposal.status.in_((WAITING, APPROVED)))
        )).scalars().all()
        if open_rows:
            raise RuntimeError("a channel-change list is still waiting or being applied")
        channels = (await session.execute(
            select(Channel).where(Channel.status == "active", Channel.youtube_refresh_token.is_not(None))
            .order_by(Channel.slug)
        )).scalars().all()
        ids = []
        for channel in channels:
            payload = await build_proposal(session, channel, client_factory(channel))
            row = ChannelChangeProposal(id=uuid.uuid4(), channel_id=channel.id, payload=payload, status=WAITING)
            session.add(row)
            ids.append(row.id)
        await session.commit()
        return ids


async def decide(session, proposal_ids: list[uuid.UUID], approve: bool) -> int:
    """The owner's one-off decision on the lists shown: only waiting lists change status."""
    rows = (await session.execute(
        select(ChannelChangeProposal).where(ChannelChangeProposal.id.in_(proposal_ids),
                                            ChannelChangeProposal.status == WAITING)
    )).scalars().all()
    now = datetime.now(timezone.utc)
    for row in rows:
        row.status = APPROVED if approve else DECLINED
        row.decided_at = now
    await session.commit()
    return len(rows)


# --- Applying an approved list ---------------------------------------------------------------

def _may_spend(remaining: int, cost: int) -> bool:
    return remaining - cost >= QUOTA_FLOOR


async def _apply_one(session, row: ChannelChangeProposal, client) -> str:
    """Applies the row's undone items in order. Returns "applied" or "paused"."""
    payload = copy.deepcopy(row.payload)
    for kind, item in items(payload):
        if item.get("done") or item.get("failed"):
            continue
        if kind == "add" and not item["playlist_id"]:
            item["failed"] = NO_PLAYLIST  # its create item failed: nothing to add the video to
        else:
            if not _may_spend(await client.remaining_quota(), COST[kind]):
                return "paused"
            try:
                await _write(session, row, payload, kind, item, client)
            except Exception as exc:
                reason = item_failure(exc)
                if reason is None:
                    raise
                item["failed"] = reason
                logger.warning("channel_changes: %s %s refused, skipped - %s", payload["channel"], kind, reason)
            else:
                item["done"] = True
        # Record reality right after YouTube answered (docs/conventions.md, Data rules).
        row.payload = copy.deepcopy(payload)
        flag_modified(row, "payload")
        await session.commit()
    row.status = APPLIED
    row.applied_at = datetime.now(timezone.utc)
    await session.commit()
    return "applied"


async def _write(session, row: ChannelChangeProposal, payload: dict, kind: str, item: dict, client) -> None:
    if kind == "create":
        pid = await client.create_playlist(
            item["title"], PLAYLIST_DESCRIPTION.format(channel=payload["channel_name"]), PUBLIC)
        item["playlist_id"] = pid
        session.add(SubNichePlaylist(id=uuid.uuid4(), channel_id=row.channel_id, sub_niche=item["sub_niche"],
                                     playlist_id=pid))
        for add in payload["add"]:
            if add["sub_niche"] == item["sub_niche"] and not add["playlist_id"]:
                add["playlist_id"] = pid
    elif kind == "make_public":
        await client.set_playlist_privacy({"id": item["playlist_id"], "title": item["title"],
                                           "description": item.get("description", "")}, PUBLIC)
    elif kind == "make_private":
        await client.set_playlist_privacy({"id": item["playlist_id"], "title": item["title"],
                                           "description": item.get("description", "")}, PRIVATE)
    elif kind == "add":
        await client.add_video_to_playlist(item["video_id"], item["playlist_id"])
    elif kind == "keywords":
        await client.update_channel_keywords(payload["youtube_channel_id"], item["new"])


async def apply_approved(session_factory=get_session, client_factory=YouTubeClient,
                         notify=notify_telegram) -> dict[str, str]:
    """Every approved list, channel by channel; never raises for one channel's failure. The owner
    gets one Telegram line when a run stops, and when a list finishes with refused items."""
    out: dict[str, str] = {}
    async with session_factory() as session:
        row_ids = (await session.execute(
            select(ChannelChangeProposal.id).where(ChannelChangeProposal.status == APPROVED)
            .order_by(ChannelChangeProposal.created_at)
        )).scalars().all()
    # One session per list: a rollback expires every object of its session, and reading an expired
    # attribute afterwards fails on an async session - so nothing is read from it after a rollback.
    for row_id in row_ids:
        async with session_factory() as session:
            row = await session.get(ChannelChangeProposal, row_id)
            channel = await session.get(Channel, row.channel_id)
            slug, name = channel.slug, channel.name
            try:
                out[slug] = await _apply_one(session, row, client_factory(channel))
            except Exception as exc:
                await session.rollback()
                logger.warning("channel_changes: %s stopped - %s: %s (resumed on the next run)", slug,
                               type(exc).__name__, exc)
                out[slug] = f"error: {type(exc).__name__}"
                await _alert(notify, f"⚠️ YTSystem channel changes ({name}) stopped: {type(exc).__name__}: "
                                     f"{str(exc)[:200]} - tried again on the next run (11:30 UTC); see /channel-changes")
            else:
                done, total = progress(row.payload)
                refused = failed(row.payload)
                logger.info("channel_changes: %s - applied %d of %d, %d refused (%s)", slug, done, total,
                            len(refused), out[slug])
                if refused and out[slug] == "applied":
                    await _alert(notify, f"⚠️ YTSystem channel changes ({name}): applied {done} of {total}; "
                                         f"{len(refused)} refused by YouTube and skipped - see /channel-changes")
    return out


async def _alert(notify, text: str) -> None:
    try:
        await notify(text)
    except Exception:  # an alert never breaks the job
        logger.exception("channel_changes: alert failed")
