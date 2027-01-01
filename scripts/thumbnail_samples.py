"""Spec 0023 AC-11 / spec 0025 CB-6 - the samples the owner approves before the deploy: three
real topics per channel, one thumbnail per design, made exactly as production will make them
(services/thumbnail_gen make_thumbnail: Claude's spec for the design, the honesty check, the image
model under the monthly ledger, licensed Commons photos, fallbacks). --designs experiments (the
default) renders each channel's two experimental designs; --designs all renders all five.

The topics are the channel's latest long-form videos that have a script. They were made before
spec 0023, so each first gets a thumbnail concept from Claude under the same rules idea_gen now
enforces (an unusable concept is asked for once more, like a refused idea). Nothing is written to
the videos: the files go to --out (outside the repo; on the server data/thumbnail_samples/, plan
R-8) with an index.html for the review. Experiments: at most 6 images (~US$0.25); all: ~24.

Run on the server (needs the database, claude_text and the image key). Before the deploy the
running image is the old code and migration 0038 is not applied, so mount a checkout of this
branch over /app and pass --no-ledger (the run counts its own spend and stops buying images
above --budget, default US$1.5):
  git fetch && git worktree add ../ytsystem-0023 origin/feature/0023-strong-thumbnails
  docker compose -p <project> run --rm -e GEMINI_API_KEY=... -v "$PWD/../ytsystem-0023:/app:ro" \\
      -v "$PWD/data/thumbnail_samples:/out" thumbnail_gen \\
      python -m scripts.thumbnail_samples --out /out --no-ledger
After the deploy, without --no-ledger, the spend goes into the image ledger.
"""

import argparse
import asyncio
import html
import sys
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from services.idea_gen.generator import _thumbnail_schema
from decimal import Decimal

from services.thumbnail_gen.generator import _image_client, make_thumbnail
from shared.db import get_session
from shared.image_client import ImageCapReached, ImageClient
from shared.llm_client import LLMClient
from shared.look import load_look
from shared.models import Channel, Video
from shared.thumbnail_concept import concept_refusal, normalize

CHANNELS = ("mind_patterns", "delta_ledger", "line_item")
TOPICS = 3

CONCEPT_PROMPT = (
    "Give this finished video its thumbnail concept: focal_subject (the one figure, object, scene, "
    "number or chart the image shows - no real person's face, no logo, no text), hook (at most 3 "
    "words, adds to the title and shares at most one word with it, articles and prepositions not "
    "counted; any number or name in it appears word for word in the script), accent_word (one word "
    "of the hook), style (one of the offered styles)."
)


class BudgetLedger:
    """--no-ledger: before migration 0038 there is no image_spend_months table; the run counts its
    own spend and stops buying images past --budget (the rest become fallbacks)."""

    def __init__(self, budget: Decimal):
        self.budget, self.total = budget, Decimal("0")

    def current_month(self) -> str:
        return "budget"  # one run, one budget

    async def reserve(self, price, month=None):
        if self.total + price > self.budget:
            raise ImageCapReached(f"--budget ${self.budget} reached")
        self.total += price
        return self.total

    async def refund(self, price, month=None):
        self.total -= price


def _topics_query(channel_id, limit: int):
    """Named columns only: the script runs before migration 0038, and select(Video) would put every
    column the branch maps (thumbnail_concept, ...) into the SELECT (review r1, H-1)."""
    return (
        select(Video.id, Video.title, Video.concept_anchor, Video.script, Video.main_actor)
        .where(Video.channel_id == channel_id, Video.script.is_not(None))
        .order_by(Video.created_at.desc()).limit(limit)
    )


async def _topics(slug: str, limit: int):
    async with get_session() as session:
        channel_id = (await session.execute(select(Channel.id).where(Channel.slug == slug))).scalar_one()
        rows = (await session.execute(_topics_query(channel_id, limit))).all()
    return rows


async def _concept(llm, video, styles) -> dict | None:
    prompt = f"{CONCEPT_PROMPT}\n\nTitle: {video.title}\nConcept: {video.concept_anchor}\n\nScript:\n{video.script}"
    for _ in (1, 2):
        answer = await llm.generate_json(prompt=prompt, schema=_thumbnail_schema(list(styles)), max_tokens=1024)
        reason = concept_refusal(answer, video.title or "", styles)
        if reason is None:
            return normalize(answer)
        prompt += f"\n\nYour concept was refused: {reason}. Give a usable one."
    return None


def _designs(look, which: str) -> tuple[str, ...]:
    return look.experiments if which == "experiments" else look.designs


async def run(out: Path, no_ledger: bool = False, budget: float = 1.5, which: str = "experiments") -> int:
    out.mkdir(parents=True, exist_ok=True)
    llm = LLMClient()
    ledger = BudgetLedger(Decimal(str(budget))) if no_ledger else None
    images = ImageClient(ledger=ledger) if no_ledger else _image_client()
    sections = []
    for slug in CHANNELS:
        look = load_look(slug).thumbnail
        styles = look.styles
        for video in await _topics(slug, TOPICS):
            concept = await _concept(llm, video, styles)
            if concept is None:
                print(f"{slug}: {video.title!r} - no usable concept after two tries, skipped")
                continue
            sample = SimpleNamespace(id=f"{slug}-{video.id}", title=video.title, concept_anchor=video.concept_anchor,
                                     script=video.script, main_actor=video.main_actor, thumbnail_concept=concept)
            variants = []
            for design in _designs(look, which):
                one = (await make_thumbnail(sample, slug, design, llm=llm, images=images,
                                            out_dir=out / sample.id / design))[0]
                one["path"] = f"{sample.id}/{design}/thumbnail-1.jpg"  # relative to index.html
                variants.append(one)
            cells = "".join(
                f'<td><img src="{html.escape(v["path"])}" width="420"><br>{html.escape(v["hook"])} - '
                f'{v["design"]} - {html.escape(v["image_source"])}{" - FALLBACK" if v["fallback"] else ""}'
                f'{("<br><small>" + html.escape(v["credit"]) + "</small>") if v["credit"] else ""}</td>'
                for v in variants
            )
            sections.append(f"<tr><td><b>{slug}</b><br>{html.escape(video.title or '')}<br>"
                            f"<small>{html.escape(str(concept))}</small></td>{cells}</tr>")
            print(f"{slug}: {video.title!r} - {[v['image_source'] for v in variants]}")
    (out / "index.html").write_text(
        "<!doctype html><meta charset=utf-8><title>Thumbnail samples</title>"
        f"<table border=1 cellpadding=6>{''.join(sections)}</table>", encoding="utf-8")
    if ledger is not None:
        print(f"spent ${ledger.total} (estimate, rounded up; not in the ledger)")
    print(f"open {out / 'index.html'}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, help="output folder outside the repo")
    parser.add_argument("--no-ledger", action="store_true", help="before migration 0038: count spend here")
    parser.add_argument("--budget", type=float, default=1.5, help="--no-ledger: stop buying images above this")
    parser.add_argument("--designs", choices=("experiments", "all"), default="experiments",
                        help="spec 0025: the two experimental designs per channel, or all five")
    args = parser.parse_args(argv)
    return asyncio.run(run(Path(args.out), args.no_ledger, args.budget, args.designs))


if __name__ == "__main__":
    sys.exit(main())
