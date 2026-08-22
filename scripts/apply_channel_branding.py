"""One-off setup script - run once per channel, after that channel's
YouTube channel exists and the `channels` table row has real, working
OAuth credentials (see scripts/bootstrap_channels.py).

Applies the banner (assets/branding/<slug>/banner.png, 2560x1440) and
the video watermark (assets/branding/<slug>/watermark.png) via the
YouTube Data API.

NOT covered here - the profile picture (assets/branding/<slug>/profile.png)
isn't settable via the YouTube Data API at all; it's tied to the
Google/Brand Account identity and must be uploaded manually via YouTube
Studio (Customization > Basic info > Picture) or the Google Account
avatar settings.

Run: python -m scripts.apply_channel_branding <channel-slug>
"""

import asyncio
import sys
from pathlib import Path

from sqlalchemy import select

from shared.db import get_session
from shared.models import Channel
from shared.youtube_client import YouTubeClient

ROOT = Path(__file__).resolve().parents[1]


def _banner_path(slug: str) -> Path:
    return ROOT / "assets" / "branding" / slug / "banner.png"


def _watermark_path(slug: str) -> Path:
    return ROOT / "assets" / "branding" / slug / "watermark.png"


async def main() -> None:
    slug = sys.argv[1] if len(sys.argv) > 1 else "mind_patterns"
    async with get_session() as session:
        channel = (await session.execute(select(Channel).where(Channel.slug == slug))).scalar_one()

    client = YouTubeClient(channel)

    channel_id = await client.get_my_channel_id()
    print(f"Channel ID: {channel_id}")

    banner_url = await client.upload_channel_banner(_banner_path(slug).read_bytes())
    await client.apply_channel_banner(channel_id, banner_url)
    print("Banner applied.")

    await client.set_watermark(channel_id, _watermark_path(slug).read_bytes())
    print("Watermark applied.")

    print(
        "Done. Profile picture must be uploaded manually - "
        "YouTube Studio > Customization > Basic info > Picture."
    )


if __name__ == "__main__":
    asyncio.run(main())
