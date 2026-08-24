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
# A single transient network blip on one poll (found live 2026-08-23:
# httpx.ConnectTimeout on one /v1/analyses/{id} GET) must not fail the
# whole wait - this is a 30-90 minute polling loop, and quality_gate has
# no outer retry of its own, so losing all the elapsed real analysis
# time to one bad poll is a bad trade. Still gives up after this many
# CONSECUTIVE poll failures, so a genuinely dead VidPulse doesn't hang
# the full timeout_s pointlessly.
MAX_CONSECUTIVE_POLL_ERRORS = 5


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

    async def wait_for_analysis(self, analysis_id: str, poll_interval_s: int = 30, timeout_s: int = 9300) -> dict:
        """VidPulse's real ASR/scene-detection pipeline is CPU-bound and
        has taken 30-40 real minutes for a ~3-minute video on this VPS -
        this polls patiently rather than assuming a fast turnaround.

        9300 (was 5400, bumped 2026-08-25 alongside VidPulse's own
        job_timeout and quality_gate's - see services/pipeline/jobs.py's
        WorkerSettings comment on the sibling VidPulse repo): kept ~300s
        above VidPulse's own 9000s job_timeout so VidPulse's side reports
        a clean "failed" status before this polling loop gives up on its
        own, same margin as before, just scaled up."""
        elapsed = 0
        consecutive_errors = 0
        while elapsed < timeout_s:
            try:
                analysis = await self.get_analysis(analysis_id)
            except httpx.HTTPError as exc:
                consecutive_errors += 1
                logger.warning(
                    "vidpulse: poll for analysis %s errored (%d/%d consecutive): %s",
                    analysis_id, consecutive_errors, MAX_CONSECUTIVE_POLL_ERRORS, exc,
                )
                if consecutive_errors >= MAX_CONSECUTIVE_POLL_ERRORS:
                    raise
            else:
                consecutive_errors = 0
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
