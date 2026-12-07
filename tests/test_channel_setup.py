"""Spec 0007: channel setup on the home server - per-channel keys, never a
value in the report, one read-only verification, activation only after it."""

import contextlib
import logging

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

    assert sorted(store.channels) == ["delta_ledger", "mind_patterns"]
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
    assert store.channels == {} and youtube.calls == []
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
