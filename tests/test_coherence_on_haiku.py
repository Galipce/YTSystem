"""Spec 0005 — quality_gate's edit-coherence check on Haiku through the
subscription (AC-1, AC-2, AC-7) and the stock-relevance check staying off.

The real claude_text app runs in-process (ASGI transport); the CLI under it
is a fake that answers in stream-json, as the CLI does when it gets images.
"""

import base64
import json
from datetime import datetime, timezone

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.asset_gen import generator as asset_gen
from services.claude_text import runner
from services.claude_text.main import create_app
from services.quality_gate import generator as quality_gate
from shared import llm_client as llm_module
from shared.config import settings
from shared.llm_allowance import Allowance
from shared.llm_client import LLMClient
from shared.models import LlmPause, LlmUsageDay

JPEG = b"\xff\xd8\xff" + b"x" * 64


def stream(structured=None, result="", is_error=False, returncode=0):
    lines = [{"type": "system", "subtype": "init"}]
    final = {"type": "result", "subtype": "success", "is_error": is_error, "result": result}
    if structured is not None:
        final["structured_output"] = structured
    lines.append(final)
    return runner.ProcessResult(returncode, "\n".join(json.dumps(x) for x in lines), "")


class FakeStarter:
    def __init__(self, outcomes=()):
        self.outcomes = list(outcomes)
        self.calls = []

    async def __call__(self, argv, stdin, env, cwd, timeout):
        self.calls.append({"argv": argv, "stdin": stdin})
        return self.outcomes.pop(0) if self.outcomes else stream({"passes": True, "reason": "fits"})


class Telegram:
    async def __call__(self, text):
        return True


@pytest.fixture
async def allowance(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "claude_daily_request_cap", 100)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'vision.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmUsageDay.__table__.create)
        await conn.run_sync(LlmPause.__table__.create)
    yield Allowance(
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        notify=Telegram(),
        now=lambda: datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
    )
    await engine.dispose()


@pytest.fixture
def haiku(monkeypatch, tmp_path):
    """VISION_PROVIDER=claude_code, switched on, benchmark passed; NVIDIA and proxy keys present."""
    monkeypatch.setattr(settings, "vision_provider", "claude_code")
    monkeypatch.setattr(settings, "coherence_check_enabled", True)
    monkeypatch.setattr(settings, "claude_text_model", "claude-haiku-5-5")
    monkeypatch.setattr(settings, "claude_code_oauth_token", "sk-ant-oat01-test")
    monkeypatch.setattr(settings, "claude_max_concurrent", 1)
    monkeypatch.setattr(settings, "nvidia_api_key", "nvapi-test")
    monkeypatch.setattr(settings, "anthropic_base_url", "http://free-claude-code:8082")
    monkeypatch.setattr(quality_gate.vision_benchmark, "passed_for", lambda model, *a: model == "claude-haiku-5-5")

    def tripwire(*args, **kwargs):
        raise AssertionError("a vision transport other than the subscription gateway was used")

    monkeypatch.setattr(llm_module, "NvidiaDirectClient", tripwire)
    monkeypatch.setattr(LLMClient, "_generate_json_vision_direct", tripwire)
    monkeypatch.setattr(LLMClient, "_generate_json_vision_routed", tripwire)
    monkeypatch.setattr(quality_gate, "_contact_sheet", lambda paths: JPEG)

    frames = tmp_path / "video" / "coherence_frames"
    frames.mkdir(parents=True)
    for n in range(2):
        (frames / f"frame_{n}.jpg").write_bytes(JPEG)
    return tmp_path / "video", {"scenes": [{"narration": "a quiet desk"}, {"narration": "a busy street"}]}


def wire(monkeypatch, starter, allowance):
    app = create_app(starter=starter, allowance=allowance, env={}, now=allowance._now)
    monkeypatch.setattr(LLMClient, "_claude_code_transport", httpx.ASGITransport(app=app))


async def test_coherence_goes_to_haiku_once_and_is_counted(haiku, allowance, monkeypatch):
    video_dir, manifest = haiku
    starter = FakeStarter()
    wire(monkeypatch, starter, allowance)

    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")

    assert (passed, reason) == (True, "fits")
    assert len(starter.calls) == 1
    argv = starter.calls[0]["argv"]
    assert argv[argv.index("--model") + 1] == "claude-haiku-5-5"
    assert argv[argv.index("--input-format") + 1] == "stream-json"
    assert "--bare" not in argv
    message = json.loads(starter.calls[0]["stdin"])["message"]
    images = [b for b in message["content"] if b["type"] == "image"]
    texts = [b["text"] for b in message["content"] if b["type"] == "text"]
    assert len(images) == 1 and base64.b64decode(images[0]["source"]["data"]) == JPEG
    assert "Frame 1" in texts[0] and "a quiet desk" in texts[0]
    assert await allowance.used() == 1


async def test_stock_relevance_stays_off_on_claude_code(monkeypatch):
    monkeypatch.setattr(settings, "asset_gen_skip_relevance", False)
    monkeypatch.setattr(asset_gen, "_vision_breaker_open", lambda: False)
    monkeypatch.setattr(settings, "vision_provider", "legacy")
    assert asset_gen._skip_relevance() is False
    monkeypatch.setattr(settings, "vision_provider", "claude_code")
    assert asset_gen._skip_relevance() is True


async def test_no_passing_benchmark_skips_with_a_note(haiku, allowance, monkeypatch):
    video_dir, manifest = haiku
    starter = FakeStarter()
    wire(monkeypatch, starter, allowance)

    monkeypatch.setattr(settings, "coherence_check_enabled", False)
    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")
    assert passed is True and reason.startswith(quality_gate.COHERENCE_NOT_RUN) and "switched off" in reason

    monkeypatch.setattr(settings, "coherence_check_enabled", True)
    monkeypatch.setattr(settings, "claude_text_model", "claude-sonnet-5-5")  # no result for this model
    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")
    assert passed is True and "no passing vision benchmark" in reason and "claude-sonnet-5-5" in reason

    assert starter.calls == [] and await allowance.used() == 0
    # The review history shows it was skipped, not passed.
    assert quality_gate._coherence_label(True, reason).startswith("SKIPPED (")
    assert quality_gate._coherence_label(True, "fits") == "PASS"
    assert quality_gate._coherence_label(False, "frame 2 is off") == "FAIL (frame 2 is off)"


async def test_refusals_and_bad_answers_skip_with_reason(haiku, allowance, monkeypatch):
    video_dir, manifest = haiku

    monkeypatch.setattr(settings, "claude_daily_request_cap", 0)  # allowance used up
    starter = FakeStarter()
    wire(monkeypatch, starter, allowance)
    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")
    assert passed is True and "allowance" in reason and starter.calls == []
    assert quality_gate._coherence_label(passed, reason).startswith("SKIPPED (")

    monkeypatch.setattr(settings, "claude_daily_request_cap", 100)
    limit = stream(result="You've hit your session limit · resets 3pm (UTC)", is_error=True, returncode=1)
    starter = FakeStarter([limit])
    wire(monkeypatch, starter, allowance)
    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")
    assert passed is True and "usage_limit" in reason and len(starter.calls) == 1  # no retry

    await allowance.pause(datetime(2026, 12, 15, 11, 0, tzinfo=timezone.utc), "expired")  # clear the pause
    unusable = stream(result="I cannot tell.")  # no structured output, no JSON
    starter = FakeStarter([unusable] * 5)
    wire(monkeypatch, starter, allowance)
    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")
    assert passed is True and "skipped" in reason and len(starter.calls) == 3  # three unusable answers
    assert quality_gate._coherence_label(passed, reason).startswith("SKIPPED (")




def test_the_gate_waits_longer_than_claude_text_on_claude_code(monkeypatch):
    # Review round 1, L-2.
    import inspect

    monkeypatch.setattr(settings, "claude_wait_timeout_s", 140.0)
    assert quality_gate._subscription_timeout() > settings.claude_wait_timeout_s
    source = inspect.getsource(quality_gate._check_edit_coherence)
    assert 'settings.vision_provider != "claude_code"' in source and "_subscription_timeout()" in source


async def test_a_sign_in_failure_skips_without_retry(haiku, allowance, monkeypatch):
    # Review round 1, L-3 (AC-7 names sign-in).
    video_dir, manifest = haiku
    expired = stream(result="OAuth token has expired · Please run /login", is_error=True, returncode=1)
    starter = FakeStarter([expired])
    wire(monkeypatch, starter, allowance)
    passed, reason = await quality_gate._check_edit_coherence("vid", video_dir, manifest, "mind_patterns")
    assert passed is True and "sign_in" in reason and len(starter.calls) == 1
    assert quality_gate._coherence_label(passed, reason).startswith("SKIPPED (")


async def test_a_rejected_request_is_named_not_retried(haiku, allowance, monkeypatch):
    # Review round 2, I-2: a 422 is not "the vision provider failing".
    from shared.llm_client import ClaudeCodeRefused

    starter = FakeStarter()
    wire(monkeypatch, starter, allowance)
    with pytest.raises(ClaudeCodeRefused) as refused:
        await LLMClient().generate_json_vision(
            prompt="x", images=[(b"%PDF", "application/pdf")], schema={"type": "object"},
        )
    assert refused.value.kind == "invalid_request"
    assert starter.calls == [] and await allowance.used() == 0
