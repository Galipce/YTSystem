"""Niche scoring model per CLAUDE.md section 5.2 (weights sum to 100):

    demand 25 | competition weakness 20 | RPM/geo value 20
    | producibility 15 | policy risk (inverse) 10 | multilingual scale 10

Scores every (category, country) combination — see config/niches.yaml for
the 4 trend-reactive content-format categories and the 6 top-RPM
English-language countries they're each evaluated against. Reads
trend_snapshots (demand) written by trend_collector, scrapes YouTube
search via yt-dlp once per category for competition weakness, and reads
the static config/*.yaml heuristics for the rest. Writes one row per
(category, country) to niche_scores.

Zero YouTube Data API quota since 2026-08-26. It previously spent one
100-unit search.list per (category, country) — 36 calls, ~3,600 units
per run out of a single channel's 10,000/day, all billed to
get_default_channel — which is what actually blocked a real Shorts
upload. yt-dlp reads the same public search results for free. The
tradeoff is documented on _youtube_signals: yt-dlp cannot region-target
search, so competition is now geo-invariant, while the per-country
dimension still lives in demand (Google Trends) and RPM (config).

Demand fallback: Google Trends (pytrends) is commonly rate-limited from
datacenter IPs (docs/open-questions.md #4) — when trend_snapshots has no
fresh google_trends rows for a (category, country), demand falls back to
a YouTube search-volume proxy (average view count of that country's top
search results for the category) instead of a flat neutral default.
"""

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from sqlalchemy import insert, select

from shared.db import get_session
from shared.models import NicheScore, TrendSnapshot

logger = logging.getLogger(__name__)

CONFIG_DIR = Path(__file__).resolve().parents[2] / "config"
LOOKBACK = timedelta(days=7)
COMPETITION_SUBS_CAP = 5_000_000
DEMAND_RISING_PCT_CAP = 2000.0
DEMAND_VIEWS_CAP = 3_000_000


def _load_config() -> tuple[list[dict], list[str], dict]:
    niches_doc = yaml.safe_load((CONFIG_DIR / "niches.yaml").read_text())
    categories = niches_doc["categories"]
    geos = niches_doc["geos"]
    rpm_doc = yaml.safe_load((CONFIG_DIR / "rpm-benchmarks.yaml").read_text())
    return categories, geos, rpm_doc


def _ytdlp_search(keyword: str, max_results: int) -> tuple[list[int], list[int]]:
    """(subscriber_counts, view_counts) for the top `max_results` search
    hits, scraped via yt-dlp. Runs in a worker thread - yt-dlp is
    blocking and this is called from async code.

    Two passes because the flat (cheap) search listing carries
    view_count but leaves channel_follower_count null; subscriber counts
    need one extra fetch per distinct channel. Verified live 2026-08-26:
    flat search returns title/view_count/channel_id, and a per-channel
    fetch returns channel_follower_count."""
    import yt_dlp

    flat_opts = {"quiet": True, "no_warnings": True, "extract_flat": True, "skip_download": True}
    views: list[int] = []
    channel_ids: list[str] = []
    with yt_dlp.YoutubeDL(flat_opts) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{keyword}", download=False)
        for entry in (info or {}).get("entries", []) or []:
            if entry.get("view_count") is not None:
                views.append(int(entry["view_count"]))
            if entry.get("channel_id"):
                channel_ids.append(entry["channel_id"])

    subs: list[int] = []
    channel_opts = dict(flat_opts, playlist_items="1")
    for channel_id in dict.fromkeys(channel_ids):  # de-duped, order preserved
        try:
            with yt_dlp.YoutubeDL(channel_opts) as ydl:
                channel_info = ydl.extract_info(f"https://www.youtube.com/channel/{channel_id}", download=False)
            followers = (channel_info or {}).get("channel_follower_count")
            if followers is not None:
                subs.append(int(followers))
        except Exception as exc:  # one unreachable channel shouldn't lose the whole signal
            logger.warning("niche_analyzer: yt-dlp channel lookup failed for %s: %s", channel_id, exc)
    return subs, views


async def _youtube_signals(keyword: str) -> tuple[float, float]:
    """(competition_weakness, demand_proxy) for one niche keyword, via
    yt-dlp instead of the YouTube Data API.

    Was `search.list` at 100 quota units per (category, country) - 36
    calls, ~3,600 units per run, over a third of a channel's entire
    10,000/day budget, all charged to get_default_channel. That is what
    actually blocked a real Shorts upload on 2026-08-26. yt-dlp scrapes
    the same public search results at zero API quota (agent-reach, the
    free-access tooling already documented for this repo in
    .claude/agents/youtube-strategist.md, uses yt-dlp for YouTube the
    same way).

    NO geo parameter, deliberately: yt-dlp cannot target search by
    region. Verified live 2026-08-26 - `--geo-bypass-country US` and
    `DE` returned byte-identical result sets, so accepting a geo
    argument here would be a lie that silently produced identical
    "per-country" numbers. The caller now computes this once per niche
    and reuses it across that niche's countries.

    What that costs: the competition score (20% of the total) is now
    geo-invariant. What it does NOT cost: the geo dimension overall
    survives intact, because demand (25%) comes from Google Trends
    per-country rows (see _demand_score - the YouTube view proxy is only
    its outage fallback) and RPM (20%) is per-country config. So
    per-country scores still differentiate on 45% of the weight, just
    not on competition."""
    try:
        subs, views = await asyncio.to_thread(_ytdlp_search, keyword, 5)
    except Exception as exc:
        logger.warning("niche_analyzer: yt-dlp signal lookup failed for %r: %s", keyword, exc)
        return 50.0, 40.0  # same neutral defaults the API path used on failure

    competition = 50.0
    if subs:
        avg_subs = sum(subs) / len(subs)
        competition = (1 - min(avg_subs, COMPETITION_SUBS_CAP) / COMPETITION_SUBS_CAP) * 100.0

    demand_proxy = 40.0
    if views:
        avg_views = sum(views) / len(views)
        demand_proxy = min(100.0, (avg_views / DEMAND_VIEWS_CAP) * 100.0)

    return competition, demand_proxy


async def _demand_score(niche: str, geo: str, fallback: float) -> float:
    since = datetime.now(timezone.utc) - LOOKBACK
    async with get_session() as session:
        result = await session.execute(
            select(TrendSnapshot.value).where(
                TrendSnapshot.source == "google_trends",
                TrendSnapshot.category == niche,
                TrendSnapshot.geo == geo,
                TrendSnapshot.metric_type == "rising_pct",
                TrendSnapshot.collected_at >= since,
            )
        )
        values = [row[0] for row in result.all()]
    if not values:
        return fallback  # pytrends outage (or simply no rising queries) -> YouTube search-volume proxy
    avg = sum(values) / len(values)
    return min(100.0, (avg / DEMAND_RISING_PCT_CAP) * 100.0)


def _rpm_score(niche: str, geo: str, rpm_doc: dict) -> float:
    base = rpm_doc["base_rpm_US"].get(niche)
    multiplier = rpm_doc["country_multiplier"].get(geo)
    if not base or multiplier is None:
        return 0.0
    effective_rpm = (base["rpm_low"] + base["rpm_high"]) / 2 * multiplier

    max_effective = max(
        (b["rpm_low"] + b["rpm_high"]) / 2 * m
        for b in rpm_doc["base_rpm_US"].values()
        for m in rpm_doc["country_multiplier"].values()
    )
    return (effective_rpm / max_effective) * 100.0 if max_effective else 0.0


async def run_scoring() -> int:
    categories, geos, rpm_doc = _load_config()
    rows = []

    for entry in categories:
        niche = entry["niche"]
        producibility = float(entry["producibility"])
        policy_risk_score = 100.0 - float(entry["policy_risk"])
        multilingual = float(entry["multilingual_scalability"])

        # Once per niche, not once per (niche, country): the yt-dlp
        # signal is geo-invariant by nature (see _youtube_signals), so
        # calling it per country would just repeat identical scraping
        # work 6x. Drops this loop from 36 lookups to 6.
        competition, demand_proxy = await _youtube_signals(entry["keywords"][0])

        for geo in geos:
            demand = await _demand_score(niche, geo, demand_proxy)
            rpm = _rpm_score(niche, geo, rpm_doc)

            total = (
                demand * 0.25
                + competition * 0.20
                + rpm * 0.20
                + producibility * 0.15
                + policy_risk_score * 0.10
                + multilingual * 0.10
            )

            rows.append(
                {
                    "id": uuid.uuid4(),
                    "niche": niche,
                    "geo": geo,
                    "demand_score": demand,
                    "competition_score": competition,
                    "rpm_score": rpm,
                    "producibility_score": producibility,
                    "policy_risk_score": policy_risk_score,
                    "multilingual_score": multilingual,
                    "total_score": total,
                }
            )

    if not rows:
        return 0

    async with get_session() as session:
        await session.execute(insert(NicheScore), rows)
        await session.commit()

    return len(rows)
