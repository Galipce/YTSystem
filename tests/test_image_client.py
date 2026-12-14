"""Spec 0023 — the image-model adapter (requirement 6-7): both providers behind one call, the
ledger reserved before and refunded after a request without an image, refusals and failures
reported as ImageUnavailable. No network: httpx.MockTransport answers."""

import base64
import json
from decimal import Decimal

import httpx
import pytest

from shared import image_client
from shared.image_client import (
    ImageCapReached,
    ImageClient,
    ImageFailed,
    ImageRefused,
    UnpricedImageModel,
    price_usd,
)

def _png() -> bytes:
    from io import BytesIO

    from PIL import Image

    buf = BytesIO()
    Image.new("RGB", (16, 9), "navy").save(buf, "PNG")
    return buf.getvalue()


PNG = _png()  # a real image: the client decodes what it returns (review r1, M-1)


class Ledger:
    def __init__(self, refuse=False):
        self.refuse = refuse
        self.reserved: list[Decimal] = []
        self.refunded: list[Decimal] = []

    def current_month(self):
        return "2026-12"

    async def reserve(self, price, month=None):
        if self.refuse:
            raise ImageCapReached("cap")
        assert month == "2026-12"
        self.reserved.append(price)
        return price

    async def refund(self, price, month=None):
        assert month == "2026-12"  # back to the month it was booked to (review r1, Info-3a)
        self.refunded.append(price)


def gemini_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "steps": [
                {"type": "user_input", "content": []},
                {
                    "type": "model_output",
                    "content": [{"type": "image", "mime_type": "image/png", "data": base64.b64encode(PNG).decode()}],
                },
            ]
        },
    )


def openai_ok(request: httpx.Request) -> httpx.Response:
    return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG).decode()}]})


def client(provider, handler, ledger=None, model=None, quality=None):
    model = model or ("gemini-3.1-flash-lite-image" if provider == "gemini" else "gpt-image-2")
    return ImageClient(
        provider=provider,
        model=model,
        quality=quality,
        api_key="k",
        ledger=ledger or Ledger(),
        transport=httpx.MockTransport(handler),
    )


async def test_gemini_request_and_answer():
    seen = {}

    def handler(request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers["x-goog-api-key"]
        seen["body"] = json.loads(request.content)
        return gemini_ok(request)

    ledger = Ledger()
    data = await client("gemini", handler, ledger).generate("a lighthouse in fog")
    assert data == PNG
    assert seen["url"] == image_client.GEMINI_URL
    assert seen["key"] == "k"
    assert seen["body"]["model"] == "gemini-3.1-flash-lite-image"
    assert seen["body"]["input"] == [{"type": "text", "text": "a lighthouse in fog"}]
    assert seen["body"]["response_format"]["aspect_ratio"] == "16:9"
    assert seen["body"]["response_format"]["image_size"] == "1K"
    assert ledger.reserved == [price_usd("gemini", "gemini-3.1-flash-lite-image", "1K")]
    assert ledger.refunded == []


async def test_openai_request_and_answer():
    seen = {}

    def handler(request):
        seen["auth"] = request.headers["authorization"]
        seen["body"] = json.loads(request.content)
        return openai_ok(request)

    ledger = Ledger()
    data = await client("openai", handler, ledger, quality="low").generate("a falling chart")
    assert data == PNG
    assert seen["auth"] == "Bearer k"
    assert seen["body"] == {
        "model": "gpt-image-2",
        "prompt": "a falling chart",
        "size": "1536x1024",
        "quality": "low",
        "output_format": "png",
        "n": 1,
    }
    assert ledger.reserved == [Decimal("0.005") + image_client.PROMPT_ALLOWANCE_USD]


def test_every_price_carries_the_prompt_allowance_and_unpriced_is_refused():
    assert price_usd("openai", "gpt-image-2", "medium") == Decimal("0.043")
    with pytest.raises(UnpricedImageModel):
        price_usd("openai", "gpt-image-9", "medium")
    with pytest.raises(UnpricedImageModel):
        ImageClient(provider="gemini", model="unknown-image", api_key="k", ledger=Ledger())


async def test_cap_reached_sends_nothing():
    calls = []

    def handler(request):
        calls.append(request)
        return gemini_ok(request)

    with pytest.raises(ImageCapReached):
        await client("gemini", handler, Ledger(refuse=True)).generate("x")
    assert calls == []


@pytest.mark.parametrize(
    "provider,response,error",
    [
        ("openai", httpx.Response(400, json={"error": {"code": "moderation_blocked", "message": "safety system"}}), ImageRefused),
        ("openai", httpx.Response(500, text="boom"), ImageFailed),
        ("openai", httpx.Response(200, json={"data": []}), ImageFailed),
        ("gemini", httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "text", "text": "I can't make that: blocked by safety"}]}]}), ImageRefused),
        ("gemini", httpx.Response(200, json={"steps": []}), ImageFailed),
        ("gemini", httpx.Response(429, text="quota"), ImageFailed),
    ],
)
async def test_failures_and_refusals_refund_the_reservation(provider, response, error):
    ledger = Ledger()
    with pytest.raises(error):
        await client(provider, lambda request: response, ledger).generate("x")
    assert ledger.reserved == ledger.refunded and len(ledger.refunded) == 1


@pytest.mark.parametrize(
    "provider,response",
    [
        ("gemini", httpx.Response(200, text="<html>not json</html>")),
        ("gemini", httpx.Response(200, json=["not", "a", "dict"])),
        ("gemini", httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "image", "data": "!!not base64!!"}]}]})),
        ("gemini", httpx.Response(200, json={"steps": [{"type": "model_output", "content": [{"type": "image", "data": base64.b64encode(b"no image here").decode()}]}]})),
        ("openai", httpx.Response(200, text="not json")),
        ("openai", httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(PNG[:20]).decode()}]})),
    ],
)
async def test_a_garbled_answer_is_a_failure_and_is_refunded(provider, response):
    """Review r1, M-1: an answer with no usable image is ImageFailed (a fallback), never another
    error that would stop the video's production."""
    ledger = Ledger()
    with pytest.raises(ImageFailed):
        await client(provider, lambda request: response, ledger).generate("x")
    assert ledger.reserved == ledger.refunded and len(ledger.refunded) == 1


async def test_a_timeout_is_a_failure_and_is_refunded():
    def handler(request):
        raise httpx.ReadTimeout("slow", request=request)

    ledger = Ledger()
    with pytest.raises(ImageFailed):
        await client("gemini", handler, ledger).generate("x")
    assert len(ledger.refunded) == 1


async def test_no_key_is_a_failure_without_spend():
    ledger = Ledger()
    c = ImageClient(provider="gemini", model="gemini-3.1-flash-lite-image", api_key="", ledger=ledger)
    with pytest.raises(ImageFailed):
        await c.generate("x")
    assert ledger.reserved == []
