"""Claude API wrapper for idea_gen/script_gen (M2). Adapter pattern per
CLAUDE.md section 6 — model choice lives in config/models.yaml, callers
never construct requests by hand.
"""

import json

from anthropic import AsyncAnthropic

from shared.config import settings

DEFAULT_MODEL = "claude-opus-4-8"


class LLMClient:
    def __init__(self, api_key: str | None = None):
        self._client = AsyncAnthropic(api_key=api_key or settings.anthropic_api_key)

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
