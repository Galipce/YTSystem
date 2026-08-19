"""Claude API wrapper for idea_gen/script_gen (M2). Adapter pattern per
CLAUDE.md section 6 — model choice lives in config/models.yaml, callers
never construct requests by hand.
"""

import base64
import json
import re

from anthropic import AsyncAnthropic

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

# When settings.anthropic_base_url is set, this must be the proxy's own
# model ID (e.g. "anthropic/groq/openai/gpt-oss-120b"), not a real
# Anthropic model name - see shared/config.py's anthropic_text_model.
DEFAULT_MODEL = settings.anthropic_text_model or "claude-opus-4-8"
# asset_gen's relevance check and quality_gate's edit-coherence check are
# the only two callers of generate_json_vision - both a short "does this
# image match this text, yes/no + one sentence" judgment, called up to
# ~150 times per video (per-scene x per-candidate). That volume on
# Opus-tier pricing is real money for a task Haiku is well suited to;
# switched here after finding the Anthropic account had actually run out
# of credit mid-session. Bump back to an Opus-tier model if relevance
# quality regresses in practice.
DEFAULT_VISION_MODEL = "claude-haiku-4-5-20251001"


class LLMClient:
    def __init__(self, api_key: str | None = None):
        self._routed = bool(settings.anthropic_base_url)
        routed = self._routed
        self._client = AsyncAnthropic(
            api_key=api_key or (settings.anthropic_proxy_api_key if routed else settings.anthropic_api_key),
            base_url=settings.anthropic_base_url or None,
        )
        # generate_json_vision always goes direct to Anthropic with the
        # real key, regardless of anthropic_base_url - see shared/
        # config.py's anthropic_base_url comment for why (no free/cheap
        # vision model tested so far reliably honors json_schema output
        # together with image input). Deliberately a second client, not
        # a shared one, so the proxy token above is never sent to real
        # Anthropic and the real key is never sent to the proxy.
        #
        # base_url is explicit here, not omitted - the anthropic SDK
        # itself falls back to the ANTHROPIC_BASE_URL *environment
        # variable* whenever the kwarg isn't passed (see anthropic/
        # _client.py: "base_url precedence: kwarg > ANTHROPIC_BASE_URL >
        # profile config"), so simply not passing base_url here still
        # silently routed this "always direct" client through the proxy
        # once that env var was set process-wide. Found live 2026-08-19:
        # quality_gate's edit-coherence check was failing every run with
        # an FCC-branded error ("NVIDIA_NIM_API_KEY is not set..."), not
        # a Google/Anthropic one - the tell that this client was hitting
        # the proxy despite the code never asking it to.
        self._vision_client = AsyncAnthropic(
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
        return json.loads(text)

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
        return json.loads(match.group(1) if match else text)

    async def generate_json_vision(
        self,
        prompt: str,
        images: list[tuple[bytes, str]],
        schema: dict,
        system: str | None = None,
        model: str = DEFAULT_VISION_MODEL,
        max_tokens: int = 1024,
    ) -> dict:
        """Same contract as generate_json, plus one or more images. `images`
        is a list of (raw_bytes, media_type) pairs, e.g. (png_bytes,
        "image/png") - used by asset_gen's stock-relevance check and
        quality_gate's edit-coherence check (see docs/adr/0019).

        No `thinking`/`effort` here (unlike generate/generate_json) - this
        always runs on DEFAULT_VISION_MODEL (Haiku, for cost), which errors
        with "adaptive thinking is not supported on this model" if sent.
        Found in production: every relevance-check candidate was failing
        closed on that 400, silently forcing 100% AI-generated fallback and,
        worse, burning the retry budget badly enough that asset_gen jobs
        blew past job_timeout and never reached ASSETS_READY."""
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

        response = await self._vision_client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system or "",
            output_config={"format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        return json.loads(text)
