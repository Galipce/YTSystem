"""Spec 0010 (B-19): one request may ask claude_text for a longer time limit, capped by the
service; asset_gen's scene breakdown and (spec 0027) script_gen are the only callers that do;
everything else unchanged.

The service is the real claude_text app in-process with a fake CLI starter that records the time
limit it is given; the client side records its request through an httpx.MockTransport."""

import ast
import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from services.asset_gen import generator as asset_gen
from services.asset_gen import main as asset_gen_main
from services.claude_text import runner
from services.claude_text.main import create_app
from shared.config import settings
from shared.llm_allowance import Allowance
from shared.llm_client import LLMClient
from shared.models import LlmPause, LlmUsageDay

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = {
    "type": "object",
    "properties": {"title": {"type": "string"}},
    "required": ["title"],
    "additionalProperties": False,
}


def _answer():
    payload = {"type": "result", "subtype": "success", "is_error": False, "result": "",
               "structured_output": {"title": "ok"}}
    return runner.ProcessResult(0, json.dumps(payload), "")


class Starter:
    def __init__(self):
        self.timeouts: list[float] = []

    async def __call__(self, argv, stdin, env, cwd, timeout):
        self.timeouts.append(timeout)
        return _answer()


class Telegram:
    async def __call__(self, text: str) -> bool:
        return True


@pytest.fixture
async def allowance(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "claude_daily_request_cap", 100)
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'limit.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(LlmUsageDay.__table__.create)
        await conn.run_sync(LlmPause.__table__.create)
    yield Allowance(
        session_factory=async_sessionmaker(engine, expire_on_commit=False),
        notify=Telegram(),
        now=lambda: datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc),
    )
    await engine.dispose()


@pytest.fixture
def subscription(monkeypatch):
    monkeypatch.setattr(settings, "text_provider", "claude_code")
    monkeypatch.setattr(settings, "claude_code_oauth_token", "sk-ant-oat01-test")
    monkeypatch.setattr(settings, "claude_text_model", "claude-haiku-5-5")
    monkeypatch.setattr(settings, "claude_max_concurrent", 1)
    monkeypatch.setattr(settings, "claude_call_timeout_s", 120.0)
    monkeypatch.setattr(settings, "claude_wait_timeout_s", 140.0)
    monkeypatch.setattr(settings, "claude_call_timeout_max_s", 360.0)


def _gateway(starter, allowance):
    app = create_app(starter=starter, allowance=allowance, env={}, now=allowance._now)
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://claude_text")


# --- service side -------------------------------------------------------------------------


async def test_a_requested_limit_reaches_the_cli_run(subscription, allowance):
    starter = Starter()
    async with _gateway(starter, allowance) as client:
        reply = await client.post("/generate", json={"prompt": "x", "schema": SCHEMA, "time_limit_s": 300})
    assert reply.status_code == 200
    assert starter.timeouts == [300.0]


@pytest.mark.parametrize("requested, used", [(1000, 360.0), (360, 360.0), (0, 1.0), (-5, 1.0), (0.5, 1.0)])
async def test_the_limit_is_capped_and_floored(subscription, allowance, requested, used):
    starter = Starter()
    async with _gateway(starter, allowance) as client:
        reply = await client.post("/generate", json={"prompt": "x", "schema": SCHEMA, "time_limit_s": requested})
    assert reply.status_code == 200
    assert starter.timeouts == [used]


@pytest.mark.parametrize("raw", ['NaN', 'Infinity', '-Infinity'])
async def test_a_non_finite_limit_is_refused_before_anything_is_counted(subscription, allowance, raw):
    """Review round 1, L-1: NaN slipped past min/max; a non-finite limit is a 422 before the
    allowance counts a request or the CLI starts."""
    starter = Starter()
    body = '{"prompt": "x", "time_limit_s": %s}' % raw
    async with _gateway(starter, allowance) as client:
        reply = await client.post("/generate", content=body, headers={"content-type": "application/json"})
    assert reply.status_code == 422
    assert starter.timeouts == []
    assert await allowance.used() == 0


async def test_the_cap_comes_from_settings(subscription, allowance, monkeypatch):
    monkeypatch.setattr(settings, "claude_call_timeout_max_s", 200.0)
    starter = Starter()
    async with _gateway(starter, allowance) as client:
        await client.post("/generate", json={"prompt": "x", "schema": SCHEMA, "time_limit_s": 300})
    assert starter.timeouts == [200.0]


# --- client side --------------------------------------------------------------------------


class Recorder:
    def __init__(self):
        self.bodies: list[dict] = []
        self.read_timeouts: list[float] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.bodies.append(json.loads(request.content))
        self.read_timeouts.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, json={"result": {"title": "ok"}})


def _client(recorder) -> LLMClient:
    client = LLMClient()
    client._claude_code_transport = httpx.MockTransport(recorder)
    return client


async def test_the_client_sends_the_limit_and_waits_for_it(subscription):
    recorder = Recorder()
    await _client(recorder).generate_json(prompt="x", schema=SCHEMA, time_limit_s=360)
    assert recorder.bodies[0]["time_limit_s"] == 360
    # the run's own limit plus the default queue margin (140 - 120)
    assert recorder.read_timeouts == [380.0]


async def test_without_a_limit_nothing_changes(subscription, allowance):
    recorder = Recorder()
    await _client(recorder).generate_json(prompt="x", schema=SCHEMA)
    assert "time_limit_s" not in recorder.bodies[0]
    assert recorder.read_timeouts == [140.0]
    starter = Starter()
    async with _gateway(starter, allowance) as client:
        await client.post("/generate", json={"prompt": "x", "schema": SCHEMA})
    assert starter.timeouts == [120.0]


async def test_other_providers_ignore_the_limit(monkeypatch):
    seen = []

    async def fake_claude(self, prompt, schema, system, max_tokens, effort):
        seen.append(("anthropic", prompt, max_tokens, effort))
        return {"title": "ok"}

    monkeypatch.setattr(LLMClient, "_generate_json_claude", fake_claude)
    monkeypatch.setattr(settings, "text_provider", "anthropic")
    a = await LLMClient().generate_json(prompt="x", schema=SCHEMA, time_limit_s=360)
    b = await LLMClient().generate_json(prompt="x", schema=SCHEMA)
    assert a == b and seen[0] == seen[1]

    def no_subscription(*args, **kwargs):
        raise AssertionError("the subscription path must not be used")

    monkeypatch.setattr(LLMClient, "_claude_code", no_subscription)
    monkeypatch.setattr(settings, "text_provider", "legacy")
    legacy_calls = []

    async def fake_once(self, *args, **kwargs):
        legacy_calls.append((args, kwargs))
        return {"title": "ok"}

    monkeypatch.setattr(LLMClient, "_generate_json_once", fake_once)
    await LLMClient().generate_json(prompt="x", schema=SCHEMA, time_limit_s=360)
    await LLMClient().generate_json(prompt="x", schema=SCHEMA)
    assert len(legacy_calls) == 2 and legacy_calls[0] == legacy_calls[1]


# --- asset_gen ----------------------------------------------------------------------------


class FakeLLM:
    def __init__(self, answer):
        self.answer = answer
        self.kwargs: list[dict] = []

    async def generate_json(self, **kwargs):
        self.kwargs.append(kwargs)
        return self.answer


def _generate_json_calls(func) -> list[ast.Call]:
    import inspect
    import textwrap

    tree = ast.parse(textwrap.dedent(inspect.getsource(func)))
    return [n for n in ast.walk(tree) if isinstance(n, ast.Call)
            and getattr(n.func, "attr", None) == "generate_json"]


async def test_both_breakdowns_ask_for_the_long_limit(monkeypatch):
    # The first breakdown stays inline in run_asset_gen (A-1: test_kokoro_tts guards its order
    # there), so its call is read from the source: the SCENE_SCHEMA call passes the long limit.
    assert asset_gen.BREAKDOWN_TIME_LIMIT_S == 360
    first = [c for c in _generate_json_calls(asset_gen.run_asset_gen)
             if any(k.arg == "schema" and getattr(k.value, "id", None) == "SCENE_SCHEMA" for k in c.keywords)]
    assert len(first) == 1
    limit = {k.arg: k.value for k in first[0].keywords}["time_limit_s"]
    assert getattr(limit, "id", None) == "BREAKDOWN_TIME_LIMIT_S"

    monkeypatch.setattr(asset_gen, "_system_prompt", lambda slug: "system")
    revisual = FakeLLM({"visuals": [{"image_prompt": "p", "stock_search_query": "q"}]})
    await asset_gen._revisual_breakdown(
        revisual, "mind_patterns", ["line one"], {"scenes": [{"narration": "line one"}]}
    )
    assert revisual.kwargs[0]["time_limit_s"] == 360


def test_no_other_caller_asks_for_a_limit():
    """CB-3: only asset_gen's two breakdown calls pass `time_limit_s` - and, since spec 0027
    (CB-6), script_gen's one request function, and since spec 0030 the fact check's one request function, and
    since spec 0032 the drawn scenes' one writing request."""
    # Review round 1, I-2: every Python file outside tests/ (dashboard, scheduler, scripts too),
    # and any call passing the keyword, not only calls named generate_json. The client's own
    # plumbing in shared/llm_client.py is the one other place allowed to pass it on.
    callers = []
    skip = {"tests", ".git", ".venv", "node_modules", "alembic"}
    for path in ROOT.rglob("*.py"):
        if skip & set(path.relative_to(ROOT).parts):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and any(k.arg == "time_limit_s" for k in node.keywords):
                func = node.func
                name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "?")
                callers.append((path.relative_to(ROOT).as_posix(), name))
    outside_client = sorted(c for c in callers if c[0] != "shared/llm_client.py")
    assert outside_client == [("services/asset_gen/drawn.py", "generate_json")] + [
        ("services/asset_gen/generator.py", "generate_json")] * 2 + [
        ("services/script_gen/facts.py", "generate_json"),
        ("services/script_gen/generator.py", "generate_json")]
    assert {name for path, name in callers if path == "shared/llm_client.py"} == {"_claude_code"}


def test_asset_gen_runs_one_job_at_a_time():
    assert asset_gen_main.WorkerSettings.max_jobs == 1
    assert asset_gen_main.WorkerSettings.job_timeout == 10800
