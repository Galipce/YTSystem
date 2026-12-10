"""Spec 0017 — actor matching (AC-3), the last-8 window (AC-2) and the title / sources helpers
of shared/actors.py. The window runs against aiosqlite; nothing here calls Claude."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import actors as A
from shared.models import Channel, PublishedVideo, Video, VideoState

NOW = datetime(2026, 12, 15, 14, 0, tzinfo=timezone.utc)
OWNER = A.ActorRules(groups=(frozenset({"google", "alphabet"}),))


# --- AC-3: matching ---------------------------------------------------------------------

def test_actor_matching():
    assert A.same_actor("NVIDIA Corp.", "Nvidia")
    assert A.same_actor("The Nvidia Corporation", "Nvidia")
    assert A.same_actor("NVIDIA Corp.", "The Nvidia Corporation")
    assert not A.same_actor("Google", "Alphabet")  # only with the owner's list
    assert A.same_actor("Google", "Alphabet Inc.", OWNER)
    assert A.same_actor("Alphabet", "google", OWNER)
    assert not A.same_actor("Meta", "Metaculus")
    assert not A.same_actor("Meta", "Metaculus", A.ActorRules(groups=(frozenset({"meta", "facebook"}),)))


@pytest.mark.parametrize("a,b", [
    ("Microsoft", "microsoft inc"), ("Microsoft", "Microsoft, Inc."), ("OpenAI", "OpenAI LLC"),
    ("the Federal Reserve", "Federal Reserve"), ("Samsung", "Samsung Group"), ("SoftBank", "SoftBank Holdings"),
    ("Arm", "Arm Holdings"), ("AT&T", "AT&T Inc."), ("Coca-Cola", "Coca Cola Company"),
])
def test_suffixes_case_punctuation_and_leading_the(a, b):
    assert A.same_actor(a, b)


def test_only_one_suffix_and_a_lone_word_kept():
    assert A.actor_key("Group") == "group"  # never matched down to nothing
    assert A.actor_key("The Company") == "company"
    assert not A.same_actor("Nvidia Holdings Group", "Nvidia")  # one trailing suffix only


def test_no_single_actor_never_matches():
    assert not A.same_actor(None, None)
    assert not A.same_actor("", "")
    assert not A.same_actor("Nvidia", None)


def test_rules_file(tmp_path):
    channels = tmp_path / "config" / "channels"
    (channels / "x").mkdir(parents=True)
    assert A.load_actor_rules("x", tmp_path) is None
    (channels / "x" / "actors.yaml").write_text(
        "same_actor:\n  - [Google, Alphabet Inc.]\noverrides:\n  abc: Nvidia Corp.\n  def: none\n  ghi:\n",
        encoding="utf-8")
    rules = A.load_actor_rules("x", tmp_path)
    assert rules.groups == (frozenset({"google", "alphabet"}),)
    assert rules.overrides == {"abc": "Nvidia Corp.", "def": None, "ghi": None}
    with pytest.raises(RuntimeError):
        A.load_actor_rules("x", tmp_path / "nowhere")


def test_delta_ledger_has_rules_and_mind_patterns_none():
    rules = A.load_actor_rules("delta_ledger")
    assert A.same_actor("Google", "Alphabet", rules) and A.same_actor("Facebook", "Meta Platforms Inc", rules) is False
    assert A.same_actor("Facebook", "Meta", rules)
    assert A.load_actor_rules("mind_patterns") is None


# --- Title and sources helpers ------------------------------------------------------------

@pytest.mark.parametrize("title,ok", [
    ("Why Nvidia Is Rehiring the Engineers It Cut", True),
    ("Nvidia's Capex Problem Nobody Mentions", True),
    ("Why NVIDIA Corp. Keeps Guiding Low", True),
    ("The Real Reason Nvidia Missed", True),        # word 4
    ("What Is the Real Reason Nvidia Missed", False),  # word 6
    ("Why Chips Are Getting Cheaper", False),
])
def test_actor_in_first_words(title, ok):
    assert A.actor_in_first_words(title, "Nvidia") is ok


def test_actor_in_first_words_uses_owner_groups():
    assert A.actor_in_first_words("Alphabet's Hidden Capex Bill", "Google", OWNER)
    assert not A.actor_in_first_words("Alphabet's Hidden Capex Bill", "Google")
    assert A.actor_in_first_words("Why the Federal Reserve Got AI Wrong", "the Federal Reserve")


def test_opening_and_banned_word():
    assert A.opening("Why Nvidia's Bet... Failed") == A.opening("why nvidias bet failed")
    assert A.opening("Why Nvidia Is") != A.opening("Why Nvidia Was")
    for text in ("Why Nvidia Quietly Cut", "quietly", "QUIETLY, then loudly"):
        assert A.has_banned_word(text)
    assert not A.has_banned_word("Why Nvidia Quietness Matters")


def test_source_lines_dedupe_and_block():
    items = [
        {"publisher": "Microsoft", "document": "FY2026 Q1 earnings call"},
        {"publisher": "microsoft", "document": "FY2026 Q1 Earnings Call."},
        {"publisher": "U.S. Bureau of Labor Statistics", "document": "JOLTS, October 2026"},
        {"publisher": "", "document": "no publisher"},
    ]
    lines = A.source_lines(items)
    assert lines == ["Microsoft, FY2026 Q1 earnings call", "U.S. Bureau of Labor Statistics, JOLTS, October 2026"]
    assert A.sources_block(lines) == "Sources:\n" + "\n".join(lines)
    text = A.with_sources("Body.\n\nSources:\nInvented, by the model", lines)
    assert text == "Body.\n\n" + A.sources_block(lines)
    assert A.sources_problem(text, lines) is None
    assert A.without_sources(text) == "Body."
    assert A.sources_problem("Body.", lines) == "no Sources block"
    assert A.sources_problem(A.with_sources("Body", lines[:1]), lines) == "the Sources block is not the script's list"
    assert A.sources_problem(f"{text}\n\nSources:\nx", lines) == "2 Sources blocks, expected one"


# --- AC-2: the window ---------------------------------------------------------------------

@pytest.fixture
async def db(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'actors.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug="delta_ledger", name="Delta Ledger", niche="ai", status="active")
        s.add(ch)
        await s.commit()
    yield factory, ch.id
    await engine.dispose()


async def _published(factory, channel_id, actor, days_ago, kind="long", title=None, by="auto", yid=None):
    async with factory() as s:
        s.add(PublishedVideo(channel_id=channel_id, youtube_video_id=yid or uuid.uuid4().hex[:11],
                             title=title or f"About {actor}", published_at=NOW - timedelta(days=days_ago),
                             kind=kind, main_actor=actor, main_actor_mapped_by=by))
        await s.commit()


async def _video(factory, channel_id, actor, state, created_days_ago=0, **kw):
    async with factory() as s:
        v = Video(id=uuid.uuid4(), channel="Delta Ledger", channel_id=channel_id, niche="ai", state=state,
                  title=kw.pop("title", f"Working {actor}"), main_actor=actor,
                  created_at=NOW - timedelta(days=created_days_ago), **kw)
        s.add(v)
        await s.commit()
        return v


async def _window(factory, channel_id, n=A.WINDOW, **kw):
    async with factory() as s:
        return await A.recent_long_form(s, channel_id, n, NOW, **kw)


async def test_ninth_newest_actor_is_allowed(db):
    factory, cid = db
    for i in range(9):
        await _published(factory, cid, f"Actor{i}", days_ago=i + 1)
    recent = await _window(factory, cid)
    assert [a for a, _ in recent] == [f"Actor{i}" for i in range(8)]
    assert A.repeated_actor("Actor8", recent, None) is None  # the 9th newest
    assert A.repeated_actor("actor7 inc", recent, None) == "Actor7"  # the 8th newest


async def test_rejected_video_not_counted(db):
    factory, cid = db
    await _video(factory, cid, "Nvidia", VideoState.REJECTED)
    await _video(factory, cid, "Intel", VideoState.SCRIPTED)
    recent = await _window(factory, cid)
    assert [a for a, _ in recent] == ["Intel"]
    assert A.repeated_actor("Nvidia", recent, None) is None


async def test_short_is_not_a_repeat(db):
    factory, cid = db
    # The long-form and its Short, both imported; the Short's row is not an entry.
    await _published(factory, cid, "Nvidia", days_ago=2, kind="long")
    await _published(factory, cid, None, days_ago=1, kind="short", by=None, title="Nvidia #shorts")
    recent = await _window(factory, cid)
    assert len(recent) == 1 and recent[0][0] == "Nvidia"
    # A pipeline video is one entry: its Short shares the row.
    await _video(factory, cid, "Intel", VideoState.UPLOADED, youtube_video_id="LONGLONG001",
                 shorts_youtube_video_id="SHORTSHORT1", scheduled_publish_at=NOW + timedelta(days=1))
    assert [a for a, _ in await _window(factory, cid)] == ["Intel", "Nvidia"]


async def test_window_order_pipeline_then_published(db):
    factory, cid = db
    await _published(factory, cid, "OldPublic", days_ago=30)
    await _published(factory, cid, "NewPublic", days_ago=2)
    await _published(factory, cid, None, days_ago=3, by=None)  # unmapped: an entry with no actor
    await _video(factory, cid, "Scheduled", VideoState.UPLOADED, youtube_video_id="SCHEDULED01",
                 scheduled_publish_at=NOW + timedelta(days=2))
    await _video(factory, cid, "InReview", VideoState.PENDING_REVIEW, created_days_ago=3)
    await _video(factory, cid, "Building", VideoState.IDEA, created_days_ago=0)
    # Uploaded and already public, not imported yet: by its publish time.
    await _video(factory, cid, "PublicPipeline", VideoState.UPLOADED, youtube_video_id="PUBLIC00001",
                 scheduled_publish_at=NOW - timedelta(days=1), metadata_titles=[{"text": "Public title"}])
    # Uploaded, public and imported: one entry, the published row's title.
    await _video(factory, cid, "Both", VideoState.PUBLISHED, youtube_video_id="BOTH0000001",
                 scheduled_publish_at=NOW - timedelta(days=10))
    await _published(factory, cid, None, days_ago=10, by=None, yid="BOTH0000001", title="Both, as published")
    recent = await _window(factory, cid, n=20)
    assert recent == [
        ("Building", "Working Building"), ("InReview", "Working InReview"), ("Scheduled", "Working Scheduled"),
        ("PublicPipeline", "Public title"), ("NewPublic", "About NewPublic"), (None, "About None"),
        ("Both", "Both, as published"), ("OldPublic", "About OldPublic"),
    ]
    assert A.repeated_actor(None, recent, None) is None  # "no single actor" never repeats
    # The video being checked is never its own repeat.
    async with factory() as s:
        from sqlalchemy import select
        building = (await s.execute(select(Video).where(Video.main_actor == "Building"))).scalar_one()
    assert ("Building", "Working Building") not in await _window(factory, cid, n=20, exclude_id=building.id)


async def test_owner_correction_beats_pipeline_actor(db):
    factory, cid = db
    await _video(factory, cid, "Nvidia", VideoState.PUBLISHED, youtube_video_id="OWNED000001",
                 scheduled_publish_at=NOW - timedelta(days=1))
    await _published(factory, cid, "TSMC", days_ago=1, by="owner", yid="OWNED000001")
    assert [a for a, _ in await _window(factory, cid)] == ["TSMC"]
