"""Classifies why a video under/overperformed, using its real +7d
YouTube Analytics row (analytics_collector's output) - CLAUDE.md section
6's feedback loop. Produces one PerformanceLesson per video and moves it
to ANALYZED; idea_gen reads recent lessons as extra context for new briefs.
"""

import uuid
from pathlib import Path

from sqlalchemy import select

from shared.db import get_session
from shared.llm_client import LLMClient
from shared.models import PerformanceLesson, StateTransition, Video, VideoAnalytics, VideoState

ROOT = Path(__file__).resolve().parents[2]
PROMPT_PATH = ROOT / "prompts" / "performance_analyzer" / "v1.md"

SCHEMA = {
    "type": "object",
    "properties": {
        "classification": {
            "type": "string",
            "enum": ["hook", "thumbnail", "topic", "retention_pacing", "no_significant_issue", "insufficient_data"],
        },
        "confidence": {"type": "number"},
        "reasoning": {"type": "string"},
        "suggested_action": {"type": "string"},
    },
    "required": ["classification", "confidence", "reasoning", "suggested_action"],
    "additionalProperties": False,
}


def _script_opening(script: str | None, word_limit: int = 150) -> str:
    if not script:
        return "(no script text available)"
    words = script.split()
    return " ".join(words[:word_limit])


def _retention_sample(retention_curve: list | None, step: int = 10) -> str:
    if not retention_curve:
        return "(no retention data available)"
    sampled = retention_curve[::step] or retention_curve
    return ", ".join(
        f"{row.get('elapsedVideoTimeRatio')}->{row.get('audienceWatchRatio')}" for row in sampled
    )


def _shorts_comparison(shorts_analytics: VideoAnalytics | None) -> str:
    if shorts_analytics is None:
        return "(no companion Shorts upload, or its +7d data isn't in yet)"
    return (
        f"views={shorts_analytics.views}, "
        f"average_view_percentage={shorts_analytics.average_view_percentage}, "
        f"subscribers_gained={shorts_analytics.subscribers_gained}"
    )


async def _due_videos() -> list[Video]:
    async with get_session() as session:
        already_analyzed = await session.execute(select(PerformanceLesson.video_id))
        analyzed_ids = {row[0] for row in already_analyzed.all()}

        result = await session.execute(
            select(Video).where(Video.state.in_([VideoState.UPLOADED, VideoState.PUBLISHED]))
        )
        candidates = list(result.scalars().all())
    return [v for v in candidates if v.id not in analyzed_ids]


async def run_performance_analyzer() -> int:
    client = LLMClient()
    template = PROMPT_PATH.read_text(encoding="utf-8")
    analyzed = 0

    for video in await _due_videos():
        async with get_session() as session:
            result = await session.execute(
                select(VideoAnalytics).where(
                    VideoAnalytics.video_id == video.id,
                    VideoAnalytics.window == "7d",
                    VideoAnalytics.kind == "long",
                )
            )
            analytics = result.scalar_one_or_none()
            if analytics is None:
                continue  # +7d window not due/collected yet

            shorts_result = await session.execute(
                select(VideoAnalytics).where(
                    VideoAnalytics.video_id == video.id,
                    VideoAnalytics.window == "7d",
                    VideoAnalytics.kind == "shorts",
                )
            )
            shorts_analytics = shorts_result.scalar_one_or_none()
            if shorts_analytics is None and video.shorts_youtube_video_id:
                continue  # the Short has its own publish slot; ANALYZED would stop its collection

        prompt = template.format(
            sub_niche=video.sub_niche or "unset",
            concept_anchor=video.concept_anchor or "unset",
            title=video.title or "unset",
            script_opening=_script_opening(video.script),
            views=analytics.views,
            likes=analytics.likes,
            comments=analytics.comments,
            average_view_duration_s=analytics.average_view_duration_s,
            average_view_percentage=analytics.average_view_percentage,
            subscribers_gained=analytics.subscribers_gained,
            impressions=analytics.impressions,
            impressions_ctr=analytics.impressions_ctr,
            traffic_sources=analytics.traffic_sources,
            retention_curve_sample=_retention_sample(analytics.retention_curve),
            shorts_comparison=_shorts_comparison(shorts_analytics),
        )

        verdict = await client.generate_json(prompt=prompt, schema=SCHEMA, max_tokens=1024)

        async with get_session() as session:
            session.add(
                PerformanceLesson(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    classification=verdict["classification"],
                    confidence=verdict["confidence"],
                    reasoning=verdict["reasoning"],
                    suggested_action=verdict["suggested_action"],
                )
            )
            fresh_video = await session.get(Video, video.id)
            from_state = fresh_video.state
            fresh_video.state = VideoState.ANALYZED
            session.add(
                StateTransition(
                    id=uuid.uuid4(),
                    video_id=video.id,
                    from_state=from_state,
                    to_state=VideoState.ANALYZED,
                    reason=f"performance_analyzer: classification={verdict['classification']}, confidence={verdict['confidence']:.2f}",
                )
            )
            await session.commit()
        analyzed += 1

    return analyzed
