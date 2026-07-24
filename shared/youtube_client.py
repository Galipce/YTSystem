"""Thin async YouTube Data API v3 client, OAuth-authenticated.

All calls are gated through shared.quota.YouTubeQuotaTracker per
CLAUDE.md section 8 ("tüm çağrılar shared/quota.py üzerinden geçer").
Access tokens are cached in redis (TTL = token expiry) so we don't
re-mint one per call.
"""

import httpx
from redis.asyncio import Redis

from shared.config import settings
from shared.quota import YouTubeQuotaTracker

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://www.googleapis.com/youtube/v3"
ACCESS_TOKEN_KEY = "yt_access_token"

# Approximate per-call costs, per YouTube Data API v3 quota docs.
COST_VIDEOS_LIST = 1
COST_SEARCH_LIST = 100
COST_CHANNELS_LIST = 1


class YouTubeClient:
    def __init__(self, redis: Redis | None = None):
        self._redis = redis or Redis.from_url(settings.redis_url)
        self._quota = YouTubeQuotaTracker(self._redis)

    async def _get_access_token(self) -> str:
        cached = await self._redis.get(ACCESS_TOKEN_KEY)
        if cached:
            return cached.decode() if isinstance(cached, bytes) else cached

        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.post(
                TOKEN_URL,
                data={
                    "client_id": settings.youtube_client_id,
                    "client_secret": settings.youtube_client_secret,
                    "refresh_token": settings.youtube_refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            data = resp.json()

        token = data["access_token"]
        ttl = max(int(data.get("expires_in", 3600)) - 60, 60)
        await self._redis.set(ACCESS_TOKEN_KEY, token, ex=ttl)
        return token

    async def _get(self, path: str, params: dict, cost: int) -> dict:
        await self._quota.consume(cost)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{API_BASE}/{path}",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
        if resp.status_code == 401:
            await self._redis.delete(ACCESS_TOKEN_KEY)
            token = await self._get_access_token()
            async with httpx.AsyncClient(timeout=15) as client:
                resp = await client.get(
                    f"{API_BASE}/{path}",
                    params=params,
                    headers={"Authorization": f"Bearer {token}"},
                )
        resp.raise_for_status()
        return resp.json()

    async def get_trending_videos(self, region_code: str = "US", max_results: int = 25) -> list[dict]:
        data = await self._get(
            "videos",
            {"part": "snippet,statistics", "chart": "mostPopular", "regionCode": region_code, "maxResults": max_results},
            COST_VIDEOS_LIST,
        )
        return data.get("items", [])

    async def search_videos(self, query: str, region_code: str = "US", max_results: int = 25) -> list[dict]:
        data = await self._get(
            "search",
            {
                "part": "snippet",
                "q": query,
                "type": "video",
                "regionCode": region_code,
                "maxResults": max_results,
                "order": "relevance",
            },
            COST_SEARCH_LIST,
        )
        return data.get("items", [])

    async def get_channel_stats(self, channel_ids: list[str]) -> list[dict]:
        if not channel_ids:
            return []
        data = await self._get(
            "channels",
            {"part": "statistics,snippet", "id": ",".join(channel_ids)},
            COST_CHANNELS_LIST,
        )
        return data.get("items", [])

    async def get_video_stats(self, video_ids: list[str]) -> list[dict]:
        if not video_ids:
            return []
        data = await self._get(
            "videos",
            {"part": "statistics", "id": ",".join(video_ids)},
            COST_VIDEOS_LIST,
        )
        return data.get("items", [])
