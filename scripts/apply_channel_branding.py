"""One-off setup script - run once, after the YouTube channel exists and
YOUTUBE_CLIENT_ID/SECRET/REFRESH_TOKEN in .env are authenticated against
the Google account that owns it.

Applies the banner (assets/branding/banner.png, 2560x1440) and the video
watermark (assets/branding/watermark.png) via the YouTube Data API.

NOT covered here - the profile picture (assets/branding/profile.png)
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
BANNER_PATH = ROOT / "assets" / "branding" / "banner.png"
WATERMARK_PATH = ROOT / "assets" / "branding" / "watermark.png"


async def main() -> None:
    slug = sys.argv[1] if len(sys.argv) > 1 else "mind_patterns"
    async with get_session() as session:
        channel = (await session.execute(select(Channel).where(Channel.slug == slug))).scalar_one()

    client = YouTubeClient(channel)

    channel_id = await client.get_my_channel_id()
    print(f"Channel ID: {channel_id}")

    banner_url = await client.upload_channel_banner(BANNER_PATH.read_bytes())
    await client.apply_channel_banner(channel_id, banner_url)
    print("Banner applied.")

    await client.set_watermark(channel_id, WATERMARK_PATH.read_bytes())
    print("Watermark applied.")

    print(
        "Done. Profile picture must be uploaded manually - "
        "YouTube Studio > Customization > Basic info > Picture."
    )


if __name__ == "__main__":
    asyncio.run(main())
