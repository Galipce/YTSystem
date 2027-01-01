"""Turns one ORIGINALITY_PASSED video's script into a scene breakdown, then
sources one visual + one narration audio clip (ElevenLabs) per scene, plus
a dedicated image+audio pair for the Shorts cut. Writes an
`assets_manifest` (relative paths under data/media/<video_id>/) and moves
the video to ASSETS_READY. `assembler` renders the actual mp4 from this.

Per-scene visual sourcing (docs/decisions/0019): real royalty-free stock (Pixabay
video, then image) is tried first, validated by a vision-LLM relevance
check against the scene's narration; only scenes with no passing stock
candidate fall back to Kie.ai AI generation. This keeps the assembled
video's AI-generated-visual share down (see Video.ai_visual_ratio,
computed by assembler, gated by quality_gate) - a pure AI-image slideshow
is exactly the pattern YouTube's 2026 inauthentic-content enforcement
targets.
"""

import asyncio
import logging
import time
import uuid
from contextvars import ContextVar
from pathlib import Path

import httpx

from sqlalchemy import func, select

from services.asset_gen import drawn
from shared import fact_check, kokoro_tts, nvidia_tts, scene_code
from shared.config import settings
from shared.db import claim_oldest_video, get_channel, get_session
from shared.kie_client import KieClient
from shared.llm_client import LLMClient
from shared.models import StateTransition, Video, VideoState
from shared.notify import notify_telegram
from shared.pixabay_client import PixabayClient
from shared.queue import enqueue_up_to
from shared.tts_client import TTSClient, TTSQuotaExceeded

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
RELEVANCE_PROMPT_PATH = ROOT / "prompts" / "asset_gen" / "relevance_check_v1.md"
MEDIA_ROOT = ROOT / "data" / "media"


def _prompt_path(slug: str, kind: str = "") -> Path:
    """Newest version of a channel's asset_gen prompt.

    CLAUDE.md section 8 requires prompts to be versioned rather than
    edited in place, but the version used to be hardcoded here as `_v1`,
    so adding a v2 file changed nothing until someone also remembered to
    edit this line. Resolving the highest version present makes adding
    the file the whole of the change.
    """
    stem = f"{slug}_{kind}" if kind else slug
    directory = ROOT / "prompts" / "asset_gen"
    versions = sorted(
        directory.glob(f"{stem}_v*.md"),
        key=lambda p: int(p.stem.rsplit("_v", 1)[1]),
    )
    if not versions:
        raise FileNotFoundError(f"no {stem}_v*.md prompt in {directory}")
    return versions[-1]


# Appended to every image-generation prompt, on top of whatever the scene
# breakdown wrote.
#
# The channel prompts already forbid on-image text, and that ban was
# strengthened once to name the subjects that exist to carry words (notes,
# signs, whiteboards, book covers, a hand writing). It still leaked: a
# Mind Patterns video generated on 2026-09-02 at 03:40, with the
# strengthened wording verified live in the container, produced a page of
# a botany textbook covered in headings, figure captions and handwriting.
#
# Telling the model that writes the prompt not to *choose* such a subject
# is not the same as telling the model that draws the image not to *draw*
# letters - only the second one is an instruction the image model ever
# sees. This is that instruction, applied at the point of generation so no
# scene can be missing it.
NO_TEXT_SUFFIX = (
    " No text, letters, words, numbers, captions, labels, signage, logos or "
    "watermarks anywhere in the image; no readable writing on any surface."
)


def _image_prompt(scene_prompt: str) -> str:
    return scene_prompt.rstrip().rstrip(".") + "." + NO_TEXT_SUFFIX


def _prior_narration(manifest: dict) -> list[str]:
    """The narration slices a previous run of this video already used."""
    return [str(sc.get("narration", "")) for sc in (manifest or {}).get("scenes", []) if sc.get("narration")]


REVISUAL_SCHEMA = {
    "type": "object",
    "properties": {
        "visuals": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "image_prompt": {"type": "string"},
                    "stock_search_query": {"type": "string"},
                },
                "required": ["image_prompt", "stock_search_query"],
            },
        }
    },
    "required": ["visuals"],
}


# Spec 0010 (B-19): the breakdown echoes a whole script back and often needs more than the
# 120 s every other Claude request gets; claude_text caps it at CLAUDE_CALL_TIMEOUT_MAX_S.
BREAKDOWN_TIME_LIMIT_S = 360


async def _revisual_breakdown(llm: LLMClient, slug: str, prior: list[str], manifest: dict) -> dict:
    """Re-source the visuals for a video that already has narration.

    The narration is taken from the manifest and never regenerated. The
    audio cache is keyed on the exact line (voice id + text, see
    _synthesize_cached), so any re-split misses every cached file and
    re-buys the whole narration - and on 2026-09-02, with the ElevenLabs
    account at 0 credits, that meant a video whose audio sat complete on
    disk could not be rebuilt at all.

    Asking the model to reuse the split was tried first and did not hold:
    it was instructed to copy each line character-for-character and still
    produced its own boundaries, so the cache hit rate stayed at zero.
    Taking the lines directly makes the reuse structural rather than a
    request the model may decline.

    Only image_prompt and stock_search_query are asked for - re-sourcing
    the visuals is the entire reason a retry happens.
    """
    numbered = "\n\n".join(f"{i + 1}. {line}" for i, line in enumerate(prior))
    result = await llm.generate_json(
        prompt=(
            "## Narration lines\n\n" + numbered + "\n\n"
            + "## Task\n\n"
            + f"Return exactly {len(prior)} visuals, one per numbered line above, in the same "
            + "order. Each needs an `image_prompt` and a `stock_search_query` for that line's "
            + "moment, following the visual direction in the system prompt. Do not return the "
            + "narration text."
        ),
        schema=REVISUAL_SCHEMA,
        system=_system_prompt(slug),
        max_tokens=16384,
        time_limit_s=BREAKDOWN_TIME_LIMIT_S,
    )
    visuals = result.get("visuals", [])
    if len(visuals) != len(prior):
        # Pad or trim rather than fail: a missing visual costs one scene a
        # generic prompt, while raising would strand a video that has
        # perfectly good narration audio already paid for.
        logger.warning(
            "asset_gen: re-source returned %d visuals for %d narration lines - aligning",
            len(visuals), len(prior),
        )
        visuals = (visuals + [{}] * len(prior))[:len(prior)]

    scenes = [
        {
            "narration": line,
            "image_prompt": str(v.get("image_prompt") or line),
            "stock_search_query": str(v.get("stock_search_query") or ""),
        }
        for line, v in zip(prior, visuals)
    ]
    prior_shorts = [
        {"narration": sc["narration"], "image_prompt": sc.get("image_prompt") or sc["narration"]}
        for sc in (manifest or {}).get("shorts", {}).get("scenes", [])
        if sc.get("narration")
    ]
    return {"scenes": scenes, "shorts_scenes": prior_shorts}


# Candidates fetched per media type, per query. Videos and images are
# both searched, so a scene is judged against up to twice this many.
#
# Was 3, which meant six looks total before a scene gave up and fell
# through to generation - shallow enough that a scene could fail for lack
# of searching rather than lack of matching footage. The relevance check
# used to cost ~100s, which is why it was that low; it now runs in
# 1.8-6.6s, so looking harder is affordable. The loop still stops at the
# first candidate that passes, so a good match early costs nothing extra
# and the deeper search only spends time on scenes that need it.
# 4, not 10. Pixabay allows 100 requests a minute, and the relevance
# check downloads one file per candidate: at 10 candidates over 2 pages
# that is up to ~20 downloads for a single scene, and several scenes run
# at once. Measured 2026-09-09: 279 HTTP 429s in three hours, which
# starved scenes of stock and pushed them onto reused stills - the very
# thing that then failed quality_gate's coherence check.
#
# The first response to that was to switch the relevance check off, which
# removed the only thing looking at the picture and made the coherence
# failures worse. This is the fix that belongs here: ask for fewer
# candidates, keep the check.
STOCK_CANDIDATES_PER_QUERY = 4

# Pages tried per media type when a whole page of candidates is rejected.
# Pixabay orders by relevance, so page 2 is genuinely different footage
# rather than more of the same.
STOCK_PAGES_PER_QUERY = 2

# Consecutive candidates whose relevance check exhausted all its retries
# before this run stops calling the vision provider at all.
#
# Why a breaker and not just the per-candidate retry: when the provider
# is systematically down (not flaky), every candidate of every scene
# burns 3 attempts, and a 30-45 scene video makes ~6 candidate checks
# per scene - hundreds of doomed round trips that drag the job past its
# job_timeout so it never reaches ASSETS_READY at all. That exact
# failure is documented in _safe_check_relevance's docstring from
# 2026-08-21, and it recurred on 2026-08-27 when the configured NIM
# vision model hit end-of-life mid-flight and no replacement on the
# catalog worked (90b times out past 120s, 11b answers "Oops, I did it
# again..." instead of JSON, the rest 404).
#
# 4 = more than one scene's worth of candidates, so a genuinely flaky
# provider still gets a real chance before the breaker trips.
VISION_BREAKER_THRESHOLD = 4

# A relevance check slower than this counts toward the breaker even when
# it eventually succeeds.
#
# The breaker used to trip only on hard failures, which missed the case
# that actually stopped the pipeline on 2026-09-02: every vision provider
# was degraded rather than down. The configured 11b returned prose instead
# of JSON, the 90b 502'd, both OpenRouter entries 402'd on an empty
# balance, and direct NVIDIA answered but took 45-170s per call. Enough
# calls succeeded slowly to keep resetting the failure streak, so the
# breaker never opened - scenes fell to ~12 minutes each, which is 6-9
# hours for one video against a 3h job_timeout. Nothing shipped.
#
# 20s is generous against the ~6 candidates per scene this runs: a
# provider answering inside it costs at most ~2 minutes of a scene, one
# that does not cannot pay for itself. A single fast success clears the
# streak, so a provider that recovers is picked straight back up.
VISION_SLOW_SECONDS = 20.0

# Hard wall-clock cap on one relevance check, including every model the
# chain walks behind it.
#
# VISION_SLOW_SECONDS only *counts* a slow check toward the breaker; it
# does not stop one. When the vision endpoint degrades - intermittently,
# which is how it actually behaves - a single check walks the whole chain
# through models that are timing out, and checks of 533s and 1171s were
# recorded on 2026-09-04. Four of those before the breaker opens is over
# an hour, on a job with a 3h timeout and 30+ scenes to get through, so
# the job dies without finishing and the video never moves.
#
# 45s is generous against a healthy check (measured 1.8-6.6s) and bounds
# the worst case to ~3 minutes before the breaker opens instead of ~70.
VISION_CHECK_TIMEOUT_SECONDS = 45.0

# Per-job, not module-global: arq runs several asset_gen jobs
# concurrently in one container (max_jobs=10), and one video's provider
# trouble shouldn't trip the breaker for another's.
_vision_failures: ContextVar[int] = ContextVar("asset_gen_vision_failures", default=0)


def _vision_breaker_open() -> bool:
    return _vision_failures.get() >= VISION_BREAKER_THRESHOLD


def _skip_relevance() -> bool:
    """Either the breaker tripped on hard failures, or an operator turned
    the check off because every provider is crawling rather than erroring
    (settings.asset_gen_skip_relevance), or vision runs on the owner's
    subscription: ~40 calls per video would use up the daily allowance, so
    the stock-relevance check stays off there (spec 0005, requirement 1)."""
    return (
        settings.asset_gen_skip_relevance
        or settings.vision_provider == "claude_code"
        or _vision_breaker_open()
    )

SCENE_SCHEMA = {
    "type": "object",
    "properties": {
        "scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "image_prompt": {"type": "string"},
                    "stock_search_query": {"type": "string"},
                },
                "required": ["narration", "image_prompt", "stock_search_query"],
                "additionalProperties": False,
            },
        },
        "shorts_scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "narration": {"type": "string"},
                    "image_prompt": {"type": "string"},
                },
                "required": ["narration", "image_prompt"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["scenes", "shorts_scenes"],
    "additionalProperties": False,
}

RELEVANCE_SCHEMA = {
    "type": "object",
    "properties": {
        "passes": {"type": "boolean"},
        "reason": {"type": "string"},
    },
    "required": ["passes", "reason"],
    "additionalProperties": False,
}


def _system_prompt(slug: str) -> str:
    return _prompt_path(slug).read_text(encoding="utf-8")


def _relevance_system_prompt(slug: str) -> str:
    """Per-channel stock bar, falling back to the shared one.

    This was a single shared file that told the model it was judging "a
    psychology-explainer video" - including when it was judging Delta
    Ledger's stock, a business/tech channel. It also declared that visual
    style mismatch is never a failure reason, which is how one Mind
    Patterns video ended up carrying six different visual languages at
    once (b/w stock, plain object photography, cinematic AI, a stock
    frame with a caption burned into it, storybook illustration, and a
    neon "digital brain" graphic).

    What passes is a channel-identity question, so it belongs next to the
    channel's scene prompt.
    """
    try:
        path = _prompt_path(slug, "relevance")
    except FileNotFoundError:
        path = RELEVANCE_PROMPT_PATH
    return path.read_text(encoding="utf-8")


async def _download(url: str) -> bytes:
    async with httpx.AsyncClient(timeout=60) as client:
        resp = await client.get(url)
    resp.raise_for_status()
    return resp.content


async def _safe_download(url: str) -> bytes | None:
    """A single Pixabay candidate download (thumbnail/video/image) is one
    of dozens across a 15-25 scene video - found for real: an unhandled
    429 (Pixabay's CDN, not just its /api/ rate limit) crashed the whole
    run. Same fail-closed contract as _safe_check_relevance: None means
    "skip this candidate", never propagate."""
    try:
        return await _download(url)
    except Exception as exc:
        logger.warning("asset_gen: candidate download failed for %s: %s", url, exc)
        return None


def _detect_image_media_type(data: bytes) -> str:
    """Pixabay serves both PNG and JPEG under URLs/fields that don't
    reliably indicate which - found for real: a hardcoded "image/jpeg"
    guess got rejected by the Anthropic API for an actual PNG candidate.
    Sniff magic bytes instead of guessing."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    return "image/jpeg"  # Pixabay's most common format; reasonable default


async def _check_relevance(llm: LLMClient, frame_bytes: bytes, narration: str, slug: str) -> tuple[bool, str]:
    # max_tokens=256 was found (for real, in production) to truncate the
    # response mid-JSON-string on some candidates (JSONDecodeError:
    # "Unterminated string") - 768 gives real headroom for the `reason`
    # sentence plus adaptive-thinking overhead.
    result = await llm.generate_json_vision(
        prompt=f"## Narration\n\n{narration}",
        images=[(frame_bytes, _detect_image_media_type(frame_bytes))],
        schema=RELEVANCE_SCHEMA,
        system=_relevance_system_prompt(slug),
        max_tokens=768,
    )
    return _as_bool(result["passes"]), str(result.get("reason", ""))


def _as_bool(value) -> bool:
    """Free vision models answer this field with a string as often as a
    boolean - measured 2026-09-02: 'true', 'Yes', and a proper False all
    came back from the same model on the same image.

    Python treats every non-empty string as true, so a model answering
    "false" would have its rejection silently read as an acceptance, and
    the mismatched stock it was rejecting would ship. Coerce explicitly
    and treat anything unrecognised as a rejection, matching this check's
    existing bias: a wrongly-rejected candidate costs one AI image, a
    wrongly-accepted one costs a visual that does not match the words."""
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "yes", "1", "pass", "passes"}


async def _safe_check_relevance(llm: LLMClient, frame_bytes: bytes, narration: str, slug: str) -> tuple[bool, str]:
    """A single relevance check is one of up to ~6 per scene (3 video +
    3 image candidates) across a 15-25 scene video - a transient API
    error or malformed response on any one of them must not take down
    the whole run. Fails closed (treated as a rejected candidate, falls
    through to the next one / the AI-generation fallback).

    Retries twice first - found live (2026-08-21): the routed vision
    provider went down for 2+ days, so *every* candidate for *every*
    scene errored and got rejected here, pushing far more scenes than
    intended onto the AI-generation fallback and, when that also
    stumbled, into run_asset_gen's unverified last-resort stock pick -
    the actual source of several since-rejected videos' random,
    narration-unrelated imagery (quality_gate's edit-coherence check
    caught them after the fact, but this is where the bad asset really
    got in). A transient error on one candidate shouldn't cost it the
    same as a real "this doesn't match" verdict.

    Backed by a circuit breaker (VISION_BREAKER_THRESHOLD): retrying is
    right for a flaky provider, but when it's systematically down the
    retries themselves become the problem - see that constant's comment.
    Once open, the remaining stock candidates in the run are accepted
    without a check rather than all being rejected. Rejecting them all
    isn't the safe option it looks like: every scene then falls back to
    AI generation, ai_visual_ratio lands near 1.0, and quality_gate
    rejects the finished video against its 0.5 ceiling - so "fail
    closed" ships nothing at all. Unverified real stock at least keeps
    that ratio low enough to pass, and the Telegram alert plus this
    log line make the degradation visible instead of silent."""
    if _skip_relevance():
        return False, "relevance check skipped - vision unavailable"

    for attempt in range(3):
        started = time.monotonic()
        try:
            result = await asyncio.wait_for(
                _check_relevance(llm, frame_bytes, narration, slug),
                timeout=VISION_CHECK_TIMEOUT_SECONDS,
            )
            elapsed = time.monotonic() - started
            if elapsed <= VISION_SLOW_SECONDS:
                _vision_failures.set(0)  # a fast success clears the streak
                return result
            # Answered, but too slowly to be worth its place in the budget.
            # The verdict is still honoured - it was paid for - while the
            # streak advances toward opening the breaker.
            logger.warning(
                "asset_gen: relevance check took %.0fs (over %.0fs budget) - counting toward breaker",
                elapsed, VISION_SLOW_SECONDS,
            )
            await _bump_vision_failures(f"slow provider ({elapsed:.0f}s)")
            return result
        except asyncio.TimeoutError:
            last_exc = TimeoutError(f"relevance check exceeded {VISION_CHECK_TIMEOUT_SECONDS:.0f}s")
            logger.warning(
                "asset_gen: relevance check hit the %.0fs cap (attempt %d/3) - abandoning it",
                VISION_CHECK_TIMEOUT_SECONDS, attempt + 1,
            )
            await _bump_vision_failures(str(last_exc))
            return False, str(last_exc)
        except Exception as exc:
            last_exc = exc
            logger.warning(
                "asset_gen: relevance check errored (attempt %d/3): %s", attempt + 1, exc
            )
    await _bump_vision_failures(str(last_exc))
    return False, f"relevance check failed after 3 attempts: {last_exc}"


async def _bump_vision_failures(reason: str) -> None:
    failures = _vision_failures.get() + 1
    _vision_failures.set(failures)
    if failures == VISION_BREAKER_THRESHOLD:
        # Exactly ==, so this alerts once per run rather than on every
        # candidate after the breaker opens.
        logger.error(
            "asset_gen: vision provider failed %d candidates in a row - opening circuit breaker, "
            "remaining stock candidates in this run are accepted UNVERIFIED",
            failures,
        )
        await notify_telegram(
            f"⚠️ YTSystem asset_gen: vision relevance check unavailable "
            f"({failures} candidates in a row) - {reason}\n\n"
            f"Stock footage for the rest of this video is being accepted without a relevance check. "
            f"Visuals may not match narration - worth reviewing before approving."
        )


async def _safe_synthesize(tts, text: str, voice_id: str) -> bytes:
    """Unlike relevance checks, a scene's narration audio has no fallback
    to fail closed onto - every scene needs its own audio, there's no
    "skip it and move on" that makes sense. Found live 2026-08-23: an
    unhandled transient ElevenLabs 401 crashed run_asset_gen outright,
    discarding every scene's already-generated (Kie.ai-billed) visual
    work from earlier in the same run. Bounded retry first; if it's
    still failing after 3 attempts, let it raise - a real, persistent
    outage should fail the job loudly (retried by the scheduler later),
    not silently ship a video with missing audio."""
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            return await tts.synthesize(text, voice_id=voice_id)
        except TTSQuotaExceeded:
            # Not transient: no number of retries buys credits. Retrying
            # it just multiplies the noise - on 2026-08-28 a drained
            # account produced 35 "401 Unauthorized" lines across the
            # backlog, which read as an auth problem and hid the real
            # one-line cause.
            raise
        except Exception as exc:
            last_exc = exc
            logger.warning("asset_gen: TTS synthesis errored (attempt %d/3): %s", attempt + 1, exc)
            if attempt < 2:
                await asyncio.sleep(2)
    raise last_exc


async def _synthesize_cached(tts, text: str, voice_id: str, path: Path) -> bytes:
    """Synthesize, or reuse the audio already on disk for this exact line.

    Every ElevenLabs character is billed, and asset_gen re-runs the WHOLE
    video from scene 1 whenever a job is retried - a failure at scene 15
    of 20 previously re-bought the first 14 narrations, and a re-trigger
    from self_heal re-bought all of them again. That is how an account
    topped up on purpose kept arriving back at "quota_exceeded": most of
    the spend was on audio we already had. Confirmed 2026-08-28 with 7 of
    84158 credits left and eight videos looping through retries.

    A sidecar holding the exact text guards correctness: the file is only
    reused when the narration (and voice) that produced it is identical,
    so an edited script still re-synthesizes rather than shipping the old
    line."""
    marker = path.with_suffix(".txt")
    # Kokoro adds its name: audio another provider left for the same line and
    # voice id is never reused (spec 0004, AC-5). The legacy fingerprint is
    # unchanged, so Magpie / ElevenLabs caches stay valid on their path.
    provider = getattr(tts, "provider", "")
    fingerprint = "\n".join([provider, voice_id, text] if provider else [voice_id, text])
    if path.exists() and marker.exists():
        try:
            if marker.read_text(encoding="utf-8") == fingerprint:
                logger.info("asset_gen: reusing existing audio %s (no ElevenLabs spend)", path.name)
                return path.read_bytes()
        except OSError:
            pass  # unreadable sidecar - just regenerate

    audio = await _safe_synthesize(tts, text, voice_id)
    path.write_bytes(audio)
    marker.write_text(fingerprint, encoding="utf-8")
    return audio


def _collapse_repeated_tail(scene_manifest: list[dict]) -> int:
    """Keep one of however many identical trailing scenes there are.

    The CTA guard covers the case where the script's last scene already
    carries the closing line and asset_gen would add it once more. It
    does not cover what the breakdown does on its own: on 5444f041 the
    same 91-character closing line came back as four consecutive scenes,
    and one video repeats it eight times.

    Dropping them here rather than fixing the prompt is deliberate - the
    prompt can be improved and still regress, and the cost of shipping
    the defect is high enough (a viewer complained on a published video,
    and repetition is the inauthentic-content shape CLAUDE.md section 2
    is built around) that it should not depend on a model behaving.

    Returns how many were removed, and mutates the list in place.
    """
    def spoken(scene: dict) -> str:
        return " ".join((scene.get("narration") or "").split())

    if len(scene_manifest) < 2 or not spoken(scene_manifest[-1]):
        return 0

    last = spoken(scene_manifest[-1])
    removed = 0
    while len(scene_manifest) > 1 and spoken(scene_manifest[-2]) == last:
        scene_manifest.pop()
        removed += 1
    return removed


def _already_closes_with(last_scene: dict, cta_line: str) -> bool:
    """True when the final scene's narration already ends on the CTA line.

    Whitespace is normalised because the script and the cta_line field
    come from the same model call but not the same string - line breaks
    and double spaces differ. endswith rather than equality because the
    closing scene sometimes carries a sentence of lead-in before the
    same final line.
    """
    spoken = " ".join((last_scene.get("narration") or "").split())
    closing = " ".join((cta_line or "").split())
    return bool(closing) and spoken.endswith(closing)


def _borrowable_still(
    scene_manifest: list[dict], video_dir: Path, index: int, drawn_too: bool = False,
) -> Path | None:
    """A long-form visual to reuse when none can be generated.

    Stills first - a clip's own pacing has nothing to do with the line it
    would now sit under - but a clip beats failing, and a whole video can
    be sourced without a single still. Picks by position so consecutive
    scenes do not all land on the same picture. Not a drawn scene (spec
    0032), whose text belongs to its own line and would be cropped in a Short,
    unless the caller has nothing else left (`drawn_too`).
    """
    if not drawn_too:
        scene_manifest = [s for s in scene_manifest if not s.get("visual", "").startswith(drawn.PREFIX)]
    stills = [
        video_dir / scene["visual"]
        for scene in scene_manifest
        if scene.get("visual", "").endswith((".png", ".jpg"))
        and (video_dir / scene["visual"]).exists()
    ]
    if stills:
        return stills[index % len(stills)]

    # No still anywhere: Delta's searches return mostly footage, so a
    # whole video can be sourced without one. Borrow a clip instead -
    # stock .mp4s are already used as scene visuals throughout, and the
    # assembler fits any of them to the scene's own narration length.
    # Returning None here instead meant raising, which discarded the
    # entire job; that is how a drained Kie.ai balance was still killing
    # jobs after the still-borrowing fallback went in.
    clips = [
        video_dir / scene["visual"]
        for scene in scene_manifest
        if scene.get("visual", "").endswith(".mp4")
        and (video_dir / scene["visual"]).exists()
    ]
    if not clips:
        return None
    return clips[index % len(clips)]


async def _pick_stock_asset(
    pixabay: PixabayClient, llm: LLMClient, query: str, narration: str, slug: str,
    require_relevance: bool = True, page: int = 1,
) -> tuple[str, bytes, dict] | None:
    """Tries Pixabay video candidates, then image candidates, running the
    relevance check on each; returns (source, asset_bytes, hit) for the
    first passing candidate, or None if nothing passes (caller falls back
    to Kie.ai AI generation).

    require_relevance=False skips the check and accepts the first
    downloadable candidate outright - only used as a last resort when
    Kie.ai's AI fallback has itself failed (see run_asset_gen) and there's
    nothing better left to try."""
    if not query.strip():
        return None

    async def _hits(search, first_page: int) -> list[dict]:
        """Both pages up front, so a scene is judged against everything
        the library offers for its query rather than the first handful.
        Pixabay orders by relevance, so page 2 is different footage, not
        more of the same."""
        found: list[dict] = []
        for offset in range(STOCK_PAGES_PER_QUERY):
            try:
                found.extend(await search(query, per_page=STOCK_CANDIDATES_PER_QUERY, page=first_page + offset))
            except Exception as exc:
                logger.warning("asset_gen: pixabay search failed for %r page %d: %s", query, first_page + offset, exc)
                break
        return found

    video_hits = await _hits(pixabay.search_videos, page)

    for hit in video_hits:
        video_variant = hit.get("videos", {}).get("medium") or {}
        video_url = video_variant.get("url")
        thumbnail_url = video_variant.get("thumbnail")
        if not video_url:
            continue
        if require_relevance and not _skip_relevance():
            if not thumbnail_url:
                continue
            thumbnail_bytes = await _safe_download(thumbnail_url)
            if thumbnail_bytes is None:
                continue
            passes, reason = await _safe_check_relevance(llm, thumbnail_bytes, narration, slug)
            if not passes:
                logger.info("asset_gen: pixabay video candidate %s rejected: %s", hit.get("id"), reason)
                continue
        video_bytes = await _safe_download(video_url)
        if video_bytes is not None:
            return "pixabay_video", video_bytes, hit

    image_hits = await _hits(pixabay.search_images, page)

    for hit in image_hits:
        image_url = hit.get("largeImageURL")
        if not image_url:
            continue
        image_bytes = await _safe_download(image_url)
        if image_bytes is None:
            continue
        if require_relevance and not _skip_relevance():
            passes, reason = await _safe_check_relevance(llm, image_bytes, narration, slug)
            if not passes:
                logger.info("asset_gen: pixabay image candidate %s rejected: %s", hit.get("id"), reason)
                continue
        return "pixabay_image", image_bytes, hit

    return None


def _narration_tts(channel):
    """The narration provider for this video, and its audio extension.

    TTS_PROVIDER=kokoro (spec 0004): Kokoro only, in the channel's own voice;
    a channel with no voice fails here, before any line or visual is made.
    No other provider takes over - a video is never narrated in two voices.
    """
    if settings.tts_provider == "kokoro":
        kokoro_tts.require_voice(channel)
        return kokoro_tts.KokoroTTS(), kokoro_tts.AUDIO_EXT
    # NVIDIA Magpie is primary (shared/nvidia_tts.py): free on the key
    # this repo already uses, where ElevenLabs is metered and kept hitting
    # 0 credits mid-pipeline - a hard stop, since narration is the one
    # asset nothing else substitutes for. ElevenLabs stays as the path
    # when no NVIDIA key is set.
    if nvidia_tts.configured():
        return nvidia_tts.NvidiaTTS(), nvidia_tts.AUDIO_EXT
    return TTSClient(), "mp3"


async def _keep_scene(tts, prior: dict, i: int, voice_id: str, video_dir: Path, audio_ext: str) -> dict:
    """A scene a targeted repair keeps: same visual, and audio re-checked
    against today's provider and voice. Unchanged -> the cache hands back the
    same file at no cost; changed (provider switched, owner picked a new
    voice) -> the line is spoken again, so one video never carries two voices
    (spec 0004, requirement 3; review round 1, M-1)."""
    kept = dict(prior)
    audio_name = f"scene_{i}.{audio_ext}"
    await _synthesize_cached(tts, kept["narration"], voice_id, video_dir / audio_name)
    kept["audio"] = audio_name
    return kept


async def run_asset_gen() -> str | None:
    async with get_session() as session:
        # grace_seconds=6000 (100min, matches this stage's own
        # STALE_CHECKS stale_minutes in scheduler/main.py) - a real run
        # can legitimately take well over an hour, see
        # claim_oldest_video's docstring for why the 120s default isn't
        # enough here.
        # Spec 0030: never a script whose facts are not checked - this claim is the gate.
        video_id = await claim_oldest_video(session, fact_check.narration_ready(), grace_seconds=6000)
        if video_id is None:
            return None
        video = await session.get(Video, video_id)
        channel = await get_channel(session, video.channel_id)
        script = video.script
        shorts_segment = video.shorts_segment
        cta_line = video.cta_line
        voice_id = channel.tts_voice_id
        prior_manifest = video.assets_manifest or {}
        # Which attempt this is, so the stock search can move off the page
        # it already picked from - see stock_page below.
        attempt = int((await session.execute(
            select(func.count()).select_from(StateTransition).where(
                StateTransition.video_id == video.id,
                StateTransition.reason.like("coherence retry%"),
            )
        )).scalar() or 0)

    # Everything below runs with no DB session/transaction open. A prior
    # version held one open for this entire function - across the LLM
    # breakdown call and a 15-25 scene loop of Pixabay searches, vision
    # relevance checks, Kie.ai fallbacks, and TTS calls, this routinely
    # takes minutes, and the underlying connection was found (for real,
    # in production) to get dropped mid-job: "InterfaceError: cannot call
    # Transaction.rollback(): the underlying connection is closed" at
    # ~144s. Fetch-then-release, do the slow work, then open a fresh
    # session just to write results - same pattern quality_gate already
    # uses for its own long-running external call.
    # The narration provider first: a channel without a Kokoro voice fails
    # here, before the breakdown spends a Claude request on every retry
    # (review round 1, L-3).
    tts, audio_ext = _narration_tts(channel)
    llm = LLMClient()
    prior_slices = _prior_narration(prior_manifest)
    # Pixabay returns the same top results for the same query every time,
    # and a re-source asks the model for fresh queries over the *same*
    # narration - so the wording barely moves and the search hands back
    # the footage the coherence check just rejected. A retry that re-picks
    # what it is retrying is theatre. Each attempt reads a page further in.
    stock_page = attempt + 1
    if prior_slices:
        breakdown = await _revisual_breakdown(llm, channel.slug, prior_slices, prior_manifest)
    else:
        breakdown = await llm.generate_json(
            prompt=f"## Script\n\n{script}\n\n## Shorts segment\n\n{shorts_segment}",
            schema=SCENE_SCHEMA,
            system=_system_prompt(channel.slug),
            # The script's full text is echoed back verbatim inside `scenes`,
            # plus an image_prompt per scene - with 15-25 scenes the JSON
            # structural overhead and image_prompt text add up fast; needs
            # generous headroom above the script's own token count or the
            # JSON gets truncated mid-string (hit this at 4096, then again
            # margin-of-error at 8192 with the old coarser scene count).
            max_tokens=16384,
            time_limit_s=BREAKDOWN_TIME_LIMIT_S,
        )

    video_dir = MEDIA_ROOT / str(video_id)
    video_dir.mkdir(parents=True, exist_ok=True)

    kie = KieClient()
    pixabay = PixabayClient()

    # quality_gate names the scenes its coherence verdict actually
    # complained about (see flagged_scene_indices). When it has, every
    # other scene is kept exactly as it was: same visual, same audio,
    # same fingerprint - so the assembler reuses those clips untouched
    # (_clip_is_reusable) and only the repaired ones are re-encoded.
    #
    # A re-source used to rebuild all fifty scenes because a complaint
    # about two frames carried no way to say which two. That is roughly
    # an hour of work to fix two pictures, against a single-slot stage.
    #
    # Empty means the verdict named no frame ("the edit feels
    # templated"), which is about the whole cut - then everything is
    # rebuilt, as before.
    targeted = set((prior_manifest or {}).get("revisual_scenes") or [])
    prior_scenes = (prior_manifest or {}).get("scenes") or []
    if targeted:
        logger.info(
            "asset_gen: repairing scenes %s for %s, keeping the other %d",
            sorted(targeted), video_id, max(len(prior_scenes) - len(targeted), 0),
        )

    # Spec 0032: on the first breakdown only - a video sent back for other pictures gets stock.
    art = drawn.Drawn()
    if not prior_slices:
        art = await drawn.draw(
            llm, channel.slug, breakdown["scenes"], script, video_dir,
            lambda n: _synthesize_cached(
                tts, breakdown["scenes"][n]["narration"], voice_id, video_dir / f"scene_{n}.{audio_ext}"),
        )

    scene_manifest = []
    for i, scene in enumerate(breakdown["scenes"]):
        if targeted and i not in targeted and i < len(prior_scenes):
            prior_scenes[i] = await _keep_scene(tts, prior_scenes[i], i, voice_id, video_dir, audio_ext)
            scene_manifest.append(prior_scenes[i])
            continue
        if i in art.visuals:
            audio_name = f"scene_{i}.{audio_ext}"
            await _synthesize_cached(tts, scene["narration"], voice_id, video_dir / audio_name)
            scene_manifest.append({"narration": scene["narration"], "visual": art.visuals[i], "audio": audio_name,
                                   "source": scene_code.SOURCE})
            continue
        stock_pick = await _pick_stock_asset(
            pixabay, llm, scene["stock_search_query"], scene["narration"], channel.slug,
            page=stock_page,
        )
        if stock_pick is not None:
            source, visual_bytes, hit = stock_pick
            visual_name = f"scene_{i}.mp4" if source == "pixabay_video" else f"scene_{i}.jpg"
            (video_dir / visual_name).write_bytes(visual_bytes)
            scene_source = {"source": source, "pixabay_id": hit.get("id"), "page_url": hit.get("pageURL")}
        else:
            try:
                image_urls = await kie.generate_image(
                    _image_prompt(scene["image_prompt"]), aspect_ratio="16:9", resolution="1K"
                )
                visual_bytes = await _download(image_urls[0])
                visual_name = f"scene_{i}.png"
                (video_dir / visual_name).write_bytes(visual_bytes)
                scene_source = {"source": "ai_generated"}
            except Exception as exc:
                # A single flagged prompt (found for real: Kie.ai's
                # underlying model rejecting one scene under Google's
                # content-safety policy) must not take down 20+ scenes of
                # already-completed work - this exact failure left a video
                # stuck in ORIGINALITY_PASSED indefinitely, retried from
                # scratch (and re-failing the same way) every cron cycle.
                # Last resort: accept the best available stock candidate
                # even though it hasn't passed the relevance check, rather
                # than dropping the scene (and its narration) or failing
                # the whole job.
                logger.warning(
                    "asset_gen: AI generation failed for scene %d, falling back to unverified stock: %s", i, exc
                )
                last_resort = await _pick_stock_asset(
                    pixabay, llm, scene["stock_search_query"], scene["narration"], channel.slug,
                    require_relevance=False, page=stock_page,
                )
                if last_resort is None:
                    # Neither a generated image nor any stock at all. This
                    # is reachable for real: the prompts say abstract
                    # slices are expected to find no stock and fall back
                    # to generation, so an exhausted image provider makes
                    # both paths fail at once - and raising here discards
                    # every scene already built, which is how a drained
                    # Kie.ai balance cost whole jobs on 2026-09-04.
                    #
                    # Reuse a still already sourced for an earlier scene.
                    # A repeated picture is a real cost - it is what the
                    # coherence check calls templated - but that check now
                    # sends the video back for fresh visuals rather than
                    # binning it, so a repeat is recoverable and a dead
                    # job is not.
                    borrowed = _borrowable_still(scene_manifest, video_dir, i) or _borrowable_still(
                        scene_manifest, video_dir, i, drawn_too=True)
                    if borrowed is None:
                        raise
                    logger.warning(
                        "asset_gen: scene %d has neither generated nor stock visual (%s) - "
                        "reusing %s", i, exc, borrowed.name,
                    )
                    scene_manifest.append({
                        "narration": scene["narration"],
                        "visual": borrowed.name,
                        "audio": f"scene_{i}.{audio_ext}",
                        "source": "reused_clip" if borrowed.suffix == ".mp4" else "reused_still",
                        "relevance_verified": False,
                    })
                    await _synthesize_cached(
                        tts, scene["narration"], voice_id, video_dir / f"scene_{i}.{audio_ext}"
                    )
                    continue
                source, visual_bytes, hit = last_resort
                visual_name = f"scene_{i}.mp4" if source == "pixabay_video" else f"scene_{i}.jpg"
                (video_dir / visual_name).write_bytes(visual_bytes)
                scene_source = {
                    "source": source,
                    "pixabay_id": hit.get("id"),
                    "page_url": hit.get("pageURL"),
                    "relevance_verified": False,
                }

        audio_name = f"scene_{i}.{audio_ext}"
        await _synthesize_cached(tts, scene["narration"], voice_id, video_dir / audio_name)

        scene_manifest.append(
            {"narration": scene["narration"], "visual": visual_name, "audio": audio_name, **scene_source}
        )

    # cta_line's own scene, appended last: reuses the FINAL real scene's
    # own visual (same file/source) rather than sourcing a new one, so the
    # closing narration plays over a natural extension of what's already
    # on screen - no cut, no black screen, no separate outro card (see
    # services/assembler for how the video-side keeps this seamless).
    # Not when the script already ends on it. script_gen writes the
    # closing beat into cta_line AND often ends the script with that same
    # sentence, so the breakdown's final scene already carries it -
    # appending the CTA scene then speaks the line twice, back to back,
    # over the same picture.
    #
    # Found 2026-09-17 from a viewer comment on a published video
    # (NjQZRC07TQA): "What that inventory number says on the next call -
    # I'll be watching." plays as scene 22 and again as scene 23. 55 of
    # 100 videos in the database carry it, 15 of them already live.
    #
    # Compared on normalised whitespace, and with endswith as well as
    # equality: the final scene sometimes carries a lead-in sentence plus
    # the closing line rather than the line alone.
    if cta_line and scene_manifest and _already_closes_with(scene_manifest[-1], cta_line):
        logger.info(
            "asset_gen: script already ends on the CTA line for %s - not adding it twice", video_id
        )
    elif cta_line and scene_manifest:
        last_scene = scene_manifest[-1]
        cta_audio_name = f"cta.{audio_ext}"
        await _synthesize_cached(tts, cta_line, voice_id, video_dir / cta_audio_name)
        cta_scene = {
            "narration": cta_line,
            "visual": last_scene["visual"],
            "audio": cta_audio_name,
            "source": last_scene["source"],
        }
        for key in ("pixabay_id", "page_url", "relevance_verified"):
            if key in last_scene:
                cta_scene[key] = last_scene[key]
        scene_manifest.append(cta_scene)

    collapsed = _collapse_repeated_tail(scene_manifest)
    if collapsed:
        logger.warning(
            "asset_gen: %s ended on %d repeats of the same line - kept one",
            video_id, collapsed + 1,
        )

    # Shorts cut gets its own per-scene image+audio, mirroring the
    # long-form loop above - NOT one static image over the whole segment
    # (found for real, 2026-08-25: narration over a single unchanging
    # photo for the entire Shorts duration is a dead giveaway of
    # templated/lazy production, and both the video and its live public
    # upload were pulled over it). Stays AI-generated only - stock rarely
    # matches a specific narrative beat well enough at a 9:16 crop to be
    # worth the extra relevance-check round trips for a handful of assets.
    shorts_scene_manifest = []
    for i, shorts_scene in enumerate(breakdown["shorts_scenes"]):
        # The Shorts image had no fallback, so one failure here threw away
        # the whole long-form video built above it. Found live 2026-09-04:
        # Kie.ai ran out of credits ("Credits insufficient") and killed
        # jobs after ~8 minutes of completed scene work each.
        #
        # The long-form video is the deliverable; the Shorts cut is a
        # companion. When no image can be generated, borrow a visual
        # already sourced for a long-form scene rather than losing both.
        shorts_image_name = f"shorts_{i}.png"
        try:
            shorts_image_urls = await kie.generate_image(
                _image_prompt(shorts_scene["image_prompt"]), aspect_ratio="9:16", resolution="1K"
            )
            shorts_image_bytes = await _download(shorts_image_urls[0])
            (video_dir / shorts_image_name).write_bytes(shorts_image_bytes)
        except Exception as exc:
            borrowed = _borrowable_still(scene_manifest, video_dir, i)
            if borrowed is None:
                logger.warning(
                    "asset_gen: no Shorts image for scene %d and nothing to borrow (%s) - "
                    "shipping the long-form video without a Shorts cut", i, exc,
                )
                shorts_scene_manifest = []
                break
            logger.warning(
                "asset_gen: Shorts image generation failed for scene %d (%s) - "
                "reusing %s from the long-form cut", i, exc, borrowed.name,
            )
            shorts_image_name = borrowed.name

        shorts_audio_name = f"shorts_{i}.{audio_ext}"
        await _synthesize_cached(tts, shorts_scene["narration"], voice_id, video_dir / shorts_audio_name)

        shorts_scene_manifest.append(
            {"narration": shorts_scene["narration"], "image": shorts_image_name, "audio": shorts_audio_name}
        )

    drawn_count = sum(1 for s in scene_manifest if s["source"] == scene_code.SOURCE)
    stock_count = sum(1 for s in scene_manifest if s["source"] not in ("ai_generated", scene_code.SOURCE))
    drawn_note = f", {drawn_count} drawn, {len(art.refused)} drawings refused" if drawn_count or art.refused else ""

    async with get_session() as session:
        fresh_video = await session.get(Video, video_id)
        fresh_video.assets_manifest = {
            "scenes": scene_manifest,
            "has_cta_scene": bool(cta_line and scene_manifest),  # last scene in the list above is the cta_line one
            "shorts": {"scenes": shorts_scene_manifest},
        }
        fresh_video.state = VideoState.ASSETS_READY
        fresh_video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video_id,
                from_state=VideoState.ORIGINALITY_PASSED,
                to_state=VideoState.ASSETS_READY,
                reason=(
                    f"asset_gen: {len(scene_manifest)} scenes ({stock_count} stock, "
                    f"{len(scene_manifest) - stock_count - drawn_count} AI-generated{drawn_note}) + shorts image/audio"
                ),
            )
        )
        await session.commit()
    # Chained immediately - see script_gen's identical comment for why
    # (2026-08-23). enqueue_up_to (2026-08-24): sweeps up backlog too -
    # see shared/queue.py's docstring. assembler is ffmpeg (CPU-heavy) on
    # a shared, already-oversubscribed VPS, so this cap stays low even
    # though asset_gen's own work here is cheap.
    await enqueue_up_to("assemble_video", "assembler", 2, Video.state == VideoState.ASSETS_READY)
    return str(video_id)

# ── backfilling a Shorts cut that was lost ────────────────────────────────

SHORTS_ONLY_SCHEMA = {
    "type": "object",
    "properties": {
        "shorts_scenes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"narration": {"type": "string"}},
                "required": ["narration"],
                "additionalProperties": False,
            },
        },
    },
    "required": ["shorts_scenes"],
    "additionalProperties": False,
}


async def backfill_shorts(video_id) -> bool:
    """Build the Shorts cut for a finished video that never got one.

    Eight videos shipped without one. All eight have a `shorts_segment`
    written by script_gen and a complete long-form manifest, and all eight
    were built on 2026-08-22/23 - before _borrowable_still existed. In
    that window a single Kie.ai image failure emptied the whole Shorts
    manifest (`shorts_scene_manifest = []; break`) and the video shipped
    long-form only. The fallback added on 2026-09-04 stops that happening
    again, but it does not go back for the ones already lost.

    This deliberately never calls image generation. The long-form visuals
    are already on disk, so the cut is assembled from those plus narration
    audio - which is free now that TTS is Magpie. That removes the one
    dependency whose failure caused this in the first place, and makes the
    backfill cost nothing but a TTS call per line.

    Returns False, without touching the video, when there is nothing to
    fix - no segment, no long-form manifest, or a Shorts cut already
    present.
    """
    async with get_session() as session:
        video = await session.get(Video, video_id)
        if video is None:
            return False
        manifest = video.assets_manifest or {}
        scene_manifest = manifest.get("scenes") or []
        existing = (manifest.get("shorts") or {}).get("scenes") or []
        segment = (video.shorts_segment or "").strip()
        channel = await get_channel(session, video.channel_id)
        voice_id = channel.tts_voice_id
        slug = channel.slug

    if not segment or not scene_manifest or existing:
        logger.info(
            "asset_gen: nothing to backfill for %s (segment=%s, long-form scenes=%d, shorts scenes=%d)",
            video_id, bool(segment), len(scene_manifest), len(existing),
        )
        return False

    # Same provider choice as run_asset_gen: on TTS_PROVIDER=kokoro the Shorts
    # cut is spoken in the channel's Kokoro voice (review round 1, L-1).
    tts, audio_ext = _narration_tts(channel)
    video_dir = MEDIA_ROOT / str(video_id)
    llm = LLMClient()
    breakdown = await llm.generate_json(
        prompt=f"## Shorts segment\n\n{segment}",
        schema=SHORTS_ONLY_SCHEMA,
        system=_system_prompt(slug),
        max_tokens=4096,
    )
    shorts_scenes = breakdown.get("shorts_scenes") or []
    if not shorts_scenes:
        logger.warning("asset_gen: backfill for %s produced no Shorts scenes", video_id)
        return False


    shorts_scene_manifest = []
    for i, shorts_scene in enumerate(shorts_scenes):
        borrowed = _borrowable_still(scene_manifest, video_dir, i)
        if borrowed is None:
            logger.warning(
                "asset_gen: backfill for %s has no long-form visual to borrow at scene %d", video_id, i
            )
            return False
        audio_name = f"shorts_{i}.{audio_ext}"
        await _synthesize_cached(tts, shorts_scene["narration"], voice_id, video_dir / audio_name)
        shorts_scene_manifest.append(
            {"narration": shorts_scene["narration"], "image": borrowed.name, "audio": audio_name}
        )

    async with get_session() as session:
        fresh = await session.get(Video, video_id)
        updated = dict(fresh.assets_manifest or {})
        updated["shorts"] = {"scenes": shorts_scene_manifest}
        fresh.assets_manifest = updated
        await session.commit()

    logger.info(
        "asset_gen: backfilled %d Shorts scenes for %s from long-form visuals",
        len(shorts_scene_manifest), video_id,
    )
    return True
