"""Thin async client for VidPulse (github.com/Galipce/VidPulse), a
sibling deployment on the same VPS (docker.galipbadem.com:8001, its own
repo/compose project - no shared auth, plain HTTP between two containers
on the same box). Used by quality_gate to enforce CLAUDE.md's "originality
engine"-adjacent rule that no video reaches the human review gate without
a passing VidPulse score.
"""

import asyncio
import logging

import httpx

from shared.config import settings

logger = logging.getLogger(__name__)

TERMINAL_STATUSES = {"done", "failed"}


class VidPulseClient:
    def __init__(self, base_url: str | None = None):
        self._base_url = (base_url or settings.vidpulse_api_base).rstrip("/")

    async def submit_video(self, video_bytes: bytes, filename: str = "video.mp4") -> str:
        async with httpx.AsyncClient(timeout=120) as client:
            resp = await client.post(
                f"{self._base_url}/v1/videos",
                files={"file": (filename, video_bytes, "video/mp4")},
            )
        resp.raise_for_status()
        return resp.json()["id"]

    async def submit_video_url(self, source_url: str) -> str:
        """VidPulse downloads the URL itself (yt-dlp) synchronously inside
        this one request - real but usually quick for the short videos
        this pipeline cares about, hence the generous timeout."""
        async with httpx.AsyncClient(timeout=180) as client:
            resp = await client.post(f"{self._base_url}/v1/videos", data={"source_url": source_url})
        resp.raise_for_status()
        return resp.json()["id"]

    async def start_analysis(self, video_id: str) -> str:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(f"{self._base_url}/v1/videos/{video_id}/analyze")
        resp.raise_for_status()
        return resp.json()["analysis_id"]

    async def get_analysis(self, analysis_id: str) -> dict:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.get(f"{self._base_url}/v1/analyses/{analysis_id}")
        resp.raise_for_status()
        return resp.json()

    async def wait_for_analysis(self, analysis_id: str, poll_interval_s: int = 30, timeout_s: int = 5400) -> dict:
        """VidPulse's real ASR/scene-detection pipeline is CPU-bound and
        has taken 30-40 real minutes for a ~3-minute video on this VPS -
        this polls patiently rather than assuming a fast turnaround."""
        elapsed = 0
        while elapsed < timeout_s:
            analysis = await self.get_analysis(analysis_id)
            if analysis["status"] in TERMINAL_STATUSES:
                return analysis
            await asyncio.sleep(poll_interval_s)
            elapsed += poll_interval_s
        raise TimeoutError(f"VidPulse analysis {analysis_id} still not done after {timeout_s}s")

    def report_url(self, analysis_id: str) -> str:
        return f"{self._base_url}/v1/analyses/{analysis_id}/report"

    async def analyze_video_file(self, video_bytes: bytes, filename: str = "video.mp4") -> dict:
        """End-to-end: submit -> start analysis -> poll to completion.
        Returns the final analysis dict plus `report_url`."""
        video_id = await self.submit_video(video_bytes, filename)
        analysis_id = await self.start_analysis(video_id)
        analysis = await self.wait_for_analysis(analysis_id)
        analysis["report_url"] = self.report_url(analysis_id)
        return analysis
