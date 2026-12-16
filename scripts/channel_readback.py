"""Read-only read-back of spec 0024's live criteria (plan R-15) - no write, no credential printed.

For each active channel, from YouTube's own answers:
  - AC-10/AC-11: every upload's declared audio language (`--video <id>` names a fresh upload);
  - AC-12: `--snapshot FILE` saves title, description, tags, category and privacy of every upload
    before the backfill (it reads no table of migration 0039, so it runs before the migration); `--compare FILE` reads them again after it and lists any difference;
  - AC-14: every non-retired sub-niche has a public playlist, every published long-form video
    with a sub-niche is in it, retired sub-niche playlists are private and still exist;
  - AC-15: the channel keywords hold no retired clinical term and fit 500 characters.
Cost: a few Data API units per 50 videos (list calls only).

Run on the server, after deploy:
  docker compose exec -T dashboard python -m scripts.channel_readback [--snapshot F | --compare F]
"""

import argparse
import asyncio
import json
import sys

from sqlalchemy import select

from shared.channel_changes import CLINICAL_WORDS, KEYWORDS_MAX, _known_playlist_ids, _video_sub_niches
from shared.concepts import load_sub_niches
from shared.db import get_session
from shared.models import Channel
from shared.youtube_client import YouTubeClient

KEPT = ("title", "description", "tags", "categoryId")


async def _details(client, ids: list[str]) -> dict[str, dict]:
    """{id: {title, description, tags, categoryId, privacy, audio}} through the client's reads."""
    snippets = await client.get_video_snippets(ids)
    privacy = await client.get_video_privacy(ids)
    return {vid: {**{k: s.get(k) for k in KEPT}, "privacy": privacy.get(vid), "audio": s.get("defaultAudioLanguage")}
            for vid, s in snippets.items()}


async def check(session, channel: Channel, client, snapshot: dict | None, videos: list[str],
                videos_only: bool = False) -> tuple[list[str], dict]:
    """`videos_only`: the pre-migration snapshot - it reads no table migration 0039 adds."""
    lines: list[str] = []
    ids = await client.list_upload_ids()
    details = await _details(client, ids)
    unset = [vid for vid, d in details.items() if not d["audio"]]
    lines.append(f"AC-11 audio language: {len(details) - len(unset)} of {len(details)} declare one"
                 + (f" - missing: {', '.join(unset[:20])}" if unset else ""))
    for vid in videos:
        if vid in details:
            lines.append(f"AC-10 {vid}: defaultAudioLanguage={details[vid]['audio']!r}")
    if snapshot is not None:
        before = snapshot.get(channel.slug, {})
        changed = [vid for vid, d in before.items() if vid in details
                   and {k: details[vid][k] for k in (*KEPT, "privacy")} != {k: d[k] for k in (*KEPT, "privacy")}]
        lines.append(f"AC-12 unchanged after the backfill: {len(before) - len(changed)} of {len(before)}"
                     + (f" - changed: {', '.join(changed)}" if changed else ""))
    if videos_only:
        return lines, details

    playlists = {p["id"]: p for p in await client.list_my_playlists()}
    by_title = {p["title"].casefold().strip(): p for p in playlists.values()}
    known = await _known_playlist_ids(session, channel)
    long_form, shorts = await _video_sub_niches(session, channel)
    for sub in load_sub_niches(channel.slug):
        title = sub.get("playlist_title") or sub["name"]
        live = playlists.get(known.get(sub["name"], "")) or (None if sub.get("retired") else by_title.get(title.casefold()))
        if sub.get("retired"):
            state = "missing (was it deleted?)" if live is None and known.get(sub["name"]) else (
                "no playlist" if live is None else live["privacy"])
            lines.append(f"AC-14 retired {sub['name']}: {state}")
            continue
        if live is None:
            lines.append(f"AC-14 {sub['name']}: NO PLAYLIST")
            continue
        members = set(await client.list_playlist_video_ids(live["id"]))
        expected = [vid for vid, (s, _) in long_form.items() if s == sub["name"]
                    and details.get(vid, {}).get("privacy") == "public" and vid not in shorts]
        missing = [vid for vid in expected if vid not in members]
        lines.append(f"AC-14 {sub['name']}: {live['privacy']} playlist, {len(expected) - len(missing)} of "
                     f"{len(expected)} published videos in it" + (f" - missing: {', '.join(missing)}" if missing else ""))
    _, keywords = await client.get_channel_keywords()
    clinical = [w for w in CLINICAL_WORDS if w in keywords.casefold()]
    lines.append(f"AC-15 keywords: {len(keywords)} characters (limit {KEYWORDS_MAX})"
                 + (f" - clinical terms: {', '.join(clinical)}" if clinical else " - no clinical term"))
    return lines, details


async def run(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="Read-only read-back of spec 0024's live criteria.")
    parser.add_argument("--snapshot", help="save every upload's metadata here (before the backfill)")
    parser.add_argument("--compare", help="compare with a snapshot saved before the backfill")
    parser.add_argument("--video", action="append", default=[], help="a fresh upload's ID (AC-10)")
    args = parser.parse_args(argv)
    snapshot = json.loads(open(args.compare, encoding="utf-8").read()) if args.compare else None
    saved: dict = {}
    async with get_session() as session:
        channels = (await session.execute(
            select(Channel).where(Channel.status == "active", Channel.youtube_refresh_token.is_not(None))
            .order_by(Channel.slug)
        )).scalars().all()
        for channel in channels:
            print(f"== {channel.name}")
            lines, details = await check(session, channel, YouTubeClient(channel), snapshot, args.video,
                                         videos_only=bool(args.snapshot))
            for line in lines:
                print(f"   {line}")
            saved[channel.slug] = details
    if args.snapshot:
        with open(args.snapshot, "w", encoding="utf-8") as fh:
            json.dump(saved, fh)
        print(f"snapshot saved: {args.snapshot}")
    return 0


def main(argv: list[str] | None = None) -> int:
    return asyncio.run(run(sys.argv[1:] if argv is None else argv))


if __name__ == "__main__":
    sys.exit(main())
