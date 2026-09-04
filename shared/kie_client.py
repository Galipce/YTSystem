"""Kie.ai image/video generation wrapper for asset_gen (M2). Adapter
pattern per CLAUDE.md section 6 — model choice lives in
config/models.yaml, callers never hit Kie.ai's API directly.

Kie.ai is async: create a task, poll for completion, then download the
result URL before it expires (endpoints verified live 2026-07-24 —
POST /api/v1/jobs/createTask + GET /api/v1/jobs/recordInfo, per
https://github.com/newtosh/kie-ai-skill).
"""

import asyncio

import httpx

from shared.config import settings

API_BASE = "https://api.kie.ai/api/v1"
DEFAULT_IMAGE_MODEL = "nano-banana-2"
POLL_INTERVAL_SECONDS = 5
POLL_TIMEOUT_SECONDS = 600


class KieTaskFailed(Exception):
    pass


class KieTaskTimeout(Exception):
    pass


class KieClient:
    def __init__(self, api_key: str | None = None):
        self._api_key = api_key or settings.kie_api_key

    async def _headers(self) -> dict:
        return {"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"}

    async def create_image_task(
        self,
        prompt: str,
        model: str = DEFAULT_IMAGE_MODEL,
        resolution: str = "1K",
        aspect_ratio: str = "1:1",
        output_format: str = "png",
    ) -> str:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.post(
                f"{API_BASE}/jobs/createTask",
                headers=await self._headers(),
                json={
                    "model": model,
                    "input": {
                        "prompt": prompt,
                        "resolution": resolution,
                        "aspect_ratio": aspect_ratio,
                        "output_format": output_format,
                    },
                },
            )
        resp.raise_for_status()
        data = resp.json().get("data")
        if not data or not data.get("taskId"):
            # Seen live 2026-09-04: a 200 with "data": null. Indexing it
            # straight away raised "'NoneType' object is not subscriptable"
            # from asset_gen - a message naming neither Kie.ai nor the
            # empty body - and killed the whole job, discarding every
            # scene already built.
            raise KieTaskFailed(f"Kie.ai returned no task id: {resp.text[:200]}")
        return data["taskId"]

    async def wait_for_result(self, task_id: str) -> list[str]:
        """Polls until the task succeeds; returns the result URLs."""
        elapsed = 0
        async with httpx.AsyncClient(timeout=15) as client:
            while elapsed < POLL_TIMEOUT_SECONDS:
                resp = await client.get(
                    f"{API_BASE}/jobs/recordInfo",
                    params={"taskId": task_id},
                    headers=await self._headers(),
                )
                resp.raise_for_status()
                data = resp.json()["data"]
                state = data["state"]
                if state == "success":
                    import json

                    urls = (json.loads(data["resultJson"]) or {}).get("resultUrls")
                    if not urls:
                        # Seen live 2026-09-04: state "success" with a null
                        # resultUrls. The caller indexes [0] straight away,
                        # so this surfaced as "'NoneType' object is not
                        # subscriptable" from asset_gen - a message that
                        # names neither Kie.ai nor the empty result, and
                        # sent the scene to unverified stock without
                        # anyone knowing why.
                        raise KieTaskFailed(
                            f"task {task_id} reported success with no result URLs"
                        )
                    return urls
                if state.startswith("fail"):
                    raise KieTaskFailed(data.get("failMsg") or f"task {task_id} failed")
                await asyncio.sleep(POLL_INTERVAL_SECONDS)
                elapsed += POLL_INTERVAL_SECONDS
        raise KieTaskTimeout(f"task {task_id} did not complete within {POLL_TIMEOUT_SECONDS}s")

    async def generate_image(self, prompt: str, **kwargs) -> list[str]:
        task_id = await self.create_image_task(prompt, **kwargs)
        return await self.wait_for_result(task_id)
