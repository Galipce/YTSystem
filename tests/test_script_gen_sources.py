"""Spec 0017, AC-10 at script time — a Delta Ledger script names at least 3 distinct sources;
fewer is a format break: one rewrite with the reason, then REJECTED and replaced before any
narration. A passing script stores its source lines. Mind Patterns' schema is unchanged.

Uses the aiosqlite harness of tests/test_script_gen_format.py; Claude is faked."""

from services.script_gen import generator as script_gen
from shared import format_rules as F
from shared.models import VideoState
from tests.test_script_gen_format import DL_SOURCES, answer, dl_script, env, mp_script  # noqa: F401 - the fixture

assert env

TWO_DISTINCT = [
    {"publisher": "Nvidia", "document": "FY2026 Q3 10-Q"},
    {"publisher": "NVIDIA", "document": "FY2026 Q3 10-Q."},  # same publisher and document - counts once
    {"publisher": "TSMC", "document": "Q3 2026 earnings call"},
]


async def test_fewer_than_three_distinct_rejected(env):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    result, claude, video, [reason] = await env.run([answer(dl_script(), sources=TWO_DISTINCT),
                                                     answer(dl_script(), sources=DL_SOURCES[:2])])
    assert len(claude.prompts) == 2  # one rewrite, no third request
    assert "sources: 2 distinct named sources, at least 3" in claude.prompts[1]
    assert result is None and video.state == VideoState.REJECTED
    assert video.script is None and video.sources is None
    assert env.originality == []  # no narration
    assert env.replacements == [video.channel_id]  # replaced (spec 0011)
    assert "sources: 2 distinct named sources" in reason


async def test_rewrite_with_three_sources_passes_and_stores_lines(env):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    result, claude, video, _ = await env.run([answer(dl_script(), sources=[]),
                                              answer(dl_script(), sources=DL_SOURCES + TWO_DISTINCT[:1])])
    assert len(claude.prompts) == 2
    assert video.state == VideoState.SCRIPTED and video.format_rules == F.MARK
    assert video.sources == ["Nvidia, FY2026 Q3 10-Q", "TSMC, Q3 2026 earnings call",
                             "U.S. Census Bureau, Annual Capital Expenditures Survey 2025"]


async def test_missing_sources_field_is_a_break(env):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    _, claude, video, _ = await env.run([answer(dl_script()), answer(dl_script())])
    assert video.state == VideoState.REJECTED and "sources: 0 distinct" in claude.prompts[1]


def test_schema_asks_delta_ledger_for_sources_only():
    assert script_gen._schema(True)["properties"]["sources"]["items"]["required"] == ["publisher", "document"]
    assert "sources" in script_gen._schema(True)["required"]
    assert script_gen._schema(False) is script_gen.SCRIPT_SCHEMA and "sources" not in script_gen.SCRIPT_SCHEMA["properties"]
    text = script_gen._prompt_path("delta_ledger").read_text(encoding="utf-8")
    assert "at least 3\ndistinct ones" in text and "`sources`" in text


async def test_mind_patterns_script_has_no_sources(env):
    await env.add("mind_patterns")
    _, claude, video, _ = await env.run([answer(mp_script())])
    assert len(claude.prompts) == 1 and video.state == VideoState.SCRIPTED and video.sources is None
