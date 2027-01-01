"""Spec 0019, requirement 2 / AC-1 - the samples the owner approves before the new looks and
structures go live: per channel, one thumbnail, a 12-second long-form clip and a 6-second Short
clip in the channel's look, and every structure's outline. Rendered from a fixed test frame and
silence, outside the repository (the owner's review copy, never committed).

Run with ffmpeg and the DejaVu fonts available - e.g. in the test image:
  docker run --rm -v "<repo>:/app:ro" -v "<out>:/out" -w /app ytsystem-test \\
      python -m scripts.render_samples --out /out
"""

import argparse
import asyncio
import sys
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw

from services.assembler import renderer as R
from services.thumbnail_gen.generator import burn_text
from shared.look import load_look
from shared.structures import load_structures

CHANNELS = {
    "mind_patterns": ("SUNK COST TRAP", "You stayed because you already paid."),
    "delta_ledger": ("THE CHIP GLUT", "Nvidia is rehiring the engineers it said AI would replace."),
    "line_item": ("ESCROW SHORTAGE", "A fixed loan. A payment that grew."),
}


def _test_frame(size: tuple[int, int]) -> bytes:
    """A neutral diagonal gradient, the same for both channels, so only the look differs."""
    w, h = size
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        shade = 70 + int(90 * y / h)
        draw.line([(0, y), (w, y)], fill=(shade, shade + 10, shade + 25))
    out = BytesIO()
    img.save(out, format="PNG")
    return out.getvalue()


async def _silence(path: Path, seconds: float) -> None:
    await R._run(R._ffmpeg("-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo", "-t", str(seconds), str(path)))


async def render(slug: str, out: Path) -> list[Path]:
    look = load_look(slug)
    thumb_text, hook = CHANNELS[slug]
    folder = out / slug
    folder.mkdir(parents=True, exist_ok=True)

    thumb = folder / "thumbnail.jpg"
    thumb.write_bytes(burn_text(_test_frame((1280, 720)), thumb_text, look=look.thumbnail))

    token = R._LOOK.set(look.video)
    try:
        frame_long, frame_short = folder / "frame_long.png", folder / "frame_short.png"
        frame_long.write_bytes(_test_frame((1920, 1080)))
        frame_short.write_bytes(_test_frame((1080, 1920)))
        audio_long, audio_short = folder / "silence_12s.wav", folder / "silence_6s.wav"
        await _silence(audio_long, 12)
        await _silence(audio_short, 6)

        base = folder / "long_base.mp4"
        await R._render_clip(frame_long, audio_long, base, R.LONG_WIDTH, R.LONG_HEIGHT, hook)
        long_clip = folder / "long_clip.mp4"
        await R._overlay_cta(base, long_clip, 5.0, 12.0)  # the subscribe reminder from 0:05
        short_clip = folder / "short_clip.mp4"
        await R._render_clip(frame_short, audio_short, short_clip, R.SHORTS_WIDTH, R.SHORTS_HEIGHT, hook)
    finally:
        R._LOOK.reset(token)
    for scratch in (frame_long, frame_short, audio_long, audio_short, base):
        scratch.unlink(missing_ok=True)

    outlines = folder / "structures.md"
    outlines.write_text(
        f"# {slug} - episode structures\n\n" + "\n".join(
            f"## {s.name} (`{s.id}`)\n\n{s.outline}" for s in load_structures(slug)),
        encoding="utf-8")
    return [thumb, long_clip, short_clip, outlines]


async def main_async(out: Path) -> int:
    for slug in CHANNELS:
        for path in await render(slug, out):
            print(path)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Render spec 0019's look and structure samples.")
    parser.add_argument("--out", required=True, type=Path, help="a folder outside the repository")
    args = parser.parse_args(argv)
    return asyncio.run(main_async(args.out))


if __name__ == "__main__":
    sys.exit(main())
