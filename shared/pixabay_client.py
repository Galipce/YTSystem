"""Pixabay stock image/video search wrapper for asset_gen (M2+). Adapter
pattern per CLAUDE.md section 6 - model/provider choice lives in
config/models.yaml, callers never hit the Pixabay API directly.

Pixabay content license: free for commercial use, no attribution legally
required (docs/open-questions.md has an open note on a conflicting claim
in third-party API docs about attribution being expected) - but Pixabay's
API terms require caching results (no repeated identical queries within
24h) and forbid hotlinking, so callers must download bytes immediately
(same pattern asset_gen already uses for Kie.ai result URLs) rather than
storing/serving the raw Pixabay URL.
"""

import httpx

from shared.config import settings

API_BASE = "https://pixabay.com/api"


class PixabayClient:
    def __init__(self, api_key: str | None = None):
        self._api_key = api_key or settings.pixabay_api_key

    async def search_images(self, query: str, per_page: int = 3, page: int = 1) -> list[dict]:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{API_BASE}/",
                params={
                    "key": self._api_key,
                    "q": query,
                    "image_type": "photo",
                    "safesearch": "true",
                    "per_page": per_page,
                    "page": page,
                },
            )
        resp.raise_for_status()
        return resp.json().get("hits", [])

    async def search_videos(self, query: str, per_page: int = 3, page: int = 1) -> list[dict]:
        async with httpx.AsyncClient(timeout=15) as client:
            resp = await client.get(
                f"{API_BASE}/videos/",
                params={
                    "key": self._api_key,
                    "q": query,
                    "safesearch": "true",
                    "per_page": per_page,
                    "page": page,
                },
            )
        resp.raise_for_status()
        return resp.json().get("hits", [])
