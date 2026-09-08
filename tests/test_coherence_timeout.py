"""One hanging model must not own a single-slot stage.

quality_gate runs one job at a time and the edit-coherence check retries
three times. Measured live 2026-09-08: the routed 90b sat for exactly 30
minutes before its own timeout fired (18:06:52 -> 18:36:54), so three
attempts is 90 minutes spent reaching no verdict at all - on top of the
35-51 minute VidPulse analysis already paid for, with every video behind
it in ASSEMBLED waiting.

The check already fails open, so a cap costs the verdict, never the
video.
"""

import asyncio
import inspect

import pytest

from services.quality_gate import generator
from services.quality_gate.generator import (
    COHERENCE_CHECK_TIMEOUT_SECONDS,
    _check_edit_coherence,
)
from shared.llm_client import VISION_FALLBACK_MODELS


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
    assert 3 * COHERENCE_CHECK_TIMEOUT_SECONDS <= 900, "worst case must stay under 15 minutes"


def test_the_model_that_only_burns_the_clock_is_not_in_the_chain():
    assert not any("90b-vision" in m for m in VISION_FALLBACK_MODELS)


@pytest.mark.asyncio
async def test_a_hanging_model_is_cut_off_and_the_check_fails_open(tmp_path, monkeypatch):
    """The whole point: a provider that hangs degrades this one gate, it
    does not halt the channel."""
    frames = tmp_path / "coherence_frames"
    frames.mkdir()
    (frames / "frame_0.jpg").write_bytes(b"\xff\xd8\xff" + b"x" * 64)

    monkeypatch.setattr(generator, "_contact_sheet", lambda paths: b"\xff\xd8\xffsheet")
    monkeypatch.setattr(generator, "COHERENCE_CHECK_TIMEOUT_SECONDS", 0.05)

    class _Hanging:
        async def generate_json_vision(self, **kwargs):
            await asyncio.sleep(30)

    monkeypatch.setattr(generator, "LLMClient", lambda: _Hanging())

    passed, reason = await asyncio.wait_for(
        _check_edit_coherence("vid", tmp_path, {"scenes": [{"narration": "a line"}]}, "delta_ledger"),
        timeout=5,
    )

    assert passed is True, "fails open - other gates still apply"
    assert "unavailable" in reason
