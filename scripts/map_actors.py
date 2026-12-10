"""Give a channel's published long-form videos their main actor (spec 0017, requirement 3).

    python -m scripts.map_actors delta_ledger [--show] [--dry-run] [--max-requests N]

Published long-form rows (published_videos with kind "long", or no kind yet), in this order:
  1. owner's corrections (config/channels/<slug>/actors.yaml, `overrides:`) - always win while
     they are in the file; a correction removed from the file goes back to unmapped and is
     mapped again by 2 or 3;
  2. the pipeline's own main actor (videos.main_actor of the video that uploaded that YouTube
     id) - no Claude request;
  3. Claude, in batches of BATCH titles, newest first, while --max-requests lasts (default 3 -
     the deploy run);
     "none" is "no single actor". A row Claude's answer does not name stays unmapped and counts
     as "no single actor" until a later run.

--show prints the mapping as it is - no Claude request, nothing written (the owner's readable
view). --dry-run makes the requests and prints, but writes nothing. Run in the channel_setup
container:
    docker compose --profile tools run --rm channel_setup python -m scripts.map_actors delta_ledger --show
"""

import argparse
import asyncio
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field

from sqlalchemy import select

from shared import actors as A

BATCH = 60
DEPLOY_REQUESTS = 3
ACTOR_MAX = 120

Classify = Callable[[list[tuple[str, str]]], Awaitable[dict[str, str | None]]]


@dataclass
class Report:
    published: list[tuple[str, str, str | None, str]] = field(default_factory=list)  # id, title, actor, by
    requests: int = 0
    unmapped_left: int = 0


SCHEMA = {
    "type": "object",
    "properties": {
        "mappings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "actor": {"type": "string", "maxLength": ACTOR_MAX},
                },
                "required": ["id", "actor"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["mappings"],
    "additionalProperties": False,
}


async def claude_classify(items: list[tuple[str, str]]) -> dict[str, str | None]:
    """One request: each video's main actor, by its title."""
    from shared.llm_client import LLMClient

    videos = "\n".join(f"- id={vid}: {title}" for vid, title in items)
    answer = await LLMClient().generate_json(
        prompt=(
            "For each video, name the ONE company, organisation or person its claim is mainly about, judging "
            "by its title - a short name as a narrator would say it (\"Nvidia\", \"the Federal Reserve\", "
            f"\"Sam Altman\"). Answer \"{A.NONE}\" when the title has no single main actor - never guess.\n\n"
            f"## Videos\n{videos}"
        ),
        schema=SCHEMA,
        system="You name the main actor of YouTube videos of an AI and technology channel. Be strict.",
        max_tokens=8192,
    )
    return {str(m.get("id")): m.get("actor") for m in answer.get("mappings") or [] if isinstance(m, dict)}


def _clean(actor) -> str | None:
    """Model output is untrusted (docs/conventions.md): "none" or empty is no single actor."""
    text = " ".join(str(actor or "").split())[:ACTOR_MAX]
    return None if not text or text.casefold() == A.NONE else text


async def _classified(classify: Classify, items, report: Report, budget: list[int]) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for start in range(0, len(items), BATCH):
        if budget[0] == 0:
            break
        batch = items[start:start + BATCH]
        raw = await classify(batch)
        budget[0] -= 1
        report.requests += 1
        # An id the answer does not name - missing, truncated, or echoed as "id=abc" past the
        # prefix strip - stays unmapped (spec 0013, review round 1, M-1).
        answers = {str(k).strip().removeprefix("id=").strip(): v for k, v in (raw or {}).items()}
        for vid, _ in batch:
            if vid in answers:
                out[vid] = _clean(answers[vid])
    return out


async def _long_form_rows(session, channel_id):
    from shared.models import PublishedVideo

    rows = (await session.execute(
        select(PublishedVideo).where(PublishedVideo.channel_id == channel_id).order_by(PublishedVideo.published_at)
    )).scalars().all()
    return [r for r in rows if r.kind != "short"]


def _newest_first(rows):
    """The request budget goes to the newest rows first: they are the ones the last-8 window
    reads (review round 1, M-1). A row without a publish date goes last."""
    dated = sorted((r for r in rows if r.published_at is not None), key=lambda r: r.published_at, reverse=True)
    return dated + [r for r in rows if r.published_at is None]


async def map_channel(session, channel, rules: A.ActorRules, classify: Classify = claude_classify,
                      max_requests: int | None = None) -> Report:
    """Maps in the session; the caller commits (or rolls back for a dry run)."""
    from shared.models import Video, VideoState

    report = Report()
    budget = [-1 if max_requests is None else max_requests]

    videos = (await session.execute(
        select(Video).where(Video.channel_id == channel.id, Video.state != VideoState.REJECTED,
                            Video.main_actor.is_not(None))
    )).scalars().all()
    by_youtube_id = {v.youtube_video_id: v.main_actor for v in videos if v.youtube_video_id}

    rows = await _long_form_rows(session, channel.id)
    todo = []
    for row in rows:
        if row.youtube_video_id in rules.overrides:
            row.main_actor, row.main_actor_mapped_by = rules.overrides[row.youtube_video_id], "owner"
            continue
        if row.main_actor_mapped_by == "owner":
            # The owner removed this correction from actors.yaml: back to unmapped, so the
            # pipeline or Claude maps it again (review round 1, L-1).
            row.main_actor, row.main_actor_mapped_by = None, None
        if row.main_actor_mapped_by is None and row.youtube_video_id in by_youtube_id:
            row.main_actor, row.main_actor_mapped_by = by_youtube_id[row.youtube_video_id][:ACTOR_MAX], "pipeline"
        elif row.main_actor_mapped_by is None:
            todo.append(row)
    todo = _newest_first(todo)
    answers = await _classified(classify, [(r.youtube_video_id, r.title) for r in todo], report, budget)
    for row in todo:
        if row.youtube_video_id in answers:
            row.main_actor, row.main_actor_mapped_by = answers[row.youtube_video_id], "auto"
    report.unmapped_left = sum(1 for r in rows if r.main_actor_mapped_by is None)
    report.published = [(r.youtube_video_id, r.title, r.main_actor, r.main_actor_mapped_by or "not mapped")
                        for r in rows]
    return report


async def current(session, channel) -> Report:
    """The mapping as stored - no request, nothing changed (--show)."""
    rows = await _long_form_rows(session, channel.id)
    return Report(
        published=[(r.youtube_video_id, r.title, r.main_actor, r.main_actor_mapped_by or "not mapped") for r in rows],
        unmapped_left=sum(1 for r in rows if r.main_actor_mapped_by is None),
    )


def print_report(slug: str, report: Report) -> None:
    print(f"== {slug}: published long-form videos ({len(report.published)})")
    for vid, title, actor, by in report.published:
        label = actor or ("no single actor" if by != "not mapped" else "-")
        print(f"  {vid}  {label:<28}  [{by}]  {title}")
    print(f"== {slug}: {report.requests} Claude request(s); {report.unmapped_left} left unmapped"
          + (" (they count as no single actor until the next run)" if report.unmapped_left else ""))


async def run(argv: list[str] | None = None, classify: Classify = claude_classify) -> int:
    from shared.db import get_session
    from shared.models import Channel

    parser = argparse.ArgumentParser(description="Give a channel's published long-form videos their main actor (spec 0017).")
    parser.add_argument("slug")
    parser.add_argument("--show", action="store_true", help="print the stored mapping - no request, nothing written")
    parser.add_argument("--dry-run", action="store_true", help="map and print, write nothing")
    parser.add_argument("--max-requests", type=int, default=DEPLOY_REQUESTS,
                        help=f"Claude requests at most (default {DEPLOY_REQUESTS}, {BATCH} titles each)")
    args = parser.parse_args(argv)

    rules = A.load_actor_rules(args.slug)
    if rules is None:
        print(f"{args.slug}: no actor rules (config/channels/{args.slug}/actors.yaml) - nothing to map")
        return 1
    async with get_session() as session:
        channel = (await session.execute(select(Channel).where(Channel.slug == args.slug))).scalar_one()
        if args.show:
            print_report(args.slug, await current(session, channel))
            return 0
        report = await map_channel(session, channel, rules, classify, max_requests=args.max_requests)
        print_report(args.slug, report)
        if args.dry_run:
            await session.rollback()
            print("dry run - nothing written")
            return 0
        await session.commit()
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(argv))


if __name__ == "__main__":
    sys.exit(main())
