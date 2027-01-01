import enum
import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, Float, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from shared.db import Base


class VideoState(str, enum.Enum):
    """Pipeline states per CLAUDE.md section 4."""

    IDEA = "IDEA"
    SCRIPTED = "SCRIPTED"
    ORIGINALITY_PASSED = "ORIGINALITY_PASSED"
    ASSETS_READY = "ASSETS_READY"
    ASSEMBLED = "ASSEMBLED"
    METADATA_READY = "METADATA_READY"
    PENDING_REVIEW = "PENDING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"  # human review gate outcome - terminal until manually reworked
    UPLOADED = "UPLOADED"
    PUBLISHED = "PUBLISHED"
    ANALYZED = "ANALYZED"


class Channel(Base):
    """One YouTube channel this system produces for. Multi-channel support:
    `slug` keys both the URL namespace (dashboard, config/channels/<slug>/)
    and prompt file naming (prompts/<service>/<slug>_v1.md). Credentials
    live here, in Postgres, rather than as more env vars - found live
    2026-08-22 that Dokploy silently regenerates this app's .env on every
    deploy, wiping any custom var not also added through its panel UI
    (bit YOUTUBE_REFRESH_TOKEN twice in one session); Postgres is never
    touched by a Dokploy deploy. Plaintext here matches today's plaintext
    .env - not a regression, encryption-at-rest is a separate future item."""

    __tablename__ = "channels"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    slug: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    niche: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="active")  # "active" | "paused" | "placeholder"
    youtube_channel_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # real UC... ID, display/links only
    youtube_handle: Mapped[str | None] = mapped_column(String(64), nullable=True)  # "@mindpatternspsych", for about/privacy pages
    youtube_client_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    youtube_client_secret: Mapped[str | None] = mapped_column(String(255), nullable=True)
    youtube_refresh_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    youtube_proxy_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    youtube_daily_quota_units: Mapped[int] = mapped_column(Integer, nullable=False, default=10000)
    youtube_playlist_id_all_episodes: Mapped[str | None] = mapped_column(String(64), nullable=True)
    youtube_category_id: Mapped[str] = mapped_column(String(8), nullable=False, default="27")  # YouTube video category, e.g. "27" Education
    tts_voice_id: Mapped[str | None] = mapped_column(String(64), nullable=True)  # ElevenLabs voice, per-channel tone
    thumbnail_accent_color: Mapped[str | None] = mapped_column(String(7), nullable=True)  # hex, e.g. "#C41E1E"
    script_target_words_min: Mapped[int] = mapped_column(Integer, nullable=False, default=1300)
    script_target_words_max: Mapped[int] = mapped_column(Integer, nullable=False, default=1700)
    script_min_words_hard_floor: Mapped[int] = mapped_column(Integer, nullable=False, default=1034)
    # Spec 0013: kept in Postgres, not redis - redis has no volume, and a restart must
    # neither forget the wait nor send a second running-low alert the same day.
    idea_refused_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # two refused ideas in one trigger: no idea before this (the next idea cron slot)
    concept_low_alert_on: Mapped[date | None] = mapped_column(Date, nullable=True)  # UTC day the "few concepts left" alert went out
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(255), nullable=False)  # dead free-text label, superseded by channel_id - kept harmless for readability
    channel_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("channels.id"), nullable=True, index=True)
    niche: Mapped[str] = mapped_column(String(255), nullable=False)
    state: Mapped[VideoState] = mapped_column(
        Enum(VideoState, name="video_state"), nullable=False, default=VideoState.IDEA
    )
    title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sub_niche: Mapped[str | None] = mapped_column(String(128), nullable=True)  # idea_gen: long-tail targeting bucket, config/sub_niches.yaml
    concept_anchor: Mapped[str | None] = mapped_column(String(255), nullable=True)  # idea_gen: named psychological concept
    brief: Mapped[str | None] = mapped_column(Text, nullable=True)  # idea_gen output (concept/angle/hook, see prompts/idea_gen)
    script: Mapped[str | None] = mapped_column(Text, nullable=True)  # script_gen output (narration text)
    format_rules: Mapped[str | None] = mapped_column(String(16), nullable=True)  # spec 0014: script written under these format rules (shared.format_rules.MARK); NULL = before deploy, never checked
    main_actor: Mapped[str | None] = mapped_column(String(120), nullable=True)  # spec 0014, Delta Ledger: the company/organization/person the anchor's claim is about
    sources: Mapped[list | None] = mapped_column(JSON, nullable=True)  # spec 0017, Delta Ledger: the script's distinct sources, one "publisher, document" line each (shared/actors.py)
    script_structure: Mapped[str | None] = mapped_column(String(40), nullable=True)  # spec 0019: the episode structure id (config/channels/<slug>/structures.yaml) the script followed; NULL = before deploy
    owner_note: Mapped[str | None] = mapped_column(String(200), nullable=True)  # spec 0019: the owner's note, added to the long-form description above the sources; NULL = none
    narrated_seconds: Mapped[float | None] = mapped_column(Float, nullable=True)  # spec 0014: assembled long-form duration, checked by quality_gate
    unique_angle: Mapped[str | None] = mapped_column(Text, nullable=True)  # script_gen: the comparison/contrast/takeaway the script commits to, see docs/decisions/0019
    shorts_segment: Mapped[str | None] = mapped_column(Text, nullable=True)  # verbatim excerpt of `script` for the Shorts cut
    shorts_title: Mapped[str | None] = mapped_column(Text, nullable=True)  # metadata_gen: Shorts-specific title, not the long-form title reused
    shorts_description: Mapped[str | None] = mapped_column(Text, nullable=True)  # metadata_gen: written-for-viewers Shorts description, not shorts_segment's spoken narration text
    cta_line: Mapped[str | None] = mapped_column(Text, nullable=True)  # script_gen: spoken like/comment/subscribe closing beat, narrated over the extended final scene (see services/assembler)
    originality_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # originality_gate: 0-100, higher = more distinct from recent scripts
    script_retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # how many times a blocked script was auto-rewritten before spec 0011 (rewrites removed; column kept for history)
    stale_retrigger_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # scheduler.self_heal_pipeline: consecutive re-triggers at stale_retrigger_state with zero progress, see STALE_ALERT_THRESHOLD
    stale_retrigger_state: Mapped[VideoState | None] = mapped_column(Enum(VideoState, name="video_state"), nullable=True)  # which state stale_retrigger_count is counting - a state change resets the count instead of carrying it over from a prior stage
    assets_manifest: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # asset_gen: scene narration/image/audio file map, see services/asset_gen
    video_path: Mapped[str | None] = mapped_column(Text, nullable=True)  # assembler output, relative to data/media/
    shorts_video_path: Mapped[str | None] = mapped_column(Text, nullable=True)  # assembler output, relative to data/media/
    ai_visual_ratio: Mapped[float | None] = mapped_column(Float, nullable=True)  # assembler: fraction of runtime that's unedited AI-generated (non-stock) visuals, see docs/decisions/0019
    edit_coherence_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # quality_gate: vision-LLM check that the cut hangs together, see docs/decisions/0019
    thumbnail_path: Mapped[str | None] = mapped_column(Text, nullable=True)  # thumbnail_gen output, relative to data/media/
    thumbnail_concept: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # spec 0023: idea_gen {focal_subject, hook, accent_word, style}; NULL = made before 0023 (one thumbnail, no selector)
    thumbnail_variants: Mapped[list | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # spec 0023: thumbnail_gen [{path, hook, accent_word, layout, framing, fallback, image_source, credit}]: three for a spec 0023 long-form video, one since spec 0025 (+ design, slot 1-5, made_at)
    thumbnail_selected: Mapped[int | None] = mapped_column(Integer, nullable=True)  # spec 0023: index into thumbnail_variants the owner picked at review (0 = first, the default); thumbnail_path follows it
    search_term: Mapped[str | None] = mapped_column(String(120), nullable=True)  # spec 0024: the search term the idea targets and the long-form title leads with; NULL = written before 0024 (old title rules apply)
    search_demand: Mapped[str | None] = mapped_column(String(16), nullable=True)  # spec 0024: shared.search_demand - "found" | "not_found" (3 attempts failed) | "not_checked" (suggestion source did not answer)
    fact_check: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # spec 0030: shared/fact_check.py - status, claims with verdict and source, corrections; NULL = made before the check
    metadata_titles: Mapped[list | None] = mapped_column(JSON, nullable=True)  # metadata_gen: [{text, rationale}] A/B title variants
    metadata_description: Mapped[str | None] = mapped_column(Text, nullable=True)  # metadata_gen output
    metadata_tags: Mapped[list | None] = mapped_column(JSON, nullable=True)  # metadata_gen: search tags
    metadata_chapters: Mapped[list | None] = mapped_column(JSON, nullable=True)  # metadata_gen: [{label, start_s}], real audio-derived timestamps
    localizations: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # metadata_gen: {lang_code: {title, description}}, see docs/decisions/0020
    metadata_validation: Mapped[dict | None] = mapped_column(JSON(none_as_null=True), nullable=True)  # spec 0008: shared/youtube_metadata.validate(); NULL = not validated
    contains_synthetic_media: Mapped[bool | None] = mapped_column(Boolean, nullable=True)  # AI disclosure flag, CLAUDE.md section 2
    youtube_video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # uploader output, the real YouTube video ID
    shorts_youtube_video_id: Mapped[str | None] = mapped_column(String(32), nullable=True)  # uploader output: the Shorts cut's own separate YouTube video ID
    scheduled_publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # uploader: the long-form video's real YouTube publishAt, also this channel's queue cursor - see services/uploader/generator.py's _next_publish_at
    shorts_scheduled_publish_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # same, for the Shorts cut's own separate queue
    related_video: Mapped[str | None] = mapped_column(String(16), nullable=True)  # spec 0015: NULL = Short uploaded before deploy (never listed/reminded), 'pending' at upload, 'reminded', 'set' by the owner
    uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)  # set by uploader; the +48h/+7d analytics windows count from the publish slot, from this only without one
    vidpulse_score: Mapped[float | None] = mapped_column(Float, nullable=True)  # quality_gate: VidPulse Pulse Score (0-100)
    vidpulse_report_url: Mapped[str | None] = mapped_column(String(512), nullable=True)  # quality_gate: link to the full VidPulse report
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    # claim_oldest_video's own claim marker (shared/db.py) - deliberately
    # separate from updated_at, which onupdate bumps on EVERY write
    # including a stage's own final "I'm done" commit. Found for real
    # 2026-08-25: that overlap made every event-driven chain trigger
    # (enqueue_up_to firing the instant a stage finishes) instantly no-op
    # on its first attempt, because the finishing stage's own commit had
    # just bumped updated_at, which claim_oldest_video's grace_seconds
    # window then read as "someone might still be working on this" -
    # for originality_gate -> asset_gen specifically (grace_seconds=6000)
    # this meant every video sat for ~100 real minutes before asset_gen
    # could ever actually claim it, no matter how "immediate" the trigger
    # was. A stage now clears this to None in the same commit that
    # advances the video, so the very next stage's immediate claim sees
    # an unclaimed row right away; only claim_oldest_video itself ever
    # sets it (on grant), so a row a job crashed on (never reaching its
    # own success write) still falls back to the existing grace_seconds
    # timeout - same self-healing behavior as before, just no longer
    # confused with ordinary business writes.
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    transitions: Mapped[list["StateTransition"]] = relationship(
        back_populates="video", order_by="StateTransition.created_at"
    )


class StateTransition(Base):
    __tablename__ = "state_transitions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id"), nullable=False)
    from_state: Mapped[VideoState | None] = mapped_column(Enum(VideoState, name="video_state"), nullable=True)
    to_state: Mapped[VideoState] = mapped_column(Enum(VideoState, name="video_state"), nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    video: Mapped["Video"] = relationship(back_populates="transitions")


class TrendSnapshot(Base):
    """Raw demand signal collected by trend_collector (CLAUDE.md section 5.1/5.2)."""

    __tablename__ = "trend_snapshots"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(64), nullable=False)  # "google_trends" | "youtube_trending"
    geo: Mapped[str] = mapped_column(String(8), nullable=False)
    category: Mapped[str | None] = mapped_column(String(128), nullable=True)
    keyword: Mapped[str] = mapped_column(Text, nullable=False)  # unbounded: some Trends "rising" queries are full sentences
    metric_type: Mapped[str] = mapped_column(String(32), nullable=False)  # "rising_pct" | "view_count" | etc.
    value: Mapped[float] = mapped_column(Float, nullable=False)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PolicyUpdate(Base):
    """Platform/policy changelog entry collected by platform_watcher (CLAUDE.md section 5.1)."""

    __tablename__ = "policy_updates"
    __table_args__ = (UniqueConstraint("url", name="uq_policy_updates_url"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    source: Mapped[str] = mapped_column(String(64), nullable=False)  # "youtube_blog" | "creator_insider"
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    url: Mapped[str] = mapped_column(String(1024), nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    relevance: Mapped[str | None] = mapped_column(String(16), nullable=True)  # "high" | "medium" | "low"


class NicheScore(Base):
    """Scored niche candidate per the CLAUDE.md section 5.2 model (0-100)."""

    __tablename__ = "niche_scores"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    niche: Mapped[str] = mapped_column(String(128), nullable=False)
    geo: Mapped[str] = mapped_column(String(8), nullable=False)
    demand_score: Mapped[float] = mapped_column(Float, nullable=False)
    competition_score: Mapped[float] = mapped_column(Float, nullable=False)
    rpm_score: Mapped[float] = mapped_column(Float, nullable=False)
    producibility_score: Mapped[float] = mapped_column(Float, nullable=False)
    policy_risk_score: Mapped[float] = mapped_column(Float, nullable=False)
    multilingual_score: Mapped[float] = mapped_column(Float, nullable=False)
    total_score: Mapped[float] = mapped_column(Float, nullable=False)
    computed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class LlmSpendMonth(Base):
    """Running Anthropic spend for one UTC calendar month (spec 0002, ADR 0022).

    Written only by shared/llm_spend.py with single-row UPDATE ... RETURNING,
    so several worker processes can add to it and claim an alert at the same
    time without a lock. An alert column is set when its Telegram message is
    being sent and reset to NULL if delivery fails."""

    __tablename__ = "llm_spend_months"

    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # "YYYY-MM", UTC
    total_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, default=Decimal("0"))
    alert_70_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alert_cap_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ImageSpendMonth(Base):
    """Running image-model spend for one UTC calendar month (spec 0023, ADR 0024).

    Written only by shared/image_spend.py with single-row statements: a reservation is one
    conditional UPDATE (total + price <= cap), so the cap holds across workers without a lock.
    cap_alert_day holds the UTC day ("YYYY-MM-DD") the cap message was last claimed - one a day."""

    __tablename__ = "image_spend_months"

    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # "YYYY-MM", UTC
    total_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), nullable=False, default=Decimal("0"))
    alert_70_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cap_alert_day: Mapped[str | None] = mapped_column(String(10), nullable=True)


class LlmUsageDay(Base):
    """Claude Code CLI attempts in one UTC day on the subscription path (spec
    0003, ADR 0023). Written only by shared/llm_allowance.py, with the same
    single-row statements and alert claims as LlmSpendMonth."""

    __tablename__ = "llm_usage_days"

    day: Mapped[str] = mapped_column(String(10), primary_key=True)  # "YYYY-MM-DD", UTC
    requests: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    alert_80_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alert_cap_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # The allowance each alert fired at: a higher allowance the same day re-arms it.
    alert_80_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)
    alert_cap_cap: Mapped[int | None] = mapped_column(Integer, nullable=True)


class LlmPause(Base):
    """Single row (id=1): until when the subscription's usage limit holds text
    work (spec 0003). Replaced on every new limit; its alert is claimed once."""

    __tablename__ = "llm_pauses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    reason: Mapped[str] = mapped_column(String(300), nullable=False)
    alert_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class VideoAnalytics(Base):
    """Real YouTube Analytics API pull for one uploaded video, one +48h/+7d
    window (CLAUDE.md section 6). analytics_collector writes these;
    performance_analyzer reads the "7d" row to classify underperformance."""

    __tablename__ = "video_analytics"
    __table_args__ = (
        UniqueConstraint("video_id", "window", "kind", name="uq_video_analytics_video_window_kind"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id"), nullable=False)
    window: Mapped[str] = mapped_column(String(8), nullable=False)  # "48h" | "7d"
    kind: Mapped[str] = mapped_column(String(8), nullable=False, default="long")  # "long" | "shorts"
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)
    likes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    comments: Mapped[int | None] = mapped_column(Integer, nullable=True)
    average_view_duration_s: Mapped[float | None] = mapped_column(Float, nullable=True)
    average_view_percentage: Mapped[float | None] = mapped_column(Float, nullable=True)
    subscribers_gained: Mapped[int | None] = mapped_column(Integer, nullable=True)
    impressions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    impressions_ctr: Mapped[float | None] = mapped_column(Float, nullable=True)
    traffic_sources: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{"insightTrafficSourceType": ..., "views": ...}, ...]
    retention_curve: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{"elapsedVideoTimeRatio": ..., "audienceWatchRatio": ...}, ...]
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PerformanceLesson(Base):
    """performance_analyzer's structured verdict on why a video under/over-
    performed (CLAUDE.md section 6: "yapılandırılmış ders olarak geri
    yazar") - idea_gen reads recent rows as extra context for new briefs."""

    __tablename__ = "performance_lessons"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    video_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("videos.id"), nullable=False)
    classification: Mapped[str] = mapped_column(String(32), nullable=False)  # "hook" | "thumbnail" | "topic" | "retention_pacing" | "no_significant_issue" | "insufficient_data"
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    reasoning: Mapped[str] = mapped_column(Text, nullable=False)  # Turkish, for the dashboard/human
    suggested_action: Mapped[str] = mapped_column(Text, nullable=False)  # Turkish, for the dashboard/human
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CompetitorInsight(Base):
    """competitor_scout: a real, high-performing (>=1M views, last 90
    days) video in this niche, run through VidPulse for its STRUCTURAL
    pattern only (hook type, beat/pacing outline, pulse score) -
    deliberately never the transcript or any wording. CLAUDE.md section 2
    forbids reusing another creator's material; idea_gen may learn "this
    shape of hook/pacing works," never anything recognizable as copied."""

    __tablename__ = "competitor_insights"
    __table_args__ = (UniqueConstraint("youtube_video_id", name="uq_competitor_insights_video_id"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    sub_niche: Mapped[str] = mapped_column(String(128), nullable=False)
    youtube_video_id: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    channel_title: Mapped[str | None] = mapped_column(String(255), nullable=True)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False)
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="found")  # "found" | "analyzed" | "failed"
    hook_type: Mapped[str | None] = mapped_column(String(255), nullable=True)
    structural_pattern_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    structural_pattern_beats: Mapped[list | None] = mapped_column(JSON, nullable=True)  # [{"label", "start_s"}]
    pulse_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    vidpulse_report_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    analyzed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PublishedVideo(Base):
    """A video already published on a channel, imported from its public page
    (spec 0007) so idea_gen does not repeat it. History only: kept apart from
    `videos`, which every production stage, review, upload and analytics job
    claims from by state - an imported video can never enter any of them."""

    __tablename__ = "published_videos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("channels.id"), nullable=False, index=True)
    youtube_video_id: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Spec 0013: the trusted-list concept this video covers. concept_mapped_by NULL = not
    # mapped yet; mapped with concept NULL = "no listed concept". "owner" is never
    # overwritten by "pipeline" or "auto" (scripts/map_concepts.py).
    concept: Mapped[str | None] = mapped_column(String(255), nullable=True)
    concept_mapped_by: Mapped[str | None] = mapped_column(String(16), nullable=True)  # "pipeline" | "auto" | "owner"
    # Spec 0017: which tab the video came from - "long" | "short"; NULL = imported before 0017
    # (counts as long-form until the next import fills it). main_actor_mapped_by NULL = not
    # mapped yet; mapped with main_actor NULL = "no single actor". "owner" is never overwritten
    # (scripts/map_actors.py).
    kind: Mapped[str | None] = mapped_column(String(8), nullable=True)
    main_actor: Mapped[str | None] = mapped_column(String(120), nullable=True)
    main_actor_mapped_by: Mapped[str | None] = mapped_column(String(16), nullable=True)  # "pipeline" | "auto" | "owner"


class StudioExport(Base):
    """Spec 0021: one YouTube Studio "Content" export the owner uploaded on /scorecard - the only
    source of per-video thumbnail impressions and click-through (shared/studio_export.py)."""

    __tablename__ = "studio_exports"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("channels.id"), nullable=False, index=True)
    range_start: Mapped[date] = mapped_column(Date, nullable=False)
    range_end: Mapped[date] = mapped_column(Date, nullable=False)  # "data as of" for impressions
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class StudioVideoStat(Base):
    """Spec 0021: one video row of a StudioExport. None = the cell was empty in the export."""

    __tablename__ = "studio_video_stats"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    export_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("studio_exports.id"), nullable=False, index=True)
    youtube_video_id: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    published_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    duration_s: Mapped[int | None] = mapped_column(Integer, nullable=True)
    views: Mapped[int | None] = mapped_column(Integer, nullable=True)
    impressions: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ctr: Mapped[float | None] = mapped_column(Float, nullable=True)
    viewed_pct: Mapped[float | None] = mapped_column(Float, nullable=True)


class ScorecardSend(Base):
    """Spec 0021: a weekly scorecard (or the week-8 report). The dashboard shows the stored
    payload, so page and message carry the same numbers. One row per week and kind; a week
    without a delivered row is sent on the next daily run (AC-8)."""

    __tablename__ = "scorecard_sends"
    __table_args__ = (UniqueConstraint("window_start", "week", "kind", name="uq_scorecard_sends_window_week_kind"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # Spec 0024: the window this send belongs to (rows sent before the restart: 2026-12-14), so
    # the restarted window's week 1 is not blocked by the original window's week 1.
    window_start: Mapped[date] = mapped_column(Date, nullable=False, default=date(2026, 12, 14),
                                               server_default="2026-12-14")
    week: Mapped[int] = mapped_column(Integer, nullable=False)  # 1-8, the last completed window week
    kind: Mapped[str] = mapped_column(String(8), nullable=False)  # "weekly" | "final"
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    # Review r1, H-1 / L-1: stored before the send, so the page has it even when Telegram refuses;
    # a week whose row is not delivered is sent again on the next daily run.
    delivered: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class MeasurementWindow(Base):
    """Spec 0024 (Requirement 1): a restart of the spec 0021 measurement window. Migration 0039
    inserts the row on the deploy day; `start` is the first Monday after it. No row = the
    original window (2026-12-14); the latest `start` counts (0040, spec 0028, records a second
    restart). Only dates move: thresholds and the rule stay in code."""

    __tablename__ = "measurement_windows"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    start: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    recorded_on: Mapped[date] = mapped_column(Date, nullable=False)  # the deploy day (Europe/Istanbul)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class SubNichePlaylist(Base):
    """Spec 0024 (Requirement 10): a sub-niche's playlist created by an approved channel-change
    list. The uploader reads this first, then the sub_niches.yaml `playlist_id` (the yaml ships
    inside the image, so a playlist made at runtime cannot live there)."""

    __tablename__ = "sub_niche_playlists"
    __table_args__ = (UniqueConstraint("channel_id", "sub_niche", name="uq_sub_niche_playlists_channel_sub_niche"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("channels.id"), nullable=False, index=True)
    sub_niche: Mapped[str] = mapped_column(String(128), nullable=False)
    playlist_id: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ChannelChangeProposal(Base):
    """Spec 0024 (Requirement 12): the exact playlist and keyword changes for one channel, shown
    to the owner before anything reaches YouTube. `payload` holds the list (and each item's
    `done` flag once applied); status waiting -> approved -> applied, or waiting -> declined."""

    __tablename__ = "channel_change_proposals"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("channels.id"), nullable=False, index=True)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="waiting")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
