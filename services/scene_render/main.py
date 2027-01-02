"""Renders one scene's code to a clip (spec 0032). It runs code Claude wrote, so the container has no
route out, no secret, no database and a read-only root (docker-compose.yml).

POST /render -> {"clip": mp4, "sheet": jpeg}, both base64. One render at a time.
"""

import asyncio
import base64
import math
import os
import shutil
import signal
import tempfile
import uuid
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

FPS = 30
ASSETS = Path(os.environ.get("SCENE_ASSETS", "/opt/scene"))
FONTS = {"archivo-black": "ArchivoBlack-Regular.ttf", "alfa-slab-one": "AlfaSlabOne-Regular.ttf",
         "dejavu-sans-mono-bold": "DejaVuSansMono-Bold.ttf"}
STILLS = (0.35, 0.7, 0.97)
COLOUR = r"^#[0-9A-Fa-f]{6}$"

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<script src="assets/gsap.min.js"></script><style>
@font-face{{font-family:Scene;src:url(assets/{font})}}
html,body{{margin:0;background:{background}}}
#root{{position:relative;width:1920px;height:1080px;overflow:hidden;background:{background};color:{ink}}}
#root *{{font-family:Scene!important;font-synthesis:none!important}}
#scene{{position:absolute;inset:0}}
#scene>svg{{position:absolute;inset:0;width:1920px;height:1080px}}
{css}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="{seconds}" data-width="1920" data-height="1080">
<div id="scene" class="clip" data-start="0" data-duration="{seconds}" data-track-index="0">{html}</div></div>
<script>const tl=gsap.timeline({{paused:true}});
{js}
window.__timelines={{main:tl}};</script></body></html>"""


class RenderRequest(BaseModel):
    html: str = Field(min_length=1, max_length=40_000)
    css: str = Field(default="", max_length=40_000)
    js: str = Field(min_length=1, max_length=40_000)
    seconds: float = Field(ge=1, le=30)
    background: str = Field(pattern=COLOUR)
    ink: str = Field(pattern=COLOUR)
    font: Literal["archivo-black", "alfa-slab-one", "dejavu-sans-mono-bold"]


class RenderError(RuntimeError):
    pass


def whole_frames(seconds: float) -> float:
    """The clip's length: whole frames, never shorter than the narration, so it is never looped."""
    return math.ceil(round(seconds * FPS, 3)) / FPS


def page(request: RenderRequest) -> str:
    return PAGE.format(font=FONTS[request.font], background=request.background, ink=request.ink,
                       css=request.css, html=request.html, js=request.js,
                       seconds=f"{whole_frames(request.seconds):.4f}")


def _started_by(mark: str) -> list[int]:
    """Every live process that inherited this run's mark, whatever its session or parent is now."""
    found = []
    for entry in Path("/proc").glob("[0-9]*"):
        try:
            if mark.encode() in (entry / "environ").read_bytes():
                found.append(int(entry.name))
        except OSError:  # gone meanwhile, or not ours
            pass
    return found


async def _end(mark: str) -> None:
    """The browser leads a session of its own (Puppeteer starts it detached), so killing the program's group
    would leave it alive with its memory. Waits until all are gone: a dying one still writes into the work folder."""
    for _ in range(50):
        alive = _started_by(mark)
        for pid in alive:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        if not alive:
            return
        await asyncio.sleep(0.1)


async def run(argv: list[str], cwd: Path, limit_s: float) -> None:
    """One program; whatever happens to it, nothing it started outlives it."""
    mark = f"SCENE_RUN={uuid.uuid4().hex}"
    name, value = mark.split("=")
    process = await asyncio.create_subprocess_exec(
        *argv, cwd=cwd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        start_new_session=True, env={**os.environ, name: value, "TMPDIR": str(cwd)})
    try:
        output, _ = await asyncio.wait_for(process.communicate(), limit_s)
    except (TimeoutError, asyncio.CancelledError) as exc:
        await _end(mark)
        await process.wait()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise RenderError(f"{argv[0]} took longer than {limit_s:.0f} s") from None
    await _end(mark)
    if process.returncode:
        raise RenderError(f"{argv[0]} failed: {output.decode(errors='replace')[-400:]}")


async def render(request: RenderRequest, runner=run) -> dict:
    seconds = whole_frames(request.seconds)
    for left in Path(tempfile.gettempdir()).glob("scene-*"):  # one render at a time: whatever is here is finished
        shutil.rmtree(left, ignore_errors=True)
    work = Path(tempfile.mkdtemp(prefix="scene-"))
    try:
        (work / "assets").mkdir()
        for name in ("gsap.min.js", FONTS[request.font]):
            shutil.copy(ASSETS / name, work / "assets" / name)
        (work / "index.html").write_text(page(request), encoding="utf-8")
        clip, sheet = work / "clip.mp4", work / "sheet.jpg"
        await runner(["hyperframes", "render", "-o", str(clip), "-f", str(FPS), "-w", "1", "-q", "standard",
                      "--low-memory-mode", "--quiet"], work, 60 + seconds * 12)
        inputs = [part for at in STILLS for part in ("-ss", f"{seconds * at:.3f}", "-i", str(clip))]
        await runner(["ffmpeg", "-v", "error", "-y", *inputs, "-filter_complex",
                      "[0:v]scale=960:-1[a];[1:v]scale=960:-1[b];[2:v]scale=960:-1[c];[a][b][c]vstack=3",
                      "-frames:v", "1", "-q:v", "3", str(sheet)], work, 60)
        return {"clip": base64.b64encode(clip.read_bytes()).decode(),
                "sheet": base64.b64encode(sheet.read_bytes()).decode()}
    finally:
        shutil.rmtree(work, ignore_errors=True)


def create_app(runner=run) -> FastAPI:
    app = FastAPI(title="scene_render", docs_url=None, redoc_url=None, openapi_url=None)
    turn = asyncio.Semaphore(1)

    @app.get("/health")
    async def health() -> dict:
        return {"ok": True}

    @app.post("/render")
    async def render_scene(request: RenderRequest):
        async with turn:
            try:
                return await render(request, runner)
            except (RenderError, OSError) as exc:
                return JSONResponse({"message": str(exc)}, status_code=422)

    return app
