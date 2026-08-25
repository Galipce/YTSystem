"""Claude API wrapper for idea_gen/script_gen (M2). Adapter pattern per
CLAUDE.md section 6 — model choice lives in config/models.yaml, callers
never construct requests by hand.
"""

import asyncio
import base64
import json
import logging
import re

from anthropic import AsyncAnthropic

logger = logging.getLogger(__name__)

from shared.config import settings

# Matches the trailing ```json fenced block used by ROUTED_JSON_REMINDER
# below - same extraction pattern already proven in this project's sibling
# repo (ambiance-pipeline's seo_generator.py).
_JSON_BLOCK_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)


def _no_thinking_model(model: str) -> str:
    """FCC's "claude-3-freecc-no-thinking/<provider>/<model>" prefix is
    the only thing that reliably stops routed calls from reasoning
    forever. Found 2026-08-18: script_gen's prompt (much bigger than
    idea_gen's, and open-ended creative writing rather than a
    constrained decision) made DeepSeek's v4-flash burn 16000 output
    tokens entirely on invisible reasoning without ever emitting visible
    text - true even with the `thinking` param dropped entirely, since
    this model reasons by default. Only the no-thinking prefix actually
    disables it; everything else (schema removal, prompt reinforcement,
    raising max_tokens) still left it reasoning unboundedly."""
    if "/" in model:
        return "claude-3-freecc-no-thinking/" + model.split("/", 1)[1]
    return model

# When settings.anthropic_base_url is set, these must be the proxy's own
# model IDs (e.g. "anthropic/groq/openai/gpt-oss-120b"), not real
# Anthropic model names - see shared/config.py's anthropic_text_model /
# anthropic_vision_model.
DEFAULT_MODEL = settings.anthropic_text_model or "claude-opus-4-8"
# asset_gen's relevance check and quality_gate's edit-coherence check are
# the only two callers of generate_json_vision - both a short "does this
# image match this text, yes/no + one sentence" judgment, called up to
# ~150 times per video (per-scene x per-candidate). Routes through the
# same proxy as generate_json when anthropic_base_url is set (2026-08-19
# decision - see shared/config.py's anthropic_vision_model comment for
# why this is safe now, unlike the earlier "always direct" design).
DEFAULT_VISION_MODEL = settings.anthropic_vision_model or "claude-haiku-4-5-20251001"
# quality_gate's edit-coherence check specifically (asset_gen's relevance
# check does NOT use this - it only ever sends one image per call, so it
# was never affected). Found live 2026-08-25, after already swapping
# DEFAULT_VISION_MODEL from the 11b to the 90b variant of the same NIM-
# hosted model expecting that to fix it: the "at most 1 image" rejection
# came back identical on the bigger model too, meaning it's a serving-
# config limit (`--limit-mm-per-prompt`) on how NVIDIA NIM has THIS
# model deployed, not something a bigger model or a different model
# picked from the same catalog would ever get past. The edit-coherence
# check's whole point is judging several frames together as one
# sequence (see prompts/quality_gate/edit_coherence_v1.md) - that's not
# replaceable with several single-image calls without losing the actual
# signal, so the real fix is routing this ONE call (once per video, not
# the ~150/video the relevance check makes) around the proxy entirely,
# straight to real Anthropic, which has no such limit. A real Anthropic
# model name, not a NIM catalog path - see force_direct on
# generate_json_vision.
DIRECT_VISION_MODEL = "claude-haiku-4-5-20251001"


class LLMClient:
    def __init__(self, api_key: str | None = None):
        self._routed = bool(settings.anthropic_base_url)
        # base_url is always explicit, never omitted - the anthropic SDK
        # itself falls back to the ANTHROPIC_BASE_URL *environment
        # variable* whenever the kwarg isn't passed (see anthropic/
        # _client.py: "base_url precedence: kwarg > ANTHROPIC_BASE_URL >
        # profile config"), which silently routed a client through the
        # proxy even when the code never asked it to (found live
        # 2026-08-19: a client built specifically to always stay off the
        # proxy still ended up on it). Pinning this explicitly, always,
        # is now the rule for every AsyncAnthropic(...) in this file.
        self._client = AsyncAnthropic(
            api_key=api_key or (settings.anthropic_proxy_api_key if self._routed else settings.anthropic_api_key),
            base_url=settings.anthropic_base_url or "https://api.anthropic.com",
        )
        # Separate client, always real Anthropic regardless of self._routed
        # - see generate_json_vision's force_direct param / DIRECT_VISION_
        # MODEL's comment. Built eagerly (not lazily) since it's cheap and
        # avoids ever branching construction on a per-call flag.
        self._direct_client = AsyncAnthropic(
            api_key=api_key or settings.anthropic_api_key,
            base_url="https://api.anthropic.com",
        )

    async def generate(
        self,
        prompt: str,
        system: str | None = None,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 4096,
        effort: str = "high",
    ) -> str:
        response = await self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system or "",
            thinking={"type": "adaptive"},
            output_config={"effort": effort},
            messages=[{"role": "user", "content": prompt}],
        )
        return "".join(block.text for block in response.content if block.type == "text")

    async def generate_json(
        self,
        prompt: str,
        schema: dict,
        system: str | None = None,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 2048,
        effort: str = "high",
    ) -> dict:
        # Bounded retry - found live 2026-08-25: asset_gen's scene
        # breakdown (this exact call, unwrapped) hit a malformed/
        # truncated JSON response from the routed proxy and crashed
        # run_asset_gen outright, discarding the job with no DB write at
        # all - to anyone looking at the dashboard afterward this reads
        # as "nothing happened, no log," because a crash before any
        # commit leaves no StateTransition behind. Every OTHER external
        # call in this pipeline already learned this lesson individually
        # (_safe_synthesize, _safe_check_relevance, quality_gate's own
        # coherence retry) - fixing it once here covers every caller of
        # generate_json (idea_gen, script_gen, originality_gate,
        # asset_gen, thumbnail_gen, metadata_gen, platform_watcher,
        # performance_analyzer) instead of requiring each one to
        # separately remember to wrap it.
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                return await self._generate_json_once(prompt, schema, system, model, max_tokens, effort)
            except Exception as exc:
                last_exc = exc
                logger.warning("llm_client: generate_json failed (attempt %d/3): %s", attempt + 1, exc)
                if attempt < 2:
                    await asyncio.sleep(2)
        raise last_exc

    async def _generate_json_once(
        self, prompt: str, schema: dict, system: str | None, model: str, max_tokens: int, effort: str
    ) -> dict:
        if self._routed:
            return await self._generate_json_routed(prompt, schema, system, model, max_tokens)

        response = await self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system or "",
            thinking={"type": "adaptive"},
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        # strict=False: a routed/free model echoing back long narration
        # text sometimes emits a literal unescaped control character
        # (e.g. a raw newline inside a string value) instead of properly
        # escaping it - found live 2026-08-23, asset_gen's scene
        # breakdown (its "narration" fields echo multi-sentence script
        # chunks back verbatim). Strict JSON rejects that outright;
        # strict=False accepts literal control characters inside strings,
        # which is the only thing this relaxes.
        return json.loads(text, strict=False)

    async def _generate_json_routed(
        self, prompt: str, schema: dict, system: str | None, model: str, max_tokens: int
    ) -> dict:
        """output_config's json_schema format isn't reliably honored once
        routed through a non-Anthropic backend (found 2026-08-18, tested
        across Groq, OpenRouter, and DeepSeek, free and paid alike): the
        model produces valid JSON but substitutes its own near-synonym key
        names ("real_world_angle" instead of the schema's "angle") and
        drops required fields, regardless of max_tokens or prompt
        reinforcement - passing output_config at all seems to make it
        worse, not better. What actually works reliably: drop
        output_config entirely, spell out the exact required keys in
        plain prompt text, and ask for one fenced ```json block - the
        same pattern already proven in ambiance-pipeline's
        seo_generator.py. Reasoning-style free/cheap models also spend a
        highly variable, sometimes unbounded number of hidden tokens
        thinking before they answer (see _no_thinking_model), so this
        floors max_tokens well above what the direct-Anthropic path
        needs for the same call, to avoid getting cut off mid-answer."""
        required = schema.get("required", [])
        reminder = (
            "\n\nRespond with ONLY a single fenced ```json code block containing one JSON "
            "object. It must have EXACTLY these top-level keys, spelled exactly as shown, "
            f"no others, no renaming: {', '.join(required)}. Nothing before or after the "
            "fenced block."
        )
        response = await self._client.messages.create(
            model=_no_thinking_model(model),
            max_tokens=max(max_tokens, 6000),
            system=(system or "") + reminder,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        match = _JSON_BLOCK_RE.search(text)
        return json.loads(match.group(1) if match else text, strict=False)  # see generate_json's strict=False comment

    async def generate_json_vision(
        self,
        prompt: str,
        images: list[tuple[bytes, str]],
        schema: dict,
        system: str | None = None,
        model: str = DEFAULT_VISION_MODEL,
        max_tokens: int = 1024,
        force_direct: bool = False,
    ) -> dict:
        """Same contract as generate_json, plus one or more images. `images`
        is a list of (raw_bytes, media_type) pairs, e.g. (png_bytes,
        "image/png") - used by asset_gen's stock-relevance check and
        quality_gate's edit-coherence check (see docs/adr/0019).

        No `thinking`/`effort` here on the direct-Anthropic path (unlike
        generate/generate_json) - DEFAULT_VISION_MODEL there is Haiku
        (for cost), which errors with "adaptive thinking is not supported
        on this model" if sent. Found in production: every relevance-check
        candidate was failing closed on that 400, silently forcing 100%
        AI-generated fallback and, worse, burning the retry budget badly
        enough that asset_gen jobs blew past job_timeout and never reached
        ASSETS_READY.

        force_direct=True bypasses self._routed entirely and always uses
        self._direct_client (real Anthropic, `model` must be a real
        Anthropic name - see DIRECT_VISION_MODEL) - for quality_gate's
        edit-coherence check specifically, which sends multiple images in
        one call and hits a hard NIM serving-side "at most 1 image" limit
        no model swap on that route gets past (see DIRECT_VISION_MODEL's
        comment). Leave False for single-image callers like asset_gen's
        relevance check, which the routed/free path handles fine."""
        content = [
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type,
                    "data": base64.standard_b64encode(image_bytes).decode("ascii"),
                },
            }
            for image_bytes, media_type in images
        ]
        content.append({"type": "text", "text": prompt})

        if force_direct:
            response = await self._direct_client.messages.create(
                model=model,
                max_tokens=max_tokens,
                system=system or "",
                output_config={"format": {"type": "json_schema", "schema": schema}},
                messages=[{"role": "user", "content": content}],
            )
            text = "".join(block.text for block in response.content if block.type == "text")
            return json.loads(text, strict=False)  # see generate_json's strict=False comment

        if self._routed:
            return await self._generate_json_vision_routed(content, schema, system, model, max_tokens)

        response = await self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system or "",
            output_config={"format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        return json.loads(text, strict=False)  # see generate_json's strict=False comment

    async def _generate_json_vision_routed(
        self, content: list[dict], schema: dict, system: str | None, model: str, max_tokens: int
    ) -> dict:
        """Same reasoning as _generate_json_routed, confirmed to hold for
        image input too (found 2026-08-19): every earlier vision test that
        still passed output_config failed to honor the schema's exact key
        names, same as the text-only case - dropping it and asking in
        plain prompt text for one fenced ```json block with exact keys
        works reliably instead, verified against nvidia's free
        nemotron-nano-12b-v2-vl through this exact request shape."""
        required = schema.get("required", [])
        reminder = (
            "\n\nRespond with ONLY a single fenced ```json code block containing one JSON "
            "object. It must have EXACTLY these top-level keys, spelled exactly as shown, "
            f"no others, no renaming: {', '.join(required)}. Nothing before or after the "
            "fenced block."
        )
        response = await self._client.messages.create(
            model=_no_thinking_model(model),
            max_tokens=max(max_tokens, 2000),
            system=(system or "") + reminder,
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        match = _JSON_BLOCK_RE.search(text)
        return json.loads(match.group(1) if match else text, strict=False)  # see generate_json's strict=False comment
