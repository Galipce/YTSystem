"""A vision provider that answers slowly is as unusable as one that errors.

On 2026-09-02 every provider was degraded rather than down: the configured
11b returned prose instead of JSON, the 90b 502'd, both OpenRouter entries
402'd on an empty balance, and direct NVIDIA answered but took 45-170s a
call. Enough calls succeeded - slowly - to keep resetting the failure
streak, so the breaker never opened. Scenes fell to ~12 minutes each,
which is 6-9 hours for one video against a 3h job_timeout, and nothing
shipped at all.

The breaker now counts slow successes too. Its existing behaviour is
unchanged otherwise: once open, remaining stock is accepted unverified,
because rejecting it all pushes ai_visual_ratio to ~1.0 and fails
quality_gate - "fail closed" ships nothing.
"""

import pytest

from services.asset_gen import generator
from services.asset_gen.generator import (
    VISION_BREAKER_THRESHOLD,
    VISION_SLOW_SECONDS,
    _safe_check_relevance,
    _vision_breaker_open,
    _vision_failures,
)


@pytest.fixture(autouse=True)
def _reset(monkeypatch):
    _vision_failures.set(0)
    monkeypatch.setattr("shared.config.settings.asset_gen_skip_relevance", False)

    async def no_telegram(*args, **kwargs):
        return None

    monkeypatch.setattr(generator, "notify_telegram", no_telegram)


def _timed(monkeypatch, seconds):
    """Makes each check appear to take `seconds`, without sleeping."""
    clock = {"t": 0.0}

    async def check(llm, frame_bytes, narration, slug):
        clock["t"] += seconds
        return True, "matches"

    monkeypatch.setattr(generator.time, "monotonic", lambda: clock["t"])
    monkeypatch.setattr(generator, "_check_relevance", check)


@pytest.mark.asyncio
async def test_slow_successes_open_the_breaker(monkeypatch):
    """The exact gap that stalled the pipeline: answers arrived, so the
    old streak-reset kept the breaker shut forever."""
    _timed(monkeypatch, VISION_SLOW_SECONDS + 21)

    for _ in range(VISION_BREAKER_THRESHOLD):
        assert _vision_breaker_open() is False
        await _safe_check_relevance(None, b"x", "n", "delta_ledger")

    assert _vision_breaker_open() is True


@pytest.mark.asyncio
async def test_a_slow_answer_is_still_honoured(monkeypatch):
    """It was already paid for - discarding the verdict would waste the
    very latency being complained about."""
    _timed(monkeypatch, VISION_SLOW_SECONDS + 5)

    passes, _ = await _safe_check_relevance(None, b"x", "n", "delta_ledger")

    assert passes is True


@pytest.mark.asyncio
async def test_fast_answers_never_open_it(monkeypatch):
    _timed(monkeypatch, 1.0)

    for _ in range(VISION_BREAKER_THRESHOLD * 3):
        await _safe_check_relevance(None, b"x", "n", "delta_ledger")

    assert _vision_breaker_open() is False


@pytest.mark.asyncio
async def test_one_fast_success_clears_the_streak(monkeypatch):
    """A provider that recovers must be picked straight back up, not
    stay penalised for the rest of the run."""
    _timed(monkeypatch, VISION_SLOW_SECONDS + 30)
    for _ in range(VISION_BREAKER_THRESHOLD - 1):
        await _safe_check_relevance(None, b"x", "n", "delta_ledger")

    _timed(monkeypatch, 0.5)
    await _safe_check_relevance(None, b"x", "n", "delta_ledger")

    assert _vision_failures.get() == 0
    assert _vision_breaker_open() is False


@pytest.mark.asyncio
async def test_hard_failures_still_open_it(monkeypatch):
    """The original behaviour must survive the change."""
    async def boom(llm, frame_bytes, narration, slug):
        raise RuntimeError("502 from every model in the chain")

    monkeypatch.setattr(generator, "_check_relevance", boom)
    monkeypatch.setattr("asyncio.sleep", _noop)

    for _ in range(VISION_BREAKER_THRESHOLD):
        passes, _ = await _safe_check_relevance(None, b"x", "n", "delta_ledger")
        assert passes is False

    assert _vision_breaker_open() is True


@pytest.mark.asyncio
async def test_an_open_breaker_stops_calling_vision_at_all(monkeypatch):
    _vision_failures.set(VISION_BREAKER_THRESHOLD)

    async def explode(*args, **kwargs):
        raise AssertionError("vision must not be called once the breaker is open")

    monkeypatch.setattr(generator, "_check_relevance", explode)

    passes, reason = await _safe_check_relevance(None, b"x", "n", "delta_ledger")

    assert passes is False
    assert "skipped" in reason


async def _noop(_seconds):
    return None
