"""One hanging model must not own a single-slot stage.

quality_gate runs one job at a time and the edit-coherence check retries
three times. Measured live 2026-09-08: the routed 90b sat for exactly 30
minutes before its own timeout fired (18:06:52 -> 18:36:54), so three
attempts is 90 minutes spent reaching no verdict at all - on top of the
35-51 minute VidPulse analysis already paid for, with every video behind
it in ASSEMBLED waiting.

The check fails open, so a cap costs the verdict, never the video. That
property is also the trap these tests exist to avoid: a broken
implementation degrades to the *same* result a working timeout produces,
so asserting on the result alone proves nothing. The first version of
this file did exactly that and passed while the code raised NameError on
every attempt, because `asyncio` was never imported. It shipped that
way. The tests below watch the mechanism instead.
"""

import asyncio
import inspect
import time

import pytest

from services.quality_gate import generator
from services.quality_gate.generator import (
    COHERENCE_CHECK_TIMEOUT_SECONDS,
    _check_edit_coherence,
)
from shared.llm_client import VISION_FALLBACK_MODELS

JPEG = b"\xff\xd8\xff" + b"x" * 64


def _prepare(tmp_path, monkeypatch, client):
    frames = tmp_path / "coherence_frames"
    frames.mkdir()
    (frames / "frame_0.jpg").write_bytes(JPEG)
    monkeypatch.setattr(generator, "_contact_sheet", lambda paths: JPEG)
    monkeypatch.setattr(generator, "LLMClient", lambda: client)
    return {"scenes": [{"narration": "a line of narration"}]}


def test_the_module_can_actually_reach_asyncio():
    """The bug that shipped: `asyncio.wait_for` was added to a module
    that never imported asyncio, and every attempt raised NameError."""
    assert "asyncio" in vars(generator), "generator must import asyncio"


def test_the_call_is_wrapped_in_a_wall_clock_cap():
    source = inspect.getsource(_check_edit_coherence)

    assert "asyncio.wait_for" in source
    assert "timeout=COHERENCE_CHECK_TIMEOUT_SECONDS" in source


def test_the_cap_is_shorter_than_the_hang_it_exists_for():
    """30 minutes was the observed hang; three of those is 90."""
    assert COHERENCE_CHECK_TIMEOUT_SECONDS <= 300, "must cut a 30-minute hang short"
    assert COHERENCE_CHECK_TIMEOUT_SECONDS >= 60, "one contact-sheet call needs real room"


def test_three_attempts_stay_within_a_bounded_budget():
    """The number that matters to the queue behind this stage."""
    assert 3 * COHERENCE_CHECK_TIMEOUT_SECONDS <= 900, "worst case stays under 15 minutes"


def test_the_model_that_only_burns_the_clock_is_not_in_the_chain():
    assert not any("90b-vision" in m for m in VISION_FALLBACK_MODELS)


@pytest.mark.asyncio
async def test_a_hanging_model_is_cut_off_by_the_timeout_itself(tmp_path, monkeypatch):
    """Watches for the cancellation, not just the degraded result - a
    NameError produces that same result without any timeout firing."""
    cancelled = []

    class _Hanging:
        async def generate_json_vision(self, **kwargs):
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                cancelled.append(True)
                raise

    manifest = _prepare(tmp_path, monkeypatch, _Hanging())
    monkeypatch.setattr(generator, "COHERENCE_CHECK_TIMEOUT_SECONDS", 0.05)

    started = time.monotonic()
    passed, reason = await _check_edit_coherence("vid", tmp_path, manifest, "delta_ledger")
    elapsed = time.monotonic() - started

    assert len(cancelled) == 3, "each attempt must be cancelled by the cap"
    assert elapsed < 5, f"three capped attempts took {elapsed:.1f}s - the cap is not firing"
    assert passed is True, "fails open - the other gates still apply"
    assert "unavailable" in reason


@pytest.mark.asyncio
async def test_a_healthy_model_answers_without_tripping_the_cap(tmp_path, monkeypatch):
    """The half that catches a broken wrapper: a model that responds
    normally must yield its real verdict, not the degraded one."""

    class _Healthy:
        async def generate_json_vision(self, **kwargs):
            return {"passes": False, "reason": "frame 1 is a bicycle wheel"}

    manifest = _prepare(tmp_path, monkeypatch, _Healthy())

    passed, reason = await _check_edit_coherence("vid", tmp_path, manifest, "delta_ledger")

    assert passed is False, "the model's real verdict must survive the wrapper"
    assert reason == "frame 1 is a bicycle wheel"
