"""Spec 0030, AC-14 - run the fact check on stored videos and print what it finds. Reads the
database, writes nothing; one Claude request per video.

    docker compose exec -T script_gen python - <id prefix> ... < scripts/fact_check_probe.py
"""

import asyncio
import sys
from datetime import datetime, timezone

from sqlalchemy import String, cast, select

from services.script_gen.facts import check
from shared.db import get_session
from shared.fact_check import TEXTS, wrong
from shared.llm_client import LLMClient
from shared.models import Video


async def main(prefixes: list[str]) -> None:
    for prefix in prefixes:
        async with get_session() as session:
            video = (await session.execute(select(Video).where(cast(Video.id, String).like(f"{prefix}%")))).scalars().one()
        claims = await check(LLMClient(), {k: getattr(video, c) for k, c in TEXTS.items()}, datetime.now(timezone.utc))
        print(f"\n== {video.title} - {len(claims)} claims, {len(wrong(claims))} wrong")
        for c in claims:
            print(f"[{c['verdict']}] {c['quote']}")
            if c["url"]:
                print(f"    {c['correct']} | {c['publisher']}, {c['date']} | {c['url']}")


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1:]))
