"""Retrying a model that has no credit is pure delay.

Found live 2026-09-02: ANTHROPIC_TEXT_MODEL pointed at a deepseek model
with an empty balance, so every generate_json call in every service -
several per video - opened with two guaranteed 402s and a 2s sleep
between them before the chain could reach a model that answers. The
video pipeline was being driven to hit a same-day publish slot at the
time.

The distinction that matters: billing and auth failures are permanent
for that model, while 429/timeout/5xx are genuinely transient and must
keep both attempts.
"""

import pytest

from shared.llm_client import TEXT_FALLBACK_MODELS, LLMClient, _is_permanent

BILLING = (
    "Error code: 402 - {'type': 'error', 'error': {'type': 'billing_error', "
    "'message': 'Upstream provider DEEPSEEK returned HTTP 402. Provider "
    "requires payment or additional credits.'}}"
)


@pytest.mark.parametrize("message", [
    BILLING,
    "billing_error: account suspended",
    "{'message': 'Insufficient Balance', 'type': 'unknown_error'}",
    "authentication_error: invalid x-api-key",
])
def test_unfixable_failures_are_permanent(message):
    assert _is_permanent(RuntimeError(message)) is True


@pytest.mark.parametrize("message", [
    "Error code: 429 - rate limit exceeded, please retry",
    "Provider request failed unexpectedly: ConnectionResetError",
    "Error code: 502 - upstream connection reset",
    "Request timed out after 45s",
])
def test_transient_failures_still_get_both_attempts(message):
    assert _is_permanent(RuntimeError(message)) is False


def test_a_character_offset_is_not_mistaken_for_a_status_code():
    """A bare "402" marker would match the offset in a JSON parse error
    and silently downgrade a retryable failure."""
    parse_error = "Expecting ',' delimiter: line 402 column 17 (char 4029)"

    assert _is_permanent(ValueError(parse_error)) is False


@pytest.mark.asyncio
async def test_billing_failure_skips_straight_to_the_next_model(monkeypatch):
    tried: list[str] = []
    slept: list[float] = []

    async def fake(self, prompt, schema, system, model, max_tokens, effort):
        tried.append(model)
        if model == "broke-model":
            raise RuntimeError(BILLING)
        return {"ok": True}

    async def fake_sleep(seconds):
        slept.append(seconds)

    monkeypatch.setattr(LLMClient, "_generate_json_once", fake)
    monkeypatch.setattr("asyncio.sleep", fake_sleep)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True

    result = await llm.generate_json("p", {"type": "object"}, model="broke-model")

    assert result == {"ok": True}
    assert tried == ["broke-model", TEXT_FALLBACK_MODELS[0]], (
        "the unfunded model must be tried once, not twice"
    )
    assert slept == [], "no backoff before an error a retry cannot fix"


@pytest.mark.asyncio
async def test_a_transient_failure_is_still_retried_on_the_same_model(monkeypatch):
    tried: list[str] = []

    async def fake(self, prompt, schema, system, model, max_tokens, effort):
        tried.append(model)
        if len(tried) == 1:
            raise RuntimeError("Error code: 502 - upstream connection reset")
        return {"ok": True}

    async def noop(_seconds):
        return None

    monkeypatch.setattr(LLMClient, "_generate_json_once", fake)
    monkeypatch.setattr("asyncio.sleep", noop)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True

    assert await llm.generate_json("p", {"type": "object"}, model="m0") == {"ok": True}
    assert tried == ["m0", "m0"], "a blip gets the second attempt it was designed for"


@pytest.mark.asyncio
async def test_every_model_unfunded_still_raises(monkeypatch):
    """Skipping retries must not turn into skipping the error."""
    async def fake(self, prompt, schema, system, model, max_tokens, effort):
        raise RuntimeError(BILLING)

    monkeypatch.setattr(LLMClient, "_generate_json_once", fake)
    llm = LLMClient.__new__(LLMClient)
    llm._routed = True

    with pytest.raises(RuntimeError):
        await llm.generate_json("p", {"type": "object"}, model="broke-model")
