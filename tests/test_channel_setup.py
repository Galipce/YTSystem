"""Spec 0007: channel setup on the home server - per-channel keys, never a
value in the report, one read-only verification, activation only after it."""

import contextlib
import logging
import uuid
from types import SimpleNamespace

import httpx
import pytest

from scripts import bootstrap_channels as setup
from shared.config import settings

MP_KEYS = {
    "MIND_PATTERNS_YOUTUBE_CLIENT_ID": "mp-client-id-FAKE-1111",
    "MIND_PATTERNS_YOUTUBE_CLIENT_SECRET": "mp-secret-FAKE-2222",
    "MIND_PATTERNS_YOUTUBE_REFRESH_TOKEN": "mp-refresh-FAKE-3333",
}
DL_KEYS = {
    "DELTA_LEDGER_YOUTUBE_CLIENT_ID": "dl-client-id-FAKE-4444",
    "DELTA_LEDGER_YOUTUBE_CLIENT_SECRET": "dl-secret-FAKE-5555",
    "DELTA_LEDGER_YOUTUBE_REFRESH_TOKEN": "dl-refresh-FAKE-6666",
}
# The retired shared set must never be read by setup.
SHARED = {"YOUTUBE_CLIENT_ID": "shared-FAKE-7777", "YOUTUBE_REFRESH_TOKEN": "shared-FAKE-8888"}


class Store:
    """An empty database, as on the home server after the VPS was lost."""

    def __init__(self):
        self.channels = {}
        self.commits = 0

    def factory(self):
        store = self

        class Session:
            def add(self, row):
                if row.id is None:  # what the database's flush would assign
                    row.id = uuid.uuid4()
                store.channels[row.slug] = row

            async def flush(self):
                return None

            async def commit(self):
                store.commits += 1

        @contextlib.asynccontextmanager
        async def session():
            yield Session()

        return session


class FakeYouTube:
    def __init__(self, answers=None):
        self.answers = answers or {}
        self.calls = []
        self.forgotten = []

    def __call__(self, channel):
        youtube = self

        class Client:
            async def forget_access_token(self):
                youtube.forgotten.append(channel.slug)

            async def get_my_channel_identity(self):
                youtube.calls.append(channel.slug)
                answer = youtube.answers.get(channel.slug, {"id": f"UC-{channel.slug}", "title": channel.name,
                                                            "handle": f"@{channel.slug}"})
                if isinstance(answer, Exception):
                    raise answer
                return answer

        return Client()


@pytest.fixture
def store(monkeypatch):
    s = Store()

    async def load_channel(session, slug):
        return s.channels.get(slug)

    monkeypatch.setattr(setup, "load_channel", load_channel)
    monkeypatch.setattr(settings, "tts_provider", "kokoro")
    return s


async def _run(store, env, youtube, argv=()):
    return await setup.run(list(argv), env=env, session_factory=store.factory(), client_factory=youtube)


async def test_setup_twice_on_an_empty_store(store):
    # AC-1
    youtube = FakeYouTube()
    for _ in range(2):
        assert await _run(store, {**MP_KEYS, **SHARED}, youtube) == 0

    assert sorted(store.channels) == ["delta_ledger", "line_item", "mind_patterns"]
    mp, dl = store.channels["mind_patterns"], store.channels["delta_ledger"]
    assert (mp.name, mp.niche, mp.youtube_category_id) == ("Mind Patterns", "psychology_behavior_daily", "27")
    assert (mp.script_target_words_min, mp.script_target_words_max, mp.script_min_words_hard_floor) == (1300, 1700, 1034)
    assert mp.thumbnail_accent_color == "#C41E1E"
    assert mp.tts_voice_id == "af_heart"  # Kokoro, never the retired ElevenLabs id
    assert mp.status == "paused"
    assert mp.youtube_client_id == MP_KEYS["MIND_PATTERNS_YOUTUBE_CLIENT_ID"]
    assert (mp.youtube_channel_id, mp.youtube_handle) == ("UC-mind_patterns", "@mind_patterns")

    assert (dl.name, dl.niche, dl.youtube_category_id) == ("Delta Ledger", "ai_tech_reality_check", "28")
    assert dl.status == "placeholder"
    assert dl.youtube_client_id is None and dl.youtube_refresh_token is None
    assert dl.tts_voice_id == "am_michael"


async def test_a_rerun_clears_a_retired_voice(store):
    youtube = FakeYouTube()
    await _run(store, MP_KEYS, youtube)
    store.channels["mind_patterns"].tts_voice_id = "SAz9YHcvj6GT2YYXdXww"
    await _run(store, MP_KEYS, youtube)
    assert store.channels["mind_patterns"].tts_voice_id == "af_heart"


async def test_missing_keys_refuse_mind_patterns(store, capsys):
    # AC-2
    for missing in MP_KEYS:
        env = {k: v for k, v in MP_KEYS.items() if k != missing} | SHARED
        assert await _run(store, env, FakeYouTube()) == 1
        assert "mind_patterns" not in store.channels
        assert f"mind_patterns: refused - missing {missing}" in capsys.readouterr().out


@pytest.mark.parametrize("shared_key", ["CLIENT_ID", "REFRESH_TOKEN"])
async def test_shared_keys_refuse_both(store, capsys, shared_key):
    # AC-2: quota is per Google Cloud project; each channel has its own client.
    env = {**MP_KEYS, **DL_KEYS}
    env[f"DELTA_LEDGER_YOUTUBE_{shared_key}"] = env[f"MIND_PATTERNS_YOUTUBE_{shared_key}"]
    youtube = FakeYouTube()
    assert await _run(store, env, youtube) == 1
    assert set(store.channels) <= {"line_item"} and youtube.calls == []  # a channel without keys is not part of the clash
    out = capsys.readouterr().out
    assert "mind_patterns: refused - shares" in out and "delta_ledger: refused - shares" in out


async def test_report_never_prints_a_value(store, capsys, caplog):
    # AC-3: known fake values, searched for in everything setup prints or logs.
    caplog.set_level(logging.DEBUG)
    env = {**MP_KEYS, **DL_KEYS, **SHARED, "MIND_PATTERNS_YOUTUBE_PROXY_URL": "socks5://proxy-FAKE-9999"}
    youtube = FakeYouTube({"delta_ledger": httpx.HTTPStatusError(
        "bad", request=httpx.Request("POST", "https://oauth2.googleapis.com/token"),
        response=httpx.Response(400, text="invalid_grant dl-refresh-FAKE-6666"))})
    await _run(store, env, youtube, ["--activate", "delta_ledger"])
    env["DELTA_LEDGER_YOUTUBE_CLIENT_ID"] = env["MIND_PATTERNS_YOUTUBE_CLIENT_ID"]
    await _run(store, env, youtube)

    seen = capsys.readouterr().out + caplog.text
    for value in [*MP_KEYS.values(), *DL_KEYS.values(), *SHARED.values(), "socks5://proxy-FAKE-9999"]:
        assert value not in seen
    assert "MIND_PATTERNS_YOUTUBE_CLIENT_SECRET: set" in seen
    assert "MIND_PATTERNS_YOUTUBE_PLAYLIST_ID: missing" in seen


async def test_verify_reports_title_and_handle_with_one_call(store, capsys):
    # AC-4
    youtube = FakeYouTube({"mind_patterns": {"id": "UC8X", "title": "Mind Patterns", "handle": "@mindpatternspsych"}})
    assert await _run(store, MP_KEYS, youtube) == 0
    assert youtube.calls == ["mind_patterns"]  # Delta Ledger has no keys: never called
    assert youtube.forgotten == ["mind_patterns"]  # new keys are proven, not a cached token
    assert "mind_patterns: verified - Mind Patterns (@mindpatternspsych)" in capsys.readouterr().out


@pytest.mark.parametrize("failure, says", [
    (httpx.HTTPStatusError("x", request=httpx.Request("POST", "https://oauth2.googleapis.com/token"),
                           response=httpx.Response(400)), "access refused or expired"),
    (httpx.HTTPStatusError("x", request=httpx.Request("GET", "https://www.googleapis.com/youtube/v3/channels"),
                           response=httpx.Response(403)), "access refused (YouTube answered 403)"),
    (httpx.ConnectError("down"), "network error"),
    (None, "reaches no YouTube channel"),
])
async def test_refused_access_stays_paused(store, capsys, failure, says):
    # AC-4: even a channel that was active is paused when its access fails.
    await _run(store, MP_KEYS, FakeYouTube(), ["--activate", "mind_patterns"])
    assert store.channels["mind_patterns"].status == "active"

    assert await _run(store, MP_KEYS, FakeYouTube({"mind_patterns": failure})) == 1
    assert store.channels["mind_patterns"].status == "paused"
    assert says in capsys.readouterr().out


async def test_activate_needs_a_verified_run(store, capsys):
    # Spec requirement 3 / AC-4
    down = FakeYouTube({"mind_patterns": httpx.ConnectError("down")})
    assert await _run(store, MP_KEYS, down, ["--activate", "mind_patterns"]) == 1
    assert store.channels["mind_patterns"].status == "paused"
    assert "mind_patterns: activate refused - not verified in this run" in capsys.readouterr().out

    assert await _run(store, MP_KEYS, FakeYouTube(), ["--activate", "mind_patterns"]) == 0
    assert store.channels["mind_patterns"].status == "active"

    # a re-run without --activate keeps an active, verified channel active
    assert await _run(store, MP_KEYS, FakeYouTube()) == 0
    assert store.channels["mind_patterns"].status == "active"


async def test_delta_ledger_leaves_placeholder_only_with_its_own_verified_keys(store):
    # Spec requirement 2
    await _run(store, MP_KEYS, FakeYouTube())
    assert store.channels["delta_ledger"].status == "placeholder"

    await _run(store, {**MP_KEYS, **DL_KEYS}, FakeYouTube({"delta_ledger": httpx.ConnectError("down")}))
    assert store.channels["delta_ledger"].status == "placeholder"

    await _run(store, {**MP_KEYS, **DL_KEYS}, FakeYouTube())
    assert store.channels["delta_ledger"].status == "paused"
    assert store.channels["delta_ledger"].youtube_client_id == DL_KEYS["DELTA_LEDGER_YOUTUBE_CLIENT_ID"]


async def test_incomplete_delta_ledger_keys_are_refused(store, capsys):
    env = {**MP_KEYS, "DELTA_LEDGER_YOUTUBE_CLIENT_ID": "dl-only-FAKE"}
    assert await _run(store, env, FakeYouTube()) == 1
    assert "delta_ledger" not in store.channels
    assert "delta_ledger: refused - incomplete keys" in capsys.readouterr().out


def test_the_shared_youtube_set_is_never_read():
    keys = setup.channel_keys("mind_patterns", SHARED)
    assert all(v == "" for v in keys.values())


# --- Review round 1 (fix-1) -------------------------------------------------

async def test_a_too_long_key_is_refused_by_name(store, capsys):
    # M-1: refused before anything reaches the database.
    env = {**MP_KEYS, "MIND_PATTERNS_YOUTUBE_CLIENT_SECRET": "x" * 256}
    assert await _run(store, env, FakeYouTube()) == 1
    assert "mind_patterns" not in store.channels
    out = capsys.readouterr().out
    assert "mind_patterns: refused - too long for its column: MIND_PATTERNS_YOUTUBE_CLIENT_SECRET" in out
    assert "x" * 256 not in out


async def test_a_database_error_never_prints_a_value(store, capsys):
    # M-1: SQLAlchemy's own error text carries every bound value of the write.
    from sqlalchemy.exc import DataError

    error = DataError("UPDATE channels SET ...", params=dict(MP_KEYS), orig=Exception("value too long"))
    assert MP_KEYS["MIND_PATTERNS_YOUTUBE_CLIENT_SECRET"] in str(error)  # the danger is real

    async def flush():
        raise error

    factory = store.factory()

    @contextlib.asynccontextmanager
    async def failing():
        async with factory() as session:
            session.flush = flush
            yield session

    rc = await setup.run([], env=MP_KEYS, session_factory=failing, client_factory=FakeYouTube())
    out = capsys.readouterr().out
    assert rc == 1
    assert "database error (DataError)" in out
    for value in MP_KEYS.values():
        assert value not in out


async def test_two_channels_reaching_one_youtube_channel_are_both_stopped(store, capsys):
    # M-2: the wrong brand account picked at Delta Ledger's consent.
    same = {"id": "UC8X", "title": "Mind Patterns", "handle": "@mindpatternspsych"}
    youtube = FakeYouTube({"mind_patterns": same, "delta_ledger": same})
    rc = await _run(store, {**MP_KEYS, **DL_KEYS}, youtube,
                    ["--activate", "mind_patterns", "--activate", "delta_ledger"])
    assert rc == 1
    assert store.channels["mind_patterns"].status == "paused"
    assert store.channels["delta_ledger"].status == "placeholder"
    out = capsys.readouterr().out
    assert "delta_ledger: refused - reaches the same YouTube channel as mind_patterns" in out
    assert "mind_patterns: activate refused" in out and "delta_ledger: activate refused" in out


async def test_a_stored_channel_id_of_a_refused_channel_still_counts(store, capsys):
    # M-2: Mind Patterns refused this run, but its row already points at UC8X.
    same = {"id": "UC8X", "title": "Mind Patterns", "handle": "@mindpatternspsych"}
    await _run(store, MP_KEYS, FakeYouTube({"mind_patterns": same}), ["--activate", "mind_patterns"])
    env = {**DL_KEYS}  # Mind Patterns' keys gone: refused, row untouched
    rc = await _run(store, env, FakeYouTube({"delta_ledger": same}), ["--activate", "delta_ledger"])
    assert rc == 1
    assert store.channels["delta_ledger"].status == "placeholder"
    assert "delta_ledger: activate refused" in capsys.readouterr().out


async def test_the_voice_does_not_depend_on_tts_provider(store, monkeypatch):
    # L-3: a setup container without TTS_PROVIDER=kokoro must not clear the voice.
    monkeypatch.setattr(settings, "tts_provider", "legacy")
    await _run(store, MP_KEYS, FakeYouTube())
    assert store.channels["mind_patterns"].tts_voice_id == "af_heart"
    assert store.channels["delta_ledger"].tts_voice_id == "am_michael"


async def test_setup_is_kept_before_the_import_starts(store):
    # I-1: an interrupted import never rolls back setup and activation.
    seen = []

    def listing(url):
        seen.append(store.commits)
        raise KeyboardInterrupt

    youtube = FakeYouTube()
    with pytest.raises(KeyboardInterrupt):
        await setup.run(["--activate", "mind_patterns", "--import-published"], env=MP_KEYS,
                        session_factory=store.factory(), client_factory=youtube, listing=listing)
    assert seen == [1]
    assert store.channels["mind_patterns"].status == "active"


class _FakeRedis:
    def __init__(self):
        self.data = {"yt_access_token:old": b"stale"}
        self.deleted = []

    async def get(self, key):
        return self.data.get(key)

    async def set(self, key, value, ex=None):
        self.data[key] = value

    async def delete(self, key):
        self.deleted.append(key)
        self.data.pop(key, None)

    async def incrby(self, key, units):
        self.data[key] = int(self.data.get(key) or 0) + units
        return self.data[key]

    async def expire(self, key, seconds):
        return True


async def test_the_real_verification_call(monkeypatch):
    # L-4: the YouTubeClient path itself - one channels.list part=snippet,
    # mine=true, 1 quota unit through shared/quota.py, customUrl -> handle.
    from shared import youtube_client
    from shared.models import Channel

    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "at-FAKE", "expires_in": 3600})
        return httpx.Response(200, json={"items": [{"id": "UC8X", "snippet": {
            "title": "Mind Patterns", "customUrl": "@mindpatternspsych"}}]})

    real_client = httpx.AsyncClient
    monkeypatch.setattr(youtube_client.httpx, "AsyncClient",
                        lambda **kw: real_client(transport=httpx.MockTransport(handler), timeout=kw.get("timeout")))
    channel = Channel(id=uuid.uuid4(), slug="mind_patterns", name="Mind Patterns", niche="x",
                      youtube_client_id="cid", youtube_client_secret="cs", youtube_refresh_token="rt",
                      youtube_daily_quota_units=10000)
    redis = _FakeRedis()
    redis.data[f"yt_access_token:{channel.id}"] = b"stale-from-old-keys"
    client = youtube_client.YouTubeClient(channel, redis=redis)

    identity = await setup.verify(channel, lambda ch: client)

    assert identity == {"id": "UC8X", "title": "Mind Patterns", "handle": "@mindpatternspsych"}
    assert f"yt_access_token:{channel.id}" in redis.deleted  # the stale token was not used
    api = [r for r in requests if r.url.host == "www.googleapis.com"]
    assert len(api) == 1
    assert api[0].url.path.endswith("/channels")
    assert dict(api[0].url.params) == {"part": "snippet", "mine": "true"}
    assert api[0].headers["Authorization"] == "Bearer at-FAKE"
    quota = [v for k, v in redis.data.items() if k.startswith(f"yt_quota:{channel.id}:")]
    assert quota == [youtube_client.COST_CHANNELS_LIST] == [1]


async def test_an_access_reaching_no_channel_is_not_verified(monkeypatch, capsys):
    channel = SimpleNamespace(slug="mind_patterns", name="Mind Patterns")

    class Client:
        async def forget_access_token(self):
            return None

        async def get_my_channel_identity(self):
            return None

    assert await setup.verify(channel, lambda ch: Client()) is None
    assert "reaches no YouTube channel" in capsys.readouterr().out


async def test_an_active_channel_is_paused_when_a_new_twin_reaches_it(store, capsys):
    # Review round 2, L-1: Mind Patterns producing; Delta Ledger consented to
    # the wrong brand account and verifies against the same YouTube channel.
    same = {"id": "UC8X", "title": "Mind Patterns", "handle": "@mindpatternspsych"}
    await _run(store, MP_KEYS, FakeYouTube({"mind_patterns": same}), ["--activate", "mind_patterns"])
    assert store.channels["mind_patterns"].status == "active"

    rc = await _run(store, {**MP_KEYS, **DL_KEYS}, FakeYouTube({"mind_patterns": same, "delta_ledger": same}))
    assert rc == 1
    assert store.channels["mind_patterns"].status == "paused"
    assert store.channels["delta_ledger"].status == "placeholder"
    assert "mind_patterns: refused - reaches the same YouTube channel as delta_ledger" in capsys.readouterr().out


# --- Spec 0026: a stored refresh token is never overwritten (R-7, AC-8) ---------------------------

async def test_a_stored_refresh_token_is_kept(store, capsys):
    # AC-8: renewed on the dashboard, then setup re-runs with the stale .env value.
    youtube = FakeYouTube()
    await _run(store, MP_KEYS, youtube)
    store.channels["mind_patterns"].youtube_refresh_token = "mp-renewed-on-dashboard-FAKE"
    capsys.readouterr()

    assert await _run(store, MP_KEYS, youtube) == 0

    assert store.channels["mind_patterns"].youtube_refresh_token == "mp-renewed-on-dashboard-FAKE"
    out = capsys.readouterr().out
    assert "mind_patterns: MIND_PATTERNS_YOUTUBE_REFRESH_TOKEN: stored token kept; .env value ignored" in out
    assert "mp-renewed-on-dashboard-FAKE" not in out and MP_KEYS["MIND_PATTERNS_YOUTUBE_REFRESH_TOKEN"] not in out


async def test_the_same_token_in_env_says_nothing(store, capsys):
    youtube = FakeYouTube()
    await _run(store, MP_KEYS, youtube)
    capsys.readouterr()
    await _run(store, MP_KEYS, youtube)
    assert "stored token kept" not in capsys.readouterr().out


async def test_a_changed_client_warns_and_keeps_token(store, capsys):
    # AC-8: a new OAuth client in .env - the stored token stays, the report says it needs renewing.
    youtube = FakeYouTube()
    await _run(store, MP_KEYS, youtube)
    capsys.readouterr()
    env = {**MP_KEYS, "MIND_PATTERNS_YOUTUBE_CLIENT_ID": "mp-client-id-NEW-FAKE",
           "MIND_PATTERNS_YOUTUBE_REFRESH_TOKEN": "mp-refresh-NEW-FAKE"}

    await _run(store, env, youtube)

    mp = store.channels["mind_patterns"]
    assert mp.youtube_refresh_token == MP_KEYS["MIND_PATTERNS_YOUTUBE_REFRESH_TOKEN"]
    assert mp.youtube_client_id == "mp-client-id-NEW-FAKE"  # every other key keeps today's behavior
    out = capsys.readouterr().out
    assert "MIND_PATTERNS_YOUTUBE_REFRESH_TOKEN: stored token kept; .env value ignored" in out
    assert ("MIND_PATTERNS_YOUTUBE_CLIENT_ID: changed - the stored refresh token belongs to the previous "
            "client; renew it from the dashboard") in out
    for value in ("mp-client-id-NEW-FAKE", "mp-refresh-NEW-FAKE", *MP_KEYS.values()):
        assert value not in out


async def test_a_channel_without_a_stored_token_gets_the_env_one(store):
    # AC-8: a new channel is still seeded from .env, as today.
    youtube = FakeYouTube()
    await _run(store, {**MP_KEYS, **DL_KEYS}, youtube)
    assert store.channels["delta_ledger"].youtube_refresh_token == DL_KEYS["DELTA_LEDGER_YOUTUBE_REFRESH_TOKEN"]
