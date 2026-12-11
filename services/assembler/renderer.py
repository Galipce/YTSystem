"""Renders the actual mp4s from an ASSETS_READY video's assets_manifest:
one clip per scene concatenated into the long-form video, plus a separate
vertical clip for the Shorts cut. Each scene's clip is either a
Ken-Burns-style pan/zoom over a still image (AI-generated or a Pixabay
stock photo) or a scaled/trimmed real Pixabay stock video clip, per that
scene's `source` (see services/asset_gen/generator.py, docs/decisions/0019).

The opening scene gets the video's title burned in as an on-screen hook
for the first few seconds (retention: viewers decide whether to keep
watching before the narration even lands, per CLAUDE.md's 15s-hook goal).

Also computes `Video.ai_visual_ratio` (share of runtime that's unedited
AI-generated visuals, not real stock) and saves a handful of representative
frames to `coherence_frames/` for quality_gate's edit-coherence check -
this is the natural place for both since assembler already knows every
scene's exact rendered duration.
"""

import asyncio
import logging
import os
import shutil
import textwrap
import uuid
from contextvars import ContextVar
from pathlib import Path

from shared.db import claim_oldest_video, get_session
from shared.format_rules import first_sentence
from shared.look import DEFAULT_VIDEO_LOOK, HOOK_POSITIONS, VideoLook, load_look
from shared.models import Channel, StateTransition, Video, VideoState
from shared.queue import enqueue_up_to

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = ROOT / "data" / "media"
CTA_PATH = ROOT / "assets" / "cta.mp4"

# quality_gate's edit-coherence check samples this many evenly-spaced
# scenes' frames rather than every scene - keeps the vision-LLM call's
# image count (and cost) bounded regardless of a 15-25 scene script.
# 6, not 8 (found live 2026-08-25): the only free NIM model confirmed
# to genuinely accept multiple images (nvidia/nemotron-nano-12b-v2-vl -
# see shared/config.py's anthropic_vision_model comment) handled 3, 6,
# and 7 images fine in live testing but failed inconsistently at 8.
COHERENCE_FRAME_COUNT = 6

# ffmpeg threads per invocation. max_jobs=1 (services/assembler/main.py)
# bounds how many assemble_video jobs run at once, but NOT how much CPU
# one job takes: a single unconstrained ffmpeg spawns a thread per core
# and saturates the box on its own. Found live 2026-08-27 - after
# capping to one job this container still sat at 363% CPU on 6 cores,
# starving the Petrichor livestream sharing the VPS (YouTube reported
# its inbound stream "bad": not receiving enough video).
#
# 2 of 6 cores leaves real headroom for that always-on stream (~2.5
# cores at 1080p30) plus the rest of the pipeline. Renders take longer;
# that is the correct trade for batch work against a live service.
FFMPEG_THREADS = os.getenv("ASSEMBLER_FFMPEG_THREADS", "2")

# x264 preset for every libx264 pass below. None was set, so ffmpeg used
# its own default of "medium" - which on 2 cores (the cap this container
# runs under, so the always-on livestream sharing the box keeps its CPU)
# pushed a full-length render past arq's 95-minute job_timeout. Found
# live 2026-08-29: a job died on TimeoutError at exactly 5700s and six
# videos piled up in ASSETS_READY behind it.
#
# YouTube re-encodes every upload on ingest, so paying for a slow local
# preset buys very little of what viewers actually receive. Same change
# already measured on the sibling Shorts renderer: over two hours per
# clip down to five or six minutes, with no visible difference.
FFMPEG_PRESET = os.getenv("ASSEMBLER_FFMPEG_PRESET", "veryfast")

# Capping threads bounds how much CPU one render *asks* for; it does not
# decide who wins when the box is oversubscribed anyway. On 2026-08-28
# this container (218%), the Petrichor livestream (211%) and VidPulse's
# worker (206%) ran at once on 6 cores - load average 27 - and the
# livestream is the one that cannot wait: YouTube marked its inbound
# stream "bad" and the broadcast would not go live at all.
#
# nice makes the trade explicit rather than leaving it to whoever grabs
# the core first. A render finishing later costs nothing; a 24/7 stream
# degrading costs the channel. Only the Linux containers run this - the
# prefix is dropped where nice does not exist so local dev on Windows
# and macOS is unaffected.
FFMPEG_NICE = os.getenv("ASSEMBLER_FFMPEG_NICE", "15")
_NICE_PREFIX = ["nice", "-n", FFMPEG_NICE] if shutil.which("nice") else []


# Every ffmpeg invocation starts with this, so none can skip the nice
# prefix or the thread cap. Spread it (*_FFMPEG_HEAD) inside a command
# list, or call _ffmpeg(...) for the short single-line ones.
_FFMPEG_HEAD = [*_NICE_PREFIX, "ffmpeg", "-y", "-threads", FFMPEG_THREADS]


def _ffmpeg(*args: str) -> list[str]:
    return [*_FFMPEG_HEAD, *args]


FPS = 30
ZOOM_RATE = 0.0008
MAX_ZOOM = 1.15
LONG_WIDTH, LONG_HEIGHT = 1920, 1080
SHORTS_WIDTH, SHORTS_HEIGHT = 1080, 1920

FONT_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
HOOK_OVERLAY_SECONDS = 4.0
HOOK_WRAP_WIDTH = 26

# assets/cta.mp4 is a like/dislike/subscribe/bell animation on a solid
# green-screen background (sampled: RGB ~(37, 255, 14)) - it's meant to be
# chroma-keyed and overlaid on top of the video, not appended as its own
# segment. Window matches the clip's own ~8s runtime.
CTA_CHROMA_COLOR = "0x25FF0E"
# Spec 0014, requirement 5: no call to action in the first 30 seconds - the first popup starts
# at 40% of the video (cta_intro_window), never before CTA_OVERLAY_START. It used to run at
# 10-18 s, asking for a like before the video had given a reason to stay.
CTA_OVERLAY_START = 30.0
CTA_OVERLAY_END = 38.0
CTA_INTRO_FRACTION = 0.40
# The source asset is a full 1920x1080 canvas where the actual visible
# like/dislike/subscribe bar only occupies its middle ~59% width/~25%
# height (the rest is chroma-key green) - scaling straight to the full
# 1920x1080 output frame (the old behavior) scaled the WHOLE canvas
# 1:1, which blew the bar up to dominate the center of the screen (found
# for real from a user screenshot). Scale the canvas down before
# overlaying instead, and anchor it near the bottom rather than dead
# center so it reads as a corner CTA, not a full-screen takeover.
CTA_WIDTH = 640  # -1 height in the scale filter preserves the source's own aspect ratio
CTA_BOTTOM_MARGIN = 60
CTA_CLIP_DURATION = CTA_OVERLAY_END - CTA_OVERLAY_START  # reused for the end-of-video window too

# Spec 0019: the channel's on-screen style (config/channels/<slug>/look.yaml) - the hook text and
# the subscribe reminder. Set once per render (run_assembler, render_shorts_only) and read by the
# clip and reminder helpers, whose signatures stay as they were; the default is today's look.
_LOOK: ContextVar[VideoLook] = ContextVar("video_look", default=DEFAULT_VIDEO_LOOK)


async def _channel_video_look(session, video) -> VideoLook:
    """The video's channel's on-screen style; today's look when the video names no channel."""
    channel_id = getattr(video, "channel_id", None)
    if channel_id is None:
        return DEFAULT_VIDEO_LOOK
    slug = getattr(await session.get(Channel, channel_id), "slug", None)
    return load_look(slug).video if isinstance(slug, str) else DEFAULT_VIDEO_LOOK


def _ffmpeg_colour(hex_colour: str, opacity: float | None = None) -> str:
    colour = "0x" + hex_colour.lstrip("#")
    return f"{colour}@{opacity}" if opacity is not None else colour


def _hook_drawtext(hook_text: str, width: int) -> str:
    """The hook overlay in the channel's own font, colours and position."""
    look = _LOOK.get()
    escaped = _escape_drawtext(_wrap_hook_text(hook_text))
    fontsize = max(28, width // 22)
    return (
        f",drawtext=fontfile={look.font_path}:text='{escaped}':"
        f"fontsize={fontsize}:fontcolor={_ffmpeg_colour(look.text)}:line_spacing=6:"
        f"box=1:boxcolor={_ffmpeg_colour(look.box, look.box_opacity)}:boxborderw=18:"
        f"x=(w-text_w)/2:y={HOOK_POSITIONS[look.hook_position]}:"
        f"enable='lt(t,{HOOK_OVERLAY_SECONDS})'"
    )


def _reminder_clip_path() -> Path | None:
    clip = _LOOK.get().reminder_clip
    return ROOT / "assets" / clip if clip else None


def _reminder_ready() -> bool:
    """A card is always drawable; a clip only when its file is in the image."""
    path = _reminder_clip_path()
    return path.exists() if path is not None else bool(_LOOK.get().reminder_card)

# VidPulse's first real analysis measured this channel's audio at -22.91
# LUFS integrated - notably quieter than a competitive YouTube loudness
# target (~-14 LUFS), which risks sounding quiet next to other videos in
# a session and/or an unpredictable platform-side gain boost. Single-pass
# loudnorm (not the more-accurate two-pass measure-then-apply) trades a
# little precision for one ffmpeg run instead of two - acceptable for
# narration-only audio with no dynamic mixing to preserve.
LOUDNORM_TARGET_I = -14.0
LOUDNORM_TARGET_TP = -1.0
LOUDNORM_TARGET_LRA = 11.0


async def _run(cmd: list[str]) -> None:
    proc = await asyncio.create_subprocess_exec(
        *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
    )
    _, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"{cmd[0]} failed: {stderr.decode(errors='replace')[-2000:]}")


async def _ffprobe_duration(path: Path) -> float:
    proc = await asyncio.create_subprocess_exec(
        "ffprobe",
        "-v", "error",
        "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(path),
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await proc.communicate()
    if proc.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {stderr.decode(errors='replace')}")
    return float(stdout.decode().strip())


def _escape_drawtext(text: str) -> str:
    """Prepares text for a SINGLE-QUOTED ffmpeg text='...' value. Reached
    by empirical isolation after two failed theoretical fixes (see git
    history) - ffmpeg's documented escaping rules didn't hold up in
    practice for this specific filter shape (drawtext with a *later*
    quoted `enable='lt(t,...)'` option in the same filter, chained after
    scale/crop/setsar, wrapped in -filter_complex):
    - An unescaped `:` combined with an embedded newline broke parsing
      even with zero apostrophes involved (reproduced in isolation) -
      colons need `\\:` even though they're supposedly literal inside
      single quotes.
    - The documented '\\'' close/escape/reopen sequence for a literal
      quote character inside a quoted span also broke in this specific
      multi-option-with-later-quote filter shape, even though it works
      fine in isolation. Sidestepped entirely by substituting a
      typographic quote (U+2019) - not an escaping trick, so there's
      nothing left for the parser to trip on, and it reads fine.
    - Commas are genuinely literal inside quotes here (verified with a
      real title containing one) - no escaping needed.
    Newlines are left alone on purpose — drawtext renders a literal \\n
    as a line break, which _wrap_hook_text relies on."""
    return text.replace("'", "’").replace(":", "\\:").replace("%", "\\%")


def _wrap_hook_text(text: str, width: int = HOOK_WRAP_WIDTH) -> str:
    return "\n".join(textwrap.wrap(text, width=width))


def cta_intro_window(total_duration: float) -> tuple[float, float]:
    """Spec 0014, requirement 5: the first like/subscribe popup starts at 40% of the video and
    never before 30 s; it runs for the clip's own ~8 s."""
    start = max(CTA_OVERLAY_START, CTA_INTRO_FRACTION * total_duration)
    return start, start + CTA_CLIP_DURATION


def shorts_hook_text(shorts_segment: str | None, title: str | None) -> str:
    """Spec 0014, requirement 6: the Short's on-screen text from the first frame is its first
    spoken sentence (the title only when the Short has no script)."""
    sentence = first_sentence(shorts_segment)
    return sentence or (title or "")


async def _render_clip(
    image_path: Path,
    audio_path: Path,
    out_path: Path,
    width: int,
    height: int,
    hook_text: str | None = None,
) -> None:
    # A video handed to the still renderer is a real and recurring
    # mistake, not a caller error worth catching once.
    #
    # asset_gen borrows a long-form visual whenever it cannot generate
    # one, and _borrowable_still falls back to an .mp4 clip when a video
    # was sourced entirely from footage - so a manifest entry named
    # "image" is quite often "scene_0.mp4". This renderer puts `-loop 1`
    # on its input and ffmpeg answers "Option loop not found", taking the
    # whole assemble_video job down and discarding the long-form render
    # finished moments earlier in the same call.
    #
    # That has now been found three separate times: on the long-form
    # scene loop (257 failed assemblies over two days), in the Shorts
    # backfill, and on the main Shorts path here. Two of those were fixed
    # by adding a branch at the call site, and the third call site still
    # had the bug. Dispatching here ends the class: every caller, present
    # and future, gets the right renderer for the file it actually has.
    if image_path.suffix.lower() == ".mp4":
        await _render_video_clip(image_path, audio_path, out_path, width, height, hook_text)
        return

    duration = await _ffprobe_duration(audio_path)
    # d=1 + matching input/output framerate advances the zoom by one step
    # per real frame; d=<total frames> (the previous, buggy version) made
    # zoompan exhaust the zoom range almost immediately and hold the last
    # (fully zoomed-in) frame for the rest of the clip - the "zooms in
    # then freezes" bug. Explicit centered x/y keeps the zoom anchored on
    # the image's middle instead of drifting toward a corner.
    zoompan = (
        f"zoompan=z='min(zoom+{ZOOM_RATE},{MAX_ZOOM})':d=1:"
        f"x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={width}x{height}:fps={FPS}"
    )
    filter_complex = f"[0:v]scale={width * 2}:{height * 2},{zoompan}"

    if hook_text:
        filter_complex += _hook_drawtext(hook_text, width)

    filter_complex += ",format=yuv420p[v]"

    await _run(
        [
            *_FFMPEG_HEAD,
            "-loop", "1", "-framerate", str(FPS), "-i", str(image_path),
            "-i", str(audio_path),
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", FFMPEG_PRESET, "-c:a", "aac",
            "-t", f"{duration:.3f}",
            str(out_path),
        ]
    )


async def _render_video_clip(
    video_path: Path,
    audio_path: Path,
    out_path: Path,
    width: int,
    height: int,
    hook_text: str | None = None,
) -> None:
    """Same contract as _render_clip, but for a real (Pixabay) stock video
    scene instead of a still image - scale+crop to fill the frame, no
    zoompan needed since it's already motion. `-stream_loop -1` on the
    input covers stock clips shorter than the scene's narration; `-t`
    trims ones that are longer, so either case lands on the exact audio
    duration. The `fps={FPS}` filter forces every clip to the same
    output framerate regardless of the stock clip's native one - found
    for real: a 60fps Pixabay source next to the 30fps AI-generated
    clips made the final _concat's stream-copy (-c copy, no re-encode)
    output report 428s (7:08) of container duration for only 274s
    (4:34) of actual audio/narration, a ~2.5 minute silent tail on a
    real published video. Mixed framerates across segments being
    stream-copy-concatenated is a known ffmpeg footgun."""
    duration = await _ffprobe_duration(audio_path)
    filter_complex = (
        f"[0:v]scale=w={width}:h={height}:force_original_aspect_ratio=increase,"
        f"crop={width}:{height},setsar=1,fps={FPS}"
    )

    if hook_text:
        filter_complex += _hook_drawtext(hook_text, width)

    filter_complex += ",format=yuv420p[v]"

    await _run(
        [
            *_FFMPEG_HEAD,
            "-stream_loop", "-1", "-i", str(video_path),
            "-i", str(audio_path),
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "1:a",
            "-c:v", "libx264", "-preset", FFMPEG_PRESET, "-c:a", "aac",
            "-t", f"{duration:.3f}",
            str(out_path),
        ]
    )


async def _clip_is_reusable(clip_path: Path, scene: dict, video_dir: Path) -> bool:
    """True when an existing clip on disk was rendered from exactly this
    scene and is intact.

    A retry re-runs the whole video from scene 0. On a 94-scene video that
    threw away 91 finished clips and started again - this render was
    redone three times on 2026-08-29, roughly 50 minutes of encoding
    discarded each time, which is also what kept six videos queued behind
    it. Same waste the TTS cache already removes for narration audio.

    Validated, not trusted: a run killed mid-write leaves a stub behind
    (clip_26.mp4 was 48 bytes after one such kill), and a re-generated
    visual or a re-synthesized narration makes the old clip wrong rather
    than merely stale. The sidecar records what produced it, and the clip
    must also be newer than both its inputs and long enough to be real."""
    marker = clip_path.with_suffix(".src")
    if not clip_path.exists() or not marker.exists():
        return False
    if clip_path.stat().st_size < 1024:
        return False  # truncated by an interrupted run
    try:
        if marker.read_text(encoding="utf-8") != _clip_fingerprint(scene):
            return False
    except OSError:
        return False
    audio_path = video_dir / scene["audio"]
    visual_path = video_dir / scene["visual"]
    for src in (audio_path, visual_path):
        if not src.exists() or src.stat().st_mtime > clip_path.stat().st_mtime:
            return False  # input changed after this clip was made
    try:
        await _ffprobe_duration(clip_path)
    except Exception:
        return False  # unplayable
    return True


def _clip_fingerprint(scene: dict) -> str:
    parts = [scene["source"], scene["visual"], scene["audio"], scene.get("narration", "")]
    return chr(10).join(parts)


async def _extract_frame(clip_path: Path, out_path: Path) -> None:
    await _run(
        _ffmpeg("-i", str(clip_path), "-vframes", "1", "-q:v", "3", str(out_path))
    )


async def _concat(clip_paths: list[Path], out_path: Path) -> None:
    """Video stays a stream copy (`-c:v copy`) - every clip is already a
    consistent {FPS}fps encode (see _render_video_clip's docstring on why
    that consistency matters for concat), so copying it through is safe
    and free. Audio is NOT copied, though: found for real 2026-08-25 on a
    published video - audio played fine, then silently cut out around
    1:54. Root cause is a well-known ffmpeg concat-demuxer pitfall - each
    scene clip is its OWN independent AAC encode (see _render_clip /
    _render_video_clip), and AAC carries per-stream encoder priming/
    padding metadata that doesn't compose when raw-copied end to end;
    stitching 15-25 of these via `-c copy` accumulates timestamp drift
    until playback (YouTube's own transcode in this case) breaks partway
    through. Re-encoding just the audio here collapses it back into one
    genuinely continuous AAC stream with no internal seams, eliminating
    the drift - video is untouched so this costs only a cheap audio pass,
    not a full re-render."""
    filelist = out_path.parent / f"{out_path.stem}_filelist.txt"
    filelist.write_text("".join(f"file '{p}'\n" for p in clip_paths), encoding="utf-8")
    await _run(
        _ffmpeg("-f", "concat", "-safe", "0", "-i", str(filelist), "-c:v", "copy", "-c:a", "aac", str(out_path))
    )


async def _overlay_cta(base_path: Path, out_path: Path, start: float, end: float) -> None:
    """Chroma-keys the shared CTA clip's green background and overlays
    just the like/subscribe graphic on top of the base video from `start`
    to `end` - `-itsoffset` delays the CTA stream's own timestamps so its
    frame 0 lands exactly at `start` in the combined timeline, rather than
    showing as a separate segment. Called once for the fixed intro window
    and, when the video has a cta_line closing beat, again for a window
    near the end (see run_assembler) - never touches audio (`-c:a copy`),
    so it composes cleanly with either call running first.

    Spec 0019: the reminder is the channel's own - its clip (look `reminder.clip`), or, for a
    look with `reminder.card`, a line of text in the channel's font and colours drawn over the
    same window instead of a keyed clip."""
    look = _LOOK.get()
    if look.reminder_card:
        width = LONG_WIDTH
        fontsize = max(28, width // 40)
        filter_complex = (
            f"[0:v]drawtext=fontfile={look.font_path}:text='{_escape_drawtext(look.reminder_card)}':"
            f"fontsize={fontsize}:fontcolor={_ffmpeg_colour(look.text)}:"
            f"box=1:boxcolor={_ffmpeg_colour(look.box, look.box_opacity)}:boxborderw=22:"
            f"x=(w-text_w)/2:y=h-text_h-{CTA_BOTTOM_MARGIN}:enable='between(t,{start},{end})'[v]"
        )
        await _run(
            [
                *_FFMPEG_HEAD,
                "-i", str(base_path),
                "-filter_complex", filter_complex,
                "-map", "[v]", "-map", "0:a",
                "-c:v", "libx264", "-preset", FFMPEG_PRESET, "-c:a", "copy",
                str(out_path),
            ]
        )
        return
    filter_complex = (
        f"[1:v]chromakey={CTA_CHROMA_COLOR}:0.18:0.05,scale={CTA_WIDTH}:-1[cta];"
        f"[0:v][cta]overlay=(W-w)/2:H-h-{CTA_BOTTOM_MARGIN}:enable='between(t,{start},{end})'[v]"
    )
    await _run(
        [
            *_FFMPEG_HEAD,
            "-i", str(base_path),
            "-itsoffset", str(start), "-i", str(_reminder_clip_path() or CTA_PATH),
            "-filter_complex", filter_complex,
            "-map", "[v]", "-map", "0:a",
            "-c:v", "libx264", "-preset", FFMPEG_PRESET, "-c:a", "copy",
            str(out_path),
        ]
    )


async def _normalize_loudness(in_path: Path, out_path: Path) -> None:
    await _run(
        [
            *_FFMPEG_HEAD,
            "-i", str(in_path),
            "-af", f"loudnorm=I={LOUDNORM_TARGET_I}:TP={LOUDNORM_TARGET_TP}:LRA={LOUDNORM_TARGET_LRA}",
            "-c:v", "copy",
            str(out_path),
        ]
    )


async def run_assembler() -> str | None:
    async with get_session() as session:
        # grace_seconds=6000 (100min) - see asset_gen's identical comment
        # / claim_oldest_video's docstring.
        video_id = await claim_oldest_video(session, Video.state == VideoState.ASSETS_READY, grace_seconds=6000)
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        title = video.title
        shorts_segment = video.shorts_segment
        manifest = video.assets_manifest
        _LOOK.set(await _channel_video_look(session, video))  # spec 0019: the channel's on-screen style

    # No DB session open below - rendering 15-25 scene clips plus concat/
    # CTA/loudnorm/shorts passes is many minutes of ffmpeg subprocesses
    # with no DB activity in between; holding a transaction open across
    # all of it risks the same dropped-connection failure found in
    # asset_gen (docs/decisions/0019 follow-up fix). Fetch-then-release, do the
    # slow work, then a fresh session just to write results.
    video_dir = MEDIA_ROOT / str(video_id)
    scenes = manifest["scenes"]

    clip_paths = []
    reused = 0
    scene_durations = []  # (source, duration_s) per scene, for ai_visual_ratio
    for i, scene in enumerate(scenes):
        clip_path = video_dir / f"clip_{i}.mp4"
        audio_path = video_dir / scene["audio"]
        visual_path = video_dir / scene["visual"]
        hook_text = title if i == 0 else None

        if await _clip_is_reusable(clip_path, scene, video_dir):
            reused += 1
        else:
            # Branch on the file, not on the manifest's source label.
            # The label is metadata and gains new values over time; the
            # extension is what ffmpeg actually cares about. When
            # "reused_still" was added for borrowed visuals it landed in
            # this else-branch even when the borrowed file was a clip, so
            # a video was rendered with `-loop 1` and every job died on
            # "Option loop not found" - 257 failed assemblies over two
            # days, with 11 videos stuck waiting behind them.
            if visual_path.suffix.lower() == ".mp4":
                await _render_video_clip(visual_path, audio_path, clip_path, LONG_WIDTH, LONG_HEIGHT, hook_text)
            else:
                await _render_clip(visual_path, audio_path, clip_path, LONG_WIDTH, LONG_HEIGHT, hook_text)
            clip_path.with_suffix(".src").write_text(_clip_fingerprint(scene), encoding="utf-8")

        clip_paths.append(clip_path)
        scene_durations.append((scene["source"], await _ffprobe_duration(audio_path)))

    if reused:
        print(f"assembler: reused {reused}/{len(scenes)} scene clips already on disk", flush=True)

    total_duration = sum(d for _, d in scene_durations)
    ai_duration = sum(d for source, d in scene_durations if source == "ai_generated")
    ai_visual_ratio = (ai_duration / total_duration) if total_duration else 0.0

    coherence_dir = video_dir / "coherence_frames"
    coherence_dir.mkdir(exist_ok=True)
    sample_step = max(1, len(clip_paths) // COHERENCE_FRAME_COUNT)
    for i in range(0, len(clip_paths), sample_step):
        await _extract_frame(clip_paths[i], coherence_dir / f"frame_{i}.jpg")

    has_cta_scene = manifest.get("has_cta_scene", False)

    final_path_raw = video_dir / "video_raw.mp4"
    if _reminder_ready():
        concat_path = video_dir / "video_concat.mp4"
        await _concat(clip_paths, concat_path)
        # Intro overlay always runs first, writing straight to final_path_raw
        # unless a second (end-of-video) pass still needs to follow it.
        intro_out = video_dir / "video_cta_intro.mp4" if has_cta_scene else final_path_raw
        await _overlay_cta(concat_path, intro_out, *cta_intro_window(total_duration))
        if has_cta_scene:
            # cta_line's own scene is the LAST entry in scene_durations (see
            # asset_gen) - anchor the popup to end exactly when the video
            # does, running for its own ~8s or the scene's actual length if
            # that line's narration is shorter.
            cta_scene_duration = scene_durations[-1][1]
            end_start = max(0.0, total_duration - min(CTA_CLIP_DURATION, cta_scene_duration))
            await _overlay_cta(intro_out, final_path_raw, end_start, total_duration)
    else:
        await _concat(clip_paths, final_path_raw)

    final_path = video_dir / "video.mp4"
    await _normalize_loudness(final_path_raw, final_path)
    narrated_seconds = await _ffprobe_duration(final_path)  # spec 0014: checked by quality_gate

    # Per-scene, mirroring the long-form loop above - NOT one static image
    # held over the whole Shorts duration (found for real, 2026-08-25: a
    # single unchanging photo under narration for an entire Shorts cut is
    # a dead giveaway of templated production; see asset_gen's identical
    # comment for the incident this traces back to).
    #
    # Backward-compatible with the old single-image manifest shape
    # (`{"image": ..., "audio": ...}`, no "scenes" key) - found for real
    # right after this landed: a video already sitting in ASSETS_READY
    # from before this fix crashed here with a KeyError, throwing away
    # ~56 minutes of already-completed long-form rendering that ran
    # earlier in this same call. Every NEW assets_manifest from asset_gen
    # already uses the "scenes" shape; this fallback only exists for
    # manifests generated before that change.
    shorts_manifest = manifest["shorts"]
    shorts_scenes = shorts_manifest["scenes"] if "scenes" in shorts_manifest else [shorts_manifest]
    shorts_clip_paths = []
    for i, shorts_scene in enumerate(shorts_scenes):
        shorts_clip_path = video_dir / f"shorts_clip_{i}.mp4"
        await _render_clip(
            video_dir / shorts_scene["image"],
            video_dir / shorts_scene["audio"],
            shorts_clip_path,
            SHORTS_WIDTH,
            SHORTS_HEIGHT,
            hook_text=shorts_hook_text(shorts_segment, title) if i == 0 else None,
        )
        shorts_clip_paths.append(shorts_clip_path)

    # No Shorts scenes is not a failure of the video - it is a video
    # without a Shorts cut, and the long-form render that just finished
    # is still good.
    #
    # This mattered: _concat on an empty list writes a zero-byte ffmpeg
    # filelist, ffmpeg rejects it with "Invalid data found when
    # processing input", and the exception takes down the whole
    # assemble_video job - discarding the long-form render completed
    # moments earlier in the same call. Found live 2026-09-09 on a video
    # whose manifest carried 30 long-form scenes and an empty
    # shorts.scenes: it had been re-rendering and dying for hours,
    # stuck in ASSETS_READY with video_path still null, because every
    # retry repeated the same 30-scene render before hitting the same
    # empty list. Same shape as the KeyError noted above, which cost 56
    # minutes once.
    shorts_path = None
    if shorts_clip_paths:
        shorts_path_raw = video_dir / "shorts_raw.mp4"
        if len(shorts_clip_paths) == 1:
            shorts_path_raw = shorts_clip_paths[0]
        else:
            await _concat(shorts_clip_paths, shorts_path_raw)
        shorts_path = video_dir / "shorts.mp4"
        await _normalize_loudness(shorts_path_raw, shorts_path)
    else:
        logger.warning(
            "assembler: %s has no Shorts scenes in its manifest - shipping the "
            "long-form video without a Shorts cut",
            video_id,
        )

    async with get_session() as session:
        fresh_video = await session.get(Video, video_id)
        fresh_video.video_path = f"{video_id}/video.mp4"
        fresh_video.shorts_video_path = f"{video_id}/shorts.mp4" if shorts_path else None
        fresh_video.ai_visual_ratio = ai_visual_ratio
        fresh_video.narrated_seconds = narrated_seconds
        fresh_video.state = VideoState.ASSEMBLED
        fresh_video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video_id,
                from_state=VideoState.ASSETS_READY,
                to_state=VideoState.ASSEMBLED,
                reason=(
                    f"assembler: {len(clip_paths)} scenes rendered + concatenated, "
                    f"{'shorts clip rendered' if shorts_path else 'no shorts cut (manifest had none)'}, "
                    f"loudness normalized to {LOUDNORM_TARGET_I} LUFS, "
                    f"ai_visual_ratio={ai_visual_ratio:.2f}"
                ),
            )
        )
        await session.commit()
    # Chained immediately - see script_gen's identical comment for why
    # (2026-08-23). Both fire here: thumbnail_gen and quality_gate each
    # trigger off ASSEMBLED independently (metadata_gen needs both of
    # their outputs, see scheduler/main.py's STALE_CHECKS), not a
    # sequential pair. enqueue_up_to (2026-08-24): sweeps up backlog too
    # - see shared/queue.py's docstring. thumbnail_gen (Kie.ai + Pillow)
    # is cheap, higher cap; quality_gate triggers VidPulse's own
    # CPU-bound analysis on an already-oversubscribed shared VPS, so it
    # stays capped low like assembler itself.
    await enqueue_up_to(
        "generate_thumbnail", "thumbnail_gen", 3, Video.state == VideoState.ASSEMBLED, Video.thumbnail_path.is_(None)
    )
    # Capped at 1, not 2 - found live 2026-08-24: 2 concurrent quality_gate
    # jobs pushed VidPulse's own worker to ~424% CPU (each analysis is
    # itself CPU-bound), on a shared VPS where load average was already
    # ~15-22 from other tenants before this. Nothing failed, everything
    # just got slower - but 1 is the safer default here.
    await enqueue_up_to("check_quality", "quality_gate", 1, Video.state == VideoState.ASSEMBLED, Video.vidpulse_score.is_(None))
    return str(video_id)


async def render_shorts_only(video_id) -> bool:
    """Render the Shorts cut for a video whose long-form is already done.

    The companion to asset_gen's backfill_shorts. Videos built on
    2026-08-22/23 lost their Shorts manifest to a Kie.ai failure that had
    no fallback at the time, and the long-form shipped alone. Once the
    manifest is rebuilt, this turns it into shorts.mp4 without touching
    the long-form video, which is finished and in some cases already
    approved.

    Returns False and changes nothing when there is no Shorts manifest to
    render, or when one has already been rendered.
    """
    async with get_session() as session:
        video = await session.get(Video, video_id)
        if video is None:
            return False
        manifest = video.assets_manifest or {}
        shorts_scenes = (manifest.get("shorts") or {}).get("scenes") or []
        already = video.shorts_video_path
        title = video.title or ""
        shorts_segment = video.shorts_segment
        _LOOK.set(await _channel_video_look(session, video))  # spec 0019

    if not shorts_scenes or already:
        logger.info(
            "assembler: no Shorts render needed for %s (scenes=%d, existing=%s)",
            video_id, len(shorts_scenes), already,
        )
        return False

    video_dir = MEDIA_ROOT / str(video_id)
    clip_paths = []
    for i, scene in enumerate(shorts_scenes):
        clip_path = video_dir / f"shorts_clip_{i}.mp4"
        visual = video_dir / scene["image"]
        audio = video_dir / scene["audio"]
        hook = shorts_hook_text(shorts_segment, title) if i == 0 else None
        # A borrowed visual is a still most of the time but not always:
        # _borrowable_still falls back to a clip when a video was sourced
        # entirely from footage, which is common on channels whose
        # searches return video rather than photos. _render_clip puts
        # `-loop 1` on its input, and ffmpeg answers an .mp4 with "Option
        # loop not found" - the same failure that cost 257 assemblies over
        # two days on the long-form path, reproduced here on 2026-09-11.
        if visual.suffix.lower() == ".mp4":
            await _render_video_clip(visual, audio, clip_path, SHORTS_WIDTH, SHORTS_HEIGHT, hook)
        else:
            await _render_clip(visual, audio, clip_path, SHORTS_WIDTH, SHORTS_HEIGHT, hook)
        clip_paths.append(clip_path)

    raw = clip_paths[0] if len(clip_paths) == 1 else video_dir / "shorts_raw.mp4"
    if len(clip_paths) > 1:
        await _concat(clip_paths, raw)
    shorts_path = video_dir / "shorts.mp4"
    await _normalize_loudness(raw, shorts_path)

    async with get_session() as session:
        fresh = await session.get(Video, video_id)
        fresh.shorts_video_path = f"{video_id}/shorts.mp4"
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=fresh.id,
                from_state=fresh.state,
                to_state=fresh.state,
                reason=(
                    f"assembler: Shorts cut backfilled from {len(clip_paths)} scene(s) "
                    "built on long-form visuals - the original was lost to a Kie.ai "
                    "failure before the borrow fallback existed"
                ),
            )
        )
        await session.commit()

    logger.info("assembler: backfilled Shorts cut for %s (%d scenes)", video_id, len(clip_paths))
    return True
