"""Hard pipeline rule (explicit user instruction, 2026-07-27): no video may
reach the human review gate / uploader unless VidPulse gives it a passing
Pulse Score. Mirrors originality_gate's blocking pattern - `vidpulse_score`
being set (pass or fail) marks a video as "already gated" so it's never
re-picked up; a video that fails stays blocked (moved to REJECTED, exactly
like a human-rejected video) rather than silently retried forever.

Extended (docs/decisions/0019) with two more gate dimensions alongside the
VidPulse Pulse Score, both aimed at the same "inauthentic content" risk:
an `ai_visual_ratio` ceiling (assembler-computed share of runtime that's
unedited AI-generated visuals rather than real stock), and an
edit-coherence vision-LLM check over assembler's sampled frames.
"""

import asyncio
import io
import logging
import re
import uuid
from pathlib import Path

from shared import vision_benchmark
from shared.config import settings
from sqlalchemy import func, select

from shared.db import claim_oldest_video, get_channel, get_session
from shared.format_rules import MARK, load_format, narrated_break
from shared.queue import enqueue_up_to, trigger_idea_gen_if_room
from shared.llm_client import ClaudeCodeRefused, LLMClient
from shared.models import StateTransition, Video, VideoState
from shared.vidpulse_client import VidPulseClient

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = ROOT / "data" / "media"
COHERENCE_PROMPT_PATH = ROOT / "prompts" / "quality_gate" / "edit_coherence_v1.md"

COHERENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "passes": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["passes", "reason"],
    "additionalProperties": False,
}


def _coherence_system_prompt(slug: str = "") -> str:
    """Per-channel, falling back to the shared file.

    The shared prompt opens by telling the model it is watching "a
    psychology-explainer". Delta Ledger's business/tech videos were being
    judged against that brief, and a server hall genuinely is unrelated to
    a psychology explainer - on 2026-09-03 five consecutive Delta videos
    were blocked with "frames are generic and unrelated" while scoring
    85.9-89.6 on VidPulse and sitting well under the AI-visual ceiling.

    Same fix already applied to asset_gen's relevance check, which had the
    identical hardcoded brief.
    """
    directory = ROOT / "prompts" / "quality_gate"
    versions = sorted(
        directory.glob(f"{slug}_coherence_v*.md"),
        key=lambda p: int(p.stem.rsplit("_v", 1)[1]),
    ) if slug else []
    path = versions[-1] if versions else COHERENCE_PROMPT_PATH
    return path.read_text(encoding="utf-8")


def _contact_sheet(frame_paths: list[Path]) -> bytes:
    """Lays the sampled frames out on one labelled grid image.

    This check needs to compare frames *against each other*, which used to
    mean sending them as N separate images - and that made it hostage to
    whichever free vision model was alive that week. The multi-image model
    it was built around (nemotron-nano-12b-v2-vl) reached EOL on
    2026-08-26, and its replacement rejects the call outright with "At
    most 1 image(s) may be provided in one prompt", so every video since
    burned 3 attempts and shipped with this gate disabled.

    One composed image sidesteps the whole class of failure: it is a
    single image to every model, multi-image-capable or not, while the
    model still sees all the frames side by side - which is the
    comparison this check is actually about. The tiles are numbered so
    the "Frame N" narration lines still line up.
    """
    from PIL import Image, ImageDraw

    TILE_W, LABEL_H, COLS = 480, 28, 3

    tiles = []
    for path in frame_paths:
        img = Image.open(path).convert("RGB")
        img = img.resize((TILE_W, round(img.height * TILE_W / img.width)))
        tiles.append(img)

    tile_h = max(t.height for t in tiles)
    rows = (len(tiles) + COLS - 1) // COLS
    sheet = Image.new("RGB", (TILE_W * COLS, (tile_h + LABEL_H) * rows), "black")
    draw = ImageDraw.Draw(sheet)

    for i, tile in enumerate(tiles):
        x = (i % COLS) * TILE_W
        y = (i // COLS) * (tile_h + LABEL_H)
        draw.text((x + 8, y + 7), f"Frame {i + 1}", fill="white")
        sheet.paste(tile, (x, y + LABEL_H))

    buf = io.BytesIO()
    sheet.save(buf, format="JPEG", quality=85)
    return buf.getvalue()


# How many times a video may go back for fresh visuals before the
# coherence verdict is treated as final.
#
# A coherence failure says some frames do not match their narration. That
# is a fixable fault in the visuals, not a fault in the video: the script,
# the narration audio and the render are all fine. Rejecting outright
# threw all of it away - 56 videos across the two channels were discarded
# this way (35 Mind Patterns, 21 Delta Ledger), each one fully rendered.
#
# Re-sourcing costs almost nothing now: asset_gen reuses the narration
# from the manifest (no TTS spend) and the relevance check that should
# have caught these in the first place runs in ~3s per candidate. Two
# attempts, because a third failure means the problem is the script's
# imagery rather than the search - and an unbounded loop would grind the
# same video forever.
# Hard wall-clock cap on one edit-coherence attempt, including every
# model the chain walks behind it.
#
# Without it a single hanging model owns the stage. Measured live
# 2026-09-08: the routed 90b sat for exactly 30 minutes before its own
# timeout fired (18:06:52 -> 18:36:54), and since this retries three
# times that is 90 minutes of a single-slot stage spent to reach no
# verdict at all - on top of the 35-51 minute VidPulse analysis already
# paid for. Every video behind it in ASSEMBLED waits the whole time.
#
# 120s is generous for one call over one contact sheet; a model needing
# longer is not worth the queue behind it. The check already fails open,
# so a timeout costs the verdict, not the video.
COHERENCE_CHECK_TIMEOUT_SECONDS = 120.0

COHERENCE_RESOURCE_ATTEMPTS = settings.coherence_resource_attempts

COHERENCE_RETRY_MARK = "coherence retry"


async def _coherence_retries_so_far(session, video_id) -> int:
    """Counted from the transition log rather than a column, so this needs
    no migration and stays visible in the video's own history."""
    result = await session.execute(
        select(func.count())
        .select_from(StateTransition)
        .where(StateTransition.video_id == video_id, StateTransition.reason.like(f"{COHERENCE_RETRY_MARK}%"))
    )
    return int(result.scalar() or 0)


def _evaluate(pulse_score: float, hook_score: float, ai_visual_ratio: float | None) -> tuple[bool, str | None]:
    """Independent bars, any one failing blocks the video - see
    docs/decisions/0015 (pulse_score/hook_score) and docs/decisions/0019
    (ai_visual_ratio)."""
    if pulse_score < settings.vidpulse_score_threshold:
        return False, f"pulse_score {pulse_score:.1f} < threshold {settings.vidpulse_score_threshold:.1f}"
    if hook_score < settings.vidpulse_hook_score_floor:
        return False, f"hook_score {hook_score:.1f} < floor {settings.vidpulse_hook_score_floor:.1f}"
    if ai_visual_ratio is not None and ai_visual_ratio > settings.ai_visual_ratio_max:
        return False, f"ai_visual_ratio {ai_visual_ratio:.2f} > max {settings.ai_visual_ratio_max:.2f}"
    return True, None


# "Frame 3", "Frames 1, 2 and 7", "frames 4-6" - the verdict names them
# in prose, and this is the only machine-readable thing in it.
_FRAME_RE = re.compile(r"[Ff]rames?\s+((?:\d+\s*(?:,|and|-|to|&|\s)*)+)")


def flagged_scene_indices(reason: str, video_dir: Path) -> list[int]:
    """The scene indices a coherence verdict complained about.

    The check labels the contact sheet "Frame 1..N" in the order of the
    sampled frames, and each sampled frame is named frame_<scene>.jpg, so
    a frame number maps back to a real scene index. Without that mapping
    the only available response to a complaint about two frames is to
    rebuild all fifty.

    Returns [] when the verdict names no frame - "the edit feels
    templated" with no specifics is a judgement about the whole cut, and
    the caller falls back to re-sourcing everything.
    """
    coherence_dir = video_dir / "coherence_frames"
    frame_paths = sorted(coherence_dir.glob("frame_*.jpg"), key=lambda p: int(p.stem.split("_")[1]))
    if not frame_paths:
        return []

    positions: set[int] = set()
    for run in _FRAME_RE.findall(reason or ""):
        numbers = [int(n) for n in re.findall(r"\d+", run)]
        if "-" in run or " to " in run:
            for a, b in zip(numbers, numbers[1:]):
                positions.update(range(a, b + 1))
        positions.update(numbers)

    scenes = []
    for position in sorted(positions):
        if 1 <= position <= len(frame_paths):
            scenes.append(int(frame_paths[position - 1].stem.split("_")[1]))
    return sorted(set(scenes))


# Every reason starting with this marks a check that did not run (spec 0005);
# the review history then says SKIPPED, never PASS.
COHERENCE_NOT_RUN = "edit-coherence check not run"


def _coherence_label(passed: bool, reason: str) -> str:
    """How the verdict reads in the video's history (StateTransition)."""
    if not passed:
        return f"FAIL ({reason})"
    if reason.startswith(COHERENCE_NOT_RUN) or reason.endswith("skipped") or " - skipped" in reason:
        return f"SKIPPED ({reason})"
    return "PASS"


def _subscription_timeout() -> float:
    """On claude_code the call may wait its turn behind a text request and
    then run: cutting it off earlier throws away a counted answer and asks
    again (review round 1, L-2)."""
    return max(COHERENCE_CHECK_TIMEOUT_SECONDS, settings.claude_wait_timeout_s + 10)


def _haiku_gate() -> str | None:
    """On VISION_PROVIDER=claude_code: why the check may not run, or None."""
    if settings.vision_provider != "claude_code":
        return None
    if not settings.coherence_check_enabled:
        return f"{COHERENCE_NOT_RUN} - switched off (COHERENCE_CHECK_ENABLED=false)"
    model = settings.claude_text_model
    if not vision_benchmark.passed_for(model):
        return f"{COHERENCE_NOT_RUN} - no passing vision benchmark for {model} in config/benchmarks/"
    return None


async def _check_edit_coherence(video_id, video_dir: Path, assets_manifest: dict, slug: str = "") -> tuple[bool, str]:
    blocked = _haiku_gate()
    if blocked:
        logger.info("quality_gate: %s for %s", blocked, video_id)
        return True, blocked

    coherence_dir = video_dir / "coherence_frames"
    frame_paths = sorted(coherence_dir.glob("frame_*.jpg"), key=lambda p: int(p.stem.split("_")[1]))
    if not frame_paths:
        logger.warning("quality_gate: no coherence frames found for %s, skipping edit-coherence check", video_id)
        return True, "no coherence frames available (assembler predates this check) - skipped"

    scenes = assets_manifest["scenes"]
    narration_lines = []
    for i, frame_path in enumerate(frame_paths, start=1):
        scene_index = int(frame_path.stem.split("_")[1])
        narration = scenes[scene_index]["narration"] if scene_index < len(scenes) else "(shorts/closing segment)"
        narration_lines.append(f"Frame {i}: \"{narration}\"")

    # One labelled grid rather than N images - see _contact_sheet().
    images = [(_contact_sheet(frame_paths), "image/jpeg")]

    llm = LLMClient()
    # max_tokens=512 was found (for real, in asset_gen's identical-shaped
    # relevance check) to sometimes truncate mid-JSON-string; 1024 gives
    # headroom for a multi-frame judgment call's longer reasoning.
    #
    # Tried routing this one call direct to real Anthropic 2026-08-25
    # (bypasses the "at most 1 image" limit the routed llama-3.2 models
    # hit) - reverted immediately: hit "credit balance too low" on the
    # real Anthropic account, and the explicit decision here is free/NIM
    # models only, not a paid Anthropic key.
    #
    # Chasing a multi-image-capable free model was a losing game: the one
    # this was built around (nvidia/nemotron-nano-12b-v2-vl) reached EOL
    # on 2026-08-26 and its replacement caps at one image, which failed
    # every video for a day. The frames now go up as a single contact
    # sheet (see _contact_sheet), so image-count limits cannot break this
    # check again regardless of which model is configured.
    #
    # Bounded retry + fail-open, not fail-closed - found live (2026-08-21):
    # the routed vision provider (NVIDIA NIM, free tier) went down hard for
    # over 2 days straight (100% failure rate, confirmed across 3 different
    # NIM-hosted vision models: one outright 500s, one hard-caps at 1 image
    # this check can't use, one times out past 90s even on 2 images) and
    # silently stalled the entire ASSEMBLED backlog with zero visibility -
    # nothing else in the pipeline depends on this specific call, but every
    # video behind it does. A provider outage should degrade this one
    # (real, but not the only) quality gate, not halt the channel.
    for attempt in range(3):
        try:
            result = await asyncio.wait_for(
                llm.generate_json_vision(
                    prompt="## Frames and their narration\n\n" + "\n".join(narration_lines),
                    images=images,
                    schema=COHERENCE_SCHEMA,
                    system=_coherence_system_prompt(slug),
                    max_tokens=1024,
                ),
                timeout=COHERENCE_CHECK_TIMEOUT_SECONDS if settings.vision_provider != "claude_code"
                else _subscription_timeout(),
            )
            return result["passes"], result["reason"]
        except ClaudeCodeRefused as exc:
            # Pause, used-up allowance, sign-in: no retry buys an answer
            # (spec 0005, requirement 6) - skip now, with the reason.
            logger.warning("quality_gate: edit-coherence check refused for %s: %s", video_id, exc)
            return True, f"{COHERENCE_NOT_RUN} - {exc.kind}: {exc}"
        except Exception as exc:
            logger.warning(
                "quality_gate: edit-coherence vision call failed for %s (attempt %d/3): %s",
                video_id, attempt + 1, exc,
            )
    logger.error(
        "quality_gate: edit-coherence check unavailable for %s after 3 attempts - "
        "shipping without it (pulse_score/hook_score/ai_visual_ratio gates still apply)",
        video_id,
    )
    return True, "edit-coherence check unavailable (vision provider failing) - skipped, other gates still applied"


def _narrated_length_break(video, slug: str) -> str | None:
    """Spec 0014: why a marked video's narrated length is out of its channel's range, else None."""
    if video.format_rules != MARK:
        return None
    fmt = load_format(slug) if slug else None
    if fmt is None:
        return None
    if video.narrated_seconds is None:
        logger.warning("quality_gate: %s carries the format mark but no narrated length - not checked", video.id)
        return None
    return narrated_break(fmt, video.narrated_seconds)


async def run_quality_gate() -> dict | None:
    async def start_replacement():
        # A REJECTED video left the channel's production count without reaching review: refill
        # the freed slot at once, under spec 0011's limits. One call site for both rejections
        # (narrated length, spec 0014; VidPulse).
        await trigger_idea_gen_if_room(video.channel_id)

    async with get_session() as session:
        # grace_seconds=6000 (100min) - see asset_gen's identical comment
        # / claim_oldest_video's docstring. This is the stage that
        # actually caught the bug live: a manually-dispatched second job
        # re-claimed a video ~18 minutes into another job's still-running
        # VidPulse analysis on the same row, well past the old 120s
        # default.
        video_id = await claim_oldest_video(
            session, Video.state == VideoState.ASSEMBLED, Video.vidpulse_score.is_(None), grace_seconds=6000
        )
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        channel = await get_channel(session, video.channel_id)
        slug = channel.slug if channel else ""

        # Spec 0014, requirement 3: a script written under the format rules is checked for its
        # narrated length first - before any VidPulse request. An unmarked video (scripted
        # before deploy) is never checked (requirement 7).
        length_reason = _narrated_length_break(video, slug)
        if length_reason is not None:
            video.state = VideoState.REJECTED
            video.claimed_at = None
            session.add(StateTransition(
                id=uuid.uuid4(), video_id=video.id, from_state=VideoState.ASSEMBLED, to_state=VideoState.REJECTED,
                reason=f"quality_gate: {length_reason} (spec 0014) - replaced",
            ))
            await session.commit()

    if length_reason is not None:
        logger.warning("quality_gate: %s rejected - %s", video.id, length_reason)
        await start_replacement()
        return {"video_id": str(video.id), "passed": False, "reason": length_reason}

    async with get_session() as session:
        video = await session.get(Video, video_id)
        video_bytes = (MEDIA_ROOT / video.video_path).read_bytes()
        ai_visual_ratio = video.ai_visual_ratio
        assets_manifest = video.assets_manifest

    video_dir = MEDIA_ROOT / str(video.id)
    coherence_passed, coherence_reason = await _check_edit_coherence(
        video.id, video_dir, assets_manifest, slug
    )

    client = VidPulseClient()
    try:
        analysis = await client.analyze_video_file(video_bytes, filename=f"{video.id}.mp4")
    except Exception as exc:
        logger.error("quality_gate: VidPulse analysis failed for %s: %s", video.id, exc)
        raise  # don't mark vidpulse_score - a transient VidPulse outage should retry, not permanently block

    if analysis["status"] != "done":
        logger.error("quality_gate: VidPulse analysis %s ended in status=%s for %s", analysis["id"], analysis["status"], video.id)
        raise RuntimeError(f"VidPulse analysis did not complete successfully: {analysis.get('error_message')}")

    pulse_score = analysis["pulse_score"] or 0.0
    hook_score = analysis.get("hook_score") or 0.0
    passed, fail_reason = _evaluate(pulse_score, hook_score, ai_visual_ratio)

    # A coherence failure alone is a fault in the visuals, not the video:
    # the script, the narration and the render are all fine, and only the
    # picture over some lines is wrong. Send it back for fresh visuals
    # instead of discarding all of that - see COHERENCE_RESOURCE_ATTEMPTS.
    # Every other bar (pulse, hook, AI ratio) still rejects outright,
    # because none of them is fixed by re-sourcing a few scenes.
    resource_it = False
    async with get_session() as session:
        if passed and not coherence_passed:
            if await _coherence_retries_so_far(session, video.id) < COHERENCE_RESOURCE_ATTEMPTS:
                resource_it = True
            else:
                # Out of re-source attempts, but coherence does not reject.
                #
                # It is a judgement about pictures, and the video behind it
                # is complete: script, narration, render, metadata. Every
                # video already passes a human review gate before upload
                # (CLAUDE.md section 6), so the useful thing to do with a
                # visual doubt is show it to that human, not bin a finished
                # video on it. Doing the opposite cost 56 videos before this
                # was a re-source at all, and then looped the survivors.
                #
                # The verdict is kept on the transition and in
                # edit_coherence_passed, so /review can surface it.
                logger.warning(
                    "quality_gate: %s still fails edit coherence after %d re-sources - "
                    "passing to human review with the verdict recorded (%s)",
                    video.id, COHERENCE_RESOURCE_ATTEMPTS, coherence_reason,
                )
                await notify_telegram(
                    "⚠️ YTSystem: a video reached review with an unresolved "
                    f"visual-coherence warning after {COHERENCE_RESOURCE_ATTEMPTS} "
                    f"re-sources.\n\n{coherence_reason}\n\n"
                    "Worth watching the visuals before approving."
                )

    async with get_session() as session:
        fresh_video = await session.get(Video, video.id)
        fresh_video.vidpulse_report_url = analysis["report_url"]
        fresh_video.edit_coherence_passed = coherence_passed
        fresh_video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
        if resource_it:
            # Back to the stage that picks visuals. Everything derived
            # from the old cut is cleared with it, for the same two
            # reasons each time: the re-cut is a different edit, so the
            # old value no longer describes it, and a stage that claims
            # on "this field is still empty" can never pick the video up
            # again while it is set.
            #
            # vidpulse_score was already cleared on that reasoning.
            # metadata_description was not, and it strands the video:
            # metadata_gen claims on `metadata_description.is_(None)`, so
            # after a re-source the video reaches ASSEMBLED with a passing
            # score and simply sits there - complete, through every gate,
            # and invisible to the one stage that would advance it to
            # PENDING_REVIEW. Found live 2026-09-11 with three videos
            # stranded, one for eleven hours.
            #
            # Clearing it is also correct on its own terms rather than
            # just unblocking the claim: metadata_chapters are real
            # audio-derived timestamps, and the video that stranded had
            # gone from 45 scenes to 46, so the old chapters pointed at
            # the wrong moments in the new cut.
            fresh_video.state = VideoState.ORIGINALITY_PASSED
            fresh_video.vidpulse_score = None
            fresh_video.video_path = None
            fresh_video.metadata_description = None
            fresh_video.metadata_chapters = None

            # Hand asset_gen the scenes the verdict actually named, so it
            # repairs those instead of rebuilding the whole video.
            #
            # A re-source used to redo every scene - fifty of them on some
            # videos - because a complaint about two frames carried no way
            # to say which two. The assembler already reuses any clip
            # whose scene is unchanged (see _clip_is_reusable), so a
            # targeted repair costs the flagged scenes and nothing else.
            #
            # An empty list means the verdict named no frame at all ("the
            # edit feels templated"), which is a judgement about the whole
            # cut - the full re-source is the right answer to that, and
            # leaving the key unset is what asks for it.
            flagged = flagged_scene_indices(coherence_reason, video_dir)
            if flagged:
                manifest = dict(fresh_video.assets_manifest or {})
                manifest["revisual_scenes"] = flagged
                fresh_video.assets_manifest = manifest
                logger.info(
                    "quality_gate: %s failed coherence on scenes %s - repairing those, keeping the rest",
                    fresh_video.id, flagged,
                )
            session.add(
                StateTransition(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    from_state=VideoState.ASSEMBLED,
                    to_state=VideoState.ORIGINALITY_PASSED,
                    reason=(
                        f"{COHERENCE_RETRY_MARK}: edit_coherence failed ({coherence_reason}) - "
                        f"re-sourcing visuals; narration audio is reused from the manifest, "
                        f"pulse_score was {pulse_score:.1f}"
                    ),
                )
            )
            await session.commit()
            logger.warning(
                "quality_gate: %s failed edit coherence - re-sourcing visuals rather than rejecting (%s)",
                video.id, coherence_reason,
            )
            await enqueue_up_to("generate_assets", "asset_gen", 2, Video.state == VideoState.ORIGINALITY_PASSED)
            return {"video_id": str(video.id), "resourcing": True, "reason": coherence_reason}

        fresh_video.vidpulse_score = pulse_score
        if not passed:
            fresh_video.state = VideoState.REJECTED

        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.ASSEMBLED,
                to_state=VideoState.ASSEMBLED if passed else VideoState.REJECTED,
                reason=(
                    f"quality_gate: VidPulse pulse_score={pulse_score:.1f} hook_score={hook_score:.1f} "
                    f"ai_visual_ratio={ai_visual_ratio if ai_visual_ratio is not None else 'n/a'} "
                    f"edit_coherence={_coherence_label(coherence_passed, coherence_reason)} "
                    f"-> {'PASS' if passed else f'BLOCKED ({fail_reason}, will not be published)'} "
                    f"report={analysis['report_url']}"
                ),
            )
        )
        await session.commit()

    if passed:
        # Chained immediately - see script_gen's identical comment for
        # why (2026-08-23). Harmless if thumbnail_gen hasn't finished
        # yet: metadata_gen's own claim condition needs both outputs set.
        # enqueue_up_to (2026-08-24): sweeps up backlog too - see
        # shared/queue.py's docstring. metadata_gen is LLM-only, light.
        await enqueue_up_to(
            "generate_metadata",
            "metadata_gen",
            3,
            Video.state == VideoState.ASSEMBLED,
            Video.thumbnail_path.is_not(None),
            Video.vidpulse_score.is_not(None),
            Video.metadata_description.is_(None),
        )
    else:
        # This video just died (REJECTED) and left the channel's
        # active-production count without ever reaching PENDING_REVIEW -
        # see trigger_idea_gen_if_room's docstring. Refill the freed slot
        # right away instead of waiting for idea_gen's own 6h cron tick.
        await start_replacement()
    return {
        "video_id": str(video.id),
        "pulse_score": pulse_score,
        "hook_score": hook_score,
        "ai_visual_ratio": ai_visual_ratio,
        "edit_coherence_passed": coherence_passed,
        "passed": passed,
        "report_url": analysis["report_url"],
    }
