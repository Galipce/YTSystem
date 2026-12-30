"""Originality gate per CLAUDE.md section 2: every script must be embedded
and compared against the channel's last N *already-passed* scripts before
it's allowed to leave production. Below-threshold videos are REJECTED and
the channel's next idea starts (spec 0011) - they never silently advance,
matching "esik altindaki videolar uretimden cikamaz".

Embedding model: sentence-transformers/all-MiniLM-L6-v2, CPU-only. No
external API needed for this (Anthropic has no embeddings endpoint; this
avoids a 4th paid provider for a single similarity check) and the model is
small enough to run inside a plain worker container.

Threshold is a heuristic (see ORIGINALITY_THRESHOLD below) calibrated on
the first two real generated scripts in this channel (Kahneman/loss-aversion
vs. Ainsworth/attachment) rather than guessed blind - see
docs/decisions/0005-originality-gate-embeddings.md for the actual numbers. It
should be revisited once more real scripts exist.
"""

import logging
import uuid
from datetime import datetime, timezone
from functools import lru_cache

from sqlalchemy import select

from shared import fact_check
from shared.db import claim_oldest_video, get_session
from shared.models import StateTransition, Video, VideoState
from shared.queue import enqueue_up_to, trigger_idea_gen_if_room

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
LOOKBACK_N = 10  # compare against the channel's last N already-passed scripts

# Cosine similarity above this -> too close to an existing script -> blocked.
# originality_score = (1 - max_similarity) * 100, so this is score < 45 fails.
SIMILARITY_REJECT_THRESHOLD = 0.55

PASSED_STATES = [
    VideoState.ORIGINALITY_PASSED,
    VideoState.ASSETS_READY,
    VideoState.ASSEMBLED,
    VideoState.METADATA_READY,
    VideoState.PENDING_REVIEW,
    VideoState.APPROVED,
    VideoState.UPLOADED,
    VideoState.PUBLISHED,
    VideoState.ANALYZED,
]


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(EMBEDDING_MODEL)


def _cosine_similarity(a, b) -> float:
    import numpy as np

    a = np.asarray(a)
    b = np.asarray(b)
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


async def run_originality_gate() -> dict | None:
    async with get_session() as session:
        video_id = await claim_oldest_video(
            session, Video.state == VideoState.SCRIPTED, Video.originality_score.is_(None)
        )
        if video_id is None:
            return None
        video = await session.get(Video, video_id)

        history_result = await session.execute(
            select(Video.id, Video.script, Video.title)
            .where(
                Video.state.in_(PASSED_STATES),
                Video.id != video.id,
                Video.script.is_not(None),
                Video.channel_id == video.channel_id,
            )
            .order_by(Video.created_at.desc())
            .limit(LOOKBACK_N)
        )
        history = history_result.all()

        model = _model()
        new_embedding = model.encode(video.script, normalize_embeddings=False)

        max_similarity = 0.0
        closest_id = None
        closest_title = None
        for hist_id, hist_script, hist_title in history:
            hist_embedding = model.encode(hist_script, normalize_embeddings=False)
            sim = _cosine_similarity(new_embedding, hist_embedding)
            if sim > max_similarity:
                max_similarity = sim
                closest_id = hist_id
                closest_title = hist_title

        originality_score = (1 - max_similarity) * 100.0
        passed = max_similarity <= SIMILARITY_REJECT_THRESHOLD

        video.originality_score = originality_score
        video.claimed_at = None  # release the claim now, not after grace_seconds - see Video.claimed_at's docstring
        # Spec 0011, requirement 5: a failed check rejects the video at once
        # and the channel's next idea starts (under the production limits).
        # The old path - stay SCRIPTED, self_heal rewrites the same idea twice
        # 70 min apart - never passed on 2026-12-08: the collision is at the
        # concept level, and each rewrite cost two Claude requests.
        video.state = VideoState.ORIGINALITY_PASSED if passed else VideoState.REJECTED
        if passed and video.fact_check is None and video.assets_manifest is None:
            video.fact_check = fact_check.start(datetime.now(timezone.utc))  # spec 0030: the 24 h count from here

        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.SCRIPTED,
                to_state=VideoState.ORIGINALITY_PASSED if passed else VideoState.REJECTED,
                reason=(
                    f"originality_gate: score={originality_score:.1f} "
                    f"max_similarity={max_similarity:.3f} "
                    f"vs closest={closest_title!r} ({closest_id}) "
                    f"compared_against={len(history)} -> "
                    + ("PASS" if passed else "REJECTED (new idea queued)")
                ),
            )
        )
        await session.commit()

        if not passed:
            await trigger_idea_gen_if_room(video.channel_id)

        if passed:
            # Chained immediately - see script_gen's identical comment for
            # why (2026-08-23). enqueue_up_to (2026-08-24): sweeps up
            # backlog too - see shared/queue.py's docstring. Spec 0030: the
            # fact check stands between this gate and narration.
            await enqueue_up_to("check_facts", "script_gen", 1, fact_check.check_due())
        return {
            "video_id": str(video.id),
            "originality_score": originality_score,
            "max_similarity": max_similarity,
            "passed": passed,
            "compared_against": len(history),
        }
