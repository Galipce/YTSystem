"""Drawn scenes (spec 0032): pick the slices, have Claude write them, render, look, keep or refuse.

`draw` never raises: whatever fails, the scene is left to the stock path and the video goes on.
"""

import hashlib
import io
import json
import logging
import os
import time
import wave
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path

from shared import scene_code, scene_render_client
from shared.config import settings
from shared.llm_allowance import Allowance
from shared.llm_client import ClaudeCodeRefused
from shared.look import load_look

logger = logging.getLogger(__name__)
PROMPTS = Path(__file__).resolve().parents[2] / "prompts" / "scene_code"
BATCH = 2  # scenes per writing request: more would not fit one request's time limit
MIN_SECONDS, MAX_SECONDS = 4.0, 20.0
PREFIX = "drawn_"


def _object(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


_TEXT = {"type": "string"}
PICK_SCHEMA = _object(picks={"type": "array", "items": {"type": "integer"}})
WRITE_SCHEMA = _object(scenes={"type": "array", "items": _object(
    index={"type": "integer"}, idea=_TEXT, html=_TEXT, css=_TEXT, js=_TEXT)})
LOOK_SCHEMA = _object(passes={"type": "boolean"}, problems={"type": "array", "items": _TEXT})


@dataclass
class Drawn:
    visuals: dict[int, str] = field(default_factory=dict)  # scene index -> clip file name
    refused: dict[int, str] = field(default_factory=dict)  # scene index -> why


@dataclass(frozen=True)
class _Slice:
    index: int
    narration: str
    seconds: float

    @property
    def clip_name(self) -> str:
        key = f"{self.seconds:.3f} {self.narration}"
        return f"{PREFIX}{hashlib.sha256(key.encode()).hexdigest()[:16]}.mp4"

    def shown(self) -> dict:
        return {"index": self.index, "seconds": round(self.seconds, 1), "narration": self.narration}


def _prompt(name: str) -> str:
    return (PROMPTS / name).read_text(encoding="utf-8")


def _seconds(audio: bytes) -> float:
    with wave.open(io.BytesIO(audio)) as sound:
        return sound.getnframes() / sound.getframerate()


async def draw(llm, slug: str, scenes: list[dict], script: str, video_dir: Path,
               narrate: Callable[[int], Awaitable[bytes]], render=scene_render_client.render,
               used: Callable[[], Awaitable[int]] | None = None) -> Drawn:
    """`narrate(i)` speaks scene i and keeps the audio for the main loop."""
    out = Drawn()
    try:
        rules = scene_code.load_rules(slug)
        # Claude on the subscription only, and Kokoro's WAV, whose header gives the line's length.
        if (rules is None or settings.tts_provider != "kokoro"
                or (settings.text_provider, settings.vision_provider) != ("claude_code", "claude_code")):
            return out
        await _Artist(llm, slug, script, video_dir, render, out, used or Allowance().used).work(rules.max_scenes, scenes, narrate)
    except ClaudeCodeRefused as exc:
        logger.warning("asset_gen: no more drawn scenes for this video, Claude refused: %s", exc)
    except Exception:
        logger.exception("asset_gen: drawing stopped, the remaining scenes use stock")
    return out


class _Artist:
    def __init__(self, llm, slug: str, script: str, video_dir: Path, render, out: Drawn, used):
        self.llm, self.script, self.video_dir, self.render, self.out = llm, script, video_dir, render, out
        self.used = used
        self.look = load_look(slug).thumbnail
        self.deadline = time.monotonic() + settings.scene_draw_budget_s

    async def _stop(self) -> str | None:
        """Why nothing more may be started; None = go on."""
        if time.monotonic() > self.deadline:
            return "no time left"
        if await self.used() >= settings.claude_scene_request_ceiling:
            return "too few Claude requests left today"
        return None

    async def work(self, most: int, scenes: list[dict], narrate) -> None:
        # Never the first scene, which carries the title for its first seconds, nor the last: the closing line
        # plays over its picture a second time.
        open_to = {i: s["narration"] for i, s in enumerate(scenes) if 0 < i < len(scenes) - 1}
        if not open_to or await self._stop():
            return
        listing = [{"index": i, "narration": n} for i, n in open_to.items()]
        answer = await self.llm.generate_json(
            prompt=f"At most {most} slices.\n\n{json.dumps(listing, ensure_ascii=False)}",
            schema=PICK_SCHEMA, system=_prompt("pick_v1.md"), attempts=1)
        picks = [i for i in dict.fromkeys(answer["picks"]) if i in open_to][:most]

        todo = []
        for i in sorted(picks):
            part = _Slice(i, open_to[i], _seconds(await narrate(i)))
            if (self.video_dir / part.clip_name).exists():  # an earlier run of this job drew it
                self.out.visuals[i] = part.clip_name
            elif MIN_SECONDS <= part.seconds <= MAX_SECONDS:
                todo.append(part)
        try:
            for at in range(0, len(todo), BATCH):
                await self._batch(todo[at:at + BATCH])
        except ClaudeCodeRefused:
            for part in todo:
                if part.index not in self.out.visuals:
                    self.out.refused.setdefault(part.index, "Claude refused the request")
            raise

    async def _batch(self, parts: list[_Slice]) -> None:
        if stop := await self._stop():
            self.out.refused |= {p.index: stop for p in parts}
            return
        try:
            written = await self._write([p.shown() for p in parts])
        except ClaudeCodeRefused:
            raise
        except Exception as exc:
            logger.warning("asset_gen: drawn scenes %s were not written: %r", [p.index for p in parts], exc)
            self.out.refused |= {p.index: "not written" for p in parts}
            return
        for part in parts:
            await self._one(part, written.get(part.index))

    async def _one(self, part: _Slice, scene: dict | None) -> None:
        try:
            why = await self._attempt(part, scene)
            if why and not await self._stop():
                logger.info("asset_gen: drawn scene %d goes back: %s", part.index, why)
                again = {**part.shown(), "your_last_scene": scene, "what_was_wrong": why}
                why = await self._attempt(part, (await self._write([again])).get(part.index))
        except ClaudeCodeRefused:
            raise
        except Exception as exc:
            why = f"{type(exc).__name__}: {exc}"
        if why:
            logger.warning("asset_gen: drawn scene %d refused, stock instead: %s", part.index, why)
            self.out.refused[part.index] = why
        else:
            self.out.visuals[part.index] = part.clip_name

    async def _write(self, items: list[dict]) -> dict[int, dict]:
        style = {"background": self.look.background, "ink": self.look.ink, "accent": self.look.accent,
                 "shape": self.look.shape, "highlight": self.look.text, "font": "Scene"}
        reply = await self.llm.generate_json(
            prompt=f"Look: {json.dumps(style)}\n\nScenes:\n{json.dumps(items, indent=1, ensure_ascii=False)}",
            schema=WRITE_SCHEMA, system=_prompt("scene_v1.md"), effort="medium", purpose="scene",
            time_limit_s=settings.claude_call_timeout_max_s, attempts=1)
        return {s["index"]: s for s in reply["scenes"]}

    async def _attempt(self, part: _Slice, scene: dict | None) -> str | None:
        """None = the clip is kept; otherwise why not."""
        if scene is None:
            return "no scene was written"
        if stop := await self._stop():
            return stop
        scene = scene_code.clean(scene)
        if found := scene_code.problems(scene, self.script):
            return "; ".join(found)
        try:
            made = await self.render(scene, part.seconds, background=self.look.background, ink=self.look.ink,
                                     font=self.look.hook_font)
        except scene_render_client.SceneRenderFailed as exc:
            return str(exc)
        seen = await self.llm.generate_json_vision(
            prompt=f"Narration: {part.narration}\n\nIntended picture: {scene['idea']}",
            images=[(made.sheet, "image/jpeg")], schema=LOOK_SCHEMA, system=_prompt("look_v1.md"), purpose="scene")
        if seen["passes"] is not True or seen["problems"]:
            return "; ".join(map(str, seen["problems"])) or "the look did not pass"
        # Whole or not at all: a repeated job takes an existing clip as finished.
        half = self.video_dir / f"{part.clip_name}.part"
        half.write_bytes(made.clip)
        os.replace(half, self.video_dir / part.clip_name)
        return None
