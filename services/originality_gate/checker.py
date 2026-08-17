"""Originality gate per CLAUDE.md section 2: every script must be embedded
and compared against the channel's last N *already-passed* scripts before
it's allowed to leave production. Below-threshold videos stay in SCRIPTED
forever (blocked) rather than silently advancing — a human/rewrite has to
break the tie, matching "esik altindaki videolar uretimden cikamaz".

Embedding model: sentence-transformers/all-MiniLM-L6-v2, CPU-only. No
external API needed for this (Anthropic has no embeddings endpoint; this
avoids a 4th paid provider for a single similarity check) and the model is
small enough to run inside a plain worker container.

Threshold is a heuristic (see ORIGINALITY_THRESHOLD below) calibrated on
the first two real generated scripts in this channel (Kahneman/loss-aversion
vs. Ainsworth/attachment) rather than guessed blind - see
docs/adr/0005-originality-gate-embeddings.md for the actual numbers. It
should be revisited once more real scripts exist.
"""

import logging
import uuid
from functools import lru_cache

from sqlalchemy import select

from shared.db import claim_oldest_video, get_session
from shared.models import StateTransition, Video, VideoState

logger = logging.getLogger(__name__)

EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
LOOKBACK_N = 10  # compare against the channel's last N already-passed scripts

# MiniLM-L6-v2's max_seq_length is 256 tokens (~200 words) - a plain
# model.encode(script) on this channel's 1300-1700 word scripts silently
# truncates to just the opening (the Hook + the start of Concept-explained,
# see prompts/script_gen/v1.md's structure), which is exactly the part
# every script in this niche is most alike by design (fixed 5-step
# structure, same "relatable everyday moment" hook style). Found for real
# (2026-08-18): every rejection's "closest match" was driven by hook/example
# overlap, and 4 genuinely new, never-before-used concepts still scored
# 31-42 on their very first attempt - the gate had never actually seen
# anything past their opening ~200 words, so real differentiation later in
# the script (the actual concept explanation, the real-world resonance
# section) never had a chance to count. Chunk the script and mean-pool the
# chunk embeddings instead, so the whole document contributes.
CHUNK_WORDS = 180  # comfortable margin under the 256-token limit for subword tokenization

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


def _embed_full_script(model, text: str):
    """See CHUNK_WORDS comment above - a naive model.encode(text) call
    would silently only embed the first ~200 words. Splitting into
    word-count chunks and mean-pooling their embeddings lets the whole
    script (including where scripts actually diverge) contribute to the
    similarity comparison, not just the structurally-similar opening."""
    import numpy as np

    words = text.split()
    chunks = [" ".join(words[i : i + CHUNK_WORDS]) for i in range(0, len(words), CHUNK_WORDS)] or [text]
    chunk_embeddings = model.encode(chunks, normalize_embeddings=False)
    return np.mean(chunk_embeddings, axis=0)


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
            .where(Video.state.in_(PASSED_STATES), Video.id != video.id, Video.script.is_not(None))
            .order_by(Video.created_at.desc())
            .limit(LOOKBACK_N)
        )
        history = history_result.all()

        model = _model()
        new_embedding = _embed_full_script(model, video.script)

        max_similarity = 0.0
        closest_id = None
        closest_title = None
        for hist_id, hist_script, hist_title in history:
            hist_embedding = _embed_full_script(model, hist_script)
            sim = _cosine_similarity(new_embedding, hist_embedding)
            if sim > max_similarity:
                max_similarity = sim
                closest_id = hist_id
                closest_title = hist_title

        originality_score = (1 - max_similarity) * 100.0
        passed = max_similarity <= SIMILARITY_REJECT_THRESHOLD

        video.originality_score = originality_score
        if passed:
            video.state = VideoState.ORIGINALITY_PASSED
        # else: state stays SCRIPTED, but originality_score is now set, so
        # this video won't be re-picked up by this query again - it's
        # blocked until a human rewrites it (originality_score reset to NULL).

        session.add(
            StateTransition(
                id=uuid.uuid4(),
                video_id=video.id,
                from_state=VideoState.SCRIPTED,
                to_state=VideoState.ORIGINALITY_PASSED if passed else VideoState.SCRIPTED,
                reason=(
                    f"originality_gate: score={originality_score:.1f} "
                    f"max_similarity={max_similarity:.3f} "
                    f"vs closest={closest_title!r} ({closest_id}) "
                    f"compared_against={len(history)} -> {'PASS' if passed else 'BLOCKED'}"
                ),
            )
        )
        await session.commit()

        return {
            "video_id": str(video.id),
            "originality_score": originality_score,
            "max_similarity": max_similarity,
            "passed": passed,
            "compared_against": len(history),
        }
