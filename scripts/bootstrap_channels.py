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
# generator.py ACCENT_COLOR, services/uploader/generator.py CATEGORY_ID.
MIND_PATTERNS_TTS_VOICE_ID = "SAz9YHcvj6GT2YYXdXww"
MIND_PATTERNS_ACCENT_COLOR = "#C41E1E"
MIND_PATTERNS_CATEGORY_ID = "27"


async def main() -> None:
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
        mind_patterns.thumbnail_accent_color = MIND_PATTERNS_ACCENT_COLOR

        delta_ledger = (
            await session.execute(select(Channel).where(Channel.slug == "delta_ledger"))
        ).scalar_one_or_none()
        if delta_ledger is None:
            delta_ledger = Channel(slug="delta_ledger")
            session.add(delta_ledger)
        delta_ledger.name = "Delta Ledger"
        delta_ledger.niche = "ai_tech_reality_check"
        delta_ledger.status = "placeholder"
        # youtube_* credential fields stay NULL until the real channel +
        # OAuth client exist - status flips to "active" at that point.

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
