"""NVIDIA build (build.nvidia.com) as a direct, second transport.

Every model call in this repo currently goes through one free-claude-code
proxy, which makes that proxy a single point of failure for the entire
pipeline - and on 2026-09-02 the model it was configured to route to
(`anthropic/deepseek/deepseek-v4-flash`) had an empty balance, so every
generate_json call in every service opened with a guaranteed 402.

The sibling coach-app repo solves the same problem by skipping the proxy
entirely: build.nvidia.com serves an OpenAI-compatible endpoint against a
free `nvapi-` key. This module is that approach, ported. Four details
carried over from coach-app's openai_client.py, each learned the hard way
there - the comments below say what breaks without them.

Configured (nvidia_api_key set) it becomes the *first* link in the model
chain, with the proxy models kept behind it. That is deliberate: two
independent transports, so neither an empty proxy balance nor an
unreachable proxy can stop the pipeline the way one already did.
Unconfigured, this module is inert and nothing changes.
"""

import asyncio
import base64
import logging

from shared.config import settings

logger = logging.getLogger(__name__)

# Chain entries carrying this prefix are served here rather than through
# the Anthropic-shaped proxy client. Proxy ids all start with
# "anthropic/", so the two namespaces cannot collide.
DIRECT_PREFIX = "nvidia:"

BASE_URL = "https://integrate.api.nvidia.com/v1"

# NVIDIA's free endpoint intermittently returns 404 and 500 for requests
# that are perfectly valid, and succeeds on an immediate retry - coach-app
# saw a 404 on the second round of a tool loop whose first round had just
# worked. The OpenAI SDK does not retry 404 at all, so retries are done
# here and the SDK's own are disabled.
#
# Two, not coach-app's six: that is a chat app where one call is the whole
# turn and the user is waiting, so retrying hard beats failing. Here every
# call sits inside a queued job that has a whole fallback chain behind it,
# and each attempt can burn the full nvidia_timeout - six attempts would
# mean twelve minutes of one model before the next one is even tried.
# Falling through fast is the better trade when there is somewhere to fall.
RETRY_ATTEMPTS = 2


def is_direct(model: str) -> bool:
    return model.startswith(DIRECT_PREFIX)


def strip_prefix(model: str) -> str:
    return model[len(DIRECT_PREFIX):] if is_direct(model) else model


def configured() -> bool:
    """Whether direct NVIDIA calls can be made at all.

    The chain filters its nvidia: entries out when this is False, so an
    unconfigured deployment never attempts a call that is certain to 401
    - it behaves exactly as it did before this module existed.
    """
    return bool(settings.nvidia_api_key)


class NvidiaDirectClient:
    """Minimal OpenAI-compatible client for build.nvidia.com.

    Deliberately not a general OpenAI adapter: this repo only ever asks
    for JSON (text or text+image), never tool calls, so the schema is
    spelled out in the prompt exactly as the proxy path already does and
    no JSON Schema is ever sent to the API. That side-steps NIM's
    rejection of boolean subschemas (`additionalProperties: false`, which
    every schema in this repo sets) without needing coach-app's schema
    sanitiser.
    """

    def __init__(self) -> None:
        from openai import AsyncOpenAI  # imported lazily: unconfigured deployments need no dependency

        # A finite timeout matters: some hosted reasoning models think for
        # minutes or hang outright, and the SDK default is 10 minutes -
        # long enough to blow an arq job_timeout on its own.
        self._client = AsyncOpenAI(
            base_url=settings.nvidia_base_url or BASE_URL,
            api_key=settings.nvidia_api_key,
            timeout=settings.nvidia_timeout,
            max_retries=0,
        )

    def _extra_body(self, model: str) -> dict:
        """Turn NIM's reasoning pass off.

        Without this, nemotron-class models spend 25s+ reasoning and then
        leak the chain-of-thought into the reply. Leaked reasoning is not
        just slow here, it is fatal: this repo parses the reply as JSON,
        and prose wrapped around (or instead of) the object is exactly the
        "no JSON object in response" failure that has taken out
        quality_gate and asset_gen runs before.

        Vision models reject these kwargs outright, so they are only sent
        on the text path.
        """
        if not settings.nvidia_disable_thinking:
            return {}
        return {"chat_template_kwargs": {"thinking": False, "enable_thinking": False}}

    async def _create(self, **kwargs) -> str:
        from openai import (
            APIConnectionError,
            APITimeoutError,
            InternalServerError,
            NotFoundError,
            RateLimitError,
        )

        transient = (
            NotFoundError,       # NVIDIA returns this transiently; the SDK never retries it
            InternalServerError,
            APIConnectionError,
            APITimeoutError,
            RateLimitError,
        )
        last_exc: Exception | None = None
        for attempt in range(RETRY_ATTEMPTS):
            try:
                completion = await self._client.chat.completions.create(**kwargs)
                return (completion.choices[0].message.content or "").strip()
            except transient as exc:
                last_exc = exc
                logger.warning(
                    "nvidia_client: transient %s (attempt %d/%d)",
                    type(exc).__name__, attempt + 1, RETRY_ATTEMPTS,
                )
                if attempt < RETRY_ATTEMPTS - 1:
                    await asyncio.sleep(min(1.5 * (attempt + 1), 4))
        raise last_exc

    async def complete_json(
        self, prompt: str, system: str, model: str, max_tokens: int
    ) -> str:
        """Returns the raw reply text; the caller parses it leniently."""
        return await self._create(
            model=strip_prefix(model),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
            max_tokens=max_tokens,
            temperature=settings.nvidia_temperature,
            extra_body=self._extra_body(model),
        )

    async def complete_json_vision(
        self, prompt: str, images: list[tuple[bytes, str]], system: str,
        model: str, max_tokens: int,
    ) -> str:
        content: list[dict] = [{"type": "text", "text": prompt}]
        for image_bytes, media_type in images:
            encoded = base64.b64encode(image_bytes).decode("ascii")
            content.append({
                "type": "image_url",
                "image_url": {"url": f"data:{media_type};base64,{encoded}"},
            })
        # No extra_body: vision models reject the NIM thinking kwargs.
        return await self._create(
            model=strip_prefix(model),
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            max_tokens=max_tokens,
            temperature=settings.nvidia_temperature,
        )
