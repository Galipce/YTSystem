import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, String, Text, func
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
    UPLOADED = "UPLOADED"
    PUBLISHED = "PUBLISHED"
    ANALYZED = "ANALYZED"


class Video(Base):
    __tablename__ = "videos"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    channel: Mapped[str] = mapped_column(String(255), nullable=False)
    niche: Mapped[str] = mapped_column(String(255), nullable=False)
    state: Mapped[VideoState] = mapped_column(
        Enum(VideoState, name="video_state"), nullable=False, default=VideoState.IDEA
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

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
