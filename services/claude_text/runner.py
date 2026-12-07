"""Runs the unmodified Claude Code CLI once, in print mode, on the owner's
subscription (spec 0003, ADR 0023).

Terms (ADR 0023): never `--bare` (it ignores the subscription token), never the
Agent SDK, and no ANTHROPIC_API_KEY in the CLI's environment - in -p mode an
API key silently replaces the subscription. The CLI gets a minimal, allow-listed
environment, no tools, no MCP servers and no saved sessions.

The process starter is injected so tests never start the CLI.
"""

import asyncio
import json
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

CLI = "claude"
DEFAULT_SYSTEM = "You are a careful writing assistant. Answer with exactly what is asked."

# Only these host variables reach the CLI; every secret of the pipeline stays out.
_PASS_ENV = ("PATH", "HOME", "LANG", "LC_ALL", "TZ", "TMPDIR")
_FIXED_ENV = {
    # One attempt inside the CLI: our client's two attempts stay the only ones,
    # and each is counted against the daily allowance (spec 0003, requirement 5).
    "MAX_STRUCTURED_OUTPUT_RETRIES": "1",
    "DISABLE_AUTOUPDATER": "1",
    "DISABLE_TELEMETRY": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
}

# Messages from the CLI docs (code.claude.com/docs/en/errors), pinned in tests.
_USAGE_LIMIT_RE = re.compile(
    r"hit your (?:session |weekly |usage |five-hour |5-hour )?limit|usage limit reached", re.IGNORECASE
)
_SIGN_IN_RE = re.compile(
    r"invalid (?:api key|bearer token|oauth token|x-api-key)|oauth token (?:has )?expired|token has expired"
    r"|please run /login|not logged in|authentication_error|unauthorized",
    re.IGNORECASE,
)
_EPOCH_RE = re.compile(r"\|(\d{10})\b")
_RESET_AT_RE = re.compile(
    r"resets\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([^)]+)\))?", re.IGNORECASE
)


@dataclass(frozen=True)
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str


Starter = Callable[[list[str], bytes, dict, str, float], Awaitable[ProcessResult]]


class CliError(Exception):
    kind = "temporary"


class TemporaryFailure(CliError):
    kind = "temporary"


class SignInFailed(CliError):
    kind = "sign_in"


class InvalidAnswer(CliError):
    kind = "invalid_answer"


class UsageLimit(CliError):
    kind = "usage_limit"

    def __init__(self, message: str, reset_at: datetime | None):
        super().__init__(message)
        self.reset_at = reset_at


def build_argv(model: str, system: str | None, schema: dict | None, effort: str) -> list[str]:
    argv = [
        CLI, "-p",
        "--model", model,
        "--output-format", "json",
        "--tools", "",
        "--strict-mcp-config",
        "--no-session-persistence",
        "--system-prompt", system or DEFAULT_SYSTEM,
        "--effort", effort,
    ]
    if schema is not None:
        argv += ["--json-schema", json.dumps(schema)]
    return argv


def build_env(host_env: Mapping[str, str], token: str) -> dict[str, str]:
    env = {name: host_env[name] for name in _PASS_ENV if host_env.get(name)}
    env.update(_FIXED_ENV)
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    return env


def parse_reset(text: str, now: datetime) -> datetime | None:
    """The reset time a usage-limit message names, as UTC; None when it names
    none we can read (the caller then pauses for one hour)."""
    match = _EPOCH_RE.search(text)
    if match:
        return datetime.fromtimestamp(int(match.group(1)), tz=timezone.utc)
    match = _RESET_AT_RE.search(text)
    if not match:
        return None
    hour, minute = int(match.group(1)), int(match.group(2) or 0)
    meridiem = (match.group(3) or "").lower()
    if meridiem == "pm" and hour < 12:
        hour += 12
    elif meridiem == "am" and hour == 12:
        hour = 0
    if hour > 23 or minute > 59:
        return None
    zone = timezone.utc
    if match.group(4):
        try:
            zone = ZoneInfo(match.group(4).strip())
        except (ZoneInfoNotFoundError, ValueError):
            zone = timezone.utc
    local_now = now.astimezone(zone)
    reset = local_now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if reset <= local_now:
        reset += timedelta(days=1)
    return reset.astimezone(timezone.utc)


def _classify(text: str, now: datetime) -> CliError:
    snippet = " ".join(text.split())[:300] or "no output"
    if _USAGE_LIMIT_RE.search(text):
        return UsageLimit(snippet, parse_reset(text, now))
    if _SIGN_IN_RE.search(text):
        return SignInFailed(snippet)
    return TemporaryFailure(snippet)


async def run_once(
    starter: Starter,
    *,
    prompt: str,
    system: str | None,
    schema: dict | None,
    effort: str,
    model: str,
    token: str,
    timeout: float,
    now: datetime,
    host_env: Mapping[str, str] | None = None,
    cwd: str = ".",
) -> str | dict:
    """One CLI run. Returns the text, or the structured output when a schema
    is given; raises a CliError subclass naming what went wrong."""
    argv = build_argv(model, system, schema, effort)
    env = build_env(host_env or {}, token)
    try:
        result = await starter(argv, prompt.encode("utf-8"), env, cwd, timeout)
    except (asyncio.TimeoutError, TimeoutError):
        raise TemporaryFailure(f"claude -p ran past its time limit of {timeout:.0f}s and was stopped")
    except OSError as exc:  # binary missing, cannot fork
        raise TemporaryFailure(f"claude -p could not start: {exc}")

    try:
        data = json.loads(result.stdout)
    except ValueError:
        data = None
    if not isinstance(data, dict):
        data = None
    text = str(data.get("result") or "") if data else ""
    failed = (
        result.returncode != 0
        or data is None
        or bool(data.get("is_error"))
        or data.get("subtype") not in (None, "success")
    )
    if failed:
        raise _classify("\n".join(part for part in (text, result.stdout if data is None else "", result.stderr) if part), now)

    if schema is None:
        return text
    structured = data.get("structured_output")
    if not isinstance(structured, dict):
        raise InvalidAnswer(f"no structured output in the answer: {' '.join(text.split())[:200]}")
    return structured


async def run_process(argv: list[str], stdin: bytes, env: dict, cwd: str, timeout: float) -> ProcessResult:
    """The real starter: one CLI process, killed when it runs past `timeout`."""
    proc = await asyncio.create_subprocess_exec(
        *argv,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
        cwd=cwd,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(stdin), timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError):
        proc.kill()
        await proc.wait()
        raise
    return ProcessResult(proc.returncode, out.decode("utf-8", "replace"), err.decode("utf-8", "replace"))
