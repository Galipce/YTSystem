"""Spec 0013 — the trusted concept list and "a concept is used once" (shared/concepts.py).

Used/unused run as real SQL against aiosqlite (channels, videos, published_videos)."""

import uuid
from pathlib import Path

import pytest
import yaml
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from shared import concepts as C
from shared.models import Channel, PublishedVideo, Video, VideoState

ROOT = Path(__file__).resolve().parents[1]

SUNK = C.Concept("Sunk Cost Fallacy", ("Sunk Cost Effect",), "Hal R. Arkes & Catherine Blumer", "The Psychology of Sunk Cost", 1985, "decisions")
LOSS = C.Concept("Loss Aversion", (), "Daniel Kahneman & Amos Tversky", "Prospect Theory", 1979, "money")
OLD = C.Concept("Learned Helplessness", (), "Martin Seligman", "Helplessness", 1975, "clinical")
LIST = [SUNK, LOSS, OLD]


@pytest.fixture
async def factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'concepts.db'}")
    async with engine.begin() as conn:
        for table in (Channel.__table__, Video.__table__, PublishedVideo.__table__):
            await conn.run_sync(table.create)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _channel(factory):
    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug="mind_patterns", name="MP", niche="psychology", status="active")
        s.add(ch)
        await s.commit()
        return ch.id


async def _video(factory, channel_id, state, anchor):
    async with factory() as s:
        s.add(Video(id=uuid.uuid4(), channel="c", channel_id=channel_id, niche="n", state=state, concept_anchor=anchor))
        await s.commit()


async def _published(factory, channel_id, concept, by="auto"):
    async with factory() as s:
        s.add(PublishedVideo(channel_id=channel_id, youtube_video_id=uuid.uuid4().hex[:11], title="t",
                             concept=concept, concept_mapped_by=by))
        await s.commit()


async def test_used_by_published_or_non_rejected(factory):
    ch = await _channel(factory)
    await _published(factory, ch, "Loss Aversion")
    await _video(factory, ch, VideoState.PENDING_REVIEW, "Sunk Cost Fallacy")
    async with factory() as s:
        assert await C.used_concepts(s, ch, LIST) == {"Loss Aversion", "Sunk Cost Fallacy"}


async def test_rejected_frees_concept(factory):
    ch = await _channel(factory)
    await _video(factory, ch, VideoState.REJECTED, "Sunk Cost Fallacy")
    await _published(factory, ch, None)  # mapped to "no listed concept"
    async with factory() as s:
        used = await C.used_concepts(s, ch, LIST)
    assert used == set()
    assert [c.name for c in C.unused(LIST, used)] == ["Sunk Cost Fallacy", "Loss Aversion"]


async def test_alias_counts_as_concept(factory):
    ch = await _channel(factory)
    await _video(factory, ch, VideoState.SCRIPTED, "the sunk cost EFFECT")
    async with factory() as s:
        assert await C.used_concepts(s, ch, LIST) == {"Sunk Cost Fallacy"}


async def test_other_channel_does_not_use_my_concept(factory):
    mine, other = await _channel(factory), None
    async with factory() as s:
        ch = Channel(id=uuid.uuid4(), slug="delta_ledger", name="DL", niche="ai", status="active")
        s.add(ch)
        await s.commit()
        other = ch.id
    await _published(factory, other, "Loss Aversion")
    async with factory() as s:
        assert await C.used_concepts(s, mine, LIST) == set()


def test_entries_outside_allowed_areas_never_unused():
    assert OLD not in C.unused(LIST, set())


def test_source_line_injected_and_model_line_replaced():
    text = "First line.\nSource: Someone Else (2001), Made Up\n#psychology"
    out = C.with_source_line(text, SUNK)
    assert "Made Up" not in out
    assert out.endswith("Source: Hal R. Arkes & Catherine Blumer (1985), The Psychology of Sunk Cost")
    assert C.source_line_problem(out, SUNK) is None
    assert C.source_line_problem(text, SUNK) is not None
    assert C.source_line_problem("no line here", SUNK) == "no source line"


def test_no_file_means_no_discipline(tmp_path):
    (tmp_path / "config" / "channels" / "delta_ledger").mkdir(parents=True)
    assert C.load_concepts("delta_ledger", tmp_path) is None


def test_an_image_without_config_channels_raises(tmp_path):
    """Fix round 1, N-1: never read a missing config folder as \"no list\"."""
    with pytest.raises(RuntimeError, match="config/channels"):
        C.load_concepts("mind_patterns", tmp_path)


def test_mind_patterns_list_shape():
    """AC-6: one concept per entry, every field, unique names/aliases, no EFT, ≥ 60 in the
    allowed areas beyond the ones the diagnosis found repeated."""
    concepts = C.load_concepts("mind_patterns")
    assert concepts is not None
    raw = yaml.safe_load(C.concepts_path("mind_patterns").read_text(encoding="utf-8"))["concepts"]
    for entry in raw:
        assert set(entry) == {"name", "aliases", "author", "work", "year", "area"}, entry
        assert entry["name"] and entry["author"] and entry["work"], entry
        assert 1800 <= int(entry["year"]) <= 2026, entry
        assert "/" not in entry["name"], f"one concept per entry: {entry['name']}"
    labels = [C.normalize(label) for c in concepts for label in c.labels]
    assert len(labels) == len(set(labels)), "a name or alias belongs to one entry only"
    assert not any("emotionally focused" in label for label in labels)
    assert all(c.area in C.AREAS for c in concepts)
    assert len(C.unused(concepts, set())) >= 60
    for area in ("decisions", "money", "work"):
        assert any(c.area == area for c in concepts), area


def test_mind_patterns_sub_niches_have_areas_and_retired_ones():
    """AC-1 / requirement 1: three retired, every other one in an allowed area, money and
    decisions added."""
    subs = C.load_sub_niches("mind_patterns")
    retired = {s["name"] for s in subs if s.get("retired")}
    assert retired == {"depression_psychology", "social_anxiety_psychology", "school_failure_psychology"}
    active = C.active_sub_niches("mind_patterns")
    assert all(s.get("area") in C.AREAS for s in active), active
    assert {"money_psychology", "decision_psychology"} <= {s["name"] for s in active}
    concepts = C.load_concepts("mind_patterns")
    assert {s["area"] for s in active} == {"decisions", "money", "work", "relationships"}  # never another channel's areas (spec 0033)
    for area in ("decisions", "money", "work", "relationships"):
        assert any(s["area"] == area for s in active), f"no sub-niche for area {area}"
        assert any(c.area == area for c in concepts), f"no concept for area {area}"


def test_every_image_that_applies_topic_rules_carries_config_channels():
    """Fix round 1, N-1: the scheduler and quality_gate images had shared/ but not
    config/channels/, so every topic rule there silently read as "no list"."""

    users = ("trigger_idea_gen_if_room", "production_hold", "shared.concepts", "youtube_metadata", "format_rules",
             "concept_allows_revival", "shared.calendar", "shared.actors")
    missing = []
    for dockerfile in ROOT.glob("**/Dockerfile"):
        if "node_modules" in dockerfile.parts or ".git" in dockerfile.parts:
            continue
        # Every source of every COPY line, flags (--chown=…, --from=…) skipped; the last token is
        # the destination (review round 2, I-1).
        sources = []
        for line in dockerfile.read_text(encoding="utf-8").splitlines():
            tokens = line.split()
            if tokens[:1] == ["COPY"]:
                sources += [t for t in tokens[1:] if not t.startswith("--")][:-1]
        if not any(s.startswith("shared") for s in sources):
            continue
        code = [ROOT / s for s in sources if not s.startswith(("shared", "config", "requirements"))]
        files = [p for src in code if src.exists() for p in ([src] if src.is_file() else src.rglob("*.py"))
                 if p.suffix == ".py"]
        if any(u in p.read_text(encoding="utf-8") for p in files for u in users):
            if not any(s.rstrip("/") in ("config", "config/channels") for s in sources):
                missing.append(dockerfile.relative_to(ROOT).as_posix())
    assert missing == []
