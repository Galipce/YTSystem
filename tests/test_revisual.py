"""A retry re-sources visuals; it must never re-split the narration.

The audio cache is keyed on the exact line (voice id + text, see
_synthesize_cached), so any re-split misses every cached file and re-buys
the whole narration. On 2026-09-02, with the ElevenLabs account at 0
credits, that meant a video whose audio sat complete on disk could not be
rebuilt at all - the job died on TTSQuotaExceeded.

Asking the model to reuse the split was tried first and did not hold: it
was told to copy each line character-for-character and still produced its
own boundaries, so the cache hit rate stayed at zero across a full run.
Taking the lines from the manifest makes the reuse structural instead of
a request the model can decline.
"""

import pytest

from services.asset_gen import generator

PRIOR = ["AMD said Zen 4 would arrive in Q1 2026.", "That was not a leak.", "It was in the brochure."]
MANIFEST = {
    "scenes": [{"narration": n, "audio": f"scene_{i}.mp3"} for i, n in enumerate(PRIOR)],
    "shorts": {"scenes": [{"narration": "Short line.", "image_prompt": "old prompt"}]},
}


class _LLM:
    def __init__(self, visuals):
        self._visuals = visuals
        self.prompt = None
        self.schema = None

    async def generate_json(self, prompt, schema, system, max_tokens, time_limit_s=None):
        # Spec 0010 (A-1): the re-source breakdown asks for the long time limit.
        assert time_limit_s == 360
        self.prompt = prompt
        self.schema = schema
        return {"visuals": self._visuals}


def _visuals(n):
    return [{"image_prompt": f"prompt {i}", "stock_search_query": f"query {i}"} for i in range(n)]


@pytest.fixture(autouse=True)
def _prompt(monkeypatch):
    monkeypatch.setattr(generator, "_system_prompt", lambda slug: "SYSTEM")


@pytest.mark.asyncio
async def test_narration_comes_from_the_manifest_not_the_model():
    llm = _LLM(_visuals(3))

    out = await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, MANIFEST)

    assert [s["narration"] for s in out["scenes"]] == PRIOR, "byte-identical, or the cache misses"


@pytest.mark.asyncio
async def test_the_model_is_never_asked_for_narration():
    """Its schema has no narration field at all, so it cannot drift."""
    llm = _LLM(_visuals(3))

    await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, MANIFEST)

    assert "narration" not in llm.schema["properties"]["visuals"]["items"]["properties"]
    assert "Do not return the narration text" in llm.prompt


@pytest.mark.asyncio
async def test_fresh_visuals_are_used():
    llm = _LLM(_visuals(3))

    out = await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, MANIFEST)

    assert [s["image_prompt"] for s in out["scenes"]] == ["prompt 0", "prompt 1", "prompt 2"]
    assert [s["stock_search_query"] for s in out["scenes"]] == ["query 0", "query 1", "query 2"]


@pytest.mark.asyncio
async def test_too_few_visuals_are_padded_not_fatal():
    """Stranding a video whose narration audio is already paid for is a
    worse outcome than one scene falling back to a generic prompt."""
    llm = _LLM(_visuals(1))

    out = await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, MANIFEST)

    assert len(out["scenes"]) == 3
    assert [s["narration"] for s in out["scenes"]] == PRIOR
    assert out["scenes"][2]["image_prompt"] == PRIOR[2]   # falls back to the line itself


@pytest.mark.asyncio
async def test_too_many_visuals_are_trimmed():
    llm = _LLM(_visuals(7))

    out = await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, MANIFEST)

    assert len(out["scenes"]) == 3


@pytest.mark.asyncio
async def test_shorts_narration_is_reused_too():
    """The Shorts cut has its own cached audio with the same problem."""
    llm = _LLM(_visuals(3))

    out = await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, MANIFEST)

    assert [s["narration"] for s in out["shorts_scenes"]] == ["Short line."]


@pytest.mark.asyncio
async def test_a_manifest_without_shorts_is_fine():
    llm = _LLM(_visuals(3))

    out = await generator._revisual_breakdown(llm, "delta_ledger", PRIOR, {"scenes": MANIFEST["scenes"]})

    assert out["shorts_scenes"] == []
