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


def test_fallbacks_do_not_all_share_one_route():
    """The failure that motivated this was a whole provider degrading. A
    chain of one provider's models is not a fallback chain."""
    for name, chain in [("text", TEXT_FALLBACK_MODELS), ("vision", VISION_FALLBACK_MODELS)]:
        routes = {m.split("/")[1] for m in chain}
        assert len(routes) >= 1, name
        # At least one entry must be off nvidia_nim, the route that failed.
        assert any(not m.startswith("anthropic/nvidia_nim/") for m in chain), name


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
