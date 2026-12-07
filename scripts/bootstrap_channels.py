"""Channel setup (spec 0007) - creates or updates every channel by its slug;
safe to re-run.

Each channel reads ONLY its own keys from the environment (the server's
.env): <SLUG>_YOUTUBE_CLIENT_ID, _CLIENT_SECRET, _REFRESH_TOKEN, and the
optional _PLAYLIST_ID and _PROXY_URL - e.g. MIND_PATTERNS_YOUTUBE_CLIENT_ID.
Every channel has its own Google Cloud project and OAuth client (quota is
per project, docs/youtube-channel-setup-delta-ledger.md step 9), so two
channels sharing a client id or a refresh token are both refused.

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

import httpx
from sqlalchemy import select

from shared.config import settings
from shared.db import get_session
from shared.models import Channel

REQUIRED_KEYS = ("CLIENT_ID", "CLIENT_SECRET", "REFRESH_TOKEN")
OPTIONAL_KEYS = ("PLAYLIST_ID", "PROXY_URL")

# Per-channel constants. Mind Patterns' script lengths were measured at
# ~188 words/minute for its 7-9 min target; Delta Ledger's come from its
# own market research (data/strategy_report_2026-08-20.md §4.5/§5.2).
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
}

# Spec 0004: each channel's Kokoro voice, chosen by the owner from the samples
# (scripts/kokoro_samples.py). None = not chosen yet - narration then refuses
# for that channel. No two channels may share a voice (an inauthentic-content
# signal). Written to tts_voice_id when TTS_PROVIDER=kokoro.
KOKORO_VOICES: dict[str, str | None] = {
    "mind_patterns": "af_heart",   # owner, 2026-12-07, from the samples
    "delta_ledger": "am_michael",  # owner, 2026-12-07, from the samples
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
    """On the Kokoro path the channel carries its chosen Kokoro voice."""
    if settings.tts_provider == "kokoro":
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


def _apply_keys(channel, keys: dict[str, str]) -> None:
    channel.youtube_client_id = keys["CLIENT_ID"] or None
    channel.youtube_client_secret = keys["CLIENT_SECRET"] or None
    channel.youtube_refresh_token = keys["REFRESH_TOKEN"] or None
    channel.youtube_playlist_id_all_episodes = keys["PLAYLIST_ID"] or None
    channel.youtube_proxy_url = keys["PROXY_URL"] or None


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

    rc = 0
    verified: dict[str, tuple] = {}
    async with session_factory() as session:
        for slug in CHANNELS:
            if slug in refused:
                print(f"{slug}: refused - {refused[slug]}; nothing written for it")
                rc = 1
                continue
            channel = await load_channel(session, slug)
            if channel is None:
                channel = Channel(slug=slug, status=CHANNELS[slug]["new_status"])
                session.add(channel)
            _apply_settings(channel, slug)
            keys = all_keys[slug]
            _apply_keys(channel, keys)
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
            print(f"{slug}: status {channel.status}")

        for slug in args.activate:
            if slug in verified:
                verified[slug][0].status = "active"
                print(f"{slug}: activated")
            else:
                print(f"{slug}: activate refused - not verified in this run")
                rc = 1

        if args.import_published:
            from scripts import import_published

            for slug, (channel, identity) in verified.items():
                handle = identity.get("handle")
                if not handle:
                    print(f"{slug}: import skipped - YouTube gave no handle for its public page")
                    continue
                url = f"https://www.youtube.com/{handle}"
                try:
                    rows = import_published.list_published(url, **({"listing": listing} if listing else {}))
                except Exception as exc:
                    print(f"{slug}: import failed - {type(exc).__name__}; nothing imported")
                    rc = 1
                    continue
                added = await import_published.import_rows(session, channel, rows)
                undated = sum(1 for r in rows if r[2] is None)
                print(f"{slug}: {len(rows)} published videos found, {added} new imported, {undated} without a date")

        await session.commit()
    return rc


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(argv))


if __name__ == "__main__":
    sys.exit(main())
