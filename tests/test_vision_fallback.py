"""Free vision models are individually unreliable and which one is healthy
changes week to week: the model this was built around reached EOL on
2026-08-26, and its configured replacement is small enough that it
regularly returns truncated or non-JSON output. Three attempts against
that one model disabled quality_gate's edit-coherence check for a whole
run - retrying a weak model does not help, asking a different one does.
"""

import pytest

from shared.llm_client import (
    VISION_FALLBACK_MODELS,
    LLMClient,
    _require_schema_keys,
    _vision_chain,
)

SCHEMA = {"type": "object", "required": ["passes", "reason"]}


def test_configured_model_is_tried_first():
    chain = _vision_chain("modelA")
    assert chain[0] == "modelA"
    assert chain[1:] == VISION_FALLBACK_MODELS


def test_chain_has_no_duplicates_when_configured_model_is_already_in_it():
    chain = _vision_chain(VISION_FALLBACK_MODELS[0])
    assert len(chain) == len(set(chain)) == len(VISION_FALLBACK_MODELS)


def test_a_reply_missing_required_keys_is_not_an_answer():
    _require_schema_keys({"passes": True, "reason": "x"}, SCHEMA)  # fine
    with pytest.raises(ValueError, match="reason"):
        _require_schema_keys({"passes": True}, SCHEMA)


@pytest.mark.asyncio
async def test_falls_through_to_a_model_that_works(monkeypatch):
    tried = []

    async def fake(self, content, schema, system, model, max_tokens):
        tried.append(model)
        if len(tried) == 1:
            raise ValueError("Unterminated string starting at: line 1 column 29")
        if len(tried) == 2:
            return {"passes": True}  # parsed, but not an answer
        return {"passes": False, "reason": "coherent"}

    monkeypatch.setattr(LLMClient, "_generate_json_vision_routed", fake)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True

    result = await llm.generate_json_vision("p", [(b"x", "image/jpeg")], SCHEMA, model="m0")

    assert result == {"passes": False, "reason": "coherent"}
    assert len(tried) == 3, "should have moved on from both unusable replies"


@pytest.mark.asyncio
async def test_raises_when_every_model_fails(monkeypatch):
    """The caller (quality_gate) owns the fail-open decision - this must
    not silently invent a verdict."""

    async def always_bad(self, *args, **kwargs):
        raise ValueError("no JSON object in response")

    monkeypatch.setattr(LLMClient, "_generate_json_vision_routed", always_bad)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True

    with pytest.raises(ValueError):
        await llm.generate_json_vision("p", [(b"x", "image/jpeg")], SCHEMA, model="m0")
