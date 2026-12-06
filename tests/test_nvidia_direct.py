"""build.nvidia.com as a second, independent transport.

Every model call in this repo went through one free-claude-code proxy, so
that proxy was a single point of failure for the whole pipeline - and on
2026-09-02 the model it was pointed at had an empty balance, so every
call in every service opened with a guaranteed 402.

The sibling coach-app repo already solved this by skipping the proxy:
build.nvidia.com serves an OpenAI-compatible endpoint against a free
nvapi- key. These tests pin the four details that repo learned the hard
way, plus the property that makes this safe to ship: with no key
configured, nothing changes at all.
"""

import pytest

from shared import nvidia_client
from shared.llm_client import (
    TEXT_FALLBACK_MODELS,
    VISION_FALLBACK_MODELS,
    LLMClient,
    _text_chain,
    _vision_chain,
)
from shared.nvidia_client import NvidiaDirectClient


@pytest.fixture
def configured(monkeypatch):
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "nvapi-test")
    monkeypatch.setattr("shared.config.settings.nvidia_text_model", "nvidia/nemotron-3-super-120b-a12b")
    monkeypatch.setattr(
        "shared.config.settings.nvidia_vision_models",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning,meta/llama-3.2-11b-vision-instruct",
    )


@pytest.fixture
def unconfigured(monkeypatch):
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "")


# ── the safety property ───────────────────────────────────────────────────

def test_without_a_key_the_chain_is_untouched(unconfigured):
    """Shipping this must be a no-op until someone sets a key. An
    unconfigured deployment that tried the direct entry anyway would add
    a guaranteed 401 to the front of every single call."""
    assert _text_chain("m0") == ["m0", *TEXT_FALLBACK_MODELS]
    assert _vision_chain("v0") == ["v0", *VISION_FALLBACK_MODELS]


def test_with_a_key_the_direct_model_leads(configured):
    chain = _text_chain("m0")

    assert chain[0] == "nvidia:nvidia/nemotron-3-super-120b-a12b"
    assert chain[1:] == ["m0", *TEXT_FALLBACK_MODELS], "the proxy chain is kept behind it"


def test_the_proxy_chain_survives_as_backup(configured):
    """The point is two transports, not a replacement: a direct endpoint
    that goes down must still fall through to the proxy."""
    chain = _text_chain("m0")

    assert any(not nvidia_client.is_direct(m) for m in chain[1:])
    assert VISION_FALLBACK_MODELS[0] in _vision_chain("v0")


def test_an_empty_vision_model_leaves_the_chain_alone(monkeypatch):
    """The kill switch for the vision half, kept separate from the text
    half because they were briefly in opposite states: on 2026-09-02 the
    90b took 45-170s a call and had to come out of the chain, before the
    11b was found to answer in 1.0-2.4s once asked tersely."""
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "nvapi-test")
    monkeypatch.setattr("shared.config.settings.nvidia_vision_models", "")

    assert _vision_chain("v0") == ["v0", *VISION_FALLBACK_MODELS]


def test_every_configured_vision_model_leads_in_order(configured):
    """One direct entry was not enough. The free vision endpoints differ
    in both speed and care, and each one is individually flaky - so the
    chain carries several, best-first, and a bad day for the leader costs
    seconds instead of the whole check."""
    chain = _vision_chain("v0")

    assert chain[:2] == [
        "nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "nvidia:meta/llama-3.2-11b-vision-instruct",
    ]
    assert chain[2] == "v0", "the proxy still backs the direct models up"


def test_a_model_listed_twice_is_tried_once(monkeypatch):
    """The list is edited from the Dokploy panel by hand, where a
    duplicate is an easy typo - and a duplicate entry means paying the
    same failing model's latency twice before moving on."""
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "nvapi-test")
    monkeypatch.setattr(
        "shared.config.settings.nvidia_vision_models", "a/one, a/one ,a/two"
    )

    assert _vision_chain("v0")[:2] == ["nvidia:a/one", "nvidia:a/two"]


def test_whitespace_around_a_listed_model_is_stripped(monkeypatch):
    """`a, b` is how a person writes a list; an unstripped " b" is a
    model ID that 404s."""
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "nvapi-test")
    monkeypatch.setattr("shared.config.settings.nvidia_vision_models", "a/one, a/two")

    assert _vision_chain("v0")[1] == "nvidia:a/two"


def test_text_stays_on_by_default_with_a_key(monkeypatch):
    """The opposite case, and the reason the transport exists: one call
    per stage, measured at 7.1s, and the call whose failure stops the
    pipeline outright."""
    monkeypatch.setattr("shared.config.settings.nvidia_api_key", "nvapi-test")
    monkeypatch.setattr("shared.config.settings.nvidia_text_model", "nvidia/nemotron-3-super-120b-a12b")

    assert _text_chain("m0")[0].startswith("nvidia:")


def test_retries_stay_low_enough_to_fall_through(monkeypatch):
    """Each attempt can burn the full timeout, and there is a whole
    fallback chain waiting behind this transport - unlike coach-app,
    where one call is the whole user-facing turn."""
    from shared import nvidia_client as nc

    assert nc.RETRY_ATTEMPTS * settings_timeout() <= 300, (
        "worst case on one model must stay well under a stage's budget"
    )


def settings_timeout() -> float:
    from shared.config import settings

    return settings.nvidia_timeout


def test_direct_and_proxy_namespaces_cannot_collide():
    """Routing is by prefix, so a proxy id must never look direct."""
    for model in TEXT_FALLBACK_MODELS + VISION_FALLBACK_MODELS:
        assert not nvidia_client.is_direct(model)
    assert nvidia_client.is_direct("nvidia:nvidia/nemotron-3-super-120b-a12b")


def test_prefix_is_stripped_before_the_model_id_is_sent():
    assert nvidia_client.strip_prefix("nvidia:meta/llama-3.2-90b") == "meta/llama-3.2-90b"
    assert nvidia_client.strip_prefix("anthropic/nvidia_nim/x") == "anthropic/nvidia_nim/x"


# ── the details carried over from coach-app ───────────────────────────────

def _client(monkeypatch, captured):
    client = NvidiaDirectClient.__new__(NvidiaDirectClient)

    class _Completions:
        async def create(self, **kwargs):
            captured.update(kwargs)
            message = type("M", (), {"content": '```json\n{"ok": true}\n```'})()
            return type("C", (), {"choices": [type("Ch", (), {"message": message})()]})()

    client._client = type("_C", (), {"chat": type("_Chat", (), {"completions": _Completions()})()})()
    return client


@pytest.mark.asyncio
async def test_thinking_is_disabled_on_the_text_path(monkeypatch, configured):
    """Without this NIM's nemotron models reason for 25s+ and leak the
    chain-of-thought into the reply - fatal here, because every reply is
    parsed as JSON."""
    monkeypatch.setattr("shared.config.settings.nvidia_disable_thinking", True)
    captured: dict = {}

    await _client(monkeypatch, captured).complete_json("p", "s", "nvidia:m", 6000)

    assert captured["extra_body"] == {
        "chat_template_kwargs": {"thinking": False, "enable_thinking": False}
    }


@pytest.mark.asyncio
async def test_thinking_kwargs_are_never_sent_to_a_vision_model(monkeypatch, configured):
    """Vision models reject them outright."""
    monkeypatch.setattr("shared.config.settings.nvidia_disable_thinking", True)
    captured: dict = {}

    await _client(monkeypatch, captured).complete_json_vision(
        "p", [(b"\x89PNG", "image/png")], "s", "nvidia:v", 1024
    )

    assert "extra_body" not in captured


@pytest.mark.asyncio
async def test_images_are_sent_as_data_uris(monkeypatch, configured):
    captured: dict = {}

    await _client(monkeypatch, captured).complete_json_vision(
        "p", [(b"abc", "image/jpeg")], "s", "nvidia:v", 1024
    )

    parts = captured["messages"][1]["content"]
    image = next(p for p in parts if p["type"] == "image_url")
    assert image["image_url"]["url"].startswith("data:image/jpeg;base64,")


@pytest.mark.asyncio
async def test_a_transient_404_is_retried(monkeypatch, configured):
    """NVIDIA's free endpoint returns 404 and 500 for valid requests and
    succeeds on retry. The OpenAI SDK does not retry 404 at all."""
    import openai

    calls = {"n": 0}

    class _Completions:
        async def create(self, **kwargs):
            calls["n"] += 1
            if calls["n"] == 1:
                raise openai.NotFoundError(
                    "not found", response=_http_response(404), body=None
                )
            message = type("M", (), {"content": '{"ok": true}'})()
            return type("C", (), {"choices": [type("Ch", (), {"message": message})()]})()

    client = NvidiaDirectClient.__new__(NvidiaDirectClient)
    client._client = type("_C", (), {"chat": type("_Chat", (), {"completions": _Completions()})()})()
    monkeypatch.setattr("asyncio.sleep", _noop)

    assert await client.complete_json("p", "s", "nvidia:m", 6000) == '{"ok": true}'
    assert calls["n"] == 2


def _http_response(status_code: int):
    """A real response object of the HTTP library the pinned openai SDK uses.

    openai 3.x builds its errors on `httpx2` and reads `response.request.headers`;
    a hand-made stand-in with `request = None` crashed the error's constructor
    before the retry logic under test ever ran (backlog B-1)."""
    import httpx2

    request = httpx2.Request("POST", "https://integrate.api.nvidia.com/v1/chat/completions")
    return httpx2.Response(status_code, request=request)


async def _noop(_seconds):
    return None


# ── it plugs into the existing chain ──────────────────────────────────────

@pytest.mark.asyncio
async def test_a_direct_failure_falls_through_to_the_proxy(monkeypatch, configured):
    """The whole reason for a second transport."""
    tried: list[str] = []

    async def fake_direct(self, prompt, schema, system, model, max_tokens):
        tried.append(model)
        raise RuntimeError("nvidia is down")

    async def fake_routed(self, prompt, schema, system, model, max_tokens):
        tried.append(model)
        return {"ok": True}

    monkeypatch.setattr(LLMClient, "_generate_json_direct", fake_direct)
    monkeypatch.setattr(LLMClient, "_generate_json_routed", fake_routed)
    monkeypatch.setattr("asyncio.sleep", _noop)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True
    llm._nvidia = None

    result = await llm.generate_json("p", {"type": "object"}, model="m0")

    assert result == {"ok": True}
    assert tried[0].startswith("nvidia:"), "direct is tried first"
    assert not tried[-1].startswith("nvidia:"), "then the proxy answers"


def test_the_direct_vision_reminder_is_terse_and_shows_an_example():
    """meta/llama-3.2-11b-vision ignores the multi-sentence reminder tuned
    for the proxy's larger text models and answers in prose - the same
    "no JSON object in response" failure that got it written off as
    unusable. Measured against a real scene frame on 2026-09-02: with a
    terse, example-led instruction it returns valid JSON in 1.0-2.4s,
    against 45-170s for the 90b. That gap is the difference between
    relevance checking being affordable per video and not."""
    llm = LLMClient.__new__(LLMClient)
    schema = {"required": ["passes", "reason"]}

    compact = llm._compact_json_reminder(schema)
    verbose = llm._json_reminder(schema)

    assert len(compact) < len(verbose), "the whole point is that it is shorter"
    assert '{"passes": "...", "reason": "..."}' in compact, "small models need the shape shown"
    assert "passes, reason" in compact
    assert "```" not in compact, "a fenced block is what the big-model reminder asks for"


def test_the_direct_vision_path_uses_the_compact_reminder():
    import inspect

    source = inspect.getsource(LLMClient._generate_json_vision_direct)

    assert "_compact_json_reminder" in source
    assert "self._json_reminder(" not in source

def test_a_single_image_model_is_skipped_for_a_multi_image_call(configured):
    """quality_gate's edit-coherence check sends six frames at once, and
    meta/llama-3.2-11b-vision-instruct answers "At most 1 image(s) may be
    provided in one prompt" - confirmed live 2026-09-07 against the real
    endpoint, and the 90b of the same family does it too, so it is how
    NIM serves that family rather than a small-model limit.

    It fails in ~0.5s, so this is not about latency: it is a guaranteed
    failed round trip on every coherence check, logged as an error, in
    front of the model that would have answered."""
    single = _vision_chain("v0", image_count=1)
    multi = _vision_chain("v0", image_count=6)

    assert "nvidia:meta/llama-3.2-11b-vision-instruct" in single
    assert "nvidia:meta/llama-3.2-11b-vision-instruct" not in multi


def test_a_multi_image_capable_model_still_leads_a_multi_image_call(configured, monkeypatch):
    """Skipping the ones that cannot must not empty the direct half of
    the chain - the whole point of the second transport is that it works
    when the proxy does not."""
    monkeypatch.setattr(
        "shared.config.settings.nvidia_vision_multi_image_models",
        "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    )

    assert _vision_chain("v0", image_count=6)[0] == (
        "nvidia:nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"
    )


def test_the_proxy_still_gets_the_multi_image_call(configured, monkeypatch):
    """The routed nemotron-nano-12b-v2-vl is the model that was verified
    to take 6 frames - filtering the direct entries must never filter
    it."""
    monkeypatch.setattr("shared.config.settings.nvidia_vision_multi_image_models", "")

    chain = _vision_chain("v0", image_count=6)

    assert chain[0] == "v0", "nothing direct survives, so the proxy leads"
    assert chain[1:] == VISION_FALLBACK_MODELS
