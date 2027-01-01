"""Channel setup (spec 0007) - creates or updates every channel by its slug;
safe to re-run.

Each channel reads ONLY its own keys from the environment (the server's
.env): <SLUG>_YOUTUBE_CLIENT_ID, _CLIENT_SECRET, _REFRESH_TOKEN, and the
optional _PLAYLIST_ID and _PROXY_URL - e.g. MIND_PATTERNS_YOUTUBE_CLIENT_ID.
Every channel has its own Google Cloud project and OAuth client (quota is
per project, docs/youtube-channel-setup-delta-ledger.md step 9), so two
channels sharing a client id or a refresh token are both refused.
A stored refresh token is never overwritten (spec 0026): the .env one only seeds a
channel that has none; renewal happens on the dashboard's YouTube connections page.

The report says "set" / "missing" per key name and never prints a value.
Each channel with keys is verified with one read-only YouTube call (1 quota
unit); a failed verification leaves it paused. A new channel starts paused;
only `--activate <slug>` un-pauses it, and only after this run verified it.

Run on the server:
  docker compose --profile tools run --rm channel_setup \\
      python -m scripts.bootstrap_channels [--import-published] [--activate mind_patterns]
"""

import argparse
import asyncio
import os
import sys
from collections.abc import Callable, Mapping
from types import SimpleNamespace

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from shared.db import get_session
from shared.models import Channel

REQUIRED_KEYS = ("CLIENT_ID", "CLIENT_SECRET", "REFRESH_TOKEN")
OPTIONAL_KEYS = ("PLAYLIST_ID", "PROXY_URL")
# The `channels` columns' own limits (shared/models.py). A longer value is
# refused by name before anything is written: a database error would print
# every bound value of the failed write, secrets included (review round 1, M-1).
MAX_LENGTH = {"CLIENT_ID": 255, "CLIENT_SECRET": 255, "PLAYLIST_ID": 64, "PROXY_URL": 512}

# Per-channel constants. Mind Patterns' script lengths were measured at
# ~188 words/minute for its 7-9 min target; Delta Ledger's come from its
# own market research (data/strategy_report_2026-08-20.md §4.5/§5.2).
# The script_* length values below are superseded by config/channels/<slug>/format.yaml (spec 0014):
# script_gen no longer reads them for a channel that has the file. Dropped later (backlog B-23).
CHANNELS: dict[str, dict] = {
    "mind_patterns": {
        "name": "Mind Patterns",
        "niche": "psychology_behavior_daily",
        "youtube_category_id": "27",  # Education
        "thumbnail_accent_color": "#C41E1E",
        "script_target_words_min": 1300,
        "script_target_words_max": 1700,
        "script_min_words_hard_floor": 1034,
        "keys_required": True,
        "new_status": "paused",
    },
    "delta_ledger": {
        "name": "Delta Ledger",
        "niche": "ai_tech_reality_check",
        "youtube_category_id": "28",  # Science & Technology
        "thumbnail_accent_color": "#C41E1E",  # same "verdict split" red-accent system, report §3.4
        "script_target_words_min": 1700,
        "script_target_words_max": 2450,
        "script_min_words_hard_floor": 1400,
        "keys_required": False,  # closed until its own channel and OAuth client exist
        "new_status": "placeholder",
    },
    "line_item": {  # spec 0033
        "name": "Line Item",
        "niche": "us_household_documents",
        "youtube_category_id": "27",  # Education
        "thumbnail_accent_color": "#D9480F",
        "script_target_words_min": 1100,
        "script_target_words_max": 1400,
        "script_min_words_hard_floor": 1000,
        "keys_required": False,  # closed until the owner has made its YouTube channel and OAuth client
        "new_status": "placeholder",
    },
}

# Spec 0004: each channel's Kokoro voice, chosen by the owner from the samples
# (scripts/kokoro_samples.py). None = not chosen yet - narration then refuses
# for that channel. No two channels may share a voice (an inauthentic-content
# signal). Written to tts_voice_id when TTS_PROVIDER=kokoro.
KOKORO_VOICES: dict[str, str | None] = {
    "mind_patterns": "af_heart",   # owner, 2026-12-07, from the samples
    "delta_ledger": "am_michael",  # owner, 2026-12-07, from the samples
    "line_item": "af_bella",  # spec 0033, chosen under the owner's delegation; the owner may change it
}


def check_kokoro_voices(voices: dict[str, str | None]) -> None:
    """Refuse a setup that gives two channels the same voice, or a voice
    outside Kokoro's official list (licence, review round 1 L-2)."""
    from shared.kokoro_tts import OFFICIAL_VOICES

    seen: dict[str, str] = {}
    for slug, voice in voices.items():
        if not voice:
            continue
        if voice not in OFFICIAL_VOICES:
            raise ValueError(f"Kokoro voice {voice!r} for {slug!r} is not one of Kokoro's official voices")
        if voice in seen:
            raise ValueError(f"Kokoro voice {voice!r} is set for both {seen[voice]!r} and {slug!r}")
        seen[voice] = slug


def apply_voice(channel, slug: str) -> None:
    """The channel carries its chosen Kokoro voice - whatever TTS_PROVIDER the
    setup container sees: the legacy voice providers are retired (spec 0007,
    review round 1 L-3), so a missing setting must not clear the voice."""
    channel.tts_voice_id = KOKORO_VOICES.get(slug)


def key_name(slug: str, key: str) -> str:
    return f"{slug.upper()}_YOUTUBE_{key}"


def channel_keys(slug: str, env: Mapping[str, str]) -> dict[str, str]:
    """This channel's own keys - never the shared YOUTUBE_* set."""
    return {key: (env.get(key_name(slug, key)) or "").strip() for key in REQUIRED_KEYS + OPTIONAL_KEYS}


def describe_keys(slug: str, keys: dict[str, str]) -> list[str]:
    """Names and set/missing only - a value is never part of the report."""
    return [f"  {key_name(slug, key)}: {'set' if keys[key] else 'missing'}" for key in REQUIRED_KEYS + OPTIONAL_KEYS]


def has_access(keys: dict[str, str]) -> bool:
    return all(keys[key] for key in REQUIRED_KEYS)


def check_keys(all_keys: dict[str, dict[str, str]]) -> dict[str, str]:
    """{slug: reason} for every channel whose keys are refused."""
    refused: dict[str, str] = {}
    for slug, keys in all_keys.items():
        present = [key for key in REQUIRED_KEYS if keys[key]]
        if CHANNELS[slug]["keys_required"] and len(present) < len(REQUIRED_KEYS):
            refused[slug] = "missing " + ", ".join(key_name(slug, k) for k in REQUIRED_KEYS if not keys[k])
        elif 0 < len(present) < len(REQUIRED_KEYS):
            refused[slug] = "incomplete keys: missing " + ", ".join(
                key_name(slug, k) for k in REQUIRED_KEYS if not keys[k]
            )
        too_long = [key_name(slug, k) for k, limit in MAX_LENGTH.items() if len(keys[k]) > limit]
        if too_long and slug not in refused:
            refused[slug] = "too long for its column: " + ", ".join(too_long)
    slugs = list(all_keys)
    for i, a in enumerate(slugs):
        for b in slugs[i + 1:]:
            for key in ("CLIENT_ID", "REFRESH_TOKEN"):
                if all_keys[a][key] and all_keys[a][key] == all_keys[b][key]:
                    reason = f"shares {key.lower().replace('_', ' ')} with another channel - each needs its own OAuth client"
                    refused[a] = refused.get(a) or reason
                    refused[b] = refused.get(b) or reason
    return refused


async def load_channel(session, slug: str) -> Channel | None:
    return (await session.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()


def _failure_kind(exc: Exception) -> str:
    """Why a verification failed - by kind and status code only, never a body."""
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        if "oauth2.googleapis.com" in str(exc.request.url):
            return f"access refused or expired (token exchange answered {code})"
        if code in (401, 403):
            return f"access refused (YouTube answered {code})"
        return f"YouTube answered {code}"
    if isinstance(exc, httpx.HTTPError):
        return f"network error ({type(exc).__name__})"
    return f"{type(exc).__name__}"


async def verify(channel, client_factory: Callable) -> dict | None:
    """One read-only call; {id, title, handle} or None, with the reason printed."""
    client = client_factory(channel)
    try:
        await client.forget_access_token()
        identity = await client.get_my_channel_identity()
    except Exception as exc:
        print(f"{channel.slug}: verification failed - {_failure_kind(exc)}; stays paused")
        return None
    if not identity:
        print(f"{channel.slug}: verification failed - the access reaches no YouTube channel; stays paused")
        return None
    print(f"{channel.slug}: verified - {identity.get('title')} ({identity.get('handle')})")
    return identity


def _apply_settings(channel, slug: str) -> None:
    spec = CHANNELS[slug]
    channel.name = spec["name"]
    channel.niche = spec["niche"]
    channel.youtube_category_id = spec["youtube_category_id"]
    channel.thumbnail_accent_color = spec["thumbnail_accent_color"]
    channel.script_target_words_min = spec["script_target_words_min"]
    channel.script_target_words_max = spec["script_target_words_max"]
    channel.script_min_words_hard_floor = spec["script_min_words_hard_floor"]
    channel.tts_voice_id = None  # nothing from a retired voice provider survives a re-run
    apply_voice(channel, slug)


def _apply_keys(channel, keys: dict[str, str], slug: str) -> list[str]:
    """Writes the .env keys - except a stored refresh token, which is never overwritten: one
    renewed from the dashboard (spec 0026) would otherwise be replaced by the stale .env value.
    Returns report lines naming keys only, never a value (R-7)."""
    notes: list[str] = []
    stored_token = channel.youtube_refresh_token
    client_changed = bool(channel.youtube_client_id and keys["CLIENT_ID"]
                          and channel.youtube_client_id != keys["CLIENT_ID"])
    channel.youtube_client_id = keys["CLIENT_ID"] or None
    channel.youtube_client_secret = keys["CLIENT_SECRET"] or None
    if stored_token:
        if keys["REFRESH_TOKEN"] and keys["REFRESH_TOKEN"] != stored_token:
            notes.append(f"{key_name(slug, 'REFRESH_TOKEN')}: stored token kept; .env value ignored")
        if client_changed:
            notes.append(f"{key_name(slug, 'CLIENT_ID')}: changed - the stored refresh token belongs to the "
                         "previous client; renew it from the dashboard (YouTube connections)")
    else:
        channel.youtube_refresh_token = keys["REFRESH_TOKEN"] or None
    channel.youtube_playlist_id_all_episodes = keys["PLAYLIST_ID"] or None
    channel.youtube_proxy_url = keys["PROXY_URL"] or None
    return notes


def _default_client(channel):
    from shared.youtube_client import YouTubeClient

    return YouTubeClient(channel)


async def run(
    argv: list[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
    session_factory: Callable = get_session,
    client_factory: Callable = _default_client,
    listing: Callable | None = None,
) -> int:
    parser = argparse.ArgumentParser(description="Create or update the channels (spec 0007).")
    parser.add_argument("--activate", action="append", default=[], choices=sorted(CHANNELS),
                        help="un-pause this channel - only after this run verified it")
    parser.add_argument("--import-published", action="store_true",
                        help="import each verified channel's published videos from its public page")
    args = parser.parse_args(argv)
    env = os.environ if env is None else env

    check_kokoro_voices(KOKORO_VOICES)  # before anything is written
    all_keys = {slug: channel_keys(slug, env) for slug in CHANNELS}
    for slug, keys in all_keys.items():
        print(f"{slug} keys:")
        print("\n".join(describe_keys(slug, keys)))
    refused = check_keys(all_keys)

    try:
        return await _setup(args, all_keys, refused, session_factory, client_factory, listing)
    except SQLAlchemyError as exc:
        # Never the exception text: SQLAlchemy appends every bound value of the
        # failed write - client secret and refresh token included (review round 1, M-1).
        print(f"database error ({type(exc).__name__}) - nothing more written; values are not shown")
        return 1


async def _setup(args, all_keys, refused, session_factory, client_factory, listing) -> int:
    rc = 0
    verified: dict[str, tuple] = {}
    async with session_factory() as session:
        before: dict[str, str] = {}
        for slug in CHANNELS:
            if slug in refused:
                print(f"{slug}: refused - {refused[slug]}; nothing written for it")
                rc = 1
                continue
            channel = await load_channel(session, slug)
            if channel is None:
                channel = Channel(slug=slug, status=CHANNELS[slug]["new_status"])
                session.add(channel)
            before[slug] = channel.status
            _apply_settings(channel, slug)
            keys = all_keys[slug]
            for note in _apply_keys(channel, keys, slug):
                print(f"{slug}: {note}")
            if not has_access(keys):
                channel.status = "placeholder"
                print(f"{slug}: placeholder - no YouTube access yet")
                continue
            await session.flush()
            identity = await verify(channel, client_factory)
            if identity is None:
                if channel.status != "placeholder":  # a placeholder that cannot verify stays closed
                    channel.status = "paused"
                rc = 1
                continue
            channel.youtube_channel_id = identity.get("id")
            channel.youtube_handle = identity.get("handle")
            if channel.status == "placeholder":
                channel.status = "paused"
            verified[slug] = (channel, identity)

        # Two channels reaching the same YouTube channel (the wrong brand account
        # picked at consent): neither may produce - one's videos would upload to
        # the other (review round 1, M-2). Refused channels' stored ids count too.
        reached: dict[str, list[str]] = {}
        for slug in CHANNELS:
            if slug in verified:
                channel_id = verified[slug][1].get("id")
            elif slug in refused:
                row = await load_channel(session, slug)
                channel_id = row.youtube_channel_id if row is not None else None
            else:
                channel_id = None
            if channel_id:
                reached.setdefault(channel_id, []).append(slug)
        for slugs in reached.values():
            if len(slugs) < 2:
                continue
            for slug in slugs:
                if slug in verified:
                    channel = verified.pop(slug)[0]
                    channel.status = "placeholder" if before.get(slug) == "placeholder" else "paused"
                    print(f"{slug}: refused - reaches the same YouTube channel as {', '.join(s for s in slugs if s != slug)}; "
                          f"status {channel.status}")
            rc = 1

        for slug in verified:
            print(f"{slug}: status {verified[slug][0].status}")
        for slug in args.activate:
            if slug in verified:
                verified[slug][0].status = "active"
                print(f"{slug}: activated")
            else:
                print(f"{slug}: activate refused - not verified in this run")
                rc = 1
        # Setup and activation are kept before the import starts: a slow or
        # interrupted import never rolls them back (review round 1, I-1).
        targets = [(slug, channel.id, identity.get("handle"), identity.get("id"))
                   for slug, (channel, identity) in verified.items()]
        await session.commit()

    if args.import_published:
        from scripts import import_published

        for slug, channel_id, handle, youtube_channel_id in targets:
            if not handle:
                print(f"{slug}: import skipped - YouTube gave no handle for its public page")
                continue
            url = f"https://www.youtube.com/{handle}"
            try:
                rows = import_published.listed_rows(url, **({"listing": listing} if listing else {}))
            except Exception as exc:
                # Spec 0018, requirement 5: the channel stops, rows already kept stay as they are.
                print(f"{slug}: import stopped - the channel's listing could not be read: "
                      f"{type(exc).__name__}: {str(exc)[:200]}; no row changed")
                rc = 1
                continue
            dates = import_published.DateSource(youtube_channel_id)
            async with session_factory() as session:
                report = await import_published.import_channel(session, channel_id, rows, dates)
                await session.commit()
            if dates.feed_error:
                print(f"{slug}: date feed unavailable - {dates.feed_error}")
            print(f"{slug}: {report.listed} published videos found, {report.added} new imported, "
                  f"{len(report.undated_ids)} without a date; {report.kinds_filled} kinds filled, "
                  f"{report.dates_filled} dates filled")
            for video_id in report.undated_ids:
                print(f"  {video_id}: no publish date")
            await _map_new_imports(slug, channel_id, session_factory)
            await _map_new_actors(slug, channel_id, session_factory, report.added)
    return rc


async def _map_new_actors(slug: str, channel_id, session_factory, added: int, classify=None) -> None:
    """Spec 0017, requirement 3: a channel with actor rules gives every newly imported
    long-form video its main actor - no Claude request when nothing new came in, at most one
    otherwise (the rest waits for the next run, or `python -m scripts.map_actors <slug>`).
    A failure never undoes the import."""
    from scripts import map_actors
    from shared.actors import load_actor_rules
    from shared.notify import notify_telegram

    rules = load_actor_rules(slug)
    if rules is None or not added:
        return
    rerun = f"python -m scripts.map_actors {slug}"
    try:
        async with session_factory() as session:
            report = await map_actors.map_channel(
                session, SimpleNamespace(id=channel_id), rules, classify or map_actors.claude_classify, max_requests=1,
            )
            await session.commit()
    except Exception as exc:
        print(f"{slug}: main-actor mapping failed - {type(exc).__name__}: {exc}; run: {rerun}")
        await notify_telegram(f"⚠️ YTSystem {slug}: main-actor mapping after the import failed "
                              f"({type(exc).__name__}) - new videos count as no single actor until `{rerun}`")
        return
    print(f"{slug}: main actors mapped ({report.requests} Claude request), {report.unmapped_left} left unmapped")
    if report.unmapped_left:
        await notify_telegram(f"⚠️ YTSystem {slug}: {report.unmapped_left} published videos have no main actor after "
                              f"the import - they count as no single actor until `{rerun}`")


async def _map_new_imports(slug: str, channel_id, session_factory, classify=None) -> None:
    """Spec 0013: every video imported later is mapped to the channel's concept list - one
    Claude request at most per import run (more than one batch waits for the next run, or
    for `python -m scripts.map_concepts <slug>`). A failure never undoes the import."""
    from scripts import map_concepts
    from shared.concepts import load_concepts
    from shared.notify import notify_telegram

    concepts = load_concepts(slug)
    if concepts is None:
        return
    rerun = f"python -m scripts.map_concepts {slug}"
    try:
        overrides = map_concepts.load_overrides(slug, concepts)
        async with session_factory() as session:
            report = await map_concepts.map_channel(
                session, SimpleNamespace(id=channel_id), concepts, overrides,
                classify or map_concepts.claude_classify, max_requests=1,
            )
            await session.commit()
    except Exception as exc:
        print(f"{slug}: concept mapping failed - {type(exc).__name__}: {exc}; run: {rerun}")
        # Review round 1, L-5: an unmapped video's concept counts as unused - say so once.
        await notify_telegram(f"⚠️ YTSystem {slug}: concept mapping after the import failed "
                              f"({type(exc).__name__}) - new videos count as unused concepts until `{rerun}`")
        return
    print(f"{slug}: concepts mapped ({report.requests} Claude request), {report.unmapped_left} left unmapped, "
          f"{report.unused} unused concepts")
    if report.unmapped_left:
        await notify_telegram(f"⚠️ YTSystem {slug}: {report.unmapped_left} published videos left unmapped after the "
                              f"import - their concepts count as unused until `{rerun}`")


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(argv))


if __name__ == "__main__":
    sys.exit(main())
