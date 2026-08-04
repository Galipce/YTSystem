"""Uploads one APPROVED video to YouTube: real resumable upload via the
Data API, custom thumbnail, and the metadata metadata_gen already
produced (first title variant, description + real chapter timestamps
formatted into YouTube's auto-chapter text convention, tags, and the
AI-disclosure flag). Privacy defaults to "unlisted" - per explicit user
direction, nothing this pipeline uploads goes public automatically; a
human decides when/if to flip a video to public in YouTube Studio.
"""

import logging
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import select

from shared.db import get_session
from shared.models import StateTransition, Video, VideoState
from shared.youtube_client import YouTubeClient

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = ROOT / "data" / "media"

# "Education" - fits a research-grounded psychology-explainer channel
# better than Entertainment/People & Blogs.
CATEGORY_ID = "27"
PRIVACY_STATUS = "unlisted"


def _format_chapters(chapters: list[dict]) -> str:
    """YouTube auto-detects chapters from description text when it finds
    3+ ascending timestamps starting at 0:00, one per line - there's no
    separate chapters field on videos.insert."""
    lines = []
    for chapter in chapters:
        total_seconds = int(chapter["start_s"])
        hours, remainder = divmod(total_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        timestamp = f"{hours}:{minutes:02d}:{seconds:02d}" if hours else f"{minutes}:{seconds:02d}"
        lines.append(f"{timestamp} {chapter['label']}")
    return "\n".join(lines)


def _build_metadata(video: Video) -> dict:
    title = video.metadata_titles[0]["text"]
    description = video.metadata_description
    if video.metadata_chapters:
        description = f"{description}\n\n{_format_chapters(video.metadata_chapters)}"

    return {
        "snippet": {
            "title": title,
            "description": description,
            "tags": video.metadata_tags,
            "categoryId": CATEGORY_ID,
            # Required for the later update_video_localizations() call to
            # succeed - found for real: YouTube rejects adding
            # `localizations` with a 400 ("defaultLanguageNotSet") unless
            # the video's own default-language snippet is explicitly
            # declared. All scripts are English (config/psychology_sources.yaml).
            "defaultLanguage": "en",
        },
        "status": {
            "privacyStatus": PRIVACY_STATUS,
            "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": bool(video.contains_synthetic_media),
        },
    }


async def run_uploader() -> str | None:
    async with get_session() as session:
        result = await session.execute(
            select(Video).where(Video.state == VideoState.APPROVED).order_by(Video.created_at.asc()).limit(1)
        )
        video = result.scalar_one_or_none()
        if video is None:
            return None

        video_bytes = (MEDIA_ROOT / video.video_path).read_bytes()
        thumbnail_bytes = (MEDIA_ROOT / video.thumbnail_path).read_bytes()
        metadata = _build_metadata(video)

        client = YouTubeClient()
        youtube_video_id = await client.upload_video(video_bytes, metadata)

        # Commit the real, now-irreversible upload before attempting
        # anything else - a later failure (e.g. the thumbnail call) must
        # never leave the DB claiming this video is unuploaded when it's
        # actually live on YouTube (found for real: a fresh channel gets a
        # 403 on thumbnails.set until it completes YouTube's phone
        # verification - not something this code can fix or retry around).
        video.youtube_video_id = youtube_video_id
        video.uploaded_at = datetime.now(timezone.utc)
        video.state = VideoState.UPLOADED
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.APPROVED,
                to_state=VideoState.UPLOADED,
                reason=f"uploader: youtube_video_id={youtube_video_id}, privacyStatus={PRIVACY_STATUS}",
            )
        )
        await session.commit()

        try:
            await client.set_video_thumbnail(youtube_video_id, thumbnail_bytes)
        except Exception as exc:
            logger.warning(
                "uploader: set_video_thumbnail failed for %s (video stays UPLOADED, YouTube will use an "
                "auto-generated thumbnail until this is retried/fixed manually): %s",
                youtube_video_id,
                exc,
            )

        if video.localizations:
            try:
                await client.update_video_localizations(youtube_video_id, video.localizations)
            except Exception as exc:
                logger.warning(
                    "uploader: update_video_localizations failed for %s (video stays UPLOADED with "
                    "English-only metadata, not fatal): %s",
                    youtube_video_id,
                    exc,
                )

        return youtube_video_id
