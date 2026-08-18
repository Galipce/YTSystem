"""Claude API wrapper for idea_gen/script_gen (M2). Adapter pattern per
CLAUDE.md section 6 — model choice lives in config/models.yaml, callers
never construct requests by hand.
"""

import base64
import json

from anthropic import AsyncAnthropic

from shared.config import settings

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
        routed = bool(settings.anthropic_base_url)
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
        self._vision_client = AsyncAnthropic(api_key=api_key or settings.anthropic_api_key)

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
