"""Spec 0019, AC-4 and AC-8 — each channel has at least four episode structures of its own (none
shared); script_gen gives each new video one, never the structure of the channel's previous video,
puts its outline in the request and records it; every existing rule check still runs; videos made
before deploy keep no structure. Real SQL on aiosqlite; Claude and arq are faked."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from shared import format_rules as F
from shared import structures as S
from shared.models import Video, VideoState
from tests.test_script_gen_format import DL_SOURCES, answer, dl_script, env, mp_script  # noqa: F401

MP = S.load_structures("mind_patterns")
DL = S.load_structures("delta_ledger")
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)


def test_four_structures_each_none_shared():
    assert len(MP) >= 4 and len(DL) >= 4
    assert S.shared_structures(MP, DL) == []
    # Plan A-2: Delta Ledger keeps its proven CEP-R as one structure among the others.
    assert "concede-and-reverse" in [s.id for s in DL]
    for s in MP + DL:
        assert 1 <= len(s.id) <= S.MAX_ID and s.name and s.outline


def test_next_structure_rules():
    ids = [s.id for s in MP]
    # Nothing used yet: file order.
    assert S.next_structure(MP, []).id == ids[0]
    # Never the previous one; the least recently used otherwise, never used counting as oldest.
    assert S.next_structure(MP, [ids[0]]).id == ids[1]
    assert S.next_structure(MP, [ids[1], ids[0]]).id == ids[2]
    used_all = [ids[2], ids[0], ids[3], ids[1]]  # newest first: ids[1] is the oldest use
    assert S.next_structure(MP, used_all).id == ids[1]
    # A video from before spec 0019 (None) neither blocks nor counts.
    assert S.next_structure(MP, [None, ids[0]]).id == ids[1]


def test_structures_file_refusals(tmp_path):
    folder = tmp_path / "config" / "channels" / "x"
    folder.mkdir(parents=True)
    with pytest.raises(FileNotFoundError):
        S.load_structures("x", tmp_path)
    three = "structures:\n" + "".join(f"  - id: s{i}\n    name: S{i}\n    outline: step {i}\n" for i in range(3))
    (folder / "structures.yaml").write_text(three, encoding="utf-8")
    with pytest.raises(ValueError, match="at least 4"):
        S.load_structures("x", tmp_path)
    dup = "structures:\n" + "".join(f"  - id: s{i % 3}\n    name: S{i}\n    outline: step {i}\n" for i in range(4))
    (folder / "structures.yaml").write_text(dup, encoding="utf-8")
    with pytest.raises(ValueError, match="share an id"):
        S.load_structures("x", tmp_path)
    with pytest.raises(RuntimeError, match="missing from this image"):
        S.load_structures("x", tmp_path / "nowhere")


async def _history(env, slug, entries):
    """Earlier videos of the channel, oldest first: (structure id or None, state)."""
    async with env.factory() as s:
        from sqlalchemy import select

        from shared.models import Channel
        ch = (await s.execute(select(Channel).where(Channel.slug == slug))).scalar_one_or_none()
        if ch is None:
            ch = Channel(id=uuid.uuid4(), slug=slug, name=slug, niche="n", status="active")
            s.add(ch)
        for i, (sid, state) in enumerate(entries):
            s.add(Video(id=uuid.uuid4(), channel=slug, channel_id=ch.id, niche="n", state=state, title="t",
                        script_structure=sid, created_at=T0 + timedelta(hours=i)))
        await s.commit()


async def test_never_back_to_back(env):
    ids = [s.id for s in MP]
    seen = []
    for _ in range(len(ids) + 2):
        await env.add("mind_patterns")
        _, _, video, _ = await env.run([answer(mp_script())])
        assert video.state == VideoState.SCRIPTED
        seen.append(video.script_structure)
        # The next video must be newer than this one (SQLite's now() has one-second resolution).
        async with env.factory() as s:
            v = await s.get(Video, env.video_id)
            v.created_at = T0 + timedelta(days=len(seen))
            await s.commit()
    assert all(a != b for a, b in zip(seen, seen[1:]))
    # Least recently used: every structure is used before any repeats.
    assert seen[: len(ids)] == ids


async def test_rejected_video_does_not_block_its_structure(env):
    ids = [s.id for s in MP]
    # Newest earlier video used ids[1] but was REJECTED (replaced); the newest kept one used ids[0].
    await _history(env, "mind_patterns", [(ids[0], VideoState.PUBLISHED), (ids[1], VideoState.REJECTED)])
    await env.add("mind_patterns")
    _, _, video, _ = await env.run([answer(mp_script())])
    assert video.script_structure == ids[1]


async def test_channels_are_independent(env):
    await _history(env, "mind_patterns", [(MP[0].id, VideoState.PUBLISHED)])
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    _, _, video, _ = await env.run([answer(dl_script(), sources=DL_SOURCES)])
    assert video.script_structure == DL[0].id


async def test_script_prompt_carries_the_structure_and_rules_still_run(env):
    await env.add("delta_ledger", anchor="Nvidia's data-center claim", main_actor="Nvidia")
    # First answer breaks length, the opening and sources; the rewrite passes.
    _, claude, video, _ = await env.run([answer(dl_script(900, opening="Welcome back everyone."), sources=[]),
                                         answer(dl_script(), sources=DL_SOURCES)])
    first = claude.prompts[0]
    assert f"## Episode structure (spec 0019): {DL[0].name}" in first and DL[0].outline in first
    assert "1600-2300 words" in first and "Main actor to name in the first 75 words: Nvidia" in first
    rewrite = claude.prompts[1]
    assert DL[0].outline in rewrite
    assert "length: 900 words" in rewrite and "sources: 0 distinct named sources" in rewrite
    assert video.state == VideoState.SCRIPTED and video.format_rules == F.MARK
    assert video.script_structure == DL[0].id


async def test_rejected_script_keeps_its_structure_on_record(env):
    await env.add("mind_patterns")
    bad = answer(mp_script(300))
    _, claude, video, _ = await env.run([bad, bad])
    assert len(claude.prompts) == 2 and MP[0].outline in claude.prompts[0]
    assert video.state == VideoState.REJECTED and video.script_structure == MP[0].id


async def test_existing_videos_keep_no_structure(env):
    # A video scripted before deploy has NULL and neither blocks nor counts.
    await _history(env, "mind_patterns", [(None, VideoState.PUBLISHED), (None, VideoState.SCRIPTED)])
    await env.add("mind_patterns")
    _, _, video, _ = await env.run([answer(mp_script())])
    assert video.script_structure == MP[0].id
    async with env.factory() as s:
        from sqlalchemy import select
        olds = (await s.execute(select(Video.script_structure).where(Video.id != env.video_id))).scalars().all()
    assert olds == [None, None]


def test_prompts_say_which_decides_the_opening():
    # Review r1, L-3: the structure sets the form of the opening, the brief's hook direction
    # colours it; Mind Patterns keeps "(not from the source book)" for its examples.
    root = S.ROOT / "prompts" / "script_gen"
    for name in ("mind_patterns_v3.md", "delta_ledger_v4.md"):
        text = " ".join((root / name).read_text(encoding="utf-8").split())
        assert "The structure's first step sets the form of the opening; the brief's hook direction" in text
    assert "(not from the source book)" in (root / "mind_patterns_v3.md").read_text(encoding="utf-8")
