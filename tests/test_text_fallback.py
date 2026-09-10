"""Retrying one model three times does not help when the proxy's route to
that provider is what broke.

On 2026-08-28 an asset_gen job died on a 502 ("Provider request failed
unexpectedly ... ConnectionResetError") after exhausting all three
attempts against the same model, with seven more 502s in the same half
hour. Live testing that day found every nvidia_nim model timing out at
45s while every open_router one answered in 1.7-5.9s - so escalation has
to cross routes, not just swap models.
"""

import pytest

from shared.llm_client import (
    TEXT_FALLBACK_MODELS,
    VISION_FALLBACK_MODELS,
    LLMClient,
    _text_chain,
)


def test_configured_model_is_tried_first():
    chain = _text_chain("modelA")
    assert chain[0] == "modelA"
    assert chain[1:] == TEXT_FALLBACK_MODELS


def _provider(model: str) -> str:
    return model.split("/")[1]


def test_chains_span_more_than_one_provider():
    """A chain whose entries share a failure domain is not a fallback
    chain. This failed twice in one day, in both directions: all-nvidia
    when nvidia was timing out, then all-open_router when open_router ran
    out of credit - the second time stopping idea_gen and thumbnail_gen
    outright, so no new videos entered the pipeline at all.

    Asserted on the chain as actually walked, not on the fallback list in
    isolation: the configured model leads it and counts toward the spread.
    That distinction became real on 2026-09-08, when the routed 90b was
    dropped for hanging 30 minutes per call and left the vision
    *fallbacks* all on open_router - while the chain itself still opened
    on nvidia_nim and remained spread across two providers."""
    from shared.llm_client import (
        DEFAULT_MODEL, DEFAULT_VISION_MODEL, _text_chain, _vision_chain,
    )

    for name, chain in [
        ("text", _text_chain(DEFAULT_MODEL)),
        ("vision", _vision_chain(DEFAULT_VISION_MODEL)),
    ]:
        routed = [m for m in chain if m.count("/") >= 2 and not m.startswith("nvidia:")]
        assert len({_provider(m) for m in routed}) >= 2, f"{name} chain sits on one provider"


def test_text_chain_never_repeats_a_provider_back_to_back():
    """Interleaved, so the very next attempt after a provider-wide outage
    is already somewhere else."""
    providers = [_provider(m) for m in TEXT_FALLBACK_MODELS]
    repeats = [(a, b) for a, b in zip(providers, providers[1:]) if a == b]
    assert not repeats, f"consecutive entries share a provider: {repeats}"


@pytest.mark.asyncio
async def test_moves_to_the_next_model_after_two_failed_attempts(monkeypatch):
    tried = []

    async def fake(self, prompt, schema, system, model, max_tokens, effort):
        tried.append(model)
        if len(tried) < 3:
            raise RuntimeError("502 Provider request failed unexpectedly")
        return {"ok": True}

    monkeypatch.setattr(LLMClient, "_generate_json_once", fake)
    monkeypatch.setattr("asyncio.sleep", _noop)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True

    result = await llm.generate_json("p", {"type": "object"}, model="m0")

    assert result == {"ok": True}
    assert tried[:2] == ["m0", "m0"], "two attempts on the configured model first"
    assert tried[2] == TEXT_FALLBACK_MODELS[0], "then the next model, not a third retry"


@pytest.mark.asyncio
async def test_unrouted_client_does_not_walk_the_chain(monkeypatch):
    """Direct Anthropic has no proxy model ids to fall back to - sending
    them would just 404."""
    tried = []

    async def fake(self, prompt, schema, system, model, max_tokens, effort):
        tried.append(model)
        raise RuntimeError("boom")

    monkeypatch.setattr(LLMClient, "_generate_json_once", fake)
    monkeypatch.setattr("asyncio.sleep", _noop)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = False

    with pytest.raises(RuntimeError):
        await llm.generate_json("p", {"type": "object"}, model="claude-real")

    assert set(tried) == {"claude-real"}


async def _noop(_seconds):
    return None


def test_no_model_known_to_be_retired_is_still_listed():
    """A model past end-of-life is not a fallback, it is two guaranteed
    failed attempts every time the chain walks past it.

    openai/gpt-oss-120b returned 410 "reached its end of life on
    2026-09-03" and sat in this list for eight days, costing every
    fallback walk two round trips on the way to something alive."""
    retired = ["gpt-oss-120b", "nemotron-nano-12b-v2-vl"]

    for chain in (TEXT_FALLBACK_MODELS, VISION_FALLBACK_MODELS):
        for model in chain:
            assert not any(dead in model for dead in retired), f"{model} is retired"
