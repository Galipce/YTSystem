"""Daily request allowance and usage-limit pause for the subscription text
path (spec 0003, ADR 0023).

Counts every attempt handed to the Claude Code CLI per UTC day, across all
services, so the pipeline stays well inside "ordinary, individual usage" of
the owner's subscription. Same concurrency pattern as shared/llm_spend.py:
every write is one single-row statement, and an alert is "claimed" by setting
its column where it is still NULL - only the worker whose UPDATE returns the
row sends it, and it puts the column back to NULL when Telegram does not take
the message, so the next request tries again.
"""

import logging
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone

from sqlalchemy import insert, or_, select, update
from sqlalchemy.exc import IntegrityError

from shared.config import settings
from shared.models import LlmPause, LlmUsageDay

logger = logging.getLogger(__name__)

PAUSE_ROW = 1


class AllowanceExhausted(RuntimeError):
    """Today's CLAUDE_DAILY_REQUEST_CAP is used up."""


class SubscriptionPaused(RuntimeError):
    """The subscription's usage limit was hit; text waits for its reset."""


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    # SQLite hands back naive datetimes; Postgres keeps the zone.
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _default_session_factory():
    from shared.db import get_session

    return get_session()


async def _default_notify(text: str) -> bool:
    from shared.notify import notify_telegram

    return await notify_telegram(text)


def _when(value: datetime) -> str:
    return _aware(value).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


class Allowance:
    def __init__(
        self,
        session_factory: Callable | None = None,
        notify: Callable[[str], Awaitable[bool]] | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self._session_factory = session_factory or _default_session_factory
        self._notify = notify or _default_notify
        self._now = now or _utc_now

    def _day(self) -> str:
        return self._now().astimezone(timezone.utc).strftime("%Y-%m-%d")

    @staticmethod
    def _cap() -> int:
        # Read on every call: raising the setting takes effect at once.
        return int(settings.claude_daily_request_cap)

    async def used(self) -> int:
        async with self._session_factory() as session:
            value = await session.scalar(select(LlmUsageDay.requests).where(LlmUsageDay.day == self._day()))
        return int(value or 0)

    async def paused_until(self) -> datetime | None:
        async with self._session_factory() as session:
            row = (await session.execute(select(LlmPause.until, LlmPause.reason).where(LlmPause.id == PAUSE_ROW))).first()
        if row is None or _aware(row[0]) <= self._now():
            return None
        return _aware(row[0])

    async def ensure_open(self) -> None:
        """Refuse before the CLI starts: during a usage-limit pause, or once
        today's allowance is used up."""
        until = await self.paused_until()
        if until is not None:
            # A pause alert Telegram did not take is tried again by every
            # refused request until it is delivered (review round 1, L-1).
            await self._pause_alert()
            raise SubscriptionPaused(
                f"Claude subscription usage limit reached: text generation is paused until {_when(until)}"
            )
        day, cap = self._day(), self._cap()
        used = await self.used()
        if used >= cap:
            await self._alert_once("cap", day, used, cap)
            raise AllowanceExhausted(
                f"Claude daily allowance of {cap} requests reached for {day} (used {used}); text "
                "generation is refused until the next UTC day or a higher CLAUDE_DAILY_REQUEST_CAP"
            )

    async def count(self) -> int:
        """Count one attempt handed to the CLI; returns today's new total and
        sends any alert this crossing earned."""
        day, cap = self._day(), self._cap()
        used = await self._add(day)
        if used * 5 >= cap * 4:
            await self._alert_once("80", day, used, cap)
        if used >= cap:
            await self._alert_once("cap", day, used, cap)
        return used

    async def pause(self, until: datetime, reason: str) -> None:
        """Hold every text request until `until`; one alert per pause."""
        reason = reason.strip()[:300] or "usage limit"
        values = {"until": until, "reason": reason, "alert_sent_at": None}
        async with self._session_factory() as session:
            row = (await session.execute(
                update(LlmPause).where(LlmPause.id == PAUSE_ROW).values(values).returning(LlmPause.id)
            )).first()
            if row is None:
                try:
                    await session.execute(insert(LlmPause).values(id=PAUSE_ROW, **values))
                except IntegrityError:  # another worker wrote it first
                    await session.rollback()
                    await session.execute(update(LlmPause).where(LlmPause.id == PAUSE_ROW).values(values))
            await session.commit()

        await self._pause_alert()

    async def _pause_alert(self) -> None:
        """One alert per pause, naming its reset time; claimed like the others."""
        claim = (
            update(LlmPause)
            .where(LlmPause.id == PAUSE_ROW, LlmPause.alert_sent_at.is_(None), LlmPause.until > self._now())
            .values(alert_sent_at=self._now())
            .returning(LlmPause.until, LlmPause.reason)
        )
        release = update(LlmPause).where(LlmPause.id == PAUSE_ROW).values(alert_sent_at=None)

        def text(row) -> str:
            return (
                f"YTSystem: Claude subscription usage limit reached ({row[1]}). Text generation is "
                f"paused until {_when(row[0])}."
            )

        await self._claimed_send(claim, release, text, "pause")

    async def _add(self, day: str) -> int:
        stmt = (
            update(LlmUsageDay)
            .where(LlmUsageDay.day == day)
            .values(requests=LlmUsageDay.requests + 1)
            .returning(LlmUsageDay.requests)
        )
        async with self._session_factory() as session:
            row = (await session.execute(stmt)).first()
            if row is None:
                try:
                    await session.execute(insert(LlmUsageDay).values(day=day, requests=1))
                    await session.commit()
                    return 1
                except IntegrityError:  # another worker opened the day first
                    await session.rollback()
                    row = (await session.execute(stmt)).first()
            await session.commit()
        return int(row[0])

    async def _alert_once(self, kind: str, day: str, used: int, cap: int) -> None:
        if kind == "80":
            column, fired_at = LlmUsageDay.alert_80_sent_at, LlmUsageDay.alert_80_cap
            reached = LlmUsageDay.requests * 5 >= cap * 4
        else:
            column, fired_at = LlmUsageDay.alert_cap_sent_at, LlmUsageDay.alert_cap_cap
            reached = LlmUsageDay.requests >= cap
        # Not sent yet today, or sent under a lower allowance that the owner
        # has since raised (review round 1, M-2 - AC-6).
        armed = or_(column.is_(None), fired_at.is_(None), fired_at < cap)
        claim = (
            update(LlmUsageDay)
            .where(LlmUsageDay.day == day, armed, reached)
            .values({column: self._now(), fired_at: cap})
            .returning(LlmUsageDay.day)
        )
        release = update(LlmUsageDay).where(LlmUsageDay.day == day).values({column: None, fired_at: None})
        if kind == "80":
            text = (
                f"YTSystem: Claude subscription text used {used} of {cap} requests for {day} - 80% of "
                "the daily allowance."
            )
        else:
            text = (
                f"YTSystem: Claude daily allowance used up - {used} of {cap} requests for {day}. Text "
                "generation is paused until the next UTC day or a higher CLAUDE_DAILY_REQUEST_CAP."
            )
        await self._claimed_send(claim, release, text, kind)

    async def _claimed_send(self, claim, release, text, kind: str) -> None:
        async with self._session_factory() as session:
            row = (await session.execute(claim)).first()
            await session.commit()
        if row is None:
            return
        if callable(text):  # the message needs what the claim returned
            text = text(row)
        delivered = False
        try:
            delivered = await self._notify(text)
        except Exception as exc:  # an alert must never break generation
            logger.error("llm_allowance: %s alert failed: %s", kind, exc)
        finally:
            # Also on cancellation: an alert counts as sent only once delivered.
            if not delivered:
                async with self._session_factory() as session:
                    await session.execute(release)
                    await session.commit()
