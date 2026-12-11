"""Spec 0007, requirement 7: a channel's already-published videos are
imported from its public page - no Data API, no production stage - and
reach idea_gen so it does not repeat them."""

import contextlib
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

from scripts import bootstrap_channels as setup
from scripts import import_published
from services.idea_gen import generator as idea_gen
from shared.config import settings
from shared.models import PublishedVideo, Video
from shared.youtube_client import YouTubeClient
from tests.test_channel_setup import MP_KEYS, FakeYouTube, Store

LISTING = [
    {"id": "aaa", "title": "Why Losing Hurts Twice", "timestamp": 1754006400},
    {"id": "bbb", "title": "The Spotlight Effect", "upload_date": "20250815"},
    {"id": "ccc", "title": "Decision Fatigue"},  # no date in the flat listing
    {"id": None, "title": "a broken entry"},
]


def test_listing_reads_id_title_and_date():
    pages = []

    def page(video_id):
        pages.append(video_id)
        return {"upload_date": "20250901"}

    rows = import_published.list_published("https://www.youtube.com/@x", listing=lambda url: LISTING, page=page)

    assert rows == [
        ("aaa", "Why Losing Hurts Twice", datetime(2025, 8, 1, tzinfo=timezone.utc)),
        ("bbb", "The Spotlight Effect", datetime(2025, 8, 15, tzinfo=timezone.utc)),
        ("ccc", "Decision Fatigue", datetime(2025, 9, 1, tzinfo=timezone.utc)),
    ]
    assert pages == ["ccc"]  # one page read, only where the listing had no date


def test_an_unreadable_date_still_imports_the_title(capsys):
    def page(video_id):
        raise RuntimeError("blocked")

    rows = import_published.list_published("u", listing=lambda url: LISTING[2:3], page=page)
    assert rows == [("ccc", "Decision Fatigue", None)]


class _ImportSession:
    def __init__(self):
        self.rows = []

    async def execute(self, query):
        known = [r.youtube_video_id for r in self.rows]
        return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: known))

    def add(self, row):
        self.rows.append(row)


async def test_a_rerun_adds_none_and_no_video_row_is_made():
    # AC-5
    session = _ImportSession()
    channel = SimpleNamespace(id=uuid.uuid4())
    rows = [("aaa", "One", None), ("bbb", "Two", None)]

    assert await import_published.import_rows(session, channel, rows) == 2
    assert await import_published.import_rows(session, channel, rows + [("ccc", "Three", None)]) == 1
    assert [r.youtube_video_id for r in session.rows] == ["aaa", "bbb", "ccc"]
    assert all(isinstance(r, PublishedVideo) for r in session.rows)
    assert not any(isinstance(r, Video) for r in session.rows)  # never a production row
    assert PublishedVideo.__tablename__ != Video.__tablename__


async def test_setup_imports_from_the_public_page_without_the_data_api(monkeypatch, capsys):
    # AC-5: the Data API is never called by the import.
    async def no_data_api(*args, **kwargs):
        raise AssertionError("the import must not call the YouTube Data API")

    monkeypatch.setattr(YouTubeClient, "_get", no_data_api)
    monkeypatch.setattr(settings, "tts_provider", "kokoro")
    store = Store()

    async def load_channel(session, slug):
        return store.channels.get(slug)

    monkeypatch.setattr(setup, "load_channel", load_channel)
    added = []

    async def import_channel(session, channel_id, rows, dates):  # spec 0018 (plan R-1): the new entry point
        added.append((channel_id, rows))
        return import_published.ImportReport(listed=len(rows), added=len(rows))

    monkeypatch.setattr(import_published, "import_channel", import_channel)
    monkeypatch.setattr(import_published, "_yt_dlp_video", lambda vid: {})
    urls = []

    def listing(url):
        urls.append(url)
        return LISTING[:2]

    youtube = FakeYouTube({"mind_patterns": {"id": "UC8X", "title": "Mind Patterns", "handle": "@mindpatternspsych"}})
    assert await setup.run(["--import-published"], env=MP_KEYS, session_factory=store.factory(),
                           client_factory=youtube, listing=listing) == 0

    assert urls == ["https://www.youtube.com/@mindpatternspsych"]
    assert [cid for cid, _ in added] == [store.channels["mind_patterns"].id]  # Delta Ledger is not verified
    assert "mind_patterns: 2 published videos found, 2 new imported, 0 without a date" in capsys.readouterr().out


async def test_idea_gen_context_lists_published_titles(monkeypatch):
    # AC-6
    channel_id = uuid.uuid4()
    kept = [PublishedVideo(channel_id=channel_id, youtube_video_id="aaa", title="Why Losing Hurts Twice"),
            PublishedVideo(channel_id=channel_id, youtube_video_id="bbb", title="The Spotlight Effect")]
    queries = []

    class Session:
        async def execute(self, query):
            queries.append(str(query))
            return SimpleNamespace(scalars=lambda: SimpleNamespace(all=lambda: kept))

    @contextlib.asynccontextmanager
    async def get_session():
        yield Session()

    monkeypatch.setattr(idea_gen, "get_session", get_session)
    context = await idea_gen._published_titles_context(channel_id)

    assert context == "- Why Losing Hurts Twice\n- The Spotlight Effect"
    assert "published_videos" in queries[0] and "LIMIT" in queries[0].upper()
    # VERIFY round 1, G-1: only this channel's titles - never another channel's.
    assert "WHERE published_videos.channel_id = " in queries[0]


async def test_idea_gen_prompt_carries_the_published_section(monkeypatch):
    # AC-6: the titles reach the brief prompt itself.
    async def ctx(*args):
        return "(ctx)"

    async def published(channel_id):
        return "- Why Losing Hurts Twice"

    @contextlib.asynccontextmanager
    async def get_session():
        yield None

    async def get_channel(session, channel_id):
        return SimpleNamespace(niche="psychology", slug="mind_patterns")

    prompts = []

    class Stop(Exception):
        pass

    class FakeLLM:
        async def generate_json(self, prompt, **kwargs):
            prompts.append(prompt)
            raise Stop

    for name in ("_recent_trend_context", "_recent_policy_context", "_recent_briefs_context",
                 "_recent_lessons_context", "_recent_competitor_patterns_context"):
        monkeypatch.setattr(idea_gen, name, ctx)
    monkeypatch.setattr(idea_gen, "_published_titles_context", published)
    monkeypatch.setattr(idea_gen, "get_session", get_session)
    monkeypatch.setattr(idea_gen, "get_channel", get_channel)

    async def no_hold(session, channel_id, now=None):  # spec 0011 (A-1): the channel has room
        return None

    async def all_unused(session, channel_id, slug):  # spec 0013: nothing used yet
        from shared.concepts import load_concepts
        return load_concepts(slug)

    monkeypatch.setattr(idea_gen, "production_hold", no_hold)
    monkeypatch.setattr(idea_gen, "unused_concepts", all_unused)
    monkeypatch.setattr(idea_gen, "LLMClient", FakeLLM)

    try:
        await idea_gen.run_idea_gen(uuid.uuid4())
    except Stop:
        pass
    assert "## Already published on this channel - do not repeat these topics\n- Why Losing Hurts Twice" in prompts[0]


def test_default_listing_also_reads_the_shorts_tab(monkeypatch):
    """Bug report 2026-12-09: --import-published kept 64 of Mind Patterns' 122
    videos - the Shorts tab was never read. Requirement 7 imports *all* of a
    channel's published videos, Shorts included."""
    import sys

    tabs = {
        "/videos": [{"id": "long1", "title": "A long video", "timestamp": 1754006400}],
        "/shorts": [{"id": "short1", "title": "A Short", "timestamp": 1754092800}],
    }
    asked = []

    class FakeYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            asked.append(url)
            tab = next((t for t in tabs if url.endswith(t)), None)
            return {"entries": tabs.get(tab, [])}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=FakeYDL))

    rows = import_published.list_published("https://www.youtube.com/@x", page=lambda vid: {})

    assert {r[0] for r in rows} == {"long1", "short1"}


def test_a_channel_without_a_shorts_tab_still_imports_its_videos(monkeypatch):
    """yt-dlp refuses a missing tab ("This channel does not have a shorts tab");
    a channel with no Shorts yet must still import its long-form videos."""
    import sys

    class FakeYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            if url.endswith("/shorts"):
                raise RuntimeError("ERROR: [youtube:tab] @x: This channel does not have a shorts tab")
            return {"entries": [{"id": "long1", "title": "A long video", "timestamp": 1754006400}]}

    monkeypatch.setitem(sys.modules, "yt_dlp", SimpleNamespace(YoutubeDL=FakeYDL))

    rows = import_published.list_published("https://www.youtube.com/@x", page=lambda vid: {})

    assert [r[0] for r in rows] == ["long1"]


def _ydl_with_missing_tabs(missing: set[str]):
    class FakeYDL:
        def __init__(self, opts):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def extract_info(self, url, download=False):
            tab = url.rsplit("/", 1)[-1]
            if tab in missing:
                raise RuntimeError(f"ERROR: [youtube:tab] @x: This channel does not have a {tab} tab")
            return {"entries": [{"id": f"{tab}1", "title": f"A {tab} entry", "timestamp": 1754006400}]}

    return SimpleNamespace(YoutubeDL=FakeYDL)


def test_a_shorts_only_channel_imports_its_shorts(monkeypatch):
    """Review round 1, Low 1: a channel with only Shorts has no /videos tab."""
    import sys

    monkeypatch.setitem(sys.modules, "yt_dlp", _ydl_with_missing_tabs({"videos"}))
    rows = import_published.list_published("https://www.youtube.com/@x", page=lambda vid: {})
    assert [r[0] for r in rows] == ["shorts1"]


def test_a_channel_with_neither_tab_still_fails_the_import(monkeypatch):
    import sys

    import pytest

    monkeypatch.setitem(sys.modules, "yt_dlp", _ydl_with_missing_tabs({"videos", "shorts"}))
    with pytest.raises(RuntimeError, match="does not have a videos tab"):
        import_published.list_published("https://www.youtube.com/@x", page=lambda vid: {})
