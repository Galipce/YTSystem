"""Thin async YouTube Data API v3 client, OAuth-authenticated.

All calls are gated through shared.quota.YouTubeQuotaTracker per
CLAUDE.md section 8 ("tüm çağrılar shared/quota.py üzerinden geçer").
Access tokens are cached in redis (TTL = token expiry) so we don't
re-mint one per call.
"""

import json
import logging
import re
from typing import TYPE_CHECKING

import httpx
from redis.asyncio import Redis

from shared.config import settings
from shared.quota import YouTubeQuotaTracker

if TYPE_CHECKING:
    from shared.models import Channel

logger = logging.getLogger(__name__)

TOKEN_URL = "https://oauth2.googleapis.com/token"
API_BASE = "https://www.googleapis.com/youtube/v3"
UPLOAD_BASE = "https://www.googleapis.com/upload/youtube/v3"
ANALYTICS_BASE = "https://youtubeanalytics.googleapis.com/v2"

# Approximate per-call costs, per YouTube Data API v3 quota docs.
_ISO8601_DURATION_RE = re.compile(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?")


def _parse_iso8601_duration(duration: str) -> int:
    """"PT1M2S" -> 62. YouTube's contentDetails.duration is always this
    shape (H/M/S components, any subset present) - never fractional
    seconds for a published video."""
    match = _ISO8601_DURATION_RE.match(duration)
    if not match:
        return 0
    hours, minutes, seconds = (int(g) if g else 0 for g in match.groups())
    return hours * 3600 + minutes * 60 + seconds


COST_VIDEOS_LIST = 1
COST_SEARCH_LIST = 100
COST_CHANNELS_LIST = 1
COST_VIDEOS_INSERT = 1600  # the single biggest line item against the 10,000/day budget
COST_VIDEOS_UPDATE = 50
COST_PLAYLIST_INSERT = 50


class YouTubeClient:
    """`channel` supplies this client's own credentials/quota - each
    channel is its own separate Google Cloud OAuth client/project, so
    nothing here reads the process-wide `settings` singleton anymore
    (found live 2026-08-22: that was fine for one channel, but a second
    channel's cached access token / quota counter would otherwise collide
    with the first's under a shared global redis key)."""

    def __init__(self, channel: "Channel", redis: Redis | None = None):
        self._channel_id = str(channel.id)
        self._client_id = channel.youtube_client_id
        self._client_secret = channel.youtube_client_secret
        self._refresh_token = channel.youtube_refresh_token
        self._token_key = f"yt_access_token:{channel.id}"
        self._redis = redis or Redis.from_url(settings.redis_url)
        self._quota = YouTubeQuotaTracker(
            self._redis, channel_id=self._channel_id, daily_quota_units=channel.youtube_daily_quota_units
        )
        # Every httpx.AsyncClient() in this file is constructed with
        # proxy=self._proxy - None (direct connection) unless configured.
        self._proxy = channel.youtube_proxy_url or None

    async def _get_access_token(self) -> str:
        cached = await self._redis.get(self._token_key)
        if cached:
            return cached.decode() if isinstance(cached, bytes) else cached

        async with httpx.AsyncClient(timeout=10, proxy=self._proxy) as client:
            resp = await client.post(
                TOKEN_URL,
                data={
                    "client_id": self._client_id,
                    "client_secret": self._client_secret,
                    "refresh_token": self._refresh_token,
                    "grant_type": "refresh_token",
                },
            )
            resp.raise_for_status()
            data = resp.json()

        token = data["access_token"]
        ttl = max(int(data.get("expires_in", 3600)) - 60, 60)
        await self._redis.set(self._token_key, token, ex=ttl)
        return token

    async def _get(self, path: str, params: dict, cost: int) -> dict:
        await self._quota.consume(cost)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=15, proxy=self._proxy) as client:
            resp = await client.get(
                f"{API_BASE}/{path}",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
            )
        if resp.status_code == 401:
            await self._redis.delete(self._token_key)
            token = await self._get_access_token()
            async with httpx.AsyncClient(timeout=15, proxy=self._proxy) as client:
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

    async def search_videos(
        self,
        query: str,
        region_code: str = "US",
        max_results: int = 25,
        order: str = "relevance",
        published_after: str | None = None,
    ) -> list[dict]:
        params = {
            "part": "snippet",
            "q": query,
            "type": "video",
            "regionCode": region_code,
            "maxResults": max_results,
            "order": order,
        }
        if published_after:
            params["publishedAfter"] = published_after
        data = await self._get(
            "search",
            params,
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

    async def get_my_channel_status(self) -> dict | None:
        """status part (privacyStatus, isLinked, longUploadsStatus,
        madeForKids, isChannelMonetizationEnabled) for the authenticated
        channel - dashboard/app/diagnosis.py's "ruled out" checklist, the
        settings a single wrong toggle can make an otherwise-fine channel
        invisible for (CLAUDE.md's own diagnosis guide, section 2)."""
        data = await self._get("channels", {"part": "status", "mine": "true"}, COST_CHANNELS_LIST)
        items = data.get("items", [])
        return items[0]["status"] if items else None

    async def forget_access_token(self) -> None:
        """Drop the cached access token, so the next call proves the stored
        refresh token itself - channel setup verifies new keys this way and
        never against a token minted from the old ones (spec 0007)."""
        await self._redis.delete(self._token_key)

    async def get_my_channel_identity(self) -> dict | None:
        """{id, title, handle} of the channel this access reaches - one
        read-only call at the lowest cost, used by channel setup to verify
        a channel's keys (spec 0007). None when the access reaches no channel."""
        data = await self._get("channels", {"part": "snippet", "mine": "true"}, COST_CHANNELS_LIST)
        items = data.get("items", [])
        if not items:
            return None
        snippet = items[0].get("snippet", {})
        return {"id": items[0].get("id"), "title": snippet.get("title"), "handle": snippet.get("customUrl")}

    async def get_video_snippet(self, video_id: str) -> dict:
        """videos.list(part=snippet) for one video - update_video_snippet
        requires the FULL snippet object on every call (YouTube rejects a
        partial patch), so a title-only correction needs this to fetch the
        current description/tags/categoryId first rather than clobbering
        them."""
        data = await self._get("videos", {"part": "snippet", "id": video_id}, COST_VIDEOS_LIST)
        items = data.get("items", [])
        if not items:
            raise RuntimeError(f"Video {video_id} not found")
        return items[0]["snippet"]

    async def create_playlist(self, title: str, description: str = "", privacy: str = "public") -> str:
        """playlists.insert - returns the new playlist ID."""
        await self._quota.consume(COST_PLAYLIST_INSERT)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.post(
                f"{API_BASE}/playlists",
                params={"part": "snippet,status"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={
                    "snippet": {"title": title, "description": description},
                    "status": {"privacyStatus": privacy},
                },
            )
        resp.raise_for_status()
        return resp.json()["id"]

    async def get_video_stats(self, video_ids: list[str]) -> list[dict]:
        if not video_ids:
            return []
        data = await self._get(
            "videos",
            {"part": "statistics", "id": ",".join(video_ids)},
            COST_VIDEOS_LIST,
        )
        return data.get("items", [])

    async def get_video_durations(self, video_ids: list[str]) -> dict[str, int]:
        """{video_id: duration_seconds} via contentDetails.duration
        (ISO 8601, e.g. "PT1M2S") - dashboard/app/diagnosis.py needs real
        seconds to place a retention-curve drop-off on a timeline instead
        of just a runtime fraction. Batches up to 50 IDs per call like
        the other videos.list callers here."""
        if not video_ids:
            return {}
        durations: dict[str, int] = {}
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i : i + 50]
            data = await self._get("videos", {"part": "contentDetails", "id": ",".join(batch)}, COST_VIDEOS_LIST)
            for item in data.get("items", []):
                durations[item["id"]] = _parse_iso8601_duration(item["contentDetails"]["duration"])
        return durations

    async def get_video_country_views(self, video_id: str, start_date: str, end_date: str) -> list[dict]:
        """views by country for one video - dashboard/app/diagnosis.py's
        "is this test audience even in a language-appropriate country"
        check (found live 2026-08-26: a channel's audio was English but
        its declared country was Turkey - the test audience's real
        country tells you whether that mismatch is actually in play for
        a given video, rather than guessing from the channel setting)."""
        return await self._report_rows("views", video_id, start_date, end_date, dimensions="country", sort="-views")

    async def get_my_channel_id(self) -> str:
        """Resolves the channel ID owned by the authenticated account -
        one-time setup calls (branding) need this, the regular pipeline
        doesn't."""
        data = await self._get("channels", {"part": "id", "mine": "true"}, COST_CHANNELS_LIST)
        items = data.get("items", [])
        if not items:
            raise RuntimeError("No channel found for the authenticated account - create it first")
        return items[0]["id"]

    async def upload_channel_banner(self, image_bytes: bytes, content_type: str = "image/png") -> str:
        """One-time channel branding setup - not quota-tracked like the
        regular pipeline calls (channelBanners.insert costs 50 units,
        negligible for a one-off action). Returns the bannerExternalUrl
        to pass to channels.update's brandingSettings.image."""
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=60, proxy=self._proxy) as client:
            resp = await client.post(
                f"{UPLOAD_BASE}/channelBanners/insert",
                params={"uploadType": "media"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": content_type},
                content=image_bytes,
            )
        resp.raise_for_status()
        return resp.json()["url"]

    async def apply_channel_banner(self, channel_id: str, banner_url: str) -> None:
        """channels.update replaces the whole brandingSettings part it's
        given - sending only {"image": ...} drops the existing
        brandingSettings.channel fields (title/description/keywords) and
        Google rejects the request outright ("Required"). Fetch the
        current brandingSettings first and merge the new banner in."""
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            get_resp = await client.get(
                f"{API_BASE}/channels",
                params={"part": "brandingSettings", "id": channel_id},
                headers={"Authorization": f"Bearer {token}"},
            )
            get_resp.raise_for_status()
            items = get_resp.json().get("items", [])
            branding_settings = items[0]["brandingSettings"] if items else {}
            branding_settings.setdefault("image", {})["bannerExternalUrl"] = banner_url

            resp = await client.put(
                f"{API_BASE}/channels",
                params={"part": "brandingSettings"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": channel_id, "brandingSettings": branding_settings},
            )
        resp.raise_for_status()

    async def apply_channel_keywords(self, channel_id: str, keywords: str) -> None:
        """channels.update replaces the whole brandingSettings part it's
        given - same merge-first pattern as apply_channel_banner (see that
        method's docstring for why). `keywords` is YouTube's own
        space-separated format with multi-word phrases quoted, e.g.
        '"business news" AI economics "chip industry"' - not a list, a
        single string, capped around 500 characters total (enforced by
        Google, not validated here)."""
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            get_resp = await client.get(
                f"{API_BASE}/channels",
                params={"part": "brandingSettings", "id": channel_id},
                headers={"Authorization": f"Bearer {token}"},
            )
            get_resp.raise_for_status()
            items = get_resp.json().get("items", [])
            branding_settings = items[0]["brandingSettings"] if items else {}
            branding_settings.setdefault("channel", {})["keywords"] = keywords

            resp = await client.put(
                f"{API_BASE}/channels",
                params={"part": "brandingSettings"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": channel_id, "brandingSettings": branding_settings},
            )
        resp.raise_for_status()

    async def apply_channel_country(self, channel_id: str, country: str) -> None:
        """Same merge-first pattern as apply_channel_keywords - found
        live 2026-08-26 (dashboard/app/diagnosis.py's audit): Delta
        Ledger's declared country was TR despite fully English,
        US-business-news content, a real signal mismatch worth fixing
        directly rather than leaving as a stale default from channel
        creation. `country` is a 2-letter ISO code (e.g. "US").

        Writes brandingSettings.channel.country, NOT snippet.country -
        found live: channels.update rejects part=snippet outright
        ("ERROR_PART_UNEXPECTED"), even though country is readable under
        snippet in a GET. brandingSettings is the only writable part
        that actually carries this field (channels.update's own
        supported-parts list: brandingSettings, status, localizations,
        contentOwnerDetails, invideoPromotion - snippet isn't among
        them)."""
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            get_resp = await client.get(
                f"{API_BASE}/channels",
                params={"part": "brandingSettings", "id": channel_id},
                headers={"Authorization": f"Bearer {token}"},
            )
            get_resp.raise_for_status()
            items = get_resp.json().get("items", [])
            branding_settings = items[0]["brandingSettings"] if items else {}
            branding_settings.setdefault("channel", {})["country"] = country

            resp = await client.put(
                f"{API_BASE}/channels",
                params={"part": "brandingSettings"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": channel_id, "brandingSettings": branding_settings},
            )
        resp.raise_for_status()

    async def set_watermark(self, channel_id: str, image_bytes: bytes, content_type: str = "image/png") -> None:
        """One-time channel branding setup - the watermark shown on hover
        over every uploaded video. Unlike channelBanners.insert (plain
        media upload), watermarks.set needs an InvideoBranding metadata
        JSON part *and* the image in one multipart/related request -
        httpx's `files=` builds multipart/form-data instead, which Google
        rejects, so this is built by hand."""
        token = await self._get_access_token()
        boundary = "ytsystem_watermark_boundary"
        metadata = json.dumps(
            {
                "position": {"type": "corner", "cornerPosition": "bottomRight"},
                # offsetMs/durationMs must be real numbers, not strings
                # (verified live - a string value gets a vague "Invalid
                # Value" 400), and durationMs=0 is also rejected (must be
                # positive). 600000ms (10 min) covers this channel's
                # typical 3-8 minute videos - effectively "whole video".
                "timing": {"type": "offsetFromStart", "offsetMs": 0, "durationMs": 600000},
            }
        )
        body = (
            f"--{boundary}\r\n"
            f"Content-Type: application/json; charset=UTF-8\r\n\r\n"
            f"{metadata}\r\n"
            f"--{boundary}\r\n"
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode() + image_bytes + f"\r\n--{boundary}--".encode()

        async with httpx.AsyncClient(timeout=60, proxy=self._proxy) as client:
            resp = await client.post(
                f"{UPLOAD_BASE}/watermarks/set",
                params={"channelId": channel_id, "uploadType": "multipart"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": f"multipart/related; boundary={boundary}",
                },
                content=body,
            )
        resp.raise_for_status()

    async def upload_video(self, video_bytes: bytes, metadata: dict, content_type: str = "video/mp4") -> str:
        """Resumable upload (Google's protocol for videos.insert): a first
        POST with the JSON metadata gets back a session `Location` URL,
        then the actual video bytes are PUT to that URL. Single-shot (the
        whole file in one PUT) - fine at this pipeline's video sizes
        (tens of MB); would need chunked PUTs with resume-on-failure for
        much larger files."""
        await self._quota.consume(COST_VIDEOS_INSERT)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            init_resp = await client.post(
                f"{UPLOAD_BASE}/videos",
                params={"uploadType": "resumable", "part": "snippet,status"},
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json; charset=UTF-8",
                    "X-Upload-Content-Type": content_type,
                },
                json=metadata,
            )
        init_resp.raise_for_status()
        upload_url = init_resp.headers["Location"]

        async with httpx.AsyncClient(timeout=600, proxy=self._proxy) as client:
            upload_resp = await client.put(upload_url, headers={"Content-Type": content_type}, content=video_bytes)
        upload_resp.raise_for_status()
        return upload_resp.json()["id"]

    async def update_video_localizations(self, video_id: str, localizations: dict[str, dict[str, str]]) -> None:
        """videos.update(part=localizations) - YouTube's native per-language
        title+description (text only, distinct from multi-audio-track
        dubbing - see docs/decisions/0020). `localizations` is
        {languageCode: {"title": ..., "description": ...}}; the video's
        default (English) snippet is untouched and stays the fallback for
        any language not in this map."""
        await self._quota.consume(COST_VIDEOS_UPDATE)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.put(
                f"{API_BASE}/videos",
                params={"part": "localizations"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": video_id, "localizations": localizations},
            )
        resp.raise_for_status()

    async def update_video_snippet(
        self,
        video_id: str,
        title: str,
        description: str,
        tags: list[str],
        category_id: str,
        default_language: str | None = None,
    ) -> None:
        """videos.update(part=snippet) - corrects an already-uploaded
        video's title/description/tags (e.g. after a metadata_gen prompt
        fix). YouTube requires the full snippet object on this call, not
        a partial patch - categoryId must be resent even though it isn't
        changing. `default_language` is required by YouTube before
        `update_video_localizations` will accept localizations for this
        video (400 "defaultLanguageNotSet" otherwise) - optional here
        since most snippet corrections don't need to touch it."""
        await self._quota.consume(COST_VIDEOS_UPDATE)
        token = await self._get_access_token()
        snippet = {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": category_id,
        }
        if default_language:
            snippet["defaultLanguage"] = default_language
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.put(
                f"{API_BASE}/videos",
                params={"part": "snippet"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": video_id, "snippet": snippet},
            )
        resp.raise_for_status()

    async def add_video_to_playlist(self, video_id: str, playlist_id: str) -> None:
        """playlistItems.insert - chains videos together (autoplay into the
        next one) and counts as its own traffic source in Studio, unlike
        search/suggested which both need existing watch history a new
        channel doesn't have yet."""
        await self._quota.consume(COST_PLAYLIST_INSERT)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.post(
                f"{API_BASE}/playlistItems",
                params={"part": "snippet"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"snippet": {"playlistId": playlist_id,
                                   "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
            )
        resp.raise_for_status()

    async def delete_video(self, video_id: str) -> None:
        """videos.delete - YouTube has no content-replacement API, so a
        video whose actual media file needs correcting (not just
        metadata) has to be deleted and re-uploaded as a new video ID."""
        await self._quota.consume(COST_VIDEOS_UPDATE)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.delete(
                f"{API_BASE}/videos",
                params={"id": video_id},
                headers={"Authorization": f"Bearer {token}"},
            )
        resp.raise_for_status()

    async def _analytics_get(self, params: dict) -> dict:
        """YouTube Analytics API v2 - a wholly separate API/quota system
        from the Data API (its own Cloud Console per-project quota, not
        the 10,000/day budget shared/quota.py tracks), so intentionally
        not gated through YouTubeQuotaTracker."""
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.get(
                f"{ANALYTICS_BASE}/reports", params=params, headers={"Authorization": f"Bearer {token}"}
            )
        if resp.status_code == 401:
            await self._redis.delete(self._token_key)
            token = await self._get_access_token()
            async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
                resp = await client.get(
                    f"{ANALYTICS_BASE}/reports", params=params, headers={"Authorization": f"Bearer {token}"}
                )
        resp.raise_for_status()
        return resp.json()

    async def _report_rows(
        self,
        metrics: str,
        video_id: str,
        start_date: str,
        end_date: str,
        dimensions: str | None = None,
        sort: str | None = None,
    ) -> list[dict]:
        params = {
            "ids": "channel==MINE",
            "startDate": start_date,
            "endDate": end_date,
            "metrics": metrics,
            "filters": f"video=={video_id}",
        }
        if dimensions:
            params["dimensions"] = dimensions
        if sort:
            params["sort"] = sort
        data = await self._analytics_get(params)
        headers = [h["name"] for h in data.get("columnHeaders", [])]
        return [dict(zip(headers, row)) for row in data.get("rows", [])]

    # --- Spec 0021: read-only reports for the distribution scorecard. Nothing below writes. ---

    async def channel_report_rows(
        self,
        metrics: str,
        start_date: str,
        end_date: str,
        dimensions: str | None = None,
        filters: str | None = None,
    ) -> list[dict]:
        """A channel-level Analytics report (ids=channel==MINE): `filters` may narrow it, e.g.
        `video==id1,id2` (YouTube allows up to 500 IDs) or `creatorContentType==shorts`."""
        params = {"ids": "channel==MINE", "startDate": start_date, "endDate": end_date, "metrics": metrics}
        if dimensions:
            params["dimensions"] = dimensions
        if filters:
            params["filters"] = filters
        data = await self._analytics_get(params)
        headers = [h["name"] for h in data.get("columnHeaders", [])]
        return [dict(zip(headers, row)) for row in data.get("rows", [])]

    async def get_traffic_source_views(self, video_ids: list[str], start_date: str, end_date: str) -> dict[str, int]:
        """{insightTrafficSourceType: views} summed over `video_ids`."""
        if not video_ids:
            return {}
        totals: dict[str, int] = {}
        for i in range(0, len(video_ids), 500):
            rows = await self.channel_report_rows(
                "views", start_date, end_date, dimensions="insightTrafficSourceType",
                filters="video==" + ",".join(video_ids[i : i + 500]),
            )
            for row in rows:
                source = row.get("insightTrafficSourceType")
                totals[source] = totals.get(source, 0) + int(row.get("views") or 0)
        return totals

    async def get_videos_views(self, video_ids: list[str], start_date: str, end_date: str) -> int:
        """Views summed over `video_ids` only (spec 0021 review r1, M-3)."""
        total = 0
        for i in range(0, len(video_ids), 500):
            rows = await self.channel_report_rows(
                "views", start_date, end_date, filters="video==" + ",".join(video_ids[i : i + 500])
            )
            total += sum(int(row.get("views") or 0) for row in rows)
        return total

    async def get_content_type_totals(self, start_date: str, end_date: str) -> dict[str, dict]:
        """{creatorContentType: {"views", "estimatedMinutesWatched"}} - keys as the API sends them,
        e.g. "shorts", "videoOnDemand" (checked live 2026-12-12, spec 0021 review r1, M-4)."""
        rows = await self.channel_report_rows(
            "views,estimatedMinutesWatched", start_date, end_date, dimensions="creatorContentType"
        )
        return {row.get("creatorContentType"): row for row in rows}

    async def get_my_subscriber_count(self) -> int | None:
        data = await self._get("channels", {"part": "statistics", "mine": "true"}, COST_CHANNELS_LIST)
        items = data.get("items", [])
        if not items:
            return None
        count = items[0].get("statistics", {}).get("subscriberCount")
        return int(count) if count is not None else None

    async def get_retention_curve(self, video_id: str, start_date: str, end_date: str) -> list[tuple[float, float]]:
        """Spec 0024 (Requirement 7): [(elapsedVideoTimeRatio, audienceWatchRatio)] for one video,
        sorted by position - YouTube reports a point every 1% of the video's length, not per
        second. Empty = no retention data yet. Analytics API: read-only, not Data API quota."""
        rows = await self._report_rows(
            "audienceWatchRatio", video_id, start_date, end_date, dimensions="elapsedVideoTimeRatio"
        )
        points = []
        for row in rows:
            ratio, watch = row.get("elapsedVideoTimeRatio"), row.get("audienceWatchRatio")
            if ratio is None or watch is None:
                continue
            points.append((float(ratio), float(watch)))
        return sorted(points)

    async def get_video_privacy(self, video_ids: list[str]) -> dict[str, str]:
        """{video_id: privacyStatus}; a deleted video is simply absent."""
        statuses: dict[str, str] = {}
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i : i + 50]
            data = await self._get("videos", {"part": "status", "id": ",".join(batch)}, COST_VIDEOS_LIST)
            for item in data.get("items", []):
                statuses[item["id"]] = item.get("status", {}).get("privacyStatus", "")
        return statuses

    # --- Spec 0024: audio-language backfill and channel hygiene. Every call goes through the
    # quota tracker; the write calls are used only by shared/audio_backfill.py and by an
    # owner-approved list in shared/channel_changes.py. ---

    async def remaining_quota(self) -> int:
        """Units left today in this channel's Data API budget (Pacific quota day)."""
        return await self._quota.remaining()

    async def list_playlist_video_ids(self, playlist_id: str) -> list[str]:
        """Every video ID in a playlist, in playlist order (50 per page, 1 unit per page)."""
        ids: list[str] = []
        page_token = None
        while True:
            params = {"part": "contentDetails", "playlistId": playlist_id, "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            data = await self._get("playlistItems", params, COST_VIDEOS_LIST)
            ids += [item["contentDetails"]["videoId"] for item in data.get("items", [])]
            page_token = data.get("nextPageToken")
            if not page_token:
                return ids

    async def list_upload_ids(self) -> list[str]:
        """Every video the channel uploaded, through its uploads playlist (any privacy)."""
        data = await self._get("channels", {"part": "contentDetails", "mine": "true"}, COST_CHANNELS_LIST)
        items = data.get("items", [])
        if not items:
            return []
        uploads = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
        return await self.list_playlist_video_ids(uploads)

    async def get_video_snippets(self, video_ids: list[str]) -> dict[str, dict]:
        """{video_id: snippet} for up to 50 IDs per call; a deleted video is absent."""
        out: dict[str, dict] = {}
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i : i + 50]
            data = await self._get("videos", {"part": "snippet", "id": ",".join(batch)}, COST_VIDEOS_LIST)
            for item in data.get("items", []):
                out[item["id"]] = item.get("snippet", {})
        return out

    async def set_audio_language(self, video_id: str, snippet: dict, language: str = "en") -> None:
        """videos.update(part=snippet) needs the FULL snippet: title, description, tags,
        categoryId and defaultLanguage are resent exactly as `snippet` (the live read) holds them
        - nothing comes from our database, so a title changed in Studio survives (plan R-12).
        Only defaultAudioLanguage is added."""
        body = {key: snippet[key] for key in ("title", "description", "tags", "categoryId", "defaultLanguage")
                if key in snippet}
        body["defaultAudioLanguage"] = language
        await self._quota.consume(COST_VIDEOS_UPDATE)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.put(
                f"{API_BASE}/videos",
                params={"part": "snippet"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": video_id, "snippet": body},
            )
        resp.raise_for_status()

    async def list_my_playlists(self) -> list[dict]:
        """[{id, title, description, privacy}] for every playlist the channel owns."""
        out: list[dict] = []
        page_token = None
        while True:
            params = {"part": "snippet,status", "mine": "true", "maxResults": 50}
            if page_token:
                params["pageToken"] = page_token
            data = await self._get("playlists", params, COST_VIDEOS_LIST)
            for item in data.get("items", []):
                snippet = item.get("snippet", {})
                out.append({"id": item["id"], "title": snippet.get("title", ""),
                            "description": snippet.get("description", ""),
                            "privacy": item.get("status", {}).get("privacyStatus", "")})
            page_token = data.get("nextPageToken")
            if not page_token:
                return out

    async def set_playlist_privacy(self, playlist: dict, privacy: str) -> None:
        """playlists.update replaces the snippet it is given: title and description are resent
        as read (`playlist` from list_my_playlists); only the privacy changes."""
        await self._quota.consume(COST_PLAYLIST_INSERT)
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=30, proxy=self._proxy) as client:
            resp = await client.put(
                f"{API_BASE}/playlists",
                params={"part": "snippet,status"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
                json={"id": playlist["id"],
                      "snippet": {"title": playlist["title"], "description": playlist.get("description", "")},
                      "status": {"privacyStatus": privacy}},
            )
        resp.raise_for_status()

    async def get_channel_keywords(self) -> tuple[str, str]:
        """(channel id, brandingSettings.channel.keywords) of the authenticated channel."""
        data = await self._get("channels", {"part": "brandingSettings", "mine": "true"}, COST_CHANNELS_LIST)
        items = data.get("items", [])
        if not items:
            raise RuntimeError("No channel found for the authenticated account")
        return items[0]["id"], items[0].get("brandingSettings", {}).get("channel", {}).get("keywords", "") or ""

    async def update_channel_keywords(self, channel_id: str, keywords: str) -> None:
        """apply_channel_keywords through the quota tracker (a read and a write, ~51 units)."""
        await self._quota.consume(COST_CHANNELS_LIST + COST_VIDEOS_UPDATE)
        await self.apply_channel_keywords(channel_id, keywords)

    async def get_video_analytics(self, video_id: str, start_date: str, end_date: str) -> dict:
        """Real YouTube Analytics API pull for one video over
        [start_date, end_date] (YYYY-MM-DD) - CLAUDE.md section 6's
        +48h/+7d feedback loop. Each report is queried independently and
        tolerated if it errors or comes back empty (e.g. a report that
        needs more accumulated data than a brand-new video has yet) -
        partial data is still useful, one failing report shouldn't lose
        the rest."""
        result: dict = {"traffic_sources": [], "retention_curve": []}

        try:
            core_rows = await self._report_rows(
                "views,likes,comments,averageViewDuration,averageViewPercentage,subscribersGained",
                video_id,
                start_date,
                end_date,
            )
            if core_rows:
                result.update(core_rows[0])
        except Exception as exc:
            logger.warning("get_video_analytics: core metrics failed for %s: %s", video_id, exc)

        try:
            impression_rows = await self._report_rows(
                "impressions,impressionsClickThroughRate", video_id, start_date, end_date
            )
            if impression_rows:
                result.update(impression_rows[0])
        except Exception as exc:
            logger.warning("get_video_analytics: impression metrics failed for %s: %s", video_id, exc)

        try:
            result["traffic_sources"] = await self._report_rows(
                "views", video_id, start_date, end_date, dimensions="insightTrafficSourceType", sort="-views"
            )
        except Exception as exc:
            logger.warning("get_video_analytics: traffic sources failed for %s: %s", video_id, exc)

        try:
            result["retention_curve"] = await self._report_rows(
                "audienceWatchRatio", video_id, start_date, end_date, dimensions="elapsedVideoTimeRatio"
            )
        except Exception as exc:
            logger.warning("get_video_analytics: retention curve failed for %s: %s", video_id, exc)

        return result

    async def set_video_thumbnail(self, video_id: str, image_bytes: bytes, content_type: str = "image/jpeg") -> None:
        token = await self._get_access_token()
        async with httpx.AsyncClient(timeout=60, proxy=self._proxy) as client:
            resp = await client.post(
                f"{UPLOAD_BASE}/thumbnails/set",
                params={"videoId": video_id, "uploadType": "media"},
                headers={"Authorization": f"Bearer {token}", "Content-Type": content_type},
                content=image_bytes,
            )
        resp.raise_for_status()
