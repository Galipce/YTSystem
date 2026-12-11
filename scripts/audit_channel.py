"""Read-only channel audit (spec 0008, requirement 7).

A checklist per channel, `ok` / `attention` with the reason, from YouTube's
own answers - two read calls (2 quota units), no write, no credential printed:
  1. channels.list part=snippet,brandingSettings,status mine=true
  2. playlists.list part=snippet id=<the "all episodes" playlist + every
     sub-niche playlist in config/channels/<slug>/sub_niches.yaml>
The imported published titles (spec 0007) are measured against YouTube's
title limit and the channel's title rule (shared/youtube_metadata.py).
Spec 0019: a cross-channel section compares every pair of audited channels (voice, thumbnail
system, on-screen style, episode structure, publishing hour) from the database and
config/channels/ - no extra YouTube call.

Run on the server:
  docker compose --profile tools run --rm channel_setup python -m scripts.audit_channel [slug ...]
"""

import argparse
import asyncio
import sys
from itertools import combinations
from pathlib import Path

import yaml
from sqlalchemy import select

from shared.db import get_session
from shared.look import compare_channels
from shared.models import Channel, PublishedVideo
from shared.youtube_metadata import CHANNEL_TITLE_MAX, FORBIDDEN, TITLE_MAX

ROOT = Path(__file__).resolve().parents[1]
CHANNEL_DESCRIPTION_MAX = 1000  # YouTube's limit for a channel description
CHANNEL_KEYWORDS_MAX = 500
EXPECTED_LANGUAGE = "en"  # every script is English (config/channels/<slug>/sources.yaml)
PLAYLISTS_PER_CALL = 50


def sub_niche_playlists(slug: str) -> dict[str, str]:
    path = ROOT / "config" / "channels" / slug / "sub_niches.yaml"
    if not path.exists():
        return {}
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return {e["name"]: e["playlist_id"] for e in doc.get("sub_niches", []) if e.get("playlist_id")}


def _line(ok: bool, item: str, detail: str) -> tuple[str, str, str]:
    return ("ok" if ok else "attention", item, detail)


def check_channel(item: dict) -> list[tuple[str, str, str]]:
    sn, br, st = item.get("snippet", {}), item.get("brandingSettings", {}), item.get("status", {})
    ch = br.get("channel", {})
    description = sn.get("description") or ""
    first_line = description.strip().splitlines()[0] if description.strip() else ""
    keywords = ch.get("keywords") or ""
    out = [
        _line(bool(sn.get("title")), "title", sn.get("title") or "missing"),
        _line(bool(sn.get("customUrl")), "handle", sn.get("customUrl") or "missing"),
        _line(0 < len(description) <= CHANNEL_DESCRIPTION_MAX, "description length",
              f"{len(description)} characters (limit {CHANNEL_DESCRIPTION_MAX})"),
        _line(bool(first_line), "description first line", first_line[:120] or "empty"),
        _line(0 < len(keywords) <= CHANNEL_KEYWORDS_MAX, "keywords",
              f"{len(keywords)} characters" if keywords else "none set"),
        _line(bool(sn.get("country")), "country",
              f"{sn.get('country')} (must be the owner's residence for AdSense; audience comes from content)"
              if sn.get("country") else "not set"),
        _line((sn.get("defaultLanguage") or ch.get("defaultLanguage")) == EXPECTED_LANGUAGE, "default language",
              str(sn.get("defaultLanguage") or ch.get("defaultLanguage") or "not set")),
        _line(st.get("madeForKids") is False and st.get("selfDeclaredMadeForKids") is False, "made for kids",
              f"madeForKids={st.get('madeForKids')}, selfDeclared={st.get('selfDeclaredMadeForKids')}"),
        _line(st.get("longUploadsStatus") == "allowed", "long uploads", str(st.get("longUploadsStatus"))),
        _line(st.get("privacyStatus") == "public", "channel visibility", str(st.get("privacyStatus"))),
        _line(bool((br.get("image") or {}).get("bannerExternalUrl")), "banner",
              "set" if (br.get("image") or {}).get("bannerExternalUrl") else "not set"),
    ]
    return out


def check_playlists(all_episodes: str | None, sub_niches: dict[str, str], found: dict[str, str]) -> list:
    out = []
    if not all_episodes:
        out.append(_line(False, "all-episodes playlist", "not configured (<SLUG>_YOUTUBE_PLAYLIST_ID)"))
    else:
        out.append(_line(all_episodes in found, "all-episodes playlist",
                         f"{found[all_episodes]!r}" if all_episodes in found else f"{all_episodes} not found on YouTube"))
    for name, pid in sorted(sub_niches.items()):
        out.append(_line(pid in found, f"playlist {name}",
                         f"{found[pid]!r}" if pid in found else f"{pid} not found on YouTube"))
    if not sub_niches:
        out.append(_line(False, "sub-niche playlists", "none configured"))
    return out


def check_titles(titles: list[str]) -> list:
    over_limit = [t for t in titles if len(t) > TITLE_MAX or any(c in t for c in FORBIDDEN)]
    over_rule = [t for t in titles if len(t) > CHANNEL_TITLE_MAX]
    out = [
        _line(not over_limit, "published titles: YouTube limits",
              f"{len(over_limit)} of {len(titles)} break them" + (f" - e.g. {over_limit[0]!r}" if over_limit else "")),
        _line(not over_rule, f"published titles: <= {CHANNEL_TITLE_MAX} characters",
              f"{len(over_rule)} of {len(titles)} longer" + (f" - e.g. {over_rule[0]!r}" if over_rule else "")),
    ]
    if not titles:
        out = [_line(False, "published titles", "none imported (run setup with --import-published)")]
    return out


async def audit(channel, client, titles: list[str]) -> list[tuple[str, str, str]]:
    if not (channel.youtube_refresh_token and channel.youtube_client_id):
        return [("attention", "access", "no access yet - nothing to audit")]
    data = await client._get("channels", {"part": "snippet,brandingSettings,status", "mine": "true"}, 1)
    items = data.get("items") or []
    if not items:
        return [("attention", "access", "the access reaches no YouTube channel")]
    lines = check_channel(items[0])
    sub_niches = sub_niche_playlists(channel.slug)
    ids = [i for i in [channel.youtube_playlist_id_all_episodes, *sub_niches.values()] if i][:PLAYLISTS_PER_CALL]
    found: dict[str, str] = {}
    if ids:
        answer = await client._get("playlists", {"part": "snippet", "id": ",".join(ids),
                                                 "maxResults": str(PLAYLISTS_PER_CALL)}, 1)
        found = {p["id"]: p.get("snippet", {}).get("title", "") for p in answer.get("items") or []}
    lines += check_playlists(channel.youtube_playlist_id_all_episodes, sub_niches, found)
    lines += check_titles(titles)
    return lines


def cross_channel(channels, root: Path = ROOT) -> int:
    """Spec 0019, requirement 6: every pair of audited channels - voice, thumbnail system,
    on-screen style, structure, publishing hour; a shared element is `attention`. Read from the
    database row and config/channels/ only: no YouTube call. Returns the attention count."""
    if len(channels) < 2:
        return 0
    print("== cross-channel (spec 0019)")
    attention = 0
    for a, b in combinations(channels, 2):
        try:
            lines = compare_channels(a, b, root)
        except Exception as exc:  # a missing look/structures file is named, the audit goes on
            lines = [("attention", "separation", f"{a.slug} / {b.slug}: failed ({type(exc).__name__}: {exc})")]
        for status, item, detail in lines:
            print(f"  {status:<9} {item}: {detail}")
            attention += status == "attention"
    return attention


def _default_client(channel):
    from shared.youtube_client import YouTubeClient

    return YouTubeClient(channel)


async def run(argv=None, *, session_factory=get_session, client_factory=_default_client) -> int:
    parser = argparse.ArgumentParser(description="Read-only channel audit (spec 0008).")
    parser.add_argument("slugs", nargs="*", help="channels to audit (default: all)")
    args = parser.parse_args(argv)
    attention = 0
    async with session_factory() as session:
        query = select(Channel).order_by(Channel.slug)
        if args.slugs:
            query = query.where(Channel.slug.in_(args.slugs))
        channels = (await session.execute(query)).scalars().all()
        for channel in channels:
            titles = (await session.execute(
                select(PublishedVideo.title).where(PublishedVideo.channel_id == channel.id)
            )).scalars().all()
            print(f"== {channel.slug} ({channel.status})")
            try:
                lines = await audit(channel, client_factory(channel), list(titles))
            except Exception as exc:  # the kind only - never a body, never a credential
                lines = [("attention", "audit", f"failed ({type(exc).__name__})")]
            for status, item, detail in lines:
                print(f"  {status:<9} {item}: {detail}")
                attention += status == "attention"
    attention += cross_channel(channels)
    print(f"{attention} item(s) need attention")
    return 0


def main(argv=None) -> int:
    return asyncio.run(run(argv))


if __name__ == "__main__":
    sys.exit(main())
