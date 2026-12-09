"""Map a channel's videos to its trusted concept list (spec 0013, requirement 3).

    python -m scripts.map_concepts mind_patterns [--dry-run]

Published videos (published_videos), in this order:
  1. owner's corrections (config/channels/<slug>/concept_overrides.yaml) - always win, and
     are never replaced later;
  2. the pipeline's own canonical concept (videos.concept_anchor of the video that uploaded
     that YouTube id) - no Claude request;
  3. Claude, in batches of BATCH titles; an answer off the list is "no listed concept".
Pipeline videos that are not REJECTED and carry a free-text concept are mapped the same way:
a match becomes the canonical name; a video still before review with no match is REJECTED
(spec 0013, constraints - the scheduler's sweep then starts the next one under spec 0011).

Prints every mapping and the number of unused concepts. --dry-run writes nothing (the Claude
requests are still made). Run in the channel_setup container:
    docker compose --profile tools run --rm channel_setup python -m scripts.map_concepts mind_patterns
"""

import argparse
import asyncio
import sys
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

import yaml
from sqlalchemy import select

from shared import concepts as C

BATCH = 40
NONE = "none"
PRE_REVIEW = ("IDEA", "SCRIPTED", "ORIGINALITY_PASSED", "ASSETS_READY", "ASSEMBLED", "METADATA_READY")

Classify = Callable[[list[tuple[str, str]], list[C.Concept]], Awaitable[dict[str, str | None]]]


@dataclass
class Report:
    published: list[tuple[str, str, str | None, str]] = field(default_factory=list)  # id, title, concept, by
    pipeline: list[tuple[str, str, str | None, str]] = field(default_factory=list)  # id, title, concept, outcome
    rejected: list[uuid.UUID] = field(default_factory=list)
    unmapped_left: int = 0
    requests: int = 0
    unused: int = 0


def load_overrides(slug: str, concepts: list[C.Concept], root=C.ROOT) -> dict[str, str | None]:
    """{youtube_video_id: canonical name | None}; an unknown name is refused loudly."""
    path = root / "config" / "channels" / slug / "concept_overrides.yaml"
    if not path.exists():
        return {}
    raw = (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("overrides") or {}
    out = {}
    for video_id, name in raw.items():
        if name is None or str(name).strip().casefold() == NONE:
            out[str(video_id)] = None
            continue
        concept = C.find(concepts, str(name))
        if concept is None:
            raise ValueError(f"concept_overrides.yaml: {video_id}: {name!r} is not on the trusted list")
        out[str(video_id)] = concept.name
    return out


def _schema(concepts: list[C.Concept]) -> dict:
    return {
        "type": "object",
        "properties": {
            "mappings": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "concept": {"type": "string", "enum": [c.name for c in concepts] + [NONE]},
                    },
                    "required": ["id", "concept"],
                    "additionalProperties": False,
                },
            }
        },
        "required": ["mappings"],
        "additionalProperties": False,
    }


async def claude_classify(items: list[tuple[str, str]], concepts: list[C.Concept]) -> dict[str, str | None]:
    """One request: which listed concept each video covers, by its title (and free-text concept)."""
    from shared.llm_client import LLMClient

    listed = "\n".join(f"- {c.name}" + (f" (also: {', '.join(c.aliases)})" if c.aliases else "") for c in concepts)
    videos = "\n".join(f"- id={vid}: {text}" for vid, text in items)
    answer = await LLMClient().generate_json(
        prompt=(
            "Map each video to the ONE concept from the list that the video mainly explains, judging by its "
            f"title. Answer \"{NONE}\" when no listed concept fits - never guess a loose fit.\n\n"
            f"## Concepts\n{listed}\n\n## Videos\n{videos}"
        ),
        schema=_schema(concepts),
        system="You classify YouTube videos of a psychology channel against a fixed concept list. Be strict.",
        max_tokens=8192,
    )
    return {str(m["id"]): m["concept"] for m in answer.get("mappings") or []}


async def _classified(classify: Classify, items, concepts, report: Report, budget: list[int]) -> dict[str, str | None]:
    """Canonical name | None per id, in batches while the request budget lasts."""
    out: dict[str, str | None] = {}
    for start in range(0, len(items), BATCH):
        if budget[0] == 0:
            break
        batch = items[start:start + BATCH]
        raw = await classify(batch, concepts)
        budget[0] -= 1
        report.requests += 1
        # Model output is untrusted (docs/conventions.md): an id the answer does not name -
        # missing, truncated, or echoed as "id=abc" past the prefix strip - stays unmapped
        # (review round 1, M-1); only an explicit "none" or an off-list name means "no listed concept".
        answers = {str(k).strip().removeprefix("id=").strip(): v for k, v in (raw or {}).items()}
        for vid, _ in batch:
            if vid not in answers:
                continue
            name = answers[vid]
            concept = C.find(concepts, name) if name not in (None, NONE) else None
            out[vid] = concept.name if concept else None
    return out


async def map_channel(session, channel, concepts: list[C.Concept], overrides: dict[str, str | None],
                      classify: Classify = claude_classify, max_requests: int | None = None) -> Report:
    """Maps in the session; the caller commits (or rolls back for a dry run)."""
    from shared.models import PublishedVideo, StateTransition, Video, VideoState

    report = Report()
    budget = [-1 if max_requests is None else max_requests]

    videos = (await session.execute(
        select(Video).where(Video.channel_id == channel.id, Video.state != VideoState.REJECTED)
    )).scalars().all()
    by_youtube_id = {}
    for v in videos:
        concept = C.find(concepts, v.concept_anchor)
        for yid in (v.youtube_video_id, v.shorts_youtube_video_id):
            if yid and concept:
                by_youtube_id[yid] = concept.name

    published = (await session.execute(
        select(PublishedVideo).where(PublishedVideo.channel_id == channel.id).order_by(PublishedVideo.published_at)
    )).scalars().all()
    todo = []
    for row in published:
        if row.youtube_video_id in overrides:
            row.concept, row.concept_mapped_by = overrides[row.youtube_video_id], "owner"
        elif row.concept_mapped_by in ("owner",):
            pass  # an owner's mapping is never replaced
        elif row.concept_mapped_by is None and row.youtube_video_id in by_youtube_id:
            row.concept, row.concept_mapped_by = by_youtube_id[row.youtube_video_id], "pipeline"
        elif row.concept_mapped_by is None:
            todo.append(row)
    answers = await _classified(classify, [(r.youtube_video_id, r.title) for r in todo], concepts, report, budget)
    for row in todo:
        if row.youtube_video_id in answers:
            row.concept, row.concept_mapped_by = answers[row.youtube_video_id], "auto"
    report.unmapped_left = sum(1 for r in published if r.concept_mapped_by is None)
    report.published = [(r.youtube_video_id, r.title, r.concept, r.concept_mapped_by or "not mapped") for r in published]

    free_text = [v for v in videos if v.concept_anchor and C.find(concepts, v.concept_anchor) is None]
    answers = await _classified(
        classify, [(str(v.id), f"{v.title} (concept: {v.concept_anchor})") for v in free_text], concepts, report, budget
    )
    for v in videos:
        concept = C.find(concepts, v.concept_anchor)
        if concept is None and str(v.id) in answers and answers[str(v.id)]:
            concept = C.find(concepts, answers[str(v.id)])
        state = v.state.value if hasattr(v.state, "value") else str(v.state)
        if concept is not None:
            v.concept_anchor = concept.name
            report.pipeline.append((str(v.id), v.title or "", concept.name, f"mapped ({state})"))
        elif state in PRE_REVIEW and (v.concept_anchor is None or str(v.id) in answers):
            v.state = VideoState.REJECTED
            v.claimed_at = None
            session.add(StateTransition(
                id=uuid.uuid4(), video_id=v.id, from_state=VideoState(state), to_state=VideoState.REJECTED,
                reason="map_concepts: concept not on the trusted list (spec 0013) - replaced",
            ))
            report.rejected.append(v.id)
            report.pipeline.append((str(v.id), v.title or "", None, "rejected"))
        else:
            report.pipeline.append((str(v.id), v.title or "", None, f"kept ({state}), concept counts as unused"))

    used = await C.used_concepts(session, channel.id, concepts)
    report.unused = len(C.unused(concepts, used))
    return report


def print_report(slug: str, report: Report) -> None:
    print(f"== {slug}: published videos ({len(report.published)})")
    for vid, title, concept, by in report.published:
        print(f"  {vid}  {concept or 'no listed concept':<32}  [{by}]  {title}")
    if report.pipeline:
        print(f"== {slug}: pipeline videos ({len(report.pipeline)})")
        for vid, title, concept, outcome in report.pipeline:
            print(f"  {vid}  {concept or '-':<32}  [{outcome}]  {title}")
    print(f"== {slug}: {report.requests} Claude request(s); {report.unmapped_left} published video(s) left unmapped; "
          f"{len(report.rejected)} rejected; {report.unused} unused concept(s)")


async def run(argv: list[str] | None = None, classify: Classify = claude_classify) -> int:
    from shared.db import get_session
    from shared.models import Channel

    parser = argparse.ArgumentParser(description="Map a channel's videos to its trusted concept list (spec 0013).")
    parser.add_argument("slug")
    parser.add_argument("--dry-run", action="store_true", help="print the mapping, write nothing")
    args = parser.parse_args(argv)

    concepts = C.load_concepts(args.slug)
    if concepts is None:
        print(f"{args.slug}: no concept list (config/channels/{args.slug}/concepts.yaml) - nothing to map")
        return 1
    overrides = load_overrides(args.slug, concepts)
    async with get_session() as session:
        channel = (await session.execute(select(Channel).where(Channel.slug == args.slug))).scalar_one()
        report = await map_channel(session, channel, concepts, overrides, classify)
        print_report(args.slug, report)
        if args.dry_run:
            await session.rollback()
            print("dry run - nothing written")
            return 0
        await session.commit()
    # A rejected video's replacement is started by the scheduler's 10-minute sweep (spec 0011:
    # only gate and review points start one directly).
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(argv))


if __name__ == "__main__":
    sys.exit(main())
