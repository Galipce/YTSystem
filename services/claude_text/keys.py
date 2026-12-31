"""Which subscription key a request may use (spec 0031).

Two keys can be set. A key the CLI's sign-in refuses is left out for one hour and the other one is
used; the owner gets one Telegram message per refusal. Kept in memory only: a restart tries every
key again. A key's value never leaves this module except as the CLI's token.
"""

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from shared.config import settings

logger = logging.getLogger(__name__)

REST = timedelta(hours=1)
FIRST = "CLAUDE_CODE_OAUTH_TOKEN"
SECOND = "CLAUDE_CODE_OAUTH_TOKEN_2"


@dataclass(frozen=True)
class Key:
    name: str
    token: str


@dataclass
class _Refusal:
    reason: str
    at: datetime
    told: bool = False  # the owner's message is sent, or being sent


class Keys:
    def __init__(self, notify: Callable[[str], Awaitable[bool]], now: Callable[[], datetime]):
        self._notify = notify
        self._now = now
        self._refusals: dict[str, _Refusal] = {}  # by token: a changed key starts clean

    def all(self) -> list[Key]:
        found: list[Key] = []
        for name, value in ((FIRST, settings.claude_code_oauth_token), (SECOND, settings.claude_code_oauth_token_2)):
            token = value.strip()
            if token and all(token != key.token for key in found):
                found.append(Key(name, token))
        return found

    def usable(self) -> list[Key]:
        """In the order to try them. A single key is never left out: there is nothing to use instead."""
        keys = self.all()
        if len(keys) < 2:
            return keys
        return [key for key in keys if not self._resting(key)]

    def _resting(self, key: Key) -> bool:
        refusal = self._refusals.get(key.token)
        return refusal is not None and self._now() - refusal.at < REST

    def refused(self, key: Key, reason: str) -> None:
        before = self._refusals.get(key.token)
        self._refusals[key.token] = _Refusal(reason, self._now(), told=before.told if before else False)

    def accepted(self, key: Key) -> None:
        self._refusals.pop(key.token, None)

    def refusals(self) -> str:
        """Every set key's variable name and why it was refused."""
        return "; ".join(
            f"{key.name}: {self._refusals[key.token].reason}" for key in self.all() if key.token in self._refusals
        )

    async def tell(self) -> None:
        """Send the messages not sent yet. Claimed before the send, given back when Telegram did
        not take it, so requests that overlap send one."""
        for key in self.all():
            refusal = self._refusals.get(key.token)
            if refusal is None or refusal.told:
                continue
            refusal.told = True
            delivered = False
            try:
                delivered = await self._notify(self._message(key, refusal))
            except Exception as exc:  # a message must never break generation
                logger.error("claude_text: the message about %s failed: %s", key.name, exc)
            finally:  # also on cancellation
                if not delivered:
                    self._give_back(key)

    def _give_back(self, key: Key) -> None:
        # The record may have been replaced while the message was on its way.
        current = self._refusals.get(key.token)
        if current is not None:
            current.told = False

    def _message(self, key: Key, refusal: _Refusal) -> str:
        others = [other for other in self.all() if other.token != key.token]
        working = [other for other in others if other.token not in self._refusals]
        if working:
            then = f"{working[0].name} is used from now on."
        elif others:
            then = f"{others[0].name} is refused too: text generation stands still."
        else:
            then = "No other key is set: text generation stands still."
        return (
            f"YTSystem: Claude refused the key in {key.name} ({refusal.reason}). {then} "
            "Renew a key with `claude setup-token`."
        )
