"""Telegram alerting for pipeline-stage job failures.

Why this exists: a video sat in ORIGINALITY_PASSED for three days
(2026-08-24 to 08-27) while asset_gen retried and failed it ten times.
Nothing was broken about the detection - scheduler's self-heal correctly
spotted it and produced 28 alerts - but TELEGRAM_BOT_TOKEN wasn't
configured, so every one of them was dropped to a log nobody reads, and
the failure was only found by someone opening the dashboard and asking
why a video hadn't moved.

Two gaps that left open, both fixed here:
  - self-heal alerts fire only after several *consecutive stale cycles*
    (hours), and only say "stuck", not why. The actual cause here was an
    exhausted ElevenLabs quota, visible in the exception the whole time.
  - nothing alerted on the job failure itself, only on the symptom of
    a video not advancing.

`stage_alert` wraps a stage's arq entrypoint and reports the real
exception the moment it happens, naming the channel, the video, and the
stage - the three things needed to know where to look.
"""

import logging
import uuid
from contextvars import ContextVar
from functools import wraps

from shared.notify import notify_telegram

logger = logging.getLogger(__name__)

# Set by shared/db.py's claim_oldest_video - the single choke point every
# stage goes through to pick up work, so wrapping the entrypoint is enough
# to know which video a failure belongs to without touching each
# generator. A ContextVar (not a module global) because asset_gen and
# others run several jobs concurrently in one container via arq's
# max_jobs; each asyncio task gets its own value.
current_video_id: ContextVar[uuid.UUID | None] = ContextVar("current_video_id", default=None)

# Truncated so a long traceback-ish message can't blow past Telegram's
# 4096-char limit and get the whole alert rejected.
MAX_ERROR_CHARS = 600


async def _describe_video(video_id: uuid.UUID | None) -> str:
    """"<channel> / <title> (<id>)" for the alert, best-effort. Never
    raises: an alert about a failure must not fail on its own lookup."""
    if video_id is None:
        return "no video claimed yet"
    try:
        from shared.db import get_session
        from shared.models import Channel, Video

        async with get_session() as session:
            video = await session.get(Video, video_id)
            if video is None:
                return f"video {video_id}"
            channel = await session.get(Channel, video.channel_id) if video.channel_id else None
            channel_name = channel.name if channel else "unknown channel"
            title = (video.title or "untitled")[:60]
            return f"{channel_name} / {title} ({video_id})"
    except Exception as exc:
        logger.warning("stage_alert: could not describe video %s: %s", video_id, exc)
        return f"video {video_id}"


def stage_alert(stage: str):
    """Wraps an arq job entrypoint so a failure sends one Telegram alert
    naming channel, video and stage, then re-raises unchanged.

    Re-raising matters: arq's own retry/failure accounting and the
    scheduler's self-heal both depend on the job actually failing. This
    only adds visibility, it must not change behavior."""

    def decorator(fn):
        @wraps(fn)
        async def wrapper(ctx, *args, **kwargs):
            current_video_id.set(None)
            try:
                return await fn(ctx, *args, **kwargs)
            except Exception as exc:
                where = await _describe_video(current_video_id.get())
                message = f"{type(exc).__name__}: {exc}"[:MAX_ERROR_CHARS]
                logger.error("stage_alert: %s failed for %s: %s", stage, where, message)
                await notify_telegram(f"⚠️ YTSystem {stage} failed\n{where}\n\n{message}")
                raise

        return wrapper

    return decorator
