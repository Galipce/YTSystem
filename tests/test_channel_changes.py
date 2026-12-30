"""Spec 0024 (Requirements 10-12, AC-14, AC-15, AC-16) - the channel-change list: playlists per
non-retired sub-niche, published long-form videos into them, "no sub-niche" listed, retired
playlists made private (never deleted), keywords without retired or clinical terms within 500
characters; nothing reaches YouTube before approval, a declined list changes nothing, an
approved list applies exactly what was shown, within the 7,000-unit floor, resuming the next day.
Real SQL on aiosqlite and the channels' real sub_niches.yaml; YouTube is a fake that records
every write."""

import contextlib
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import channel_changes as cc
from shared.concepts import load_sub_niches
from shared.models import Channel, ChannelChangeProposal, PublishedVideo, StateTransition, SubNichePlaylist, Video, VideoState

MP_IDS = {s["name"]: s.get("playlist_id") for s in load_sub_niches("mind_patterns")}
LATER = datetime(2099, 1, 1, tzinfo=timezone.utc)  # a publishAt still ahead


class FakeYouTube:
    def __init__(self, playlists=(), members=None, uploads=(), privacy=None, keywords="old words", remaining=10_000):
        self.playlists = [dict(p) for p in playlists]
        self.members = members or {}
        self.uploads = list(uploads)
        self.privacy = privacy or {}
        self.keywords = keywords
        self.remaining = remaining
        self.writes = []
        self.created = 0

    # reads
    async def list_my_playlists(self):
        return [dict(p) for p in self.playlists]

    async def list_playlist_video_ids(self, pid):
        return list(self.members.get(pid, []))

    async def list_upload_ids(self):
        return list(self.uploads)

    async def get_video_privacy(self, ids):
        return {i: self.privacy.get(i, "public") for i in ids}

    async def get_channel_keywords(self):
        return "UCchannel", self.keywords

    async def remaining_quota(self):
        return self.remaining

    # writes
    def _spend(self, units):
        assert self.remaining - units >= 7000, "the floor was crossed"
        self.remaining -= units

    async def create_playlist(self, title, description="", privacy="public"):
        self._spend(50)
        self.created += 1
        pid = f"PLnew{self.created}"
        self.writes.append(("create", title, privacy))
        self.playlists.append({"id": pid, "title": title, "description": description, "privacy": privacy})
        return pid

    async def set_playlist_privacy(self, playlist, privacy):
        self._spend(50)
        self.writes.append(("privacy", playlist["id"], privacy, playlist["title"]))

    async def add_video_to_playlist(self, video_id, playlist_id):
        self._spend(50)
        self.writes.append(("add", video_id, playlist_id))

    async def update_channel_keywords(self, channel_id, keywords):
        self._spend(51)
        self.writes.append(("keywords", channel_id, keywords))


class Env:
    def __init__(self, factory):
        self.factory = factory

    @contextlib.asynccontextmanager
    async def session(self):
        async with self.factory() as s:
            yield s

    async def channel(self, slug, name):
        async with self.factory() as s:
            ch = Channel(id=uuid.uuid4(), slug=slug, name=name, niche="n", status="active", youtube_refresh_token="r")
            s.add(ch)
            await s.commit()
            return ch

    async def video(self, ch, yid, sub_niche, short_id=None, title=None, scheduled=None):
        async with self.factory() as s:
            s.add(Video(id=uuid.uuid4(), channel=ch.slug, channel_id=ch.id, niche="n", state=VideoState.PUBLISHED,
                        title=title or f"Video {yid}", youtube_video_id=yid, sub_niche=sub_niche,
                        shorts_youtube_video_id=short_id, scheduled_publish_at=scheduled))
            await s.commit()

    async def imported(self, ch, yid, kind="long"):
        async with self.factory() as s:
            s.add(PublishedVideo(channel_id=ch.id, youtube_video_id=yid, title=f"Imported {yid}", kind=kind))
            await s.commit()

    async def proposals(self):
        async with self.factory() as s:
            return (await s.execute(select(ChannelChangeProposal))).scalars().all()


@pytest.fixture
async def env(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'cc.db'}")
    async with engine.begin() as conn:
        for t in (Channel.__table__, Video.__table__, StateTransition.__table__, PublishedVideo.__table__,
                  SubNichePlaylist.__table__, ChannelChangeProposal.__table__):
            await conn.run_sync(t.create)
    yield Env(async_sessionmaker(engine, expire_on_commit=False))
    await engine.dispose()


def mp_youtube():
    return FakeYouTube(
        playlists=[
            {"id": MP_IDS["work_failure_psychology"], "title": "Work failure", "description": "d1", "privacy": "public"},
            {"id": MP_IDS["procrastination_psychology"], "title": "Procrastination", "description": "d2",
             "privacy": "private"},
            {"id": MP_IDS["depression_psychology"], "title": "Depression Psychology", "description": "d3",
             "privacy": "public"},
            {"id": MP_IDS["school_failure_psychology"], "title": "School failure", "description": "", "privacy": "private"},
            {"id": "PLother", "title": "Money Psychology", "description": "", "privacy": "public"},  # matched by title
        ],
        members={MP_IDS["work_failure_psychology"]: ["V4"]},
        uploads=["V1", "V2", "V3", "V4", "S1", "P1", "X9"],
        privacy={"P1": "private"},
        keywords='"depression psychology explained" anxiety',
    )


async def _mp(env):
    ch = await env.channel("mind_patterns", "Mind Patterns")
    await env.video(ch, "V1", "work_failure_psychology", short_id="S1")
    await env.video(ch, "V2", "loneliness_psychology")
    await env.imported(ch, "V3")  # an older imported video: no sub-niche
    await env.video(ch, "V4", "work_failure_psychology")  # already in its playlist
    await env.video(ch, "P1", "money_psychology", scheduled=LATER)  # private: scheduled, not published yet
    await env.video(ch, "V5", "depression_psychology")  # retired sub-niche: not added (and not on YouTube)
    return ch


# --- AC-14: the list ---------------------------------------------------------------------------

async def test_the_list_holds_exactly_the_playlist_and_video_changes(env):
    ch = await _mp(env)
    yt = mp_youtube()
    async with env.factory() as s:
        p = await cc.build_proposal(s, ch, yt)
    assert yt.writes == []  # building reads only
    created = {i["sub_niche"]: i["title"] for i in p["create"]}
    active = {s["name"] for s in load_sub_niches("mind_patterns") if not s.get("retired")}
    assert set(created) == active - {"work_failure_psychology", "procrastination_psychology", "money_psychology"}
    assert created["loneliness_psychology"] == "Loneliness Psychology"  # the English playlist_title
    assert [i["sub_niche"] for i in p["make_public"]] == ["procrastination_psychology"]
    assert [(i["sub_niche"], i["description"]) for i in p["make_private"]] == [("depression_psychology", "d3")]
    assert [(i["video_id"], i["sub_niche"], i["playlist_id"]) for i in p["add"]] == [
        ("V1", "work_failure_psychology", MP_IDS["work_failure_psychology"]),
        ("V2", "loneliness_psychology", None),  # its playlist is created first
        ("P1", "money_psychology", "PLother"),  # not public yet: in its playlist when published (L-2)
    ]
    assert [i["scheduled"] for i in p["add"]] == [False, False, True]
    assert [(i["video_id"], i["title"]) for i in p["no_sub_niche"]] == [("V3", "Imported V3"), ("X9", "")]
    assert p["shorts_left_out"] == 1  # S1: only "all episodes", as the uploader does (R-13a)
    assert p["keywords"]["old"] == '"depression psychology explained" anxiety'


async def test_delta_ledger_without_playlists_creates_one_per_series(env):
    ch = await env.channel("delta_ledger", "Delta Ledger")
    await env.video(ch, "D1", "capex_dosyalari")
    yt = FakeYouTube(uploads=["D1"])
    async with env.factory() as s:
        p = await cc.build_proposal(s, ch, yt)
    assert len(p["create"]) == 7 and "AI Claims vs Reality" in [i["title"] for i in p["create"]]
    assert p["make_private"] == [] and [i["video_id"] for i in p["add"]] == ["D1"]


# --- AC-15: keywords ----------------------------------------------------------------------------

@pytest.mark.parametrize("slug", ["mind_patterns", "delta_ledger"])
def test_keywords_fit_and_hold_no_retired_or_clinical_term(slug):
    keywords = cc.build_keywords(slug)
    assert 0 < len(keywords) <= 500
    low = keywords.casefold()
    for word in cc.CLINICAL_WORDS:
        assert word not in low, word
    for sub in load_sub_niches(slug):
        for term in sub.get("keywords") or []:
            if sub.get("retired"):
                assert term.casefold() not in low, term
    first_active = next(s for s in load_sub_niches(slug) if not s.get("retired"))
    assert keywords.startswith(f'"{first_active["keywords"][0]}"')  # sub-niche keywords first (R-14)


def test_mind_patterns_keywords_add_concepts_until_full():
    keywords = cc.build_keywords("mind_patterns")
    assert "Sunk Cost Fallacy" in keywords or len(keywords) > 400


# --- AC-16: approval ------------------------------------------------------------------------------

async def _built(env, yt):
    ch = await _mp(env)
    ids = await cc.build_all(session_factory=env.session, client_factory=lambda c: yt)
    return ch, ids


async def test_nothing_reaches_youtube_before_approval(env):
    yt = mp_youtube()
    _, ids = await _built(env, yt)
    assert [p.status for p in await env.proposals()] == ["waiting"]
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt) == {}
    assert yt.writes == []
    with pytest.raises(RuntimeError, match="still waiting"):  # never two lists at once
        await cc.build_all(session_factory=env.session, client_factory=lambda c: yt)


async def test_a_declined_list_changes_nothing(env):
    yt = mp_youtube()
    _, ids = await _built(env, yt)
    async with env.factory() as s:
        assert await cc.decide(s, ids, approve=False) == 1
    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt)
    assert yt.writes == [] and [p.status for p in await env.proposals()] == ["declined"]
    async with env.factory() as s:
        assert await cc.decide(s, ids, approve=True) == 0  # one-off: a decided list stays decided


async def test_an_approved_list_applies_exactly_what_was_shown(env):
    yt = mp_youtube()
    ch, ids = await _built(env, yt)
    [shown] = [p.payload for p in await env.proposals()]
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt) == {
        "mind_patterns": "applied"}
    expected = ([("create", i["title"], "public") for i in shown["create"]]
                + [("privacy", i["playlist_id"], "public", i["title"]) for i in shown["make_public"]]
                + [("privacy", i["playlist_id"], "private", i["title"]) for i in shown["make_private"]])
    assert yt.writes[:len(expected)] == expected
    lonely = next(w for w in yt.writes if w[0] == "create" and w[1] == "Loneliness Psychology")
    lonely_id = next(p["id"] for p in yt.playlists if p["title"] == lonely[1])
    assert [w for w in yt.writes if w[0] == "add"] == [("add", "V1", MP_IDS["work_failure_psychology"]),
                                                      ("add", "V2", lonely_id), ("add", "P1", "PLother")]
    assert yt.writes[-1] == ("keywords", "UCchannel", shown["keywords"]["new"])
    assert len(yt.writes) == cc.progress(shown)[1]  # nothing more than the list
    assert not any(w[0] == "delete" for w in yt.writes)  # retired playlists are never deleted
    [row] = await env.proposals()
    assert row.status == "applied" and cc.progress(row.payload) == (len(yt.writes), len(yt.writes))
    async with env.factory() as s:
        stored = {r.sub_niche: r.playlist_id for r in (await s.execute(select(SubNichePlaylist))).scalars()}
    assert stored["loneliness_psychology"] == lonely_id  # the uploader reads it from here


async def test_the_quota_floor_pauses_and_the_next_day_resumes(env):
    yt = mp_youtube()
    yt.remaining = 7000 + 50 * 3  # room for three writes
    ch, ids = await _built(env, yt)
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt) == {
        "mind_patterns": "paused"}
    assert len(yt.writes) == 3 and yt.remaining >= 7000
    [row] = await env.proposals()
    total = cc.progress(row.payload)[1]
    assert row.status == "approved" and cc.progress(row.payload) == (3, total)
    yt.remaining = 100_000  # the next quota day
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt) == {
        "mind_patterns": "applied"}
    assert len(yt.writes) == total  # nothing applied twice


def _refused(status, reason):
    request = httpx.Request("POST", "https://www.googleapis.com/youtube/v3/playlistItems")
    response = httpx.Response(status, json={"error": {"errors": [{"reason": reason}]}}, request=request)
    return httpx.HTTPStatusError(f"{status} {reason}", request=request, response=response)


class Alerts(list):
    async def __call__(self, text):
        self.append(text)
        return True


async def test_an_item_youtube_refuses_is_skipped_and_the_list_finishes(env):
    # Review round 1 M-2: a video deleted after "Build" never blocks the rest or every later list.
    yt = mp_youtube()
    real_add = yt.add_video_to_playlist

    async def add(video_id, playlist_id):
        if video_id == "V1":
            raise _refused(404, "videoNotFound")
        await real_add(video_id, playlist_id)

    yt.add_video_to_playlist = add
    ch, ids = await _built(env, yt)
    [shown] = [p.payload for p in await env.proposals()]
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    alerts = Alerts()
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=alerts) == {
        "mind_patterns": "applied"}
    assert yt.writes[-1] == ("keywords", "UCchannel", shown["keywords"]["new"])  # the rest still applied
    [row] = await env.proposals()
    total = cc.progress(shown)[1]
    assert row.status == "applied" and cc.progress(row.payload) == (total - 1, total)
    assert [(k, i["video_id"], i["failed"]) for k, i in cc.failed(row.payload)] == [
        ("add", "V1", "YouTube 404 videoNotFound")]
    assert len(alerts) == 1 and "1 refused" in alerts[0]
    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=alerts)
    assert len(alerts) == 1  # nothing left to apply, no second alert
    assert len(await cc.build_all(session_factory=env.session, client_factory=lambda c: yt)) == 1  # not stuck


async def test_a_refused_playlist_skips_its_videos_without_a_call(env):
    yt = mp_youtube()
    real_create = yt.create_playlist

    async def create(title, description="", privacy="public"):
        if title == "Loneliness Psychology":
            raise _refused(400, "invalidPlaylistSnippet")
        return await real_create(title, description, privacy)

    yt.create_playlist = create
    ch, ids = await _built(env, yt)
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    alerts = Alerts()
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=alerts) == {
        "mind_patterns": "applied"}
    assert not any(w[0] == "add" and w[1] == "V2" for w in yt.writes)
    [row] = await env.proposals()
    assert {(k, i.get("video_id") or i.get("title"), i["failed"]) for k, i in cc.failed(row.payload)} == {
        ("create", "Loneliness Psychology", "YouTube 400 invalidPlaylistSnippet"), ("add", "V2", cc.NO_PLAYLIST)}
    async with env.factory() as s:
        stored = {r.sub_niche for r in (await s.execute(select(SubNichePlaylist))).scalars()}
    assert "loneliness_psychology" not in stored


@pytest.mark.parametrize("error", [_refused(403, "quotaExceeded"), _refused(403, "insufficientPermissions"),
                                   _refused(500, "backendError"), httpx.ConnectError("down")])
async def test_a_channel_failure_stops_alerts_and_resumes_never_skips(env, error):
    yt = mp_youtube()
    real_add = yt.add_video_to_playlist
    calls = {"n": 0}

    async def add(video_id, playlist_id):
        calls["n"] += 1
        if calls["n"] == 1:
            raise error
        await real_add(video_id, playlist_id)

    yt.add_video_to_playlist = add
    ch, ids = await _built(env, yt)
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    alerts = Alerts()
    out = await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=alerts)
    assert out["mind_patterns"].startswith("error:")
    [row] = await env.proposals()
    assert row.status == "approved" and cc.failed(row.payload) == []
    assert len(alerts) == 1 and "stopped" in alerts[0]
    assert await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=alerts) == {
        "mind_patterns": "applied"}  # the next run resumes from the same item
    [row] = await env.proposals()
    assert cc.progress(row.payload)[0] == cc.progress(row.payload)[1]


def test_only_an_item_specific_4xx_is_an_item_failure():
    assert cc.item_failure(_refused(404, "playlistNotFound")) == "YouTube 404 playlistNotFound"
    assert cc.item_failure(_refused(403, "playlistItemsNotAccessible")) == "YouTube 403 playlistItemsNotAccessible"
    for reason in ("quotaExceeded", "rateLimitExceeded", "insufficientPermissions"):
        assert cc.item_failure(_refused(403, reason)) is None
    assert cc.item_failure(_refused(401, "authError")) is None
    assert cc.item_failure(_refused(503, "backendError")) is None
    assert cc.item_failure(RuntimeError("x")) is None


async def test_the_scheduler_job_never_raises(monkeypatch):
    from scheduler import main as scheduler

    async def boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(scheduler.channel_changes, "apply_approved", boom)
    await scheduler.apply_channel_changes(None)
    job = next(j for j in scheduler.WorkerSettings.cron_jobs if j.name == "cron:apply_channel_changes")
    assert job.hour == {11} and job.minute == {30}


async def test_the_readback_script_reports_every_live_criterion(env):
    # Plan R-15: the post-deploy read-back is read-only and names each criterion's state.
    from scripts import channel_readback

    class Live(FakeYouTube):
        async def get_video_snippets(self, ids):
            return {i: {"title": f"T {i}", "description": "d", "tags": [], "categoryId": "27",
                        **({"defaultAudioLanguage": "en"} if i != "V3" else {})} for i in ids}

    ch = await _mp(env)
    yt = Live(**{k: getattr(mp_youtube(), k) for k in ("playlists", "members", "uploads", "privacy", "keywords")})
    async with env.factory() as s:
        lines, details = await channel_readback.check(s, ch, yt, None, ["V1"])
    text = "\n".join(lines)
    assert "AC-11 audio language: 6 of 7 declare one - missing: V3" in text
    assert "AC-10 V1: defaultAudioLanguage='en'" in text
    assert "AC-14 retired depression_psychology: public" in text and "AC-14 loneliness_psychology: NO PLAYLIST" in text
    assert "AC-14 work_failure_psychology: public playlist, 1 of 2 published videos in it - missing: V1" in text
    assert "AC-15 keywords:" in text and "clinical terms: depression, anxiety" in text
    assert yt.writes == []
    async with env.factory() as s:
        later, _ = await channel_readback.check(s, ch, yt, {"mind_patterns": details}, [])
    assert "AC-12 unchanged after the backfill: 7 of 7" in "\n".join(later)


def test_a_channel_wide_4xx_is_never_an_item_failure():
    # Review round 2 M-1: a revoked refresh token (the token endpoint's 400 invalid_grant), a generic
    # 403, a page that is not YouTube's JSON or an unknown reason stops the run - never consumes the list.
    token = httpx.Request("POST", "https://oauth2.googleapis.com/token")
    grant = httpx.Response(400, json={"error": "invalid_grant", "error_description": "Token has been expired or revoked."},
                           request=token)
    assert cc.item_failure(httpx.HTTPStatusError("400", request=token, response=grant)) is None
    api = httpx.Request("POST", "https://www.googleapis.com/youtube/v3/playlistItems")
    html = httpx.Response(403, text="<html>Forbidden</html>", request=api)
    assert cc.item_failure(httpx.HTTPStatusError("403", request=api, response=html)) is None
    for reason in ("forbidden", "channelClosed", "youtubeSignupRequired", "somethingNew"):
        assert cc.item_failure(_refused(403, reason)) is None, reason
    # the item reasons still are
    assert cc.item_failure(_refused(404, "videoNotFound")) == "YouTube 404 videoNotFound"


async def test_a_revoked_token_keeps_the_list_approved_for_the_next_run(env):
    yt = mp_youtube()
    token = httpx.Request("POST", "https://oauth2.googleapis.com/token")

    async def revoked(*args, **kwargs):
        raise httpx.HTTPStatusError("400", request=token, response=httpx.Response(
            400, json={"error": "invalid_grant"}, request=token))

    ch, ids = await _built(env, yt)
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    yt.create_playlist = yt.set_playlist_privacy = yt.add_video_to_playlist = yt.update_channel_keywords = revoked
    alerts = Alerts()
    out = await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt, notify=alerts)
    assert out["mind_patterns"] == "error: HTTPStatusError" and len(alerts) == 1 and "stopped" in alerts[0]
    [row] = await env.proposals()
    assert row.status == "approved" and cc.failed(row.payload) == [] and cc.progress(row.payload)[0] == 0


async def test_one_channel_stopping_never_stops_the_next(env):
    # Found while fixing review round 2 M-1: after a rollback the next list must still be applied.
    mp = mp_youtube()
    dl_ch = await env.channel("delta_ledger", "Delta Ledger")
    await env.video(dl_ch, "D1", "capex_dosyalari")
    dl = FakeYouTube(uploads=["D1"])
    await _mp(env)
    ids = await cc.build_all(session_factory=env.session,
                             client_factory=lambda c: mp if c.slug == "mind_patterns" else dl)
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)

    async def down(*args, **kwargs):
        raise httpx.ConnectError("down")

    mp.create_playlist = down
    alerts = Alerts()
    out = await cc.apply_approved(session_factory=env.session, notify=alerts,
                                  client_factory=lambda c: mp if c.slug == "mind_patterns" else dl)
    assert out == {"mind_patterns": "error: ConnectError", "delta_ledger": "applied"} or \
        out == {"delta_ledger": "applied", "mind_patterns": "error: ConnectError"}
    assert len(alerts) == 1 and "Mind Patterns" in alerts[0]
    statuses = {p.payload["channel"]: p.status for p in await env.proposals()}
    assert statuses == {"mind_patterns": "approved", "delta_ledger": "applied"}


async def test_unlisted_or_hidden_videos_are_listed_never_added(env):
    # Review round 2 L-1: only a video the uploader scheduled joins a public playlist before it is
    # public; an unlisted video (a public playlist would expose it) or one the owner hid is listed.
    ch = await env.channel("delta_ledger", "Delta Ledger")
    await env.video(ch, "S9", "capex_dosyalari", scheduled=LATER)
    await env.video(ch, "U1", "capex_dosyalari", scheduled=LATER)  # owner made it unlisted
    await env.video(ch, "H1", "capex_dosyalari")  # owner hid it: private, no schedule
    await env.video(ch, "O1", "capex_dosyalari", scheduled=datetime(2026, 1, 1, tzinfo=timezone.utc))  # past
    yt = FakeYouTube(uploads=["S9", "U1", "H1", "O1"],
                     privacy={"S9": "private", "U1": "unlisted", "H1": "private", "O1": "private"})
    async with env.factory() as s:
        p = await cc.build_proposal(s, ch, yt, now=datetime(2026, 12, 16, tzinfo=timezone.utc))
    assert [(i["video_id"], i["scheduled"]) for i in p["add"]] == [("S9", True)]
    assert [(i["video_id"], i["privacy"]) for i in p["not_public"]] == [
        ("U1", "unlisted"), ("H1", "private"), ("O1", "private")]
    assert p["no_sub_niche"] == []


async def test_the_readback_lists_non_english_studio_titles_and_both_upload_ids(env):
    # VERIFY round 1 L-1: AC-11 needs English (not just any language), AC-10 the long-form video and
    # its Short, AC-12 the Studio-edited video named on its own line.
    from scripts import channel_readback

    class Live(FakeYouTube):
        def __init__(self, titles, langs=None, **kw):
            super().__init__(**kw)
            self.titles = titles
            self.langs = {"V3": None, "V2": "tr", **(langs or {})}

        async def get_video_snippets(self, ids):
            langs = self.langs
            return {i: {"title": self.titles.get(i, f"T {i}"), "description": "d", "tags": [], "categoryId": "27",
                        **({"defaultAudioLanguage": langs.get(i, "en")} if langs.get(i, "en") else {})} for i in ids}

    ch = await _mp(env)
    base = {k: getattr(mp_youtube(), k) for k in ("playlists", "members", "uploads", "privacy", "keywords")}
    before = Live({"V4": "Owner's Studio title"}, langs={"V4": None}, **base)  # V4: no audio language yet
    async with env.factory() as s:
        _, details = await channel_readback.check(s, ch, before, None, [])
    after = Live({"V4": "Owner's Studio title", "V1": "Something else"}, **base)
    async with env.factory() as s:
        lines, _ = await channel_readback.check(s, ch, after, {"mind_patterns": details}, ["V1", "S1", "ZZ"],
                                                studio=["V4", "V1"])
    text = "\n".join(lines)
    assert "AC-11 audio language: 6 of 7 declare one - missing: V3" in text
    assert "AC-11 not English: V2=tr" in text
    assert "AC-10 V1: defaultAudioLanguage='en'" in text and "AC-10 S1: defaultAudioLanguage='en'" in text
    assert "AC-10 ZZ: not among this channel's uploads" in text
    assert "AC-12 V4 (title edited in Studio): \"Owner's Studio title\" - unchanged" in text
    assert "AC-12 V1 (title edited in Studio): 'Something else' - CHANGED from 'T V1'" in text
    # Review round 5 L-2: the Studio line proves the backfill only for a video it changed.
    assert "AC-12 V4 (title edited in Studio): \"Owner's Studio title\" - unchanged; audio None -> 'en' (backfilled)" in text
    assert "; audio 'en' -> 'en' (NOT backfilled - name a Studio-edited video that had no audio language)" in text
    assert after.writes == []


async def test_the_readback_state_shows_nothing_before_approval_and_exactly_the_list_after(env):
    # VERIFY round 1 L-1 (AC-16): a state saved before "Build a new list" is compared after Build, after
    # a Decline, and after the apply - then it lists exactly the shown list; reads only.
    from scripts import channel_readback

    class Stateful(FakeYouTube):  # YouTube as it stands after each write
        async def set_playlist_privacy(self, playlist, privacy):
            await super().set_playlist_privacy(playlist, privacy)
            next(p for p in self.playlists if p["id"] == playlist["id"])["privacy"] = privacy

        async def add_video_to_playlist(self, video_id, playlist_id):
            await super().add_video_to_playlist(video_id, playlist_id)
            self.members.setdefault(playlist_id, []).append(video_id)

        async def update_channel_keywords(self, channel_id, keywords):
            await super().update_channel_keywords(channel_id, keywords)
            self.keywords = keywords

    base = mp_youtube()
    yt = Stateful(**{k: getattr(base, k) for k in ("playlists", "members", "uploads", "privacy", "keywords")})
    before = await channel_readback.channel_state(yt)
    ch, ids = await _built(env, yt)
    assert channel_readback.state_changes(before, await channel_readback.channel_state(yt)) == []  # after Build
    [shown] = [p.payload for p in await env.proposals()]
    async with env.factory() as s:
        await cc.decide(s, ids, approve=True)
    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt)
    after = await channel_readback.channel_state(yt)
    changes = channel_readback.state_changes(before, after)
    titles = {pid: p["title"] for pid, p in after["playlists"].items()}
    def created(i):  # review round 5 I-1: the created line names its videos, as the page does
        vids = sorted(a["video_id"] for a in shown["add"] if a["sub_niche"] == i["sub_niche"])
        return f"playlist created: {i['title']!r} (public, {len(vids)} videos" + (f": {', '.join(vids)}" if vids else "") + ")"

    expected = {created(i) for i in shown["create"]}
    expected |= {f"playlist {i['title']!r}: private -> public" for i in shown["make_public"]}
    expected |= {f"playlist {i['title']!r}: public -> private" for i in shown["make_private"]}
    created = {i["sub_niche"] for i in shown["create"]}
    for pid in {a["playlist_id"] for a in shown["add"] if a["sub_niche"] not in created}:
        vids = sorted(a["video_id"] for a in shown["add"] if a["playlist_id"] == pid)
        expected.add(f"playlist {titles[pid]!r}: added {', '.join(vids)}")
    expected.add(f"keywords: {shown['keywords']['old']!r} -> {shown['keywords']['new']!r}")
    assert set(changes) == expected and len(changes) == len(expected)


async def test_the_readback_state_after_a_decline_says_nothing_changed(env):
    from scripts import channel_readback

    yt = mp_youtube()
    before = await channel_readback.channel_state(yt)
    ch, ids = await _built(env, yt)
    async with env.factory() as s:
        await cc.decide(s, ids, approve=False)
    await cc.apply_approved(session_factory=env.session, client_factory=lambda c: yt)
    assert channel_readback.state_changes(before, await channel_readback.channel_state(yt)) == []
