"""Runs the unmodified Claude Code CLI once, in print mode, on the owner's
subscription (spec 0003, ADR 0023).

Terms (ADR 0023): never `--bare` (it ignores the subscription token), never the
Agent SDK, and no ANTHROPIC_API_KEY in the CLI's environment - in -p mode an
API key silently replaces the subscription. The CLI gets a minimal, allow-listed
environment, no tools, no MCP servers and no saved sessions. One exception (spec 0030): a request
that asks for web search gets the built-in WebSearch tool and nothing else - no page fetch, no
shell, no files - and its answer carries the addresses the searches really returned.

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
SEARCH_TOOL = "WebSearch"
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
    r"|please run /login|not logged in|authentication_error|unauthorized"
    # Seen live 2026-12-31: "Your organization has disabled Claude subscription access for Claude Code".
    r"|organization has (?:been )?disabled"
    # `-p` mode words a refused key differently from the interactive CLI (docs, read 2026-12-31).
    r"|failed to authenticate|oauth token (?:has been )?revoked|invalid authentication credentials"
    r"|account does not have access to claude",
    re.IGNORECASE,
)
_EPOCH_RE = re.compile(r"\|(\d{10})\b")
# A WebSearch result names what it found as `Links: [{"title": ..., "url": ...}, ...]` (probed live
# 2026-12-30 on CLI 2.1.332).
_LINKS_RE = re.compile(r"Links:\s*(?=\[)")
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


def build_argv(
    model: str, system: str | None, schema: dict | None, effort: str, images: bool = False,
    web_search: bool = False,
) -> list[str]:
    # Images go in as a stream-json user message (spec 0005; probed live
    # 2026-12-07 on CLI 2.1.332), which needs stream-json output as well.
    io_format = (
        ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose"]
        if images else ["--output-format", "stream-json", "--verbose"] if web_search
        else ["--output-format", "json"]
    )
    argv = [
        CLI, "-p",
        "--model", model,
        *io_format,
        "--tools", SEARCH_TOOL if web_search else "",
        *(["--allowedTools", SEARCH_TOOL] if web_search else []),
        "--strict-mcp-config",
        "--no-session-persistence",
        "--system-prompt", system or DEFAULT_SYSTEM,
        "--effort", effort,
    ]
    if schema is not None:
        argv += ["--json-schema", json.dumps(schema)]
    return argv


def build_stdin(prompt: str, images: list[dict] | None) -> bytes:
    """Plain text, or one stream-json user message: image blocks, then the text."""
    if not images:
        return prompt.encode("utf-8")
    content = [
        {"type": "image", "source": {"type": "base64", "media_type": i["media_type"], "data": i["data"]}}
        for i in images
    ]
    content.append({"type": "text", "text": prompt})
    message = {"type": "user", "message": {"role": "user", "content": content}}
    return (json.dumps(message) + "\n").encode("utf-8")


def _result_line(stdout: str) -> dict | None:
    """The final `result` event of a stream-json run."""
    found = None
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict) and event.get("type") == "result":
            found = event
    return found


def found_sources(stdout: str) -> list[dict]:
    """Every address the WebSearch results of a stream-json run named, once each, in order
    (spec 0030). Read from the tool results, never from the model's own words: an address the
    model makes up is not in here."""
    out: dict[str, dict] = {}
    searches: set[str] = set()
    for line in stdout.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        message = event.get("message") if isinstance(event, dict) else None
        blocks = message.get("content") if isinstance(message, dict) else None
        for block in blocks if isinstance(blocks, list) else []:
            if not isinstance(block, dict):
                continue
            if event.get("type") == "assistant" and block.get("type") == "tool_use" and block.get("name") == SEARCH_TOOL:
                searches.add(block.get("id"))
            if event.get("type") != "user" or block.get("type") != "tool_result" or block.get("tool_use_id") not in searches:
                continue
            content = block.get("content")
            if isinstance(content, list):
                content = "\n".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
            for link in _links(str(content or "")):
                out.setdefault(link["url"], link)
    return list(out.values())


def _links(text: str) -> list[dict]:
    """Only the first `Links:` list of a result: what follows it is text from the web."""
    match = _LINKS_RE.search(text)
    if not match:
        return []
    try:
        found, _ = json.JSONDecoder().raw_decode(text[match.end():])
    except ValueError:
        return []
    return [
        {"url": i["url"], "title": str(i.get("title") or "")} for i in found
        if isinstance(i, dict) and str(i.get("url") or "").startswith(("https://", "http://"))
    ]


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


def _without(token: str, text: str) -> str:
    """`text` as one line without the key (spec 0031); call it before cutting, never before classifying."""
    return " ".join((text.replace(token, "[key]") if token else text).split())


def _classify(text: str, now: datetime, token: str) -> CliError:
    snippet = _without(token, text)[:300] or "no output"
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
    images: list[dict] | None = None,
    web_search: bool = False,
) -> str | dict:
    """One CLI run. Returns the text, or the structured output when a schema
    is given; raises a CliError subclass naming what went wrong."""
    argv = build_argv(model, system, schema, effort, images=bool(images), web_search=web_search)
    env = build_env(host_env or {}, token)
    try:
        result = await starter(argv, build_stdin(prompt, images), env, cwd, timeout)
    except (asyncio.TimeoutError, TimeoutError):
        raise TemporaryFailure(f"claude -p ran past its time limit of {timeout:.0f}s and was stopped")
    except OSError as exc:  # binary missing, cannot fork
        raise TemporaryFailure(f"claude -p could not start: {_without(token, str(exc))}")

    if images or web_search:
        data = _result_line(result.stdout)
    else:
        try:
            data = json.loads(result.stdout)
        except ValueError:
            data = None
    if not isinstance(data, dict):
        data = None
    text = str(data.get("result") or "") if data else ""
    reported = data is not None and (bool(data.get("is_error")) or data.get("subtype") not in (None, "success"))
    failed = result.returncode != 0 or data is None or reported
    if failed:
        # Only the CLI's own words may read as a refused key (spec 0031): `text` is the model's
        # answer unless the result line reports the failure, and a stream's raw output holds text from
        # the model and the web. The CLI names a failed sign-in in the result line there too.
        said = text if reported else ""
        raw = result.stdout if data is None and not (images or web_search) else ""
        raise _classify("\n".join(part for part in (said, raw, result.stderr) if part), now, token)

    if schema is None:
        return text
    structured = data.get("structured_output")
    if not isinstance(structured, dict):
        raise InvalidAnswer(f"no structured output in the answer: {_without(token, text)[:200]}")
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
