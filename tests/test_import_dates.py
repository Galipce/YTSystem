"""Spec 0018 — the published-video import finishes without page reads: a kept row with a date is
never read again, missing kinds come from the listing's tab, missing dates from the channel's
public feed (one page read at most, never after a refusal), and the run ends with one summary per
channel. Real SQL on aiosqlite; listing, feed and page are faked - no network."""

import contextlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from scripts import bootstrap_channels as setup
from scripts import import_published as I
from shared.config import settings
from shared.models import Channel, PublishedVideo, Video
from shared.youtube_client import YouTubeClient
from tests.test_channel_setup import MP_KEYS, FakeYouTube

T0 = datetime(2025, 6, 1, tzinfo=timezone.utc)
FEED_DAY = datetime(2026, 12, 1, 15, 0, tzinfo=timezone.utc)


@pytest.fixture
async def factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'import-dates.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


def _vid(n: int) -> str:
    return f"vid{n:08d}"  # 11 characters, like a YouTube id


async def _channel(factory, slug="mind_patterns"):
    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="x", status="paused")
        s.add(ch)
        await s.commit()
        return ch


async def _keep(factory, ch, vid, title, published_at=None, kind=None):
    async with factory() as s:
        s.add(PublishedVideo(channel_id=ch.id, youtube_video_id=vid, title=title, published_at=published_at, kind=kind))
        await s.commit()


async def _kept(factory):
    async with factory() as s:
        return {r.youtube_video_id: r for r in (await s.execute(select(PublishedVideo))).scalars().all()}


class Recorder:
    """A fake feed and page that record every call."""

    def __init__(self, feed=None, page=None):
        self.feed_answer, self.page_answer = feed, page
        self.feed_calls, self.page_calls = [], []

    def feed(self, channel_id):
        self.feed_calls.append(channel_id)
        if isinstance(self.feed_answer, Exception):
            raise self.feed_answer
        return dict(self.feed_answer or {})

    def page(self, video_id):
        self.page_calls.append(video_id)
        if isinstance(self.page_answer, Exception):
            raise self.page_answer
        return (self.page_answer or {}).get(video_id, {})

    def source(self, channel_id="UCmindpatterns"):
        return I.DateSource(channel_id, feed=self.feed, page=self.page)


async def _import(factory, ch, rows, dates):
    async with factory() as s:
        report = await I.import_channel(s, ch.id, rows, dates)
        await s.commit()
    return report


BOT_CHECK = RuntimeError("ERROR: [youtube] x: Sign in to confirm you're not a bot")


# --- AC-1 ---------------------------------------------------------------------------------

async def test_rerun_with_pages_refused_finishes_and_fills_every_kind(factory):
    ch = await _channel(factory)
    for n in range(122):
        await _keep(factory, ch, _vid(n), f"Title {n}", published_at=None if n < 3 else T0 + timedelta(days=n))
    # The listing carries no dates (as on the server); 64 long-form, 58 Shorts.
    rows = [(_vid(n), f"Title {n}", None, "long" if n < 64 else "short") for n in range(122)]
    fake = Recorder(feed={}, page=BOT_CHECK)

    report = await _import(factory, ch, rows, fake.source())

    kept = await _kept(factory)
    assert len(kept) == 122
    assert {vid: r.kind for vid, r in kept.items()} == {vid: kind for vid, _, _, kind in rows}
    assert report.kinds_filled == 122 and report.added == 0
    # Only the 3 undated rows ask for a date; one refused page read stops all page reads.
    assert fake.page_calls == [_vid(0)]
    assert fake.feed_calls == ["UCmindpatterns"]
    assert report.undated_ids == [_vid(0), _vid(1), _vid(2)]


# --- AC-2 ---------------------------------------------------------------------------------

async def test_kept_dated_row_is_never_read_again(factory):
    ch = await _channel(factory)
    await _keep(factory, ch, _vid(1), "Original title", published_at=T0, kind="long")
    await _keep(factory, ch, _vid(2), "Kept without kind", published_at=T0 + timedelta(days=1))
    fake = Recorder(feed={_vid(1): FEED_DAY}, page={_vid(1): {"upload_date": "20990101"}})
    rows = [(_vid(1), "A changed title", None, "short"), (_vid(2), "Also changed", FEED_DAY, "short")]

    report = await _import(factory, ch, rows, fake.source())

    assert fake.page_calls == [] and fake.feed_calls == []
    kept = await _kept(factory)
    assert (kept[_vid(1)].title, kept[_vid(1)].published_at.replace(tzinfo=timezone.utc), kept[_vid(1)].kind) == (
        "Original title", T0, "long")  # an existing kind is not replaced either
    assert (kept[_vid(2)].title, kept[_vid(2)].published_at.replace(tzinfo=timezone.utc)) == (
        "Kept without kind", T0 + timedelta(days=1))
    assert kept[_vid(2)].kind == "short"
    assert (report.dates_filled, report.kinds_filled, report.undated_ids) == (0, 1, [])


# --- AC-3 ---------------------------------------------------------------------------------

async def test_new_undated_video_takes_the_feed_date(factory):
    ch = await _channel(factory)
    fake = Recorder(feed={_vid(7): FEED_DAY}, page=BOT_CHECK)

    report = await _import(factory, ch, [(_vid(7), "New video", None, "long")], fake.source())

    kept = await _kept(factory)
    assert kept[_vid(7)].published_at.replace(tzinfo=timezone.utc) == FEED_DAY
    assert (kept[_vid(7)].title, kept[_vid(7)].kind, kept[_vid(7)].channel_id) == ("New video", "long", ch.id)
    assert fake.page_calls == []  # the feed covered it
    assert (report.added, report.undated_ids) == (1, [])


async def test_page_read_is_the_fallback_when_the_feed_does_not_cover(factory):
    ch = await _channel(factory)
    fake = Recorder(feed={}, page={_vid(8): {"upload_date": "20250901"}})

    await _import(factory, ch, [(_vid(8), "Older video", None, "long")], fake.source())

    assert (await _kept(factory))[_vid(8)].published_at.replace(tzinfo=timezone.utc) == datetime(
        2025, 9, 1, tzinfo=timezone.utc)
    assert fake.page_calls == [_vid(8)]


# --- AC-4 ---------------------------------------------------------------------------------

async def test_kept_undated_row_takes_the_feed_date_or_stays_undated(factory):
    ch = await _channel(factory)
    await _keep(factory, ch, _vid(1), "Recent, undated", kind="long")
    await _keep(factory, ch, _vid(2), "Old, undated", kind="long")
    fake = Recorder(feed={_vid(1): FEED_DAY}, page=BOT_CHECK)
    rows = [(_vid(1), "Recent, undated", None, "long"), (_vid(2), "Old, undated", None, "long")]

    report = await _import(factory, ch, rows, fake.source())

    kept = await _kept(factory)
    assert kept[_vid(1)].published_at.replace(tzinfo=timezone.utc) == FEED_DAY
    assert kept[_vid(2)].published_at is None
    assert (report.dates_filled, report.undated_ids) == (1, [_vid(2)])
    assert fake.feed_calls == ["UCmindpatterns"]  # fetched once for the channel


async def test_a_refused_feed_never_stops_the_run(factory):
    ch = await _channel(factory)
    await _keep(factory, ch, _vid(1), "Undated", kind="long")
    fake = Recorder(feed=RuntimeError("403 Forbidden"), page=BOT_CHECK)
    source = fake.source()

    report = await _import(factory, ch, [(_vid(1), "Undated", None, "long"), (_vid(2), "New", None, "short")], source)

    assert report.undated_ids == [_vid(1), _vid(2)] and report.added == 1
    assert fake.feed_calls == ["UCmindpatterns"] and fake.page_calls == [_vid(1)]
    assert source.feed_error == "RuntimeError: 403 Forbidden"


# --- AC-5 ---------------------------------------------------------------------------------

async def test_new_video_no_source_dates_is_kept_and_reported(factory):
    ch = await _channel(factory)
    fake = Recorder(feed={}, page={})  # the page answers, without a date

    report = await _import(factory, ch, [(_vid(9), "Nobody dates me", None, "short")], fake.source())

    row = (await _kept(factory))[_vid(9)]
    assert (row.title, row.kind, row.published_at) == ("Nobody dates me", "short", None)
    assert (report.added, report.undated_ids) == (1, [_vid(9)])


# --- the feed (plan R-4): parsed from a fixed sample, fetched from the public URL ----------------

RSS = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns:media="http://search.yahoo.com/mrss/"
      xmlns="http://www.w3.org/2005/Atom">
 <title>Mind Patterns</title>
 <entry>
  <id>yt:video:abcdefghijk</id>
  <yt:videoId>abcdefghijk</yt:videoId>
  <title>Why Losing Hurts Twice</title>
  <published>2026-12-01T15:00:00+00:00</published>
 </entry>
 <entry>
  <yt:videoId>ABC_def-123</yt:videoId>
  <published>2026-11-30T20:30:00-05:00</published>
 </entry>
 <entry><yt:videoId>too-short</yt:videoId><published>2026-11-29T00:00:00+00:00</published></entry>
 <entry><yt:videoId>lmnopqrstuv</yt:videoId><published>not a date</published></entry>
 <entry><published>2026-11-28T00:00:00+00:00</published></entry>
</feed>"""


def test_feed_parser_reads_only_valid_ids_and_dates():
    assert I.parse_feed(RSS) == {
        "abcdefghijk": FEED_DAY,
        "ABC_def-123": datetime(2026, 12, 1, 1, 30, tzinfo=timezone.utc),
    }


def test_feed_is_fetched_from_the_public_feed_url(monkeypatch):
    asked = []

    class Response:
        content = RSS

        def raise_for_status(self):
            return None

    def get(url, **kwargs):
        asked.append((url, kwargs.get("params")))
        return Response()

    monkeypatch.setattr(I.httpx, "get", get)
    assert I._feed_dates("UC8Xabc")["abcdefghijk"] == FEED_DAY
    assert asked == [("https://www.youtube.com/feeds/videos.xml", {"channel_id": "UC8Xabc"})]


def test_listed_rows_never_read_a_page(monkeypatch):
    def no_page(video_id):
        raise AssertionError("listed_rows must not read a video's page")

    monkeypatch.setattr(I, "_yt_dlp_video", no_page)
    listing = [{"id": _vid(1), "title": "Long", "_tab": "videos"},
               {"id": _vid(2), "title": "Short", "upload_date": "20250815", "_tab": "shorts"},
               {"id": None, "title": "broken"}]
    assert I.listed_rows("u", listing=lambda url: listing) == [
        (_vid(1), "Long", None, "long"),
        (_vid(2), "Short", datetime(2025, 8, 15, tzinfo=timezone.utc), "short"),
    ]


# --- the run through channel setup (AC-6 ... AC-9) ----------------------------------------------

MP = {"id": "UCmindpatterns", "title": "Mind Patterns", "handle": "@mindpatternspsych"}


@pytest.fixture
def hooks(monkeypatch):
    """The mapping hooks recorded (their own behavior is spec 0013/0017's, tested there)."""
    calls = {"concepts": [], "actors": []}

    async def map_imports(slug, channel_id, session_factory, classify=None):
        calls["concepts"].append(slug)

    async def map_actors(slug, channel_id, session_factory, added, classify=None):
        calls["actors"].append((slug, added))

    monkeypatch.setattr(setup, "_map_new_imports", map_imports)
    monkeypatch.setattr(setup, "_map_new_actors", map_actors)
    monkeypatch.setattr(settings, "tts_provider", "kokoro")
    return calls


def _fakes(monkeypatch, feed=None, page=BOT_CHECK):
    fake = Recorder(feed=feed if feed is not None else {}, page=page)
    monkeypatch.setattr(I, "_feed_dates", fake.feed)
    monkeypatch.setattr(I, "_yt_dlp_video", fake.page)
    return fake


async def _setup_run(factory, listing):
    return await setup.run(["--import-published"], env=MP_KEYS, session_factory=factory,
                           client_factory=FakeYouTube({"mind_patterns": MP}), listing=listing)


async def test_summary_counts_a_mixed_run(factory, monkeypatch, capsys, hooks):
    ch = await _channel(factory)
    await _keep(factory, ch, "keptDated01", "Kept, dated", published_at=T0)        # AC-1/AC-2
    await _keep(factory, ch, "keptFeed001", "Kept, feed dates it")                 # AC-4, filled
    await _keep(factory, ch, "keptOld0001", "Kept, nobody dates it")               # AC-4, undated
    fake = _fakes(monkeypatch, feed={"keptFeed001": FEED_DAY, "newFeed0001": FEED_DAY})
    listing = [
        {"id": "keptDated01", "title": "Kept, dated", "_tab": "videos"},
        {"id": "keptFeed001", "title": "Kept, feed dates it", "_tab": "shorts"},
        {"id": "keptOld0001", "title": "Kept, nobody dates it", "_tab": "videos"},
        {"id": "newFeed0001", "title": "New, feed dates it", "_tab": "videos"},     # AC-3
        {"id": "newNone0001", "title": "New, nobody dates it", "_tab": "shorts"},  # AC-5
        {"id": "newListed01", "title": "New, listing dated", "upload_date": "20250815", "_tab": "videos"},
    ]

    assert await _setup_run(factory, lambda url: listing) == 0

    out = capsys.readouterr().out
    assert ("mind_patterns: 6 published videos found, 3 new imported, 2 without a date; "
            "3 kinds filled, 1 dates filled") in out
    assert "  keptOld0001: no publish date\n" in out and "  newNone0001: no publish date\n" in out
    assert "keptDated01: no publish date" not in out and "newFeed0001: no publish date" not in out
    assert fake.feed_calls == ["UCmindpatterns"] and fake.page_calls == ["keptOld0001"]
    kept = await _kept(factory)
    assert {vid: r.kind for vid, r in kept.items()} == {e["id"]: I.KINDS[e["_tab"]] for e in listing}
    assert kept["newFeed0001"].published_at.replace(tzinfo=timezone.utc) == FEED_DAY


async def test_refused_listing_stops_the_channel_and_changes_no_row(factory, monkeypatch, capsys, hooks):
    ch = await _channel(factory)
    await _keep(factory, ch, "keptUndated", "Kept without date or kind")
    fake = _fakes(monkeypatch, feed={"keptUndated": FEED_DAY})

    def listing(url):
        raise RuntimeError("ERROR: [youtube:tab] @mindpatternspsych: Sign in to confirm you're not a bot " + "x" * 300)

    assert await _setup_run(factory, listing) == 1

    out = capsys.readouterr().out
    line = next(line for line in out.splitlines() if "import stopped" in line)
    assert line.startswith("mind_patterns: import stopped - the channel's listing could not be read: "
                           "RuntimeError: ERROR: [youtube:tab] @mindpatternspsych: Sign in to confirm")
    assert line.endswith("; no row changed") and len(line) < 330  # the reason is cut to 200 characters
    row = (await _kept(factory))["keptUndated"]
    assert (row.title, row.published_at, row.kind) == ("Kept without date or kind", None, None)
    assert fake.feed_calls == [] and fake.page_calls == []
    assert hooks["actors"] == [] and hooks["concepts"] == []


async def test_import_makes_no_data_api_call(factory, monkeypatch, capsys, hooks):
    async def no_data_api(*args, **kwargs):
        raise AssertionError("the import must not call the YouTube Data API")

    monkeypatch.setattr(YouTubeClient, "_get", no_data_api)
    monkeypatch.setattr(I, "_yt_dlp_video", Recorder(page=BOT_CHECK).page)
    asked = []

    class Response:
        content = RSS

        def raise_for_status(self):
            return None

    def get(url, **kwargs):
        asked.append(url)
        return Response()

    monkeypatch.setattr(I.httpx, "get", get)  # the real _feed_dates, the network faked
    listing = [{"id": "abcdefghijk", "title": "Why Losing Hurts Twice", "_tab": "videos"}]

    assert await _setup_run(factory, lambda url: listing) == 0

    assert asked == ["https://www.youtube.com/feeds/videos.xml"]  # a public feed, not googleapis.com
    assert "1 published videos found, 1 new imported, 0 without a date" in capsys.readouterr().out


async def test_feed_refusal_is_reported_and_the_run_finishes(factory, monkeypatch, capsys, hooks):
    _fakes(monkeypatch, feed=RuntimeError("Client error '403 Forbidden'"))
    listing = [{"id": "newVideo001", "title": "New", "_tab": "videos"}]

    assert await _setup_run(factory, lambda url: listing) == 0

    out = capsys.readouterr().out
    assert "mind_patterns: date feed unavailable - RuntimeError: Client error '403 Forbidden'" in out
    assert "1 new imported, 1 without a date" in out and "  newVideo001: no publish date" in out


async def test_actor_mapping_gets_the_added_count(factory, monkeypatch, hooks):
    _fakes(monkeypatch)
    listing = [{"id": "newLong0001", "title": "A", "upload_date": "20250815", "_tab": "videos"},
               {"id": "newShort001", "title": "B", "upload_date": "20250816", "_tab": "shorts"}]

    assert await _setup_run(factory, lambda url: listing) == 0
    assert await _setup_run(factory, lambda url: listing) == 0  # a re-run adds nothing

    assert hooks["actors"] == [("mind_patterns", 2), ("mind_patterns", 0)]
    assert hooks["concepts"] == ["mind_patterns", "mind_patterns"]
