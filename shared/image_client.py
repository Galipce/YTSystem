"""Image-model adapter for thumbnail focal images (spec 0023, requirement 6; ADR 0024).

One call, `generate(prompt) -> bytes`, over plain httpx (no SDK). The provider and model come
from config (`IMAGE_PROVIDER`, `IMAGE_MODEL`, `IMAGE_QUALITY`); callers never reach a provider's
API directly. It is a paid component, so every call goes through the monthly image ledger
(`shared/image_spend.py`): the image's price is reserved before the request (refused when it
would pass the cap, so the month never goes over) and given back when no image arrives.

Every way an image cannot be had is an `ImageUnavailable` (failed, refused, cap reached): the
caller makes a fallback composition instead and production continues (requirement 7).

Endpoints and prices checked 2026-12-14:
- Gemini: POST https://generativelanguage.googleapis.com/v1beta/interactions, key in
  `x-goog-api-key`, `response_format` {type: image, aspect_ratio, image_size}; the image is the
  `image` entry of the `model_output` step (aistudio.google.com/docs/image-generation).
- OpenAI: POST https://api.openai.com/v1/images/generations, `data[0].b64_json`
  (developers.openai.com/api/docs/guides/image-generation).
"""

import base64
import logging
from decimal import Decimal

import httpx

from shared.config import settings

logger = logging.getLogger(__name__)

GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/interactions"
GEMINI_API_REVISION = "2026-05-20"
OPENAI_URL = "https://api.openai.com/v1/images/generations"
OPENAI_SIZE = "1536x1024"  # the only landscape size; cover-cropped to 1280x720 by the renderer
GEMINI_ASPECT = "16:9"
REQUEST_TIMEOUT_S = 120.0

# Text input is billed too (a prompt is ~200-400 tokens at <= US$5/M tokens); this allowance
# is added to every image so the ledger never under-states the bill.
PROMPT_ALLOWANCE_USD = Decimal("0.002")

# USD per image, list prices checked 2026-12-14: (provider, model, quality) -> price.
# Gemini quality = image_size ("1K"; the pricing page prices 1K regardless of aspect ratio).
# OpenAI quality = low | medium | high at 1536x1024.
PRICES_USD: dict[tuple[str, str, str], Decimal] = {
    ("gemini", "gemini-nano-banana-3", "1K"): Decimal("0.0336"),
    ("gemini", "gemini-nano-banana-2.1", "1K"): Decimal("0.0336"),
    ("gemini", "gemini-3.1-flash-lite-image", "1K"): Decimal("0.0336"),
    ("gemini", "gemini-3.1-flash-image", "1K"): Decimal("0.067"),
    ("gemini", "gemini-2.5-flash-image", "1K"): Decimal("0.039"),
    ("openai", "gpt-image-2", "low"): Decimal("0.005"),
    ("openai", "gpt-image-2", "medium"): Decimal("0.041"),
    ("openai", "gpt-image-2", "high"): Decimal("0.165"),
}

_REFUSAL_MARKERS = ("safety", "blocked", "moderation", "content_policy", "policy_violation", "prohibited")


class ImageUnavailable(RuntimeError):
    """No image for this request - the caller makes a fallback composition (requirement 7)."""


class ImageFailed(ImageUnavailable):
    """The image service failed (HTTP error, timeout, an answer without an image)."""


class ImageRefused(ImageUnavailable):
    """The image service refused the prompt (safety / moderation)."""


class ImageCapReached(ImageUnavailable):
    """The month's image spend would pass IMAGE_MONTHLY_CAP_USD."""


class UnpricedImageModel(ValueError):
    """A provider/model/quality with no price - its spend could not be capped."""


def price_usd(provider: str, model: str, quality: str) -> Decimal:
    key = (provider, model, quality)
    if key not in PRICES_USD:
        raise UnpricedImageModel(
            f"IMAGE_PROVIDER={provider!r} IMAGE_MODEL={model!r} IMAGE_QUALITY={quality!r} has no "
            "price in shared/image_client.py - add it before use, or the monthly cap cannot hold"
        )
    return PRICES_USD[key] + PROMPT_ALLOWANCE_USD


def _looks_refused(text: str) -> bool:
    lowered = text.lower()
    return any(marker in lowered for marker in _REFUSAL_MARKERS)


def _check_decodes(data: bytes) -> None:
    """Raises when `data` is not a complete image Pillow can read (review r1, M-1)."""
    from io import BytesIO

    from PIL import Image

    with Image.open(BytesIO(data)) as img:
        img.load()


def _default_ledger():
    from shared.image_spend import ImageSpendLedger

    return ImageSpendLedger()


class ImageClient:
    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        quality: str | None = None,
        api_key: str | None = None,
        ledger=None,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.provider = (provider or settings.image_provider).strip().lower()
        if self.provider not in ("gemini", "openai"):
            raise ValueError(f"IMAGE_PROVIDER must be gemini or openai, got {self.provider!r}")
        self.model = model or settings.image_model
        self.quality = quality or (
            settings.image_quality if self.provider == "openai" else "1K"
        )
        if api_key is None:
            api_key = settings.gemini_api_key if self.provider == "gemini" else settings.openai_api_key
        self._api_key = api_key
        self.price = price_usd(self.provider, self.model, self.quality)
        self._ledger = ledger
        self._transport = transport

    @property
    def ledger(self):
        if self._ledger is None:
            self._ledger = _default_ledger()
        return self._ledger

    async def generate(self, prompt: str) -> bytes:
        """One image for `prompt`, as encoded image bytes (PNG/JPEG). Raises ImageUnavailable."""
        if not self._api_key:
            raise ImageFailed(f"no API key for IMAGE_PROVIDER={self.provider}")
        # Reserved before the request (raises ImageCapReached), given back when no image comes.
        month = self.ledger.current_month()  # a refund goes back to the month it was booked to
        await self.ledger.reserve(self.price, month)
        try:
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_S, transport=self._transport) as client:
                if self.provider == "gemini":
                    data = await self._gemini(client, prompt)
                else:
                    data = await self._openai(client, prompt)
            _check_decodes(data)
            return data
        except ImageUnavailable:
            await self.ledger.refund(self.price, month)
            raise
        except httpx.HTTPError as exc:
            await self.ledger.refund(self.price, month)
            raise ImageFailed(f"{self.provider} image request failed: {exc!r}") from exc
        except Exception as exc:
            # A garbled answer (not JSON, not a dict, bad base64, bytes that are no image) is a
            # failed image like any other, never an error that stops production (review r1, M-1).
            await self.ledger.refund(self.price, month)
            raise ImageFailed(f"{self.provider} answered with no usable image: {exc!r}") from exc
        except BaseException:
            await self.ledger.refund(self.price, month)
            raise

    async def _gemini(self, client: httpx.AsyncClient, prompt: str) -> bytes:
        resp = await client.post(
            GEMINI_URL,
            headers={
                "x-goog-api-key": self._api_key,
                "Content-Type": "application/json",
                "Api-Revision": GEMINI_API_REVISION,
            },
            json={
                "model": self.model,
                "input": [{"type": "text", "text": prompt}],
                "response_format": {
                    "type": "image",
                    "mime_type": "image/png",
                    "aspect_ratio": GEMINI_ASPECT,
                    "image_size": self.quality,
                },
            },
        )
        if resp.status_code >= 400:
            self._raise_http(resp)
        body = resp.json()
        for step in body.get("steps") or []:
            if step.get("type") != "model_output":
                continue
            for part in step.get("content") or []:
                if part.get("type") == "image" and part.get("data"):
                    return base64.b64decode(part["data"])
        text = resp.text[:300]
        if _looks_refused(text):
            raise ImageRefused(f"gemini refused the prompt: {text}")
        raise ImageFailed(f"gemini answered without an image: {text}")

    async def _openai(self, client: httpx.AsyncClient, prompt: str) -> bytes:
        resp = await client.post(
            OPENAI_URL,
            headers={"Authorization": f"Bearer {self._api_key}", "Content-Type": "application/json"},
            json={
                "model": self.model,
                "prompt": prompt,
                "size": OPENAI_SIZE,
                "quality": self.quality,
                "output_format": "png",
                "n": 1,
            },
        )
        if resp.status_code >= 400:
            self._raise_http(resp)
        items = resp.json().get("data") or []
        if items and items[0].get("b64_json"):
            return base64.b64decode(items[0]["b64_json"])
        raise ImageFailed(f"openai answered without an image: {resp.text[:300]}")

    def _raise_http(self, resp: httpx.Response):
        text = resp.text[:300]
        if resp.status_code == 400 and _looks_refused(text):
            raise ImageRefused(f"{self.provider} refused the prompt: {text}")
        raise ImageFailed(f"{self.provider} HTTP {resp.status_code}: {text}")
