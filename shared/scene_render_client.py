"""The renderer's adapter (spec 0032, FD-3): one scene's code in, a clip and a sheet of stills out."""

import base64
from dataclasses import dataclass

import httpx

from shared.config import settings


class SceneRenderFailed(RuntimeError):
    """The renderer was unreachable, too slow, or could not render this scene."""


@dataclass(frozen=True)
class Rendered:
    clip: bytes  # mp4, 1920x1080, 30 fps, no sound
    sheet: bytes  # jpeg: three stills, the earliest on top


async def render(scene: dict, seconds: float, *, background: str, ink: str, font: str,
                 transport: httpx.AsyncBaseTransport | None = None) -> Rendered:
    body = {"html": scene["html"], "css": scene.get("css") or "", "js": scene["js"], "seconds": seconds,
            "background": background, "ink": ink, "font": font}
    try:
        async with httpx.AsyncClient(transport=transport, timeout=settings.scene_render_timeout_s) as http:
            reply = await http.post(f"{settings.scene_render_url.rstrip('/')}/render", json=body)
    except httpx.HTTPError as exc:
        raise SceneRenderFailed(f"scene_render unreachable or too slow: {exc!r}") from exc
    if reply.status_code != 200:
        raise SceneRenderFailed(f"scene_render answered {reply.status_code}: {reply.text[:300]}")
    try:
        answer = reply.json()
        return Rendered(base64.b64decode(answer["clip"]), base64.b64decode(answer["sheet"]))
    except (ValueError, KeyError, TypeError) as exc:
        raise SceneRenderFailed(f"scene_render sent an unusable answer: {exc!r}") from exc
