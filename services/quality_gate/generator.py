"""Hard pipeline rule (explicit user instruction, 2026-07-27): no video may
reach the human review gate / uploader unless VidPulse gives it a passing
Pulse Score. Mirrors originality_gate's blocking pattern - `vidpulse_score`
being set (pass or fail) marks a video as "already gated" so it's never
re-picked up; a video that fails stays blocked (moved to REJECTED, exactly
like a human-rejected video) rather than silently retried forever.
"""

import logging
import uuid
from pathlib import Path

from sqlalchemy import select

from shared.config import settings
from shared.db import get_session
from shared.models import StateTransition, Video, VideoState
from shared.vidpulse_client import VidPulseClient

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
MEDIA_ROOT = ROOT / "data" / "media"


def _evaluate(pulse_score: float, hook_score: float) -> tuple[bool, str | None]:
    """Two independent bars: the aggregate score, and a hook-specific
    floor so a weak hook can't hide behind strong other sub-scores - see
    docs/adr/0015-production-improvements-and-threshold-revision.md."""
    if pulse_score < settings.vidpulse_score_threshold:
        return False, f"pulse_score {pulse_score:.1f} < threshold {settings.vidpulse_score_threshold:.1f}"
    if hook_score < settings.vidpulse_hook_score_floor:
        return False, f"hook_score {hook_score:.1f} < floor {settings.vidpulse_hook_score_floor:.1f}"
    return True, None


async def run_quality_gate() -> dict | None:
    async with get_session() as session:
        result = await session.execute(
            select(Video)
            .where(Video.state == VideoState.ASSEMBLED, Video.vidpulse_score.is_(None))
            .order_by(Video.created_at.asc())
            .limit(1)
        )
        video = result.scalar_one_or_none()
        if video is None:
            return None

        video_bytes = (MEDIA_ROOT / video.video_path).read_bytes()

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
    passed, fail_reason = _evaluate(pulse_score, hook_score)

    async with get_session() as session:
        fresh_video = await session.get(Video, video.id)
        fresh_video.vidpulse_score = pulse_score
        fresh_video.vidpulse_report_url = analysis["report_url"]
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
                    f"-> {'PASS' if passed else f'BLOCKED ({fail_reason}, will not be published)'} "
                    f"report={analysis['report_url']}"
                ),
            )
        )
        await session.commit()

    return {
        "video_id": str(video.id),
        "pulse_score": pulse_score,
        "hook_score": hook_score,
        "passed": passed,
        "report_url": analysis["report_url"],
    }
