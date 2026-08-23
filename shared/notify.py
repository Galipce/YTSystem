"""Fire-and-forget ops alerting. Same fallback-to-log pattern as the
sibling YTMomoBobo/instagram-autodm projects' own Telegram _notify()
helpers - a failed alert must never break the caller.
"""

import logging

import httpx

from shared.config import settings

logger = logging.getLogger(__name__)


async def notify_telegram(text: str) -> None:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning("notify_telegram: no bot token/chat id configured, alert dropped: %s", text)
        return
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            await client.post(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                json={"chat_id": settings.telegram_chat_id, "text": text},
            )
    except Exception as exc:
        logger.error("notify_telegram: send failed: %s", exc)
