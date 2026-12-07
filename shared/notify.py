"""Fire-and-forget ops alerting. Same fallback-to-log pattern as the
sibling YTMomoBobo/instagram-autodm projects' own Telegram _notify()
helpers - a failed alert must never break the caller.

Returns whether Telegram accepted the message (2xx). Most callers ignore
it; the spend ledger (shared/llm_spend.py) uses it so an undelivered
alert is tried again instead of being marked as sent.
"""

import logging

import httpx

from shared.config import settings

logger = logging.getLogger(__name__)


async def notify_telegram(text: str) -> bool:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning("notify_telegram: no bot token/chat id configured, alert dropped: %s", text)
        return False
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.post(
                f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
                json={"chat_id": settings.telegram_chat_id, "text": text},
            )
    except Exception as exc:
        logger.error("notify_telegram: send failed: %s", exc)
        return False
    if not response.is_success:
        logger.error("notify_telegram: Telegram answered %s: %s", response.status_code, response.text[:200])
        return False
    return True
