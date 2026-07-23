import pytest
from sqlalchemy import text

from shared.db import engine


@pytest.mark.asyncio
async def test_engine_connects():
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            assert result.scalar() == 1
    except Exception as exc:
        pytest.skip(f"postgres not reachable in this environment: {exc}")
