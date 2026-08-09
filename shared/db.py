import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.sql import func
from sqlalchemy.sql.expression import ColumnExpressionArgument

from shared.config import settings

engine = create_async_engine(settings.database_url, pool_pre_ping=True)
async_session_factory = async_sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


@asynccontextmanager
async def get_session() -> AsyncIterator[AsyncSession]:
    async with async_session_factory() as session:
        yield session


async def claim_oldest_video(session: AsyncSession, *conditions: ColumnExpressionArgument) -> uuid.UUID | None:
    """Every pipeline stage picks its "oldest eligible video" the same
    way; this makes that pick atomic instead of a plain SELECT. Found for
    real: firing a stage's trigger more than once in quick succession
    (three manual check_quality enqueues landed in the same worker burst)
    let all of them pick the *same* video before any had written back,
    running three full VidPulse analyses on it. FOR UPDATE SKIP LOCKED
    makes genuinely simultaneous pickers skip a row someone else already
    has; bumping updated_at here - not only at the job's eventual final
    write - also restarts self_heal_pipeline's staleness window from the
    moment work actually began, so it won't mistake a slow-but-healthy
    in-flight job for a stuck one and re-trigger it.

    Caller must import Video itself (avoids a shared.db <-> shared.models
    import cycle) and pass conditions exactly like `.where(*conditions)`;
    commits immediately so the row lock is held only for this pick, not
    across the caller's subsequent (possibly slow) work.
    """
    from shared.models import Video  # local import: shared.models imports shared.db's Base

    result = await session.execute(
        select(Video.id).where(*conditions).order_by(Video.created_at.asc()).limit(1).with_for_update(skip_locked=True)
    )
    row = result.first()
    if row is None:
        return None
    video_id = row[0]
    await session.execute(update(Video).where(Video.id == video_id).values(updated_at=func.now()))
    await session.commit()
    return video_id
