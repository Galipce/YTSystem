"""claude_text - the one place the Claude Code CLI runs (spec 0003, ADR 0023).

Every text request of the pipeline on TEXT_PROVIDER=claude_code arrives here,
so one semaphore is the system-wide concurrency limit and the subscription
token lives in this container only. Before the CLI starts: the token must be
set, no usage-limit pause may hold, and today's allowance must have room. Every
attempt handed to the CLI is counted.

Run: uvicorn services.claude_text.main:create_app --factory --host 0.0.0.0 --port 8100
Internal network only - no published port.
"""

import asyncio
import logging
import math
import os
import tempfile
from collections.abc import Callable, Mapping
from typing import Literal
from datetime import datetime, timedelta, timezone

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from services.claude_text import runner
from shared.config import settings
from shared.llm_allowance import Allowance, AllowanceExhausted, SubscriptionPaused

logger = logging.getLogger(__name__)

PAUSE_WITHOUT_RESET = timedelta(hours=1)
# One image per request - the contact sheet is all spec 0005 sends - so a
# request's images can never add up past the CLI's 10 MB piped-stdin cap
# (review round 2, L-2).
MAX_IMAGES = 1
MAX_IMAGE_BASE64 = 8_000_000  # ~6 MB of image
EFFORTS = ("low", "medium", "high", "xhigh", "max")


class ApiKeyPresent(RuntimeError):
    """ANTHROPIC_API_KEY in this container would bill the API, not the subscription."""


class ImageIn(BaseModel):
    """One image (spec 0005), validated before anything is counted (review round 1, L-4)."""

    media_type: Literal["image/jpeg", "image/png", "image/webp", "image/gif"]
    data: str = Field(min_length=1, max_length=MAX_IMAGE_BASE64)


class GenerateRequest(BaseModel):
    prompt: str
    system: str | None = None
    json_schema: dict | None = Field(default=None, alias="schema")
    effort: str = "low"
    # Spec 0005: [{"media_type": "image/jpeg", "data": "<base64>"}]
    images: list[ImageIn] | None = Field(default=None, max_length=MAX_IMAGES)
    # Spec 0010: a longer limit for one request, capped by CLAUDE_CALL_TIMEOUT_MAX_S.
    # A non-finite value is refused in the handler before anything is counted (review round 1,
    # L-1); pydantic's own finite check cannot be used: FastAPI's 422 body echoes the input and
    # NaN is not JSON.
    time_limit_s: float | None = None
    # Spec 0030: the CLI may search the web (and nothing else); the reply then has "searched",
    # the addresses its searches returned.
    web_search: bool = False


def _run_limit(requested: float | None) -> float:
    """The CLI run's time limit: the default without a request, else the request floored at 1 s
    and capped at `claude_call_timeout_max_s` (spec 0010, CB-1)."""
    if requested is None:
        return float(settings.claude_call_timeout_s)
    return min(max(float(requested), 1.0), float(settings.claude_call_timeout_max_s))


def _refusal(status: int, kind: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"kind": kind, "message": message})


def create_app(
    *,
    starter: runner.Starter | None = None,
    allowance: Allowance | None = None,
    env: Mapping[str, str] | None = None,
    now: Callable[[], datetime] | None = None,
) -> FastAPI:
    host_env = os.environ if env is None else env
    if host_env.get("ANTHROPIC_API_KEY"):
        raise ApiKeyPresent(
            "ANTHROPIC_API_KEY is set in claude_text's environment - with it `claude -p` bills the "
            "Anthropic API instead of the subscription (ADR 0023). Remove it from .env."
        )
    start = starter or runner.run_process
    usage = allowance or Allowance()
    clock = now or (lambda: datetime.now(timezone.utc))
    workdir = host_env.get("CLAUDE_TEXT_WORKDIR") or tempfile.gettempdir()
    turn = asyncio.Semaphore(max(1, int(settings.claude_max_concurrent)))

    app = FastAPI(title="claude_text", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    @app.post("/generate")
    async def generate(request: GenerateRequest, http: Request):
        token = settings.claude_code_oauth_token
        if not token:
            return _refusal(
                503, "missing_token",
                "CLAUDE_CODE_OAUTH_TOKEN is not set - run `claude setup-token` and put the token in "
                ".env; no other provider is used instead",
            )
        if request.time_limit_s is not None and not math.isfinite(request.time_limit_s):
            return _refusal(422, "invalid_request", "time_limit_s must be a finite number of seconds")
        if request.web_search and request.images:
            return _refusal(422, "invalid_request", "web_search and images cannot be combined")
        searched: list[dict] = []

        async def starting(argv, stdin, env, cwd, timeout):
            outcome = await start(argv, stdin, env, cwd, timeout)
            if request.web_search:
                searched.extend(runner.found_sources(outcome.stdout))
            return outcome

        effort = request.effort if request.effort in EFFORTS else "low"
        async with turn:
            # uvicorn keeps running a request whose client has gone; a caller that
            # gave up while waiting must not cost a CLI run nor an allowance slot
            # (review round 1, M-1).
            if await http.is_disconnected():
                return _refusal(503, "temporary", "the caller disconnected before its turn")
            try:
                await usage.ensure_open()
            except SubscriptionPaused as exc:
                return _refusal(429, "paused", str(exc))
            except AllowanceExhausted as exc:
                return _refusal(429, "allowance", str(exc))
            await usage.count()
            try:
                result = await runner.run_once(
                    starting,
                    prompt=request.prompt,
                    system=request.system,
                    schema=request.json_schema,
                    effort=effort,
                    model=settings.claude_text_model,
                    token=token,
                    timeout=_run_limit(request.time_limit_s),
                    now=clock(),
                    host_env=host_env,
                    cwd=workdir,
                    images=[i.model_dump() for i in request.images] if request.images else None,
                    web_search=request.web_search,
                )
            except runner.UsageLimit as exc:
                until = exc.reset_at if exc.reset_at and exc.reset_at > clock() else clock() + PAUSE_WITHOUT_RESET
                await usage.pause(until, str(exc))
                return _refusal(429, "usage_limit", f"Claude subscription usage limit reached: {exc}")
            except runner.SignInFailed as exc:
                return _refusal(
                    401, "sign_in",
                    f"Claude Code sign-in failed ({exc}) - renew the token with `claude setup-token`",
                )
            except runner.InvalidAnswer as exc:
                return _refusal(502, "invalid_answer", str(exc))
            except runner.CliError as exc:
                logger.warning("claude_text: temporary failure: %s", exc)
                return _refusal(503, "temporary", str(exc))
        return {"result": result, "searched": searched} if request.web_search else {"result": result}

    return app
