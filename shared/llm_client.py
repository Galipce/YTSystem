"""Claude API wrapper for idea_gen/script_gen (M2). Adapter pattern per
CLAUDE.md section 6 — model choice lives in config/models.yaml, callers
never construct requests by hand.
"""

import asyncio
import base64
import json
import logging
import re

import httpx

from anthropic import (
    APIConnectionError,
    AsyncAnthropic,
    ContractSpendLimitReachedError,
    EnforcedSpendLimitReachedError,
    InternalServerError,
    RampLimitExceededError,
    RateLimitError,
    RequestTimeoutError,
)

from shared import llm_spend, nvidia_client
from shared.nvidia_client import NvidiaDirectClient
from shared.config import settings

logger = logging.getLogger(__name__)

# Matches the trailing ```json fenced block used by ROUTED_JSON_REMINDER
# below - same extraction pattern already proven in this project's sibling
# repo (ambiance-pipeline's seo_generator.py).
_JSON_BLOCK_RE = re.compile(r"```json\s*(\{.*?\})\s*```", re.DOTALL)


def _loads_lenient(text: str) -> dict:
    """Pulls the JSON object out of a response that may be wrapped in prose.

    The reminder asks for one fenced block and nothing else, and the
    fenced path above handles the models that comply. The free models do
    not always comply, and when they don't, parsing the whole reply
    fails on whatever they wrapped it in - seen live 2026-08-28 in
    quality_gate's edit-coherence check as "Extra data: line 1 column 5"
    and "Expecting value: line 1 column 1" on all three attempts, which
    disabled the gate for the whole run even though the model had
    actually answered.

    raw_decode reads one value and stops, so it tolerates trailing
    commentary; scanning to the first brace tolerates a leading preamble.
    A reply with no JSON at all still raises, which is what we want -
    that is a genuinely useless answer, not a formatting quirk.
    """
    text = text.strip()
    match = _JSON_BLOCK_RE.search(text)
    if match:
        return json.loads(match.group(1), strict=False)

    decoder = json.JSONDecoder(strict=False)
    start = text.find("{")
    if start == -1:
        raise json.JSONDecodeError("no JSON object in response", text or "", 0)
    body = text[start:]
    try:
        return decoder.raw_decode(body)[0]
    except ValueError:
        return decoder.raw_decode(_repair_bare_values(body))[0]


# A value position: right after a colon (optionally spaced), or after an
# opening bracket or comma inside an array.
_BARE_VALUE_RE = re.compile(r'(?<=[:\[,])(\s*)(True|False|None|Yes|No|yes|no|true|false|null)(\s*)(?=[,}\]])')
_PY_TO_JSON = {"True": "true", "False": "false", "None": "null"}


def _repair_bare_values(text: str) -> str:
    """Rewrite the unquoted values free models put in value positions.

    They answer a boolean field with Python's `True`/`False`/`None`, or
    with a bare `no`, none of which is JSON - seen live 2026-09-02 as
    "Expecting value: line 1 column 12 (char 11)", which is the offset
    right after `{"passes": `. A whole relevance check then fell through
    the entire vision chain, and one such check was measured at 473s.

    Only value positions are touched (after a colon, or after `[`/`,`
    inside an array), and only this fixed set of tokens, so prose inside
    a string - "the image shows no people" - is never rewritten.
    """
    def sub(match: re.Match) -> str:
        lead, token, trail = match.group(1), match.group(2), match.group(3)
        if token in _PY_TO_JSON:
            return f"{lead}{_PY_TO_JSON[token]}{trail}"
        if token in {"true", "false", "null"}:
            return match.group(0)      # already valid JSON, leave it alone
        return f'{lead}"{token}"{trail}'   # bare yes/no -> a string the caller coerces

    return _BARE_VALUE_RE.sub(sub, text)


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

# Free vision models are individually unreliable, and which one is
# healthy changes week to week - nemotron-nano-12b-v2-vl was the one
# that worked until it reached EOL on 2026-08-26, and the configured
# replacement (llama-3.2-11b-vision) answers but is small enough that it
# regularly emits truncated or non-JSON output ("Unterminated string",
# "no JSON object in response") - three attempts against that one model
# disabled quality_gate's edit-coherence check for a whole run.
#
# Retrying the same weak model does not help; asking a different one
# does. Ordered strongest-first after the configured model, skipping
# duplicates. Same escalation shape already proven for text in the
# sibling VidPulse repo.
# Same escalation for text. Retrying one model three times does not help
# when the proxy's upstream connection is what broke: on 2026-08-28 an
# asset_gen job died on 502 "Provider request failed unexpectedly ...
# ConnectionResetError" after exhausting all three attempts against the
# same model, with seven more 502s in the same half hour. A different
# model routes through a different provider and usually answers.
# Alternating providers, deliberately - never two of the same in a row.
#
# This has now failed twice in one day, in both directions. On the morning
# of 2026-08-30 every nvidia_nim model timed out while open_router
# answered, so the chain was moved wholly onto open_router. By that night
# open_router had run out of credit (402 on every model, including the
# configured default) while nvidia_nim was serving again - and because the
# whole chain sat on one provider, idea_gen and thumbnail_gen simply
# stopped, with no new videos entering the pipeline at all.
#
# A fallback chain whose entries share a failure domain is not a fallback
# chain. Whatever is measured fastest today, keep the providers
# interleaved so a whole-provider outage always has somewhere to go.
#
# All verified live through this proxy before being listed; timings from
# 2026-08-30 21:00 UTC.
# Probed live 2026-09-11, every entry, through this proxy:
#
#   gpt-oss-20b      timed out at 90s
#   deepseek-v4-flash  402, OpenRouter balance exhausted
#   gpt-oss-120b     410 Gone - "reached its end of life on
#                    2026-09-03T08:00:00Z". Removed: a dead model is not a
#                    fallback, it is two guaranteed failed attempts every
#                    time the chain walks past it.
#   qwen3-235b       402, same balance
#
# So the routed half of this chain is currently unusable end to end, and
# what actually answers is the direct NVIDIA entry that leads it
# (nemotron-3-super-120b, verified working the same day). The two 402s
# clear the moment OpenRouter is funded, which is why they stay.
# Reordered when the 120b came out: with three entries and two of them on
# open_router, the NIM one has to sit between them or the chain ends on
# two same-provider attempts in a row - the exact shape a provider-wide
# outage turns into wasted round trips. Putting the fast-failing entry
# first also helps: deepseek returns its 402 in 0.4s, where gpt-oss-20b
# spent 90s timing out on the day this was measured.
TEXT_FALLBACK_MODELS = [
    "anthropic/open_router/deepseek/deepseek-v4-flash",     # 1.7s when funded
    "anthropic/nvidia_nim/openai/gpt-oss-20b",              # 6.6s when healthy
    "anthropic/open_router/qwen/qwen3-235b-a22b",           # 3.6s when funded
]

# Same alternating-provider rule as the text chain above, and the same
# lesson learned the same way: a chain is only a fallback if its entries
# can fail independently.
#
# nemotron-nano-12b-v2-vl is gone for good - the proxy now answers 410
# "reached its end of life on 2026-08-26" - so it is removed rather than
# left as dead weight the chain has to walk past.
#
# Not listed, and why: qwen3-vl-*-thinking reject the call with "Reasoning
# is mandatory for this endpoint and cannot be disabled", which collides
# with the no-thinking prefix these routed calls need; gemma-3-12b and the
# configured llama-3.2-11b both fail on this pipeline's requests.
#
# Verified live 2026-08-30 21:00 UTC; open_router entries were verified
# earlier the same day and are 402 only while that account is unfunded.
VISION_FALLBACK_MODELS = [
    # The 90b was here at "12.4s" and is gone, which is worth stating
    # rather than leaving a gap: on 2026-09-08 it hung for exactly 30
    # minutes before its own timeout fired, twice, inside a check that
    # retries three times - 90 minutes of a single-slot stage to reach no
    # verdict. That morning's benchmark had it timing out at 180s on one
    # frame, direct. A chain entry that only burns the clock is worse
    # than no entry.
    "anthropic/open_router/meta-llama/llama-4-maverick",        # 5.8s when funded
    "anthropic/open_router/google/gemma-4-31b-it",              # 16.2s when funded
]


def _model_chain(first: str, fallbacks: list[str], direct: str = "") -> list[str]:
    """Ordered, de-duplicated chain, direct-NVIDIA first when available.

    `direct` leads because it is a different transport, not merely a
    different model: everything else in the chain reaches its provider
    through one free-claude-code proxy, so a proxy that is unreachable -
    or pointed at an unfunded model, as on 2026-09-02 - takes out every
    entry behind it at once. When NVIDIA is not configured the entry is
    dropped rather than attempted, so an unconfigured deployment behaves
    exactly as it did before.
    """
    lead = [f"{nvidia_client.DIRECT_PREFIX}{direct}"] if direct and nvidia_client.configured() else []
    seen, chain = set(), []
    for m in [*lead, first, *fallbacks]:
        if m and m not in seen:
            seen.add(m)
            chain.append(m)
    return chain


def _split_models(value: str) -> list[str]:
    """De-duplicated, whitespace-stripped. These lists are hand-edited in
    the Dokploy panel, where `a, b` is how a person writes a list and a
    repeated entry is an easy typo - an unstripped " b" is a model ID
    that 404s, and a duplicate pays the same failing model twice."""
    seen, out = set(), []
    for model in value.split(","):
        model = model.strip()
        if model and model not in seen:
            seen.add(model)
            out.append(model)
    return out


def _direct_vision_models(image_count: int = 1) -> list[str]:
    """The configured direct vision models that can take this many images.

    Most of these NIM endpoints accept exactly one image and reject the
    rest of the request outright, so for quality_gate's six-frame
    coherence check they are not fallbacks at all - just a guaranteed
    failed round trip that buries the real error in the log.
    """
    models = _split_models(settings.nvidia_vision_models)
    if image_count <= 1:
        return models
    allowed = set(_split_models(settings.nvidia_vision_multi_image_models))
    return [m for m in models if m in allowed]


def _vision_chain(first: str, image_count: int = 1) -> list[str]:
    """Every direct model leads, in configured order, then the proxy.

    One direct entry was not enough: the models differ in both speed and
    care (see settings.nvidia_vision_models), and any single free
    endpoint can start timing out on any given day - which is exactly
    what took the whole check out on 2026-09-02. Several, ordered
    best-first, means a bad day for one costs seconds rather than the
    check.
    """
    lead = (
        [nvidia_client.DIRECT_PREFIX + m for m in _direct_vision_models(image_count)]
        if nvidia_client.configured() else []
    )
    seen, chain = set(), []
    for m in [*lead, first, *VISION_FALLBACK_MODELS]:
        if m and m not in seen:
            seen.add(m)
            chain.append(m)
    return chain


# Matched against the exception text. Each marker is specific enough not
# to collide with an unrelated message: a bare "402" would match the
# character offset in a JSON parse error ("line 70 column 177 (char
# 6010)"), so the status code is only matched in the form the SDK
# actually prints it.
_PERMANENT_ERROR_MARKERS = (
    "billing_error",
    "insufficient balance",
    "requires payment",
    "error code: 402",
    "invalid_api_key",
    "authentication_error",
)


def _is_permanent(exc: Exception) -> bool:
    """Whether asking this same model again is pointless.

    An unfunded or misconfigured model fails identically every time, so
    the second attempt and the 2s sleep before it are pure delay. Found
    live 2026-09-02: ANTHROPIC_TEXT_MODEL pointed at a deepseek model
    with no credit, so *every* generate_json call in every service - and
    there are several per video - opened by burning two guaranteed 402s
    before the chain could reach a model that answers.

    Deliberately narrow. Rate limits (429), timeouts and 5xx are all
    genuinely transient and keep both attempts; only billing and auth
    failures, which no amount of retrying resolves, are treated as
    permanent. The model is skipped, never the whole chain - the next
    model routes through a different provider and usually answers.
    """
    text = str(exc).lower()
    return any(marker in text for marker in _PERMANENT_ERROR_MARKERS)


def _text_chain(first: str) -> list[str]:
    return _model_chain(first, TEXT_FALLBACK_MODELS, settings.nvidia_text_model)


ANTHROPIC_API_URL = "https://api.anthropic.com"


class MissingAnthropicKey(RuntimeError):
    """TEXT_PROVIDER=anthropic without ANTHROPIC_API_KEY (spec 0002, AC-8)."""


class ClaudeRefusal(RuntimeError):
    """stop_reason == "refusal": asking the same prompt again will not help."""


# Subscription text path (TEXT_PROVIDER=claude_code, spec 0003): the
# claude_text service answers with a `kind`. These never clear on a retry:
# a missing token, today's allowance, a usage-limit pause, a failed sign-in.
_CLAUDE_CODE_PERMANENT = {"missing_token", "allowance", "paused", "usage_limit", "sign_in"}


class ClaudeCodeRefused(RuntimeError):
    """claude_text refused or failed for a reason a retry cannot fix (spec 0003)."""

    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind


class ClaudeCodeTemporary(RuntimeError):
    """claude_text unreachable, or the CLI crashed, timed out or was overloaded."""


class ClaudeCodeInvalidAnswer(ValueError):
    """The CLI answered without the structured output the schema asked for."""


# Claude text path (TEXT_PROVIDER=anthropic, spec 0002, requirement 7): an
# allow-list of what may get the second attempt; every other error fails at
# once. Anthropic answers "credit balance is too low" as a 400, a linked
# organisation's billing limit as a 402 - neither is listed. The account
# spend / ramp limits arrive as RateLimitError subclasses but never clear on
# retry, so they are carved out (review round 1, L-1).
_CLAUDE_NEVER_RETRY = (
    llm_spend.SpendCapReached,
    llm_spend.UnpricedModel,  # a ValueError, so it must win over the parse-failure rule
    ClaudeRefusal,
    MissingAnthropicKey,
    EnforcedSpendLimitReachedError,
    ContractSpendLimitReachedError,
    RampLimitExceededError,
)
_CLAUDE_RETRY = (
    RateLimitError,
    InternalServerError,  # 5xx, 529 overloaded
    RequestTimeoutError,  # 408
    APIConnectionError,  # incl. APITimeoutError
    ValueError,  # unparseable JSON or missing required keys (JSONDecodeError is a ValueError)
)


def _claude_retryable(exc: Exception) -> bool:
    return not isinstance(exc, _CLAUDE_NEVER_RETRY) and isinstance(exc, _CLAUDE_RETRY)


def _response_text(response) -> str:
    return "".join(block.text for block in response.content if block.type == "text")


def _require_schema_keys(result: dict, schema: dict) -> dict:
    """A reply missing required keys is not an answer, even though it
    parsed. Treat it like a failure so the chain moves on instead of
    handing the caller a dict that KeyErrors deeper in."""
    missing = [k for k in schema.get("required", []) if k not in result]
    if missing:
        raise ValueError(f"response missing required keys: {', '.join(missing)}")
    return result


# Spec 0030: the key under which a web_search answer carries the addresses really found.
SEARCHED = "_searched"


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
        # Built on first direct call, not here: a deployment without an
        # nvapi- key must not need the openai dependency at all.
        self._nvidia: NvidiaDirectClient | None = None

    # Claude text path (spec 0002). Its own client, built on first use with an
    # explicit base_url, so ANTHROPIC_BASE_URL (the proxy) can never capture it
    # - see the base_url note in __init__. Class-level defaults, so an instance
    # made without __init__ (several tests do) still has them.
    _text_client: AsyncAnthropic | None = None
    _spend: llm_spend.SpendLedger | None = None

    # Subscription path (spec 0003): tests swap in an in-process transport.
    _claude_code_transport: httpx.AsyncBaseTransport | None = None

    @property
    def _claude_text_mode(self) -> bool:
        return settings.text_provider == "anthropic"

    @property
    def _claude_code_mode(self) -> bool:
        return settings.text_provider == "claude_code"

    @staticmethod
    def _claude_code_wait(time_limit_s: float | None) -> float:
        """How long the caller waits for claude_text: the default wait, or a requested run limit
        plus the same queue margin a default request gets (spec 0010, CB-2)."""
        if time_limit_s is None:
            return settings.claude_wait_timeout_s
        return time_limit_s + (settings.claude_wait_timeout_s - settings.claude_call_timeout_s)

    async def _claude_code_once(
        self, prompt: str, system: str | None, schema: dict | None, effort: str,
        images: list[dict] | None = None, time_limit_s: float | None = None,
        web_search: bool = False, purpose: str = "text",
    ) -> str | dict:
        """One request to the claude_text service = one CLI attempt."""
        body = {"prompt": prompt, "system": system, "schema": schema, "effort": effort}
        if images:
            body["images"] = images
        if time_limit_s is not None:
            body["time_limit_s"] = time_limit_s
        if web_search:
            body["web_search"] = True
        if purpose != "text":
            body["purpose"] = purpose
        try:
            async with httpx.AsyncClient(
                transport=self._claude_code_transport, timeout=self._claude_code_wait(time_limit_s)
            ) as http:
                reply = await http.post(f"{settings.claude_text_url.rstrip('/')}/generate", json=body)
        except httpx.HTTPError as exc:
            raise ClaudeCodeTemporary(f"claude_text unreachable or too slow: {exc!r}") from exc
        if reply.status_code == 200:
            answer = reply.json()
            if web_search and isinstance(answer["result"], dict):
                return {**answer["result"], SEARCHED: answer.get("searched") or []}
            return answer["result"]
        if reply.status_code == 422:
            # FastAPI refused the request shape: our own bug, and no retry
            # fixes it - name it instead of calling it a provider failure
            # (spec 0005, review round 2, I-2).
            raise ClaudeCodeRefused("invalid_request", f"claude_text rejected the request: {reply.text[:300]}")
        try:
            detail = reply.json()
        except ValueError:
            detail = {}
        kind = detail.get("kind", "temporary")
        message = detail.get("message") or f"claude_text answered {reply.status_code}"
        if kind in _CLAUDE_CODE_PERMANENT:
            raise ClaudeCodeRefused(kind, message)
        if kind == "invalid_answer":
            raise ClaudeCodeInvalidAnswer(message)
        raise ClaudeCodeTemporary(message)

    async def _claude_code(
        self, prompt: str, system: str | None, schema: dict | None, effort: str,
        images: list[dict] | None = None, attempts: int = 2, time_limit_s: float | None = None,
        web_search: bool = False, purpose: str = "text",
    ) -> str | dict:
        """Two attempts, as on every other path; a refusal (ClaudeCodeRefused)
        fails at once. A JSON answer missing required keys counts as a failed
        attempt."""
        last_exc: Exception | None = None
        for attempt in range(attempts):
            try:
                result = await self._claude_code_once(
                    prompt, system, schema, effort, images, time_limit_s, web_search, purpose)
                if schema is None:
                    return result
                if not isinstance(result, dict):
                    raise ClaudeCodeInvalidAnswer("structured output is not a JSON object")
                return _require_schema_keys(result, schema)
            except (ClaudeCodeTemporary, ValueError) as exc:
                last_exc = exc
                logger.warning("llm_client: claude_code request failed (attempt %d/2): %s", attempt + 1, exc)
                if attempt == 0 and attempts > 1:
                    await asyncio.sleep(2)
        raise last_exc

    def _claude_text(self) -> tuple[AsyncAnthropic, str]:
        """The client and model for the Claude text path, or a clear error
        before anything is sent (spec 0002, AC-8)."""
        if not settings.anthropic_api_key:
            raise MissingAnthropicKey(
                "ANTHROPIC_API_KEY is not set - TEXT_PROVIDER=anthropic needs it; "
                "no other provider is used instead"
            )
        model = settings.claude_text_model
        llm_spend.require_priced(model)
        if self._text_client is None:
            self._text_client = AsyncAnthropic(api_key=settings.anthropic_api_key, base_url=ANTHROPIC_API_URL)
        return self._text_client, model

    async def _claude_create(self, **request):
        """One Claude text request under the monthly cap: refuse at the cap,
        send, then record the cost before anyone parses the answer - an
        answer we reject was still billed."""
        client, model = self._claude_text()
        ledger = self._spend or llm_spend.SpendLedger()
        self._spend = ledger
        await ledger.ensure_open()
        response = await client.messages.create(model=model, **request)
        cost = llm_spend.cost_usd(model, response.usage)
        try:
            await ledger.add(cost)
        except Exception as exc:
            # The answer is paid for: a ledger or alert failure must not turn
            # into a resend (review round 1, L-2). The cost is lost from the
            # month's total, so say exactly how much.
            logger.error("llm_client: spend ledger failed, $%s for %s not recorded: %s", cost, model, exc)
        if getattr(response, "stop_reason", None) == "refusal":
            raise ClaudeRefusal(f"{model} refused the request")
        return response

    async def _generate_json_claude(
        self, prompt: str, schema: dict, system: str | None, max_tokens: int, effort: str
    ) -> dict:
        """One model, no fallback chain (ADR 0022): only a transient error
        (_claude_retryable) gets one more attempt; anything else fails at once."""
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                response = await self._claude_create(
                    max_tokens=max_tokens,
                    system=system or "",
                    thinking={"type": "adaptive"},
                    output_config={"effort": effort, "format": {"type": "json_schema", "schema": schema}},
                    messages=[{"role": "user", "content": prompt}],
                )
                result = json.loads(_response_text(response), strict=False)
                return _require_schema_keys(result, schema)
            except Exception as exc:
                if not _claude_retryable(exc):
                    raise
                last_exc = exc
                logger.warning("llm_client: Claude generate_json failed (attempt %d/2): %s", attempt + 1, exc)
                if attempt == 0:
                    await asyncio.sleep(2)
        raise last_exc

    async def generate(
        self,
        prompt: str,
        system: str | None = None,
        model: str = DEFAULT_MODEL,
        max_tokens: int = 4096,
        effort: str = "high",
    ) -> str:
        if self._claude_code_mode:
            return await self._claude_code(prompt, system, None, effort)
        if self._claude_text_mode:
            response = await self._claude_create(
                max_tokens=max_tokens,
                system=system or "",
                thinking={"type": "adaptive"},
                output_config={"effort": effort},
                messages=[{"role": "user", "content": prompt}],
            )
            return _response_text(response)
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
        effort: str = "low",
        time_limit_s: float | None = None,
        web_search: bool = False,
        attempts: int = 2,
        purpose: str = "text",  # spec 0032: "scene" = the scene model, on claude_code only
    ) -> dict:
        # TEXT_PROVIDER=claude_code: the owner's subscription through the
        # claude_text service (spec 0003); `model` is ignored here too.
        # `time_limit_s` (spec 0010) only means something there; the other
        # providers never see it.
        if self._claude_code_mode:
            return await self._claude_code(
                prompt, system, schema, effort, attempts=attempts, time_limit_s=time_limit_s, web_search=web_search,
                purpose=purpose)
        if web_search:
            # Spec 0030: never a paid search, never an unchecked answer passed off as a checked one.
            raise ClaudeCodeRefused("invalid_request", "web_search needs TEXT_PROVIDER=claude_code")
        # TEXT_PROVIDER=anthropic: Claude only, `model` is ignored in favour
        # of CLAUDE_TEXT_MODEL (spec 0002). No caller passes one today.
        if self._claude_text_mode:
            return await self._generate_json_claude(prompt, schema, system, max_tokens, effort)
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
        # Two attempts per model, then the next model - rather than three
        # attempts at one. A transient blip is usually gone by the second
        # try; a provider that is actually down stays down however many
        # times the same model is asked (see TEXT_FALLBACK_MODELS).
        last_exc: Exception | None = None
        chain = _text_chain(model) if self._routed else [model]
        # NOTE: _is_permanent below skips the second attempt on errors a
        # retry cannot fix - see its docstring.
        for candidate in chain:
            for attempt in range(2):
                try:
                    return await self._generate_json_once(
                        prompt, schema, system, candidate, max_tokens, effort
                    )
                except Exception as exc:
                    last_exc = exc
                    logger.warning(
                        "llm_client: generate_json failed on %s (attempt %d/2): %s",
                        candidate, attempt + 1, exc,
                    )
                    if _is_permanent(exc):
                        break
                    if attempt == 0:
                        await asyncio.sleep(2)
            if candidate != chain[-1]:
                logger.warning("llm_client: giving up on %s, trying the next model", candidate)
        raise last_exc

    async def _generate_json_once(
        self, prompt: str, schema: dict, system: str | None, model: str, max_tokens: int, effort: str
    ) -> dict:
        if nvidia_client.is_direct(model):
            return await self._generate_json_direct(prompt, schema, system, model, max_tokens)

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

    def _json_reminder(self, schema: dict) -> str:
        """The exact-keys instruction both non-Anthropic paths depend on.

        Shared so the direct-NVIDIA transport gets the same wording that
        was tuned for the proxy - a routed model handed a JSON Schema
        renames keys and drops required fields (see
        _generate_json_routed), and that behaviour is a property of the
        model, not of how it was reached.
        """
        required = schema.get("required", [])
        return (
            "\n\nRespond with ONLY a single fenced ```json code block containing one JSON "
            "object. It must have EXACTLY these top-level keys, spelled exactly as shown, "
            f"no others, no renaming: {', '.join(required)}. Nothing before or after the "
            "fenced block."
        )

    async def _generate_json_direct(
        self, prompt: str, schema: dict, system: str | None, model: str, max_tokens: int
    ) -> dict:
        """build.nvidia.com, called directly - see shared/nvidia_client.py.

        Same prompt shape and same lenient parsing as the proxy path; only
        the transport differs. The schema is never sent, which also avoids
        NIM rejecting the boolean subschemas every schema here sets.
        """
        client = self._nvidia or NvidiaDirectClient()
        self._nvidia = client
        text = await client.complete_json(
            prompt=prompt,
            system=(system or "") + self._json_reminder(schema),
            model=model,
            max_tokens=max(max_tokens, 6000),
        )
        return _loads_lenient(text)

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
        reminder = self._json_reminder(schema)
        response = await self._client.messages.create(
            model=_no_thinking_model(model),
            max_tokens=max(max_tokens, 6000),
            system=(system or "") + reminder,
            messages=[{"role": "user", "content": prompt}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        return _loads_lenient(text)  # tolerates prose around the JSON

    async def generate_json_vision(
        self,
        prompt: str,
        images: list[tuple[bytes, str]],
        schema: dict,
        system: str | None = None,
        model: str = DEFAULT_VISION_MODEL,
        max_tokens: int = 1024,
        purpose: str = "text",
    ) -> dict:
        """Same contract as generate_json, plus one or more images. `images`
        is a list of (raw_bytes, media_type) pairs, e.g. (png_bytes,
        "image/png") - used by asset_gen's stock-relevance check and
        quality_gate's edit-coherence check (see docs/decisions/0019).

        No `thinking`/`effort` here on the direct-Anthropic path (unlike
        generate/generate_json) - DEFAULT_VISION_MODEL there is Haiku
        (for cost), which errors with "adaptive thinking is not supported
        on this model" if sent. Found in production: every relevance-check
        candidate was failing closed on that 400, silently forcing 100%
        AI-generated fallback and, worse, burning the retry budget badly
        enough that asset_gen jobs blew past job_timeout and never reached
        ASSETS_READY."""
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

        # VISION_PROVIDER=claude_code (spec 0005): the owner's subscription
        # through claude_text, one attempt per call - the caller (quality_gate)
        # already retries three times, and every attempt is counted against
        # the daily allowance. `model` is ignored for CLAUDE_TEXT_MODEL.
        if settings.vision_provider == "claude_code":
            encoded = [
                {"media_type": media_type, "data": base64.standard_b64encode(image_bytes).decode("ascii")}
                for image_bytes, media_type in images
            ]
            return await self._claude_code(prompt, system, schema, "low", images=encoded, attempts=1, purpose=purpose)

        if self._routed:
            # Walk the chain rather than retrying one weak model - see
            # VISION_FALLBACK_MODELS.
            last_exc: Exception | None = None
            chain = _vision_chain(model, len(images))
            for candidate in chain:
                try:
                    if nvidia_client.is_direct(candidate):
                        result = await self._generate_json_vision_direct(
                            images, prompt, schema, system, candidate, max_tokens
                        )
                    else:
                        result = await self._generate_json_vision_routed(
                            content, schema, system, candidate, max_tokens
                        )
                    return _require_schema_keys(result, schema)
                except Exception as exc:
                    last_exc = exc
                    logger.warning(
                        "llm_client: vision model %s unusable (%s) - %s",
                        candidate, exc,
                        "trying next" if candidate != chain[-1] else "chain exhausted",
                    )
            raise last_exc

        response = await self._client.messages.create(
            model=model,
            max_tokens=max_tokens,
            system=system or "",
            output_config={"format": {"type": "json_schema", "schema": schema}},
            messages=[{"role": "user", "content": content}],
        )
        text = "".join(block.text for block in response.content if block.type == "text")
        return json.loads(text, strict=False)  # see generate_json's strict=False comment

    def _compact_json_reminder(self, schema: dict) -> str:
        """The terse, example-led form small vision models need.

        _json_reminder was tuned for the proxy's larger text models and is
        several sentences long. meta/llama-3.2-11b-vision ignores it and
        answers in prose - the same "no JSON object in response" failure
        it gives through the proxy, which is why that model was written
        off as unusable. Measured against a real scene frame on
        2026-09-02: with the wording below it returns valid JSON in
        1.0-2.4s, against 45-170s for the 90b, which is the difference
        between relevance checking being affordable and not.
        """
        keys = ", ".join(schema.get("required", []))
        example = ", ".join(f'"{k}": "..."' for k in schema.get("required", []))
        return (
            "\n\nYou answer only with JSON. No explanation, no preamble.\n"
            f"Reply with exactly one JSON object, these keys only: {keys}.\n"
            f"Like this and nothing else: {{{example}}}"
        )

    async def _generate_json_vision_direct(
        self, images: list[tuple[bytes, str]], prompt: str, schema: dict,
        system: str | None, model: str, max_tokens: int,
    ) -> dict:
        """build.nvidia.com's vision models, called directly.

        Takes the raw images rather than the Anthropic-shaped `content`
        blocks built above, because the OpenAI dialect wants data: URIs -
        nvidia_client does that conversion.
        """
        client = self._nvidia or NvidiaDirectClient()
        self._nvidia = client
        # The instruction rides on the *user* turn, not the system prompt.
        # Measured against a real frame on 2026-09-02, three placements,
        # twice each: in the system prompt the 11b answers in prose every
        # time ("No, the image does not show a person at work...") - the
        # failure that had this model written off. Moved to the user turn,
        # behind the same full channel bar as system, it returns parseable
        # JSON in 1.5-8.8s. In both places it emits Python's `False`,
        # which is not JSON at all.
        #
        # This is not a latency fix dressed up as a correctness one: prose
        # fails _loads_lenient, which sends generate_json_vision on to the
        # 90b (45-170s) and then two 402s. The parse failure *was* the
        # latency.
        text = await client.complete_json_vision(
            prompt=prompt + self._compact_json_reminder(schema),
            images=images,
            system=system or "",
            model=model,
            max_tokens=max(max_tokens, 1024),
        )
        return _loads_lenient(text)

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
        return _loads_lenient(text)  # tolerates prose around the JSON
