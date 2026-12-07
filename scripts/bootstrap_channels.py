"""One-off setup script - run once, after alembic migration 0022 lands and
before 0023 (which makes videos.channel_id NOT NULL). Idempotent - safe to
rerun (upsert by slug, backfill is a no-op once every video has a
channel_id).

Creates the "mind_patterns" channel row from today's real, live credentials
(read from shared.config.settings, never hardcoded - same pattern
alembic/env.py already uses for database_url) and a placeholder
"ai_reality_check" row (status="placeholder", credentials NULL until the
new YouTube channel + Google Cloud OAuth client exist). Then backfills
every existing video's channel_id to "mind_patterns".

Run: python -m scripts.bootstrap_channels
"""

import asyncio

from sqlalchemy import select, update

from shared.config import settings
from shared.db import get_session
from shared.models import Channel, Video

# Today's real hardcoded per-channel constants, being moved into the DB -
# see services/asset_gen/generator.py VOICE_ID, services/thumbnail_gen/
# generator.py ACCENT_COLOR, services/uploader/generator.py CATEGORY_ID,
# services/script_gen/generator.py's former TARGET_WORDS_MIN/MAX and
# MIN_WORDS_HARD_FLOOR (measured from Mind Patterns' own TTS voice at
# ~188 words/minute for its 7-9min target).
MIND_PATTERNS_TTS_VOICE_ID = "SAz9YHcvj6GT2YYXdXww"
MIND_PATTERNS_ACCENT_COLOR = "#C41E1E"
MIND_PATTERNS_CATEGORY_ID = "27"
MIND_PATTERNS_WORDS_MIN = 1300
MIND_PATTERNS_WORDS_MAX = 1700
MIND_PATTERNS_WORDS_FLOOR = 1034

# Delta Ledger's targets come from its own market research
# (data/strategy_report_2026-08-20.md §4.5/§5.2: 9-13min fits a new
# specialist channel), not copied from Mind Patterns - estimated at the
# same ~188 wpm pending this channel's own TTS voice choice (tts_voice_id
# stays NULL here, see config/channels/delta_ledger/models.yaml).
DELTA_LEDGER_ACCENT_COLOR = "#C41E1E"  # same "verdict split" red-accent system, report §3.4
DELTA_LEDGER_CATEGORY_ID = "28"  # "Science & Technology"
DELTA_LEDGER_WORDS_MIN = 1700
DELTA_LEDGER_WORDS_MAX = 2450
DELTA_LEDGER_WORDS_FLOOR = 1400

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


async def main() -> None:
    check_kokoro_voices(KOKORO_VOICES)  # before anything is written
    async with get_session() as session:
        mind_patterns = (
            await session.execute(select(Channel).where(Channel.slug == "mind_patterns"))
        ).scalar_one_or_none()
        if mind_patterns is None:
            mind_patterns = Channel(slug="mind_patterns")
            session.add(mind_patterns)
        mind_patterns.name = "Mind Patterns"
        mind_patterns.niche = "psychology_behavior_daily"
        mind_patterns.status = "active"
        mind_patterns.youtube_client_id = settings.youtube_client_id
        mind_patterns.youtube_client_secret = settings.youtube_client_secret
        mind_patterns.youtube_refresh_token = settings.youtube_refresh_token
        mind_patterns.youtube_proxy_url = settings.youtube_proxy_url
        mind_patterns.youtube_daily_quota_units = settings.youtube_daily_quota_units
        mind_patterns.youtube_playlist_id_all_episodes = settings.youtube_playlist_id_all_episodes
        mind_patterns.youtube_category_id = MIND_PATTERNS_CATEGORY_ID
        mind_patterns.tts_voice_id = MIND_PATTERNS_TTS_VOICE_ID
        apply_voice(mind_patterns, "mind_patterns")
        mind_patterns.thumbnail_accent_color = MIND_PATTERNS_ACCENT_COLOR
        mind_patterns.script_target_words_min = MIND_PATTERNS_WORDS_MIN
        mind_patterns.script_target_words_max = MIND_PATTERNS_WORDS_MAX
        mind_patterns.script_min_words_hard_floor = MIND_PATTERNS_WORDS_FLOOR

        delta_ledger = (
            await session.execute(select(Channel).where(Channel.slug == "delta_ledger"))
        ).scalar_one_or_none()
        if delta_ledger is None:
            delta_ledger = Channel(slug="delta_ledger")
            session.add(delta_ledger)
        delta_ledger.name = "Delta Ledger"
        delta_ledger.niche = "ai_tech_reality_check"
        delta_ledger.status = "placeholder"
        delta_ledger.youtube_category_id = DELTA_LEDGER_CATEGORY_ID
        delta_ledger.thumbnail_accent_color = DELTA_LEDGER_ACCENT_COLOR
        delta_ledger.script_target_words_min = DELTA_LEDGER_WORDS_MIN
        delta_ledger.script_target_words_max = DELTA_LEDGER_WORDS_MAX
        delta_ledger.script_min_words_hard_floor = DELTA_LEDGER_WORDS_FLOOR
        apply_voice(delta_ledger, "delta_ledger")
        # youtube_client_id/secret/refresh_token/playlist_id and
        # tts_voice_id stay NULL until the real channel + OAuth client +
        # voice choice exist - status flips to "active" at that point.

        await session.flush()  # need mind_patterns.id before the backfill UPDATE

        await session.execute(
            update(Video).where(Video.channel_id.is_(None)).values(channel_id=mind_patterns.id)
        )
        await session.commit()

        total = (await session.execute(select(Video.id).where(Video.channel_id == mind_patterns.id))).all()
        print(f"mind_patterns: {mind_patterns.id} ({len(total)} videos backfilled)")
        print(f"delta_ledger: {delta_ledger.id} (placeholder, no videos yet)")


if __name__ == "__main__":
    asyncio.run(main())
